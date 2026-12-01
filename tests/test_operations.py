"""Recorridos de recepción, incluidos conflictos entre el canal web y el mostrador."""
import re
import unittest
from datetime import timedelta
from unittest.mock import patch

from app import create_app
from appointment_email import AppointmentEmail
from auth import User
from extensions import db
import clinic as c
from datos_cita import AppointmentContact, contacto_de
from operations import DeskContact, DeskReceipt
from privacy import fingerprint, seal


class Operations(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "BOOKING_VERIFICATION_MODE": "simulation",
                               "BOOKING_SIM_EMAIL_CODE": "123456"})
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        c.seed_demo()
        self.user = User(username="recepcion", role="recepcion", password_hash="fixture", enabled=True)
        self.admin = User(username="admin", role="admin", password_hash="fixture", enabled=True)
        db.session.add_all([self.user, self.admin])
        db.session.commit()
        self.client = self.app.test_client()
        self.login(self.user)
        self.service = c.active_services()[0]
        for offset in range(5, 13):
            self.day = c.local_today() + timedelta(days=offset)
            self.slots = c.availability(self.service.id, self.day)
            if len(self.slots) >= 2:
                break
        self.slot = self.slots[0]

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()

    def login(self, user):
        with self.client.session_transaction() as session:
            session.clear()
            session.update(uid=user.id, rev=user.revision)

    def token(self, response):
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[-1300:])
        return re.search(r'name="intent" value="([^"]+)"', response.get_data(as_text=True)).group(1)

    def proposal(self, slot=None, **fields):
        slot = slot or self.slot
        return self.client.post("/agenda/nueva", data={
            "service": self.service.id,
            "slot": f"{slot['professional_id']}|{slot['start']}",
            "name": "Paciente Presencial", "email": "visita@example.org", "phone": "300 020 1010", **fields,
        })

    def confirm(self, token, **fields):
        return self.client.post("/agenda/confirmar", data={"intent": token, "confirmar": "si", **fields})

    def verified_confirm(self, token):
        return self.confirm(token, codigo_email="123456")

    def direct(self, identity, slot=None):
        slot = slot or self.slot
        a = c.book(identity, "Contacto digital", self.service.id, slot["professional_id"], slot["start"])
        db.session.commit()
        return a

    def test_review_and_repeat_create_do_not_duplicate_or_impersonate(self):
        existing = c._patient("573000201010", "Contacto WhatsApp")
        db.session.commit()
        review = self.proposal(phone="+573000201010")
        token = self.token(review)
        self.assertNotIn('name="codigo_whatsapp"', review.get_data(as_text=True))
        self.assertIn('name="codigo_email"', review.get_data(as_text=True))
        self.assertEqual(c.Appointment.query.count(), 0)
        self.assertEqual(AppointmentEmail.query.count(), 0)
        for invalid in (self.confirm(token, confirmar="no"), self.confirm("invalid-token")):
            self.assertEqual(invalid.status_code, 409)
        self.login(self.admin)
        self.assertEqual(self.confirm(token).status_code, 409)
        self.login(self.user)
        for fields in ({}, {"codigo_email": "111111"}, {"codigo_email": "0"}):
            retry = self.confirm(token, **fields)
            self.assertEqual(retry.status_code, 422)
            page = retry.get_data(as_text=True)
            self.assertIn(token, page)
            self.assertIn("visita@example.org", page)
            self.assertIn("+573000201010", page)
            self.assertIn('role="alert"', page)
            self.assertEqual(c.Appointment.query.count(), 0)
            self.assertEqual(DeskReceipt.query.count(), 0)
            self.assertEqual(AppointmentContact.query.count(), 0)
            self.assertEqual(AppointmentEmail.query.count(), 0)
        accepted = self.verified_confirm(token)
        self.assertEqual(accepted.status_code, 302)
        self.assertEqual(self.confirm(token).location, accepted.location)
        a = c.Appointment.query.one()
        self.assertEqual(AppointmentEmail.query.count(), 1)
        self.assertEqual(AppointmentEmail.query.one().appointment_id, a.id)
        self.assertEqual(AppointmentEmail.query.one().status, "queued")
        self.assertEqual(a.patient.channel, "desk")
        self.assertNotEqual(a.patient_id, existing.id)
        self.assertFalse(a.patient.opt_in)
        self.assertEqual(c.Reminder.query.count(), 0)
        contact = contacto_de(a)
        self.assertEqual(contact.celular, "+573000201010")
        self.assertEqual(contact.correo, "visita@example.org")
        self.assertNotIn(contact.correo, contact.email_cipher)
        self.assertEqual(DeskContact.query.count(), 0)
        self.assertEqual(c.Audit.query.filter_by(action="appointment.create").one().actor_hash, fingerprint(f"staff:{self.user.id}"))
        self.assertEqual(DeskReceipt.query.count(), 1)
        detail = self.client.get(accepted.location).get_data(as_text=True)
        self.assertIn("Paciente Presencial", detail)
        self.assertNotIn(a.patient.identity, detail)
        self.assertIn("+573000201010", detail)
        self.assertIn("visita@example.org", detail)
        self.assertEqual(existing.name, "Contacto WhatsApp")

    def test_review_conflict_and_expiry_do_not_book(self):
        token = self.token(self.proposal())
        with patch("operations.unix_time", return_value=10**12):
            self.assertEqual(self.confirm(token).status_code, 409)
        self.assertEqual(DeskReceipt.query.count(), 0)
        winner = self.direct("web:" + "a" * 32)
        self.assertEqual(self.verified_confirm(token).status_code, 409)
        self.assertEqual(c.Appointment.query.one().id, winner.id)
        self.assertEqual(c.Patient.query.count(), 1)
        self.assertEqual(DeskReceipt.query.count(), 0)
        self.assertEqual(AppointmentEmail.query.count(), 0)

    def test_only_email_code_confirms_and_legacy_whatsapp_cannot_bypass_it(self):
        token = self.token(self.proposal())
        for fields in ({"codigo": "0000"}, {"codigo_whatsapp": "654321"}):
            blocked = self.confirm(token, **fields)
            self.assertEqual(blocked.status_code, 422)
            self.assertNotIn('name="codigo_whatsapp"', blocked.get_data(as_text=True))
            self.assertIn('name="codigo_email"', blocked.get_data(as_text=True))
            self.assertEqual(c.Appointment.query.count(), 0)
        wrong = self.confirm(token, codigo_email="999999")
        self.assertEqual(wrong.status_code, 422)
        accepted = self.confirm(token, codigo_email="123456")
        self.assertEqual(accepted.status_code, 302)
        self.assertEqual(c.Appointment.query.count(), 1)
        self.assertEqual(contacto_de(c.Appointment.query.one()).celular, "+573000201010")

    def test_failed_code_attempts_commit_and_lock_the_challenge(self):
        token = self.token(self.proposal())
        for _ in range(5):
            result = self.confirm(token, codigo_email="999999")
            self.assertEqual(result.status_code, 422)
            self.assertEqual(c.Appointment.query.count(), 0)
        # Un código correcto posterior no reinicia el contador ni crea la reserva.
        result = self.verified_confirm(token)
        self.assertNotEqual(result.status_code, 302)
        self.assertEqual(c.Appointment.query.count(), 0)
        self.assertEqual(DeskReceipt.query.count(), 0)

    def test_code_status_resend_and_permissions_keep_same_intent(self):
        token = self.token(self.proposal())
        status = self.client.post("/agenda/codigo", data={"intent": token, "canal": "estado"})
        self.assertEqual(status.status_code, 200)
        self.assertIn(token, status.get_data(as_text=True))
        self.assertEqual(c.Appointment.query.count(), 0)
        too_soon = self.client.post("/agenda/codigo", data={"intent": token, "canal": "email"})
        self.assertEqual(too_soon.status_code, 422)
        self.assertIn(token, too_soon.get_data(as_text=True))
        self.assertEqual(self.client.post("/agenda/codigo", data={"intent": token, "canal": "whatsapp"}).status_code, 409)
        self.login(self.admin)
        self.assertEqual(self.client.post("/agenda/codigo", data={"intent": token, "canal": "estado"}).status_code, 409)
        self.login(self.user)
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.assertEqual(self.client.post("/agenda/codigo", data={"intent": token, "canal": "email"}).status_code, 400)

    def test_required_contact_can_be_corrected_and_old_desk_phone_is_readable(self):
        for invalid in ({"email": ""}, {"email": "x@y"}, {"phone": ""}, {"phone": "3000"}):
            response = self.proposal(**invalid)
            self.assertEqual(response.status_code, 409)
            page = response.get_data(as_text=True)
            self.assertIn('value="Paciente Presencial"', page)
            self.assertIn(f'{self.slot["start"]}" checked', page)
            self.assertNotIn('name="intent"', page)
        self.assertEqual(c.Appointment.query.count(), 0)
        old = self.direct("desk:" + "e" * 32)
        db.session.add(DeskContact(patient_id=old.patient_id, number_cipher=seal("321 000 0000")))
        db.session.commit()
        detail = self.client.get(f"/agenda/cita/{old.code}").get_data(as_text=True)
        self.assertIn("321 000 0000", detail)

    def test_move_then_cancel_web_booking_checks_original_and_releases_time(self):
        a = self.direct("web:" + "b" * 32)
        path = f"/agenda/cita/{a.code}"
        current = a.start_at
        self.assertIn("Portal de pacientes", self.client.get(path).get_data(as_text=True))
        self.assertNotIn(a.patient.identity, self.client.get(path).get_data(as_text=True))
        stale_cancel = self.token(self.client.get(path + "/cancelar"))
        slot = self.slots[-1]
        self.assertEqual(self.client.get(path + "/cambiar").status_code, 200)
        token = self.token(self.client.post(path + "/cambiar", data={
            "slot": f"{slot['professional_id']}|{slot['start']}",
        }))
        self.assertEqual(a.start_at, current)
        self.assertEqual(self.confirm(token).status_code, 302)
        self.assertNotEqual(a.start_at, current)
        self.assertEqual(self.confirm(stale_cancel).status_code, 409)
        self.assertEqual(a.status, "confirmed")
        fresh = self.token(self.client.get(path + "/cancelar"))
        self.assertEqual(self.confirm(fresh).status_code, 302)
        self.assertEqual(self.confirm(fresh).status_code, 302)
        self.assertEqual(a.status, "cancelled")
        self.assertEqual(c.Occupied.query.filter_by(appointment_id=a.id).count(), 0)
        self.assertEqual(DeskReceipt.query.count(), 2)
        for event in ["appointment.cancel", "appointment.reschedule"]:
            self.assertEqual(c.Audit.query.filter_by(action=event).one().actor_hash, fingerprint(f"staff:{self.user.id}"))

    def test_week_and_day_filters_links_and_validation(self):
        a = self.direct("sim:573010001234")
        args = {"fecha": self.day.isoformat(), "estado": "confirmed", "profesional": a.professional_id}
        for path in ["/agenda", "/agenda/semana"]:
            response = self.client.get(path, query_string=args)
            self.assertEqual(response.status_code, 200)
            self.assertIn(f"/agenda/cita/{a.code}", response.get_data(as_text=True))
            hidden = self.client.get(path, query_string={**args, "estado": "cancelled"})
            self.assertNotIn(a.code, hidden.get_data(as_text=True))
            other = self.client.get(path, query_string={**args, "fecha": (self.day + timedelta(days=9)).isoformat()})
            self.assertNotIn(a.code, other.get_data(as_text=True))
        self.assertEqual(self.client.get("/agenda/semana?fecha=invalida").status_code, 400)
        self.assertEqual(self.client.get("/agenda/semana?estado=invalido").status_code, 400)
        form = self.client.get("/agenda/nueva", query_string={"fecha": self.day.isoformat(), "servicio": self.service.id})
        self.assertIn(self.slots[-1]["start"], form.get_data(as_text=True))
        self.assertEqual(self.proposal(name="1").status_code, 409)
        self.assertEqual(self.proposal(phone="bot:web").status_code, 409)
        self.assertEqual(self.proposal(slot={**self.slot, "start": "2020-01-01T11:00"}).status_code, 409)
        self.assertEqual(self.client.get("/agenda/cita/DG-NOEXISTE").status_code, 404)

    def test_permissions_csrf_policy_check_at_confirmation(self):
        a = self.direct("573011010100")
        path = f"/agenda/cita/{a.code}"
        cancellation = self.token(self.client.get(path + "/cancelar"))
        c.settings().cancel_hours = 24 * 60
        db.session.commit()
        self.assertEqual(self.confirm(cancellation).status_code, 409)
        self.assertEqual(a.status, "confirmed")
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.assertEqual(self.confirm(cancellation).status_code, 400)
        self.app.config["WTF_CSRF_ENABLED"] = False
        visitor = self.app.test_client()
        for page in [path, path + "/cancelar", path + "/cambiar", "/agenda/semana", "/agenda/nueva"]:
            self.assertEqual(visitor.get(page).status_code, 302)
        self.assertEqual(visitor.post("/agenda/confirmar", data={"intent": cancellation, "confirmar": "si"}).status_code, 302)
        self.assertEqual(a.status, "confirmed")
