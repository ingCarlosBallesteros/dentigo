import unittest
from datetime import datetime, timedelta

from app import create_app
from appointment_email_content import build_message, portal_url
from extensions import db
import clinic as c
from privacy import seal


class AppointmentEmailContent(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        c.seed_demo()
        self.cfg = c.settings()
        self.cfg.clinic_name = "DentiGO Centro"
        self.cfg.address = "Carrera 5 #18-33, Pereira"
        self.cfg.timezone = "America/Bogota"
        self.cfg.cancel_hours = 2
        self.cfg.reschedule_hours = 2
        self.cfg.contact = "Correo: equipo@example.org"
        self.app.config["PUBLIC_BASE_URL"] = "https://dentigo.online"
        service = c.Service(name="Higiene oral", description="", duration=30, active=True)
        professional = c.Professional(name="Dra. Ana Pérez", specialty="Odontología general", active=True)
        patient = c.Patient(name_cipher=seal("María Gómez"), phone_hash="unused",
                            phone_cipher=seal("web:" + "x" * 32), channel="web", opt_in=False)
        start = datetime(2026, 11, 24, 14, 30)
        self.appointment = c.Appointment(code="DG-123456789ABC", patient=patient,
                                        service=service, professional=professional,
                                        start_at=start, end_at=start + timedelta(minutes=30),
                                        status="confirmed")

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def message(self, **overrides):
        args = dict(appointment=self.appointment, destination="paciente@example.org",
                    sender="consultorio@example.org", message_id="<dentigo.123@example.org>")
        args.update(overrides)
        return build_message(**args)

    def test_complete_multipart_message_has_local_time_and_private_calendar(self):
        message = self.message()
        self.assertEqual(message["Subject"], "Tu cita está confirmada · DentiGO")
        self.assertEqual(message["To"], "paciente@example.org")
        self.assertEqual(message["From"], "DentiGO <consultorio@example.org>")
        self.assertEqual(message["Message-ID"], "<dentigo.123@example.org>")
        plain = message.get_body(preferencelist=("plain",)).get_content()
        html = message.get_body(preferencelist=("html",)).get_content()
        for value in ("María Gómez", "martes, 24 de noviembre de 2026",
                      "09:30 a 10:00 (America/Bogota)", "Dra. Ana Pérez", "Higiene oral",
                      "Carrera 5 #18-33, Pereira", "DG-123456789ABC", "2 horas",
                      "https://dentigo.online/pacientes/"):
            with self.subTest(value=value):
                self.assertIn(value, plain)
                self.assertIn(value, html)
        self.assertNotIn("0000", plain)
        self.assertNotIn("WhatsApp", plain)
        self.assertNotIn("DGW-", plain)
        attachments = list(message.iter_attachments())
        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments[0].get_filename(), "cita-dentigo.ics")
        self.assertEqual(attachments[0].get_content_type(), "text/calendar")
        ics = attachments[0].get_payload(decode=True).decode("utf-8")
        self.assertIn("DTSTART:20261124T143000Z", ics)
        self.assertIn("CLASS:PRIVATE", ics)
        self.assertNotIn("María Gómez", ics)
        self.assertNotIn("paciente@example.org", ics)

    def test_html_escapes_user_and_configured_values(self):
        self.appointment.patient.name_cipher = seal('<img src=x onerror="alert(1)">')
        self.appointment.professional.name = '<script>alert("x")</script>'
        self.cfg.address = 'Calle 1 & 2 <b>Local</b>'
        self.cfg.contact = '<a href="javascript:alert(1)">Contacto</a>'
        message = self.message()
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertNotIn('<script>', html)
        self.assertNotIn('<img ', html)
        self.assertNotIn('<a href="javascript:', html)
        self.assertIn('&lt;img src=x', html)
        self.assertIn('Calle 1 &amp; 2 &lt;b&gt;Local&lt;/b&gt;', html)

    def test_email_headers_reject_injection(self):
        for field in ("destination", "sender", "message_id"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.message(**{field: "valid@example.org\r\nBcc: victim@example.org"})

    def test_management_link_only_uses_configured_https_origin(self):
        for bad in ("http://dentigo.online", "https://user:pass@example.org", "https://example.org/path",
                    "https://example.org?redirect=elsewhere", "https://example.org/#fragment",
                    "https://example.org:8443", "javascript:alert(1)", "https://bad\\host.org",
                    "https://example.org\n.evil.org", "https://example.org:broken"):
            with self.subTest(value=bad):
                self.app.config["PUBLIC_BASE_URL"] = bad
                self.assertEqual(portal_url(), "https://dentigo.online/pacientes/")
        self.app.config["PUBLIC_BASE_URL"] = "https://agenda.example.org/"
        self.assertEqual(portal_url(), "https://agenda.example.org/pacientes/")

    def test_policies_match_configured_rules_without_inventing_address(self):
        self.cfg.reschedule_hours = None
        self.cfg.cancel_hours = 1
        self.cfg.address = ""
        plain = self.message().get_body(preferencelist=("plain",)).get_content()
        self.assertIn("Para reprogramar tu cita, contacta al consultorio.", plain)
        self.assertIn("al menos 1 hora de anticipación", plain)
        self.assertIn("Consulta la ubicación en el portal de pacientes.", plain)
        self.cfg.cancel_hours = 0
        plain = self.message().get_body(preferencelist=("plain",)).get_content()
        self.assertIn("Puedes cancelar tu cita desde el portal antes de la hora programada.", plain)


if __name__ == "__main__":
    unittest.main()
