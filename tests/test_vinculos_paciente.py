"""Enlaces de una cita de otros canales con una cuenta ya autenticada."""
from datetime import timedelta
import os
import re
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.engine import make_url

import clinic
from app import create_app
from auth import User
from extensions import db
from vinculos_paciente import VinculoCita


class VincularReservas(unittest.TestCase):
    def setUp(self):
        config = {"TESTING": True}
        if value := os.environ.get("DENTIGO_BOT_TEST_URL"):
            uri = make_url(value)
            if uri.get_backend_name() != "mysql" or not re.fullmatch(r"dentigo_bt_[0-9a-f]{16}", uri.database or ""):
                raise RuntimeError("Usa un esquema temporal dedicado a pruebas.")
            config["SQLALCHEMY_DATABASE_URI"] = uri
        self.app = create_app(config)
        self.ctx = self.app.app_context()
        self.ctx.push()
        if inspect(db.engine).get_table_names():
            raise RuntimeError("El esquema de pruebas debe estar vacío.")
        db.create_all()
        clinic.seed_demo()
        user = User(username="recepcion", role="recepcion", password_hash="test", revision=1)
        db.session.add(user)
        db.session.commit()
        self.staff = self.app.test_client()
        with self.staff.session_transaction() as access:
            access.update(uid=user.id, rev=1)
        self.first, self.second = self.app.test_client(), self.app.test_client()
        for i, client in enumerate((self.first, self.second)):
            response = client.post("/pacientes/cuenta/registro", data={
                "nombre": "Persona del Portal", "correo":f"persona{i}@example.org", "celular":"3125551234",
                "password":"Una contraseña correcta", "confirmar":"Una contraseña correcta",
            })
            self.assertEqual(response.status_code, 303)
        self.service = clinic.active_services()[0]
        day = clinic.local_today() + timedelta(days=8)
        self.day = day + timedelta(days=(-day.weekday()) % 7)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()

    def visit(self, identity):
        slot = clinic.availability(self.service.id, self.day)[0]
        appointment = clinic.book(identity, "Titular de recepción", self.service.id, slot["professional_id"], slot["start"])
        db.session.commit()
        return appointment

    def issue(self, visit):
        page = self.staff.post(f"/agenda/cita/{visit.code}/vinculo")
        self.assertEqual(page.status_code, 200)
        return re.search(r"DGV-(?:[A-Z2-7]{4}-){7}[A-Z2-7]{4}", page.get_data(as_text=True)).group()

    def claim(self, client, key):
        return client.post("/pacientes/vincular-cita", data={"clave":key})

    def test_solo_el_titular_con_clave_accede_a_esa_cita_y_sus_pagos(self):
        wa = "573100123456"
        visit = self.visit(wa)
        other_visit = self.visit(wa)
        self.staff.post(f"/agenda/cita/{visit.code}/pagos/cargo", data={"monto":"49000"})
        crm = f"/agenda/cita/{visit.code}/vinculo"
        calendar = f"/pacientes/citas/{visit.code}/calendario.ics"
        self.assertNotIn(visit.code, self.first.get("/pacientes/mis-citas").get_data(as_text=True))
        self.assertEqual(self.first.get(calendar).status_code, 404)
        self.assertEqual(self.first.post(crm).status_code, 302)
        key = self.issue(visit)
        self.assertEqual(self.claim(self.app.test_client(), key).status_code, 302)
        self.assertEqual(self.claim(self.first, visit.code).status_code, 400)
        self.assertEqual(self.claim(self.first, "0000").status_code, 400)
        self.assertEqual(self.claim(self.first, key).status_code, 303)
        self.assertEqual(self.claim(self.second, key).status_code, 400)
        self.assertEqual(self.claim(self.first, key).status_code, 400)
        self.assertIsNone(VinculoCita.query.one().hash_token)
        self.assertNotIn("DGV-", self.staff.post(crm).get_data(as_text=True))
        one = self.first.get("/pacientes/mis-citas").get_data(as_text=True)
        self.assertIn(visit.code, one)
        self.assertNotIn(other_visit.code, one)
        self.assertIn(visit.code, self.first.get("/pacientes/mis-pagos").get_data(as_text=True))
        self.assertNotIn(visit.code, self.second.get("/pacientes/mis-pagos").get_data(as_text=True))
        self.assertEqual(self.first.get(calendar).status_code, 200)
        self.assertEqual(self.second.get(calendar).status_code, 404)
        self.assertEqual(visit.patient.channel, "wa")
        self.assertEqual(clinic.owned(wa, visit.code).id, visit.id)
        action = "CANCELAR CITA " + visit.code
        for client, stage in ((self.second,"menu"), (self.first,"cancel_confirm")):
            result = client.post("/pacientes/mensaje", json={"text":action,"id":uuid4().hex})
            self.assertEqual(result.get_json()["stage"], stage)
        self.first.post("/pacientes/mensaje", json={"text":"sí","id":uuid4().hex})
        db.session.refresh(visit)
        self.assertEqual(visit.status, "cancelled")
        self.assertEqual(other_visit.status, "confirmed")

    def test_expiracion_rotacion_y_origen_de_la_reserva(self):
        visit = self.visit("desk:" + "a"*32)
        key = self.issue(visit)
        new = self.issue(visit)
        self.assertNotEqual(new, key)
        self.assertEqual(self.claim(self.first, key).status_code, 400)
        item = VinculoCita.query.one()
        item.vence = clinic.utcnow() - timedelta(seconds=1)
        db.session.commit()
        self.assertEqual(self.claim(self.first, new).status_code, 400)
        self.assertIsNone(item.space_id)
        self.assertEqual(self.claim(self.first, self.issue(visit)).status_code, 303)
        for identity in ("web:"+"c"*32, "sim:573109876543"):
            prohibited = self.visit(identity)
            self.assertEqual(self.staff.post(f"/agenda/cita/{prohibited.code}/vinculo").status_code, 404)

    @unittest.skipUnless(os.environ.get("DENTIGO_BOT_TEST_URL"), "Concurrencia contra el MySQL de pruebas")
    def test_dos_pacientes_reclaman_la_misma_clave_en_paralelo(self):
        key = self.issue(self.visit("desk:" + "3"*32))
        barrier = threading.Barrier(2, timeout=10)
        def claim(client):
            barrier.wait()
            return self.claim(client, key).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(claim, (self.first, self.second)))
        self.assertCountEqual(statuses, [303, 400])
        db.session.expire_all()
        self.assertIsNotNone(VinculoCita.query.one().space_id)
        self.assertEqual(clinic.Audit.query.filter_by(action="appointment.link.claim").count(), 1)
