"""Cuenta de paciente: acceso, conversión de invitado y recuperación independiente."""
import os
import re
import unittest
from datetime import timedelta
from sqlalchemy import inspect
from sqlalchemy.engine import make_url

import clinic
from app import create_app
from cuenta_paciente import PatientAccount
from auth import User
from extensions import db
from portal import PortalSpace
from privacy import open_text


class CuentasPaciente(unittest.TestCase):
    password = "Dientes y citas 324"
    name = "Ana del Río"
    email = "Ana@example.org"
    mobile = "3114445566"
    prefix = "/pacientes/cuenta"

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
        db.session.commit()
        self.client = self.app.test_client()
        self.other = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()

    def register(self, client=None, **fields):
        form = dict(nombre=self.name, correo=self.email, celular=self.mobile,
                    password=self.password, confirmar=self.password)
        return (client or self.client).post(self.prefix + "/registro", data={**form, **fields})

    def login(self, client, **fields):
        return client.post(self.prefix + "/ingresar", data={"correo": self.email, "password": self.password, **fields})

    def test_atajos_de_la_guia_regresan_a_la_seccion_privada(self):
        for ruta, seccion in (('/pacientes/mis-pagos', 'pagos'), ('/pacientes/mis-citas', 'citas')):
            self.assertTrue(self.client.get(ruta).location.endswith('/ingresar?seccion=' + seccion))
        self.register()
        self.client.post(self.prefix + '/salir')
        res = self.client.post(self.prefix + '/ingresar?seccion=pagos',
                               data={'correo': self.email, 'password': self.password})
        self.assertTrue(res.location.endswith('/pacientes/mis-pagos'))
        self.assertTrue(self.client.get(self.prefix + '/ingresar?seccion=citas').location.endswith('/pacientes/mis-citas'))
        destino = self.client.get(self.prefix + '/ingresar?seccion=https://example.org').location
        self.assertTrue(destino.endswith('/pacientes/mi-panel'))

    def test_conversion_preserva_la_cita_y_revoca_la_clave_de_invitado(self):
        guest = self.client.post("/pacientes/iniciar", json={}).get_json()
        key = guest["recovery_code"]
        self.assertEqual(self.other.post("/pacientes/recuperar", json={"code": key}).status_code, 200)
        space = PortalSpace.query.one()
        service = clinic.active_services()[0]
        first = clinic.local_today() + timedelta(days=5)
        day = first + timedelta(days=(-first.weekday()) % 7)
        slot = clinic.availability(service.id, day)[0]
        visit = clinic.book(space.identity, self.name, service.id, slot["professional_id"], slot["start"])
        db.session.commit()
        self.assertEqual(self.register().status_code, 303)
        state = self.client.get("/pacientes/estado").get_json()
        self.assertEqual(state["appointments"][0]["code"], visit.code)
        self.assertTrue(state["registered"])
        self.assertEqual(self.client.post("/pacientes/clave", json={}).status_code, 403)
        self.assertIsNone(self.client.post("/pacientes/iniciar", json={}).get_json()["recovery_code"])
        self.assertFalse(self.other.get("/pacientes/estado").get_json()["active"])
        self.assertEqual(self.other.post("/pacientes/recuperar", json={"code": key}).status_code, 403)
        # Incluso una clave de invitado válida criptográficamente no accede a un espacio registrado.
        code = open_text(space.key_cipher)
        self.assertEqual(self.other.post("/pacientes/recuperar", json={"code": code}).status_code, 403)
        self.assertEqual(self.other.post("/pacientes/cuenta/ingresar",
                                        data={"correo": self.email, "password": "0000"}).status_code, 401)
        self.assertEqual(self.login(self.other, correo=self.email.upper()).status_code, 303)
        self.assertEqual(self.other.get("/pacientes/estado").get_json()["appointments"][0]["code"], visit.code)

    def test_fallo_de_registro_y_perfil_no_exponen_datos_ni_modifican_otras_cuentas(self):
        self.assertEqual(self.register(correo="correo").status_code, 400)
        self.assertEqual(self.register(celular="0000").status_code, 400)
        self.assertEqual(self.register(confirmar="distinta").status_code, 400)
        self.assertEqual(PortalSpace.query.count(), 0)
        self.assertEqual(self.register().status_code, 303)
        account = PatientAccount.query.one()
        self.assertEqual((account.nombre, account.correo, account.celular), (self.name, self.email, "+57" + self.mobile))
        protected = account.password_hash + account.name_cipher + account.email_cipher + account.mobile_cipher + account.email_index
        for plaintext in (self.name, self.email, self.mobile, self.password):
            self.assertNotIn(plaintext, protected)
        self.assertEqual(self.register(client=self.other, correo=self.email.upper()).status_code, 409)
        self.assertFalse(self.other.get("/pacientes/estado").get_json()["active"])
        self.assertEqual(PortalSpace.query.count(), 1)
        self.assertEqual(self.register(client=self.other, correo="otra@example.org").status_code, 303)
        change = dict(accion="contacto", nombre="Lucía Rivera", correo="otra@example.org", celular="3209998877")
        self.assertEqual(self.client.post(self.prefix + "/perfil", data={**change, "password_actual":"incorrecta"}).status_code, 403)
        self.assertEqual(self.client.post(self.prefix + "/perfil", data={**change, "password_actual":self.password}).status_code, 409)
        self.assertEqual(account.nombre, self.name)
        self.assertEqual(self.client.post(self.prefix + "/perfil",
                                         data={**change, "correo":"nueva@example.org", "password_actual":self.password}).status_code, 303)
        self.assertEqual(account.correo, "nueva@example.org")
        self.client.post(self.prefix + "/salir")
        self.assertEqual(self.login(self.client).status_code, 401)
        self.assertEqual(self.login(self.client, correo="nueva@example.org").status_code, 303)

    def test_clave_privada_de_un_solo_uso_y_sesiones_revocadas(self):
        new = "Otra contraseña de prueba"
        self.register()
        self.login(self.other)
        before = self.other.get_cookie("session").value
        response = self.client.post(self.prefix + "/perfil", data={"accion":"clave", "password_actual":self.password})
        match = re.search(r'DGR-(?:[A-Z2-7]{4}-){7}[A-Z2-7]{4}', response.get_data(as_text=True))
        self.assertIsNotNone(match)
        secret = match.group()
        self.assertNotIn(secret, PatientAccount.query.one().recovery_hash)
        self.assertNotIn(secret, self.client.get(self.prefix + "/perfil").get_data(as_text=True))
        client = self.app.test_client()
        data = dict(correo=self.email, clave="0000", password=new, confirmar=new)
        self.assertEqual(client.post(self.prefix + "/recuperar", data=data).status_code, 403)
        self.assertEqual(client.post(self.prefix + "/recuperar", data={**data, "clave":secret}).status_code, 303)
        self.assertEqual(client.post(self.prefix + "/recuperar", data={**data, "clave":secret}).status_code, 403)
        self.other.set_cookie("session", before)
        self.assertFalse(self.other.get("/pacientes/estado").get_json()["active"])
        self.assertFalse(self.client.get("/pacientes/estado").get_json()["active"])
        self.assertEqual(self.login(self.client).status_code, 401)
        self.assertEqual(self.login(self.client, password=new).status_code, 303)
        self.assertEqual(self.login(self.other, password=new).status_code, 303)
        self.assertEqual(self.client.post(self.prefix + "/perfil", data={"accion":"password", "password_actual":new,
                             "password":self.password, "confirmar":self.password}).status_code, 303)
        self.assertFalse(self.other.get("/pacientes/estado").get_json()["active"])
        self.assertTrue(self.client.get("/pacientes/estado").get_json()["registered"])
        self.client.post(self.prefix + "/salir")
        self.assertTrue(self.client.get(self.prefix + "/perfil").location.endswith("/ingresar"))

    def test_csrf_y_limite_de_ingreso(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.assertEqual(self.register().status_code, 400)
        self.app.config["WTF_CSRF_ENABLED"] = False
        for _ in range(12):
            self.assertEqual(self.login(self.client).status_code, 401)
        response = self.login(self.client)
        self.assertEqual(response.status_code, 429)
        self.assertTrue(response.headers["Retry-After"].isdigit())

    def test_el_ingreso_de_paciente_cierra_el_acceso_del_equipo(self):
        staff = User(username="equipo", role="admin", revision=2, password_hash="solo-prueba")
        db.session.add(staff)
        db.session.commit()
        with self.client.session_transaction() as cookie:
            cookie.update(uid=staff.id, rev=2)
        self.assertEqual(self.register().status_code, 303)
        self.assertTrue(self.client.get("/pacientes/estado").get_json()["registered"])
        with self.client.session_transaction() as cookie:
            self.assertNotIn("uid", cookie)
            self.assertNotIn("rev", cookie)
