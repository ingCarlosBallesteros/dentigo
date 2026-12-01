"""Pruebas de agenda e historial por identidad del portal."""
import unittest
from datetime import timedelta
from uuid import uuid4

import clinic
from app import create_app
from cuenta_paciente import PatientAccount, email_index
from extensions import db


class PanelPacienteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.contexto = self.app.app_context()
        self.contexto.push()
        db.create_all()
        clinic.seed_demo()
        db.session.commit()
        self.navegador = self.app.test_client()
        self.otro = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.contexto.pop()

    def registrar(self, navegador, correo):
        clave = "PruebaDePanelSegura"
        r = navegador.post("/pacientes/cuenta/registro", data={
            "nombre": "Luz Pérez", "correo": correo, "celular": "3140000101",
            "password": clave, "confirmar": clave,
        })
        self.assertEqual(r.status_code, 303)
        return PatientAccount.query.filter_by(email_index=email_index(correo)).one()

    def agregar(self, cuenta, dias, estado="confirmed"):
        paciente = clinic._patient("web:" + cuenta.space_id, cuenta.nombre)
        servicio = clinic.active_services()[0]
        profesional = clinic.professionals(servicio.id)[0]
        inicio = clinic.utcnow() + timedelta(days=dias)
        cita = clinic.Appointment(patient_id=paciente.id, service_id=servicio.id,
                                  professional_id=profesional.id, code="DG-" + uuid4().hex[:12].upper(),
                                  start_at=inicio, end_at=inicio + timedelta(minutes=30), status=estado)
        db.session.add(cita)
        db.session.commit()
        return cita.code

    def test_panel_y_filtros_aislan_el_historial_y_las_acciones(self):
        self.assertEqual(self.navegador.get("/pacientes/mi-panel").status_code, 302)
        self.assertEqual(self.navegador.get("/pacientes/mis-citas").status_code, 302)
        self.assertEqual(self.navegador.post("/pacientes/mi-panel/recordatorios", data={"recibir": "si"}).status_code, 302)
        yo = self.registrar(self.navegador, "luz@example.org")
        otro = self.registrar(self.otro, "otra@example.org")
        proxima = self.agregar(yo, 5)
        anterior = self.agregar(yo, -2)
        cancelada = self.agregar(yo, 10, "cancelled")
        ajena = self.agregar(otro, 1)

        page = self.navegador.get("/pacientes/mi-panel").get_data(as_text=True)
        for codigo in (proxima, anterior, cancelada):
            self.assertIn(codigo, page)
        self.assertNotIn(ajena, page)
        for estado, esperado in (("proximas", proxima), ("anteriores", anterior), ("canceladas", cancelada)):
            page = self.navegador.get("/pacientes/mis-citas?estado=" + estado).get_data(as_text=True)
            self.assertIn(esperado, page)
            for ausente in {proxima, anterior, cancelada, ajena} - {esperado}:
                self.assertNotIn(ausente, page)
            if estado == "proximas":
                self.assertIn("accion=reprogramar", page)
                self.assertIn("accion=cancelar", page)
                self.assertIn("/pacientes/citas/" + proxima + "/calendario.ics", page)
            else:
                self.assertNotIn("accion=cancelar", page)
        self.assertEqual(self.navegador.get("/pacientes/mis-citas?pagina=999").status_code, 404)
        self.assertEqual(self.navegador.get("/pacientes/mis-citas?estado=otro").status_code, 400)

    def test_avisos_se_pueden_cambiar_sin_alterar_la_preferencia_ajena(self):
        yo = self.registrar(self.navegador, "ana@example.org")
        otro = self.registrar(self.otro, "otra@example.org")
        self.otro.post("/pacientes/mi-panel/recordatorios", data={"recibir": "si"})
        for valor in ("si", "no"):
            res = self.navegador.post("/pacientes/mi-panel/recordatorios", data={"recibir": valor, "space_id": otro.space_id})
            self.assertEqual(res.status_code, 303)
            self.assertEqual(clinic._patient("web:" + yo.space_id).opt_in, valor == "si")
            self.assertTrue(clinic._patient("web:" + otro.space_id).opt_in)
        self.assertEqual(self.navegador.post("/pacientes/mi-panel/recordatorios", data={"recibir": "invalid"}).status_code, 400)
