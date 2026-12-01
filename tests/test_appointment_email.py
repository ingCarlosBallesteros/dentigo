"""Confirmaciones posreserva: transacción, entrega y prevención de duplicados."""
from datetime import timedelta
from email.message import EmailMessage
import smtplib
import unittest
from unittest.mock import patch

from app import create_app
import appointment_email as mail
import clinic as c
from datos_cita import AppointmentContact, guardar_contacto
from extensions import db


class AppointmentEmailTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "BOOKING_VERIFICATION_MODE": "live",
            "BOOKING_SMTP_HOST": "smtp.example.org", "BOOKING_SMTP_PORT": "465",
            "BOOKING_SMTP_SECURITY": "ssl", "BOOKING_SMTP_USERNAME": "mailer",
            "BOOKING_SMTP_PASSWORD": "test-secret", "BOOKING_SMTP_FROM": "citas@example.org"})
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        c.seed_demo()
        db.session.commit()
        self.owner = "web:" + "a" * 32

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def slot(self, service, days=7):
        day = c.local_today() + timedelta(days=days)
        for _ in range(7):
            slots = c.availability(service.id, day)
            if slots:
                return slots[0]
            day += timedelta(days=1)
        self.fail("Missing test availability")

    def book(self, *, owner=None, with_contact=True, commit=True):
        service = c.active_services()[0]
        slot = self.slot(service)
        appointment = c.book(owner or self.owner, "Paciente de prueba", service.id,
                             slot["professional_id"], slot["start"])
        if with_contact:
            guardar_contacto(appointment, "paciente@example.org", "3001234567")
        if commit:
            db.session.commit()
        return appointment

    def test_booking_and_contact_rollback_also_discards_email(self):
        self.book(commit=False)
        self.assertEqual(mail.AppointmentEmail.query.count(), 1)
        db.session.rollback()
        self.assertEqual(c.Appointment.query.count(), 0)
        self.assertEqual(AppointmentContact.query.count(), 0)
        self.assertEqual(mail.AppointmentEmail.query.count(), 0)

    def test_contact_and_queue_rollback_can_be_retried_without_duplicates(self):
        appointment = self.book(with_contact=False)
        self.assertEqual(mail.AppointmentEmail.query.count(), 0)
        guardar_contacto(appointment, "paciente@example.org", "3001234567")
        db.session.rollback()
        self.assertEqual(mail.AppointmentEmail.query.count(), 0)
        guardar_contacto(appointment, "paciente@example.org", "3001234567")
        guardar_contacto(appointment, "paciente@example.org", "3001234567")
        original = mail.enqueue_confirmation(appointment)
        original.status = "accepted"
        db.session.commit()
        again = mail.enqueue_confirmation(appointment)
        db.session.commit()
        self.assertEqual(mail.AppointmentEmail.query.count(), 1)
        self.assertEqual(again.id, original.id)
        self.assertEqual(again.status, "accepted")

    def test_no_contact_cannot_queue_and_simulator_never_queues(self):
        appointment = self.book(with_contact=False)
        with self.assertRaises(ValueError):
            mail.enqueue_confirmation(appointment)
        self.book(owner="sim:573001234567")
        self.assertEqual(mail.AppointmentEmail.query.count(), 0)

    def test_worker_commits_claim_before_smtp_and_does_not_send_twice(self):
        self.book()
        messages = []
        def send(message, config):
            self.assertFalse(db.session().in_transaction())
            messages.append(message)
            return "accepted", None
        with patch.object(mail, "_send_message", side_effect=send) as sender:
            self.assertEqual(mail.work_once(), 1)
            self.assertEqual(mail.work_once(), 0)
        sender.assert_called_once()
        row = mail.AppointmentEmail.query.one()
        self.assertEqual((row.status, row.attempts), ("accepted", 1))
        self.assertIsNotNone(row.completed_at)
        self.assertEqual(messages[0]["To"], "paciente@example.org")
        self.assertEqual(messages[0]["Message-ID"], "<" + row.id + "@dentigo.online>")

    def test_cancelled_or_past_booking_is_not_sent(self):
        appointment = self.book()
        c.cancel(self.owner, appointment.code)
        db.session.commit()
        with patch.object(mail, "_send_message") as sender:
            mail.work_once()
        sender.assert_not_called()
        self.assertEqual(mail.AppointmentEmail.query.one().status, "cancelled")
        appointment = self.book()
        appointment.start_at = c.utcnow() - timedelta(minutes=1)
        db.session.commit()
        with patch.object(mail, "_send_message") as sender:
            mail.work_once()
        sender.assert_not_called()
        self.assertEqual(mail.AppointmentEmail.query.filter_by(appointment_id=appointment.id).one().status, "cancelled")

    def test_pending_mail_uses_rescheduled_appointment(self):
        appointment = self.book()
        old_start = appointment.start_at
        slot = self.slot(appointment.service, days=9)
        c.reschedule(self.owner, appointment.code, slot["professional_id"], slot["start"])
        db.session.commit()
        self.assertNotEqual(appointment.start_at, old_start)
        with patch.object(mail, "_send_message", return_value=("accepted", None)) as sender:
            mail.work_once()
        message = sender.call_args.args[0]
        calendar = next(part for part in message.walk() if part.get_content_type() == "text/calendar")
        self.assertIn("DTSTART:" + appointment.start_at.strftime("%Y%m%dT%H%M%SZ"), calendar.get_content())

    def test_safe_retries_are_bounded_and_preserve_message_identity(self):
        self.book()
        with patch.object(mail, "_send_message", return_value=("queued", "smtp_rejected")) as sender:
            for count in range(1, 4):
                mail.work_once()
                row = mail.AppointmentEmail.query.one()
                self.assertEqual(row.attempts, count)
                self.assertEqual(row.status, "queued" if count < 3 else "failed")
                if count < 3:
                    self.assertEqual(mail.work_once(), 0)
                    row.retry_at = c.utcnow() - timedelta(seconds=1)
                    db.session.commit()
            self.assertEqual(mail.work_once(), 0)
        self.assertEqual(sender.call_count, 3)
        self.assertEqual(len({call.args[0]["Message-ID"] for call in sender.call_args_list}), 1)

    def test_ambiguous_and_interrupted_sends_are_never_retried(self):
        self.book()
        with patch.object(mail, "_send_message", return_value=("uncertain", "network_ambiguous")) as sender:
            mail.work_once()
            mail.work_once()
        sender.assert_called_once()
        self.assertEqual(mail.AppointmentEmail.query.one().status, "uncertain")
        self.book()
        row = mail.AppointmentEmail.query.filter_by(status="queued").one()
        row.status, row.claimed_at = "sending", c.utcnow() - timedelta(minutes=6)
        db.session.commit()
        with patch.object(mail, "_send_message") as sender:
            mail.work_once()
        sender.assert_not_called()
        self.assertEqual(row.status, "uncertain")
        self.assertEqual(row.error_code, "interrupted")

    def test_missing_configuration_does_not_undo_booking(self):
        self.book()
        self.app.config["BOOKING_SMTP_PASSWORD"] = ""
        with patch.object(mail, "_send_message") as sender:
            mail.work_once()
        sender.assert_not_called()
        self.assertEqual(c.Appointment.query.one().status, "confirmed")
        row = mail.AppointmentEmail.query.one()
        self.assertEqual((row.status, row.error_code), ("failed", "configuration_required"))

    def test_test_simulation_never_calls_smtp_and_is_rejected_outside_testing(self):
        self.book()
        self.app.config["BOOKING_VERIFICATION_MODE"] = "simulation"
        with patch.object(mail, "_send_message") as sender:
            mail.work_once()
        sender.assert_not_called()
        self.assertEqual(mail.AppointmentEmail.query.one().status, "simulated")
        self.book()
        self.app.testing = False
        with patch.object(mail, "_send_message") as sender:
            mail.work_once()
        sender.assert_not_called()
        self.assertEqual(mail.AppointmentEmail.query.filter_by(status="failed").count(), 1)

    def test_transport_distinguishes_acceptance_rejection_and_ambiguity(self):
        config = mail._smtp_config()
        message = EmailMessage()
        message["From"], message["To"] = "citas@example.org", "paciente@example.org"
        message.set_content("Prueba")
        cases = [
            (None, ("accepted", None)),
            (smtplib.SMTPDataError(451, b"temporary"), ("queued", "smtp_rejected")),
            (smtplib.SMTPDataError(550, b"permanent"), ("failed", "smtp_rejected")),
            (smtplib.SMTPServerDisconnected("lost after DATA"), ("uncertain", "network_ambiguous")),
        ]
        for error, expected in cases:
            with self.subTest(result=expected), patch.object(mail.smtplib, "SMTP_SSL") as smtp:
                client = smtp.return_value
                client.send_message.return_value = {}
                client.send_message.side_effect = error
                self.assertEqual(mail._send_message(message, config), expected)
        with patch.object(mail.smtplib, "SMTP_SSL", side_effect=OSError("connect")):
            self.assertEqual(mail._send_message(message, config), ("queued", "connection_unavailable"))
        with patch.object(mail.smtplib, "SMTP_SSL") as smtp:
            smtp.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"auth failed")
            self.assertEqual(mail._send_message(message, config), ("failed", "smtp_authentication_failed"))

    def test_successful_smtp_acceptance_survives_quit_disconnect(self):
        with patch.object(mail.smtplib, "SMTP_SSL") as smtp:
            smtp.return_value.send_message.return_value = {}
            smtp.return_value.quit.side_effect = smtplib.SMTPServerDisconnected("quit")
            self.assertEqual(mail._send_message(EmailMessage(), mail._smtp_config()), ("accepted", None))

    def test_starttls_upgrades_connection_before_login(self):
        config = mail._smtp_config()
        config.update(security="starttls", port=587)
        with patch.object(mail.smtplib, "SMTP") as smtp:
            smtp.return_value.send_message.return_value = {}
            self.assertEqual(mail._send_message(EmailMessage(), config), ("accepted", None))
        methods = [call[0] for call in smtp.return_value.method_calls]
        self.assertEqual(methods[:5], ["ehlo", "starttls", "ehlo", "login", "send_message"])
