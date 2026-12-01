"""Alta administrativa con Google y retiro sin perder las citas registradas."""
import unittest
from datetime import timedelta

import clinic
from app import create_app
from auth import User
from extensions import db
from google_calendar_sync import GoogleCalendarConnection
from professional_registry import ProfessionalArchive


class AdminDoctors(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        clinic.seed_demo()
        self.admin = User(username="doctor-admin", role="admin", password_hash="test-only", enabled=True)
        self.reception = User(username="doctor-reception", role="recepcion", password_hash="test-only", enabled=True)
        db.session.add_all([self.admin, self.reception])
        db.session.commit()
        self.client = self.app.test_client()
        self.login(self.admin)

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def login(self, account):
        with self.client.session_transaction() as session:
            session.clear()
            session.update(uid=account.id, rev=account.revision)

    def test_alta_valida_y_correo_invalido_son_atomicos(self):
        values = {"name": "Dra. Alta Calendar", "specialty": "Odontología general",
                  "google_email": "no-es-correo", "active": "1"}
        result = self.client.post("/configurar/professional/nuevo", data=values)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(clinic.Professional.query.filter_by(name=values["name"]).first())
        self.assertEqual(GoogleCalendarConnection.query.count(), 0)
        values["google_email"] = "Doctora.Calendar@example.org"
        result = self.client.post("/configurar/professional/nuevo", data=values, follow_redirects=True)
        self.assertEqual(result.status_code, 200)
        professional = clinic.Professional.query.filter_by(name=values["name"]).one()
        connection = db.session.get(GoogleCalendarConnection, professional.id)
        self.assertEqual(connection.email, "doctora.calendar@example.org")
        self.assertEqual(connection.status, "pending")
        self.assertIn("doctora.calendar@example.org", result.get_data(as_text=True))
        self.assertIn("Conectar Google", result.get_data(as_text=True))
        self.assertIn(f"/google-calendar/{professional.id}", result.get_data(as_text=True))
        self.assertEqual(clinic.Schedule.query.filter_by(professional_id=professional.id).count(), 0)

    def test_retirar_con_cita_conserva_historial_y_oculta_directorio_y_horarios(self):
        service = clinic.active_services()[0]
        day = clinic.local_today() + timedelta(days=4)
        monday = day + timedelta(days=(7 - day.weekday()) % 7)
        slot = clinic.availability(service.id, monday)[0]
        professional = db.session.get(clinic.Professional, slot["professional_id"])
        visit = clinic.book("sim:573001234321", "Paciente de prueba", service.id,
                            professional.id, slot["start"])
        db.session.commit()
        path = f"/profesionales/{professional.id}/eliminar"
        self.assertEqual(self.client.post(path, data={}).status_code, 302)
        self.assertIsNone(db.session.get(ProfessionalArchive, professional.id))
        result = self.client.post(path, data={"confirm": "1"}, follow_redirects=True)
        self.assertEqual(result.status_code, 200)
        self.assertIn("Reasígnalas desde la agenda", result.get_data(as_text=True))
        self.assertIsNotNone(db.session.get(ProfessionalArchive, professional.id))
        self.assertFalse(professional.active)
        self.assertEqual(visit.status, "confirmed")
        self.assertEqual(visit.professional_id, professional.id)
        for path in ("/catalogo/professional", "/catalogo/schedule", "/pacientes"):
            self.assertNotIn(professional.name, self.client.get(path).get_data(as_text=True))
        self.assertEqual(self.client.get(f"/configurar/professional/{professional.id}").status_code, 404)
        self.assertEqual(self.client.get(f"/configurar/schedule/nuevo?profesional={professional.id}").status_code, 404)
        self.assertEqual(self.client.get(f"/catalogo/schedule?profesional={professional.id}").status_code, 404)

    def test_permisos_y_formulario_horario_asociado(self):
        professional = clinic.professionals()[0]
        result = self.client.get(f"/configurar/schedule/nuevo?profesional={professional.id}")
        self.assertEqual(result.status_code, 200)
        self.assertIn(f'<option value="{professional.id}" selected>', result.get_data(as_text=True))
        result = self.client.get(f"/catalogo/schedule?profesional={professional.id}")
        self.assertEqual(result.status_code, 200)
        for other in clinic.professionals()[1:]:
            self.assertNotIn(other.name, result.get_data(as_text=True))
        self.login(self.reception)
        self.assertEqual(self.client.get("/catalogo/professional").status_code, 403)
        self.assertEqual(self.client.post(f"/profesionales/{professional.id}/eliminar", data={"confirm": "1"}).status_code, 403)
        self.assertEqual(self.client.post("/configurar/professional/nuevo", data={}).status_code, 403)
        self.assertTrue(professional.active)

    def test_cambio_de_email_con_conexion_vigente_revierte_otros_cambios(self):
        professional = clinic.professionals()[0]
        original = professional.name
        connection = GoogleCalendarConnection(professional_id=professional.id,
                                               email="original@example.org", status="connected")
        db.session.add(connection)
        db.session.commit()
        result = self.client.post(f"/configurar/professional/{professional.id}", data={
            "name": "No guardar este nombre", "specialty": professional.specialty,
            "google_email": "otra@example.org", "active": "1",
        })
        self.assertEqual(result.status_code, 200)
        self.assertIn("Desconecta Google Calendar", result.get_data(as_text=True))
        db.session.refresh(professional)
        self.assertEqual(professional.name, original)
        self.assertEqual(connection.email, "original@example.org")
