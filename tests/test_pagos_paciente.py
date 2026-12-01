import os
import re
import unittest
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.engine import make_url

import clinic
from app import create_app
from auth import User
from cuenta_paciente import PatientAccount, email_index
from extensions import db
from pagos_paciente import CargoCita, MovimientoPago
from portal import PortalSession, PortalSpace, TOKEN_SLOT, utc
from privacy import fingerprint, seal


class PagosDesdeElPortal(unittest.TestCase):
    def setUp(self):
        config = {"TESTING": True}
        if raw := os.environ.get("DENTIGO_BOT_TEST_URL"):
            url = make_url(raw)
            if url.get_backend_name() != "mysql" or not re.fullmatch(r"dentigo_bt_[a-f0-9]{16}", url.database or ""):
                raise RuntimeError("Solo se permiten esquemas MySQL desechables.")
            config["SQLALCHEMY_DATABASE_URI"] = url
        self.app = create_app(config)
        self.ctx = self.app.app_context()
        self.ctx.push()
        if inspect(db.engine).get_table_names():
            raise RuntimeError("El esquema de prueba debe estar vacío.")
        db.create_all()
        clinic.seed_demo()
        self.staff = self.app.test_client()
        personal = User(username="recepcion", password_hash="fixture", role="recepcion")
        db.session.add(personal)
        db.session.commit()
        with self.staff.session_transaction() as session:
            session.update(uid=personal.id, rev=personal.revision)
        self.owner, space = self.portal("ana")
        self.other, _ = self.portal("bea")
        fecha = clinic.local_today() + timedelta(days=7)
        fecha += timedelta(days=(7 - fecha.weekday()) % 7)
        serv = clinic.active_services()[0]
        slot = clinic.availability(serv.id, fecha)[0]
        self.visit = clinic.book(space.identity, "Ana", serv.id, slot["professional_id"], slot["start"])
        db.session.commit()
        self.path = f"/agenda/cita/{self.visit.code}/pagos"
        self.report = f"/pacientes/mis-pagos/{self.visit.code}/reportar"

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()

    def portal(self, nombre):
        client = self.app.test_client()
        space = PortalSpace(id=uuid4().hex, key_hash=uuid4().hex, key_cipher=seal("fixture"))
        email = f"{nombre}@example.org"
        db.session.add(space)
        db.session.flush()
        db.session.add(PatientAccount(space_id=space.id, email_index=email_index(email), email_cipher=seal(email),
                                      name_cipher=seal(nombre), mobile_cipher=seal("+573002221133"), password_hash="fixture"))
        token = uuid4().hex + "a"*11
        db.session.add(PortalSession(key=fingerprint("session:" + token), space_id=space.id,
                                     expires=utc() + timedelta(hours=1)))
        db.session.commit()
        with client.session_transaction() as session:
            session[TOKEN_SLOT] = token
        return client, space

    def cobro(self):
        self.staff.post(self.path + "/cargo", data={"monto":"100000"})
        self.staff.post(self.path + "/cargo", data={"monto":"100000"})
        self.assertEqual(CargoCita.query.count(), 1)

    def datos(self, monto, referencia):
        return dict(monto=monto, metodo="transferencia", referencia=referencia, operacion=uuid4().hex)

    def test_por_cita_aislada_reporte_parcial_y_recibo(self):
        self.assertEqual(CargoCita.query.count(), 0)
        self.assertIn("Todavía no tienes cobros", self.owner.get("/pacientes/mis-pagos").get_data(as_text=True))
        self.assertEqual(self.owner.get(self.path).status_code, 302)
        self.cobro()
        self.assertIn("100.000 COP", self.owner.get("/pacientes/mis-pagos").get_data(as_text=True))
        self.assertNotIn(self.visit.code, self.other.get("/pacientes/mis-pagos").get_data(as_text=True))
        data = self.datos("40000", "REF-PAGO-123")
        self.assertEqual(self.other.post(self.report, data=data).status_code, 404)
        self.assertEqual(self.owner.post(self.report, data=data).status_code, 303)
        self.owner.post(self.report, data=data)
        self.owner.post(self.report, data=dict(data, operacion=uuid4().hex))
        m = MovimientoPago.query.one()
        self.assertEqual(m.estado, "pending")
        self.assertNotIn(data["referencia"], m.referencia_cifrada)
        recibo = "/pacientes/mis-pagos/recibo/" + m.codigo
        self.assertEqual(self.owner.get(recibo).status_code, 404)
        self.assertIn(self.visit.code, self.staff.get("/agenda/pagos-pendientes").get_data(as_text=True))
        direccion = self.path + f"/movimientos/{m.id}/revisar"
        self.assertEqual(self.owner.post(direccion, data={"decision":"confirmar"}).status_code, 302)
        self.staff.post(direccion, data={"decision":"confirmar"})
        self.staff.post(direccion, data={"decision":"confirmar"})
        self.assertEqual(db.session.get(CargoCita, self.visit.id).saldo, 60000)
        self.assertEqual(clinic.Audit.query.filter_by(action="payment.confirmed").count(), 1)
        self.assertEqual(self.other.get(recibo).status_code, 404)
        self.assertIn("40.000 COP", self.owner.get(recibo).get_data(as_text=True))
        recibo_caja = "/agenda/pagos/recibo/" + m.codigo
        self.assertIn("40.000 COP", self.staff.get(recibo_caja).get_data(as_text=True))
        self.assertEqual(self.owner.get(recibo_caja).status_code, 302)
        self.assertEqual(self.app.test_client().get(recibo).status_code, 302)

    def test_no_sobregiro_y_no_autorizacion_posterior_a_cancelar(self):
        self.cobro()
        self.owner.post(self.report, data=self.datos("30000", "TR-1"))
        m = MovimientoPago.query.one()
        self.staff.post(self.path+"/caja", data=self.datos("80000","TR-2"))
        self.owner.post(self.report, data=self.datos("80000","TR-3"))
        self.assertEqual(MovimientoPago.query.count(), 1)
        revisar = self.path + f"/movimientos/{m.id}/revisar"
        self.staff.post(revisar, data={"decision":"rechazar"})
        self.assertEqual(db.session.get(CargoCita, self.visit.id).disponible, 100000)
        caja = self.datos("65000", "CAJA 34")
        self.staff.post(self.path+"/caja", data=caja)
        self.staff.post(self.path+"/caja", data=caja)
        self.assertEqual(db.session.get(CargoCita, self.visit.id).saldo, 35000)
        self.owner.post(self.report, data=self.datos("35000", "TR-4"))
        previo = MovimientoPago.query.filter_by(estado="pending").one()
        clinic.cancel(self.visit.patient.identity, self.visit.code)
        db.session.commit()
        self.staff.post(self.path+f"/movimientos/{previo.id}/revisar", data={"decision":"confirmar"})
        self.owner.post(self.report, data=self.datos("1","TR-5"))
        self.assertEqual(MovimientoPago.query.count(), 3)
        self.assertEqual(previo.estado, "pending")
        self.assertEqual(db.session.get(CargoCita, self.visit.id).saldo, 0)
        pagado = MovimientoPago.query.filter_by(estado="confirmed").one()
        self.assertEqual(self.owner.get("/pacientes/mis-pagos/recibo/"+pagado.codigo).status_code, 200)

    def test_solo_se_corrige_un_valor_vigente_y_sin_abonos(self):
        self.cobro()
        self.staff.post(self.path+"/cargo", data={"monto":"120000","anterior":"50000"})
        self.assertEqual(CargoCita.query.one().monto, 100000)
        self.staff.post(self.path+"/cargo", data={"monto":"120000","anterior":"100000"})
        self.staff.post(self.path+"/cargo", data={"monto":"130000","anterior":"100000"})
        self.assertEqual(CargoCita.query.one().monto, 120000)
        self.owner.post(self.report, data=self.datos("10000", "TR-CORRECCION"))
        self.staff.post(self.path+"/cargo", data={"monto":"150000","anterior":"120000"})
        self.assertEqual(CargoCita.query.one().monto, 120000)

    @unittest.skipUnless(os.environ.get("DENTIGO_BOT_TEST_URL"), "Requiere bloqueos InnoDB nativos")
    def test_concurrencia_dos_abonos_superan_el_saldo(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.cobro()
        cookie = self.owner.get_cookie("session").value
        inicio = Barrier(2, timeout=8)

        def enviar(indice):
            navegador = self.app.test_client()
            navegador.set_cookie("session", cookie)
            inicio.wait()
            return navegador.post(self.report, data=self.datos("75000", f"REF-{indice}")).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(enviar, range(2))), [303, 303])
        db.session.expire_all()
        self.assertEqual(MovimientoPago.query.one().monto, 75000)
        self.assertEqual(CargoCita.query.one().disponible, 25000)
