import unittest
from datetime import timedelta

from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable

import clinic as c
from app import create_app
from auth import User
from datos_cita import (
    AppointmentContact, contacto_de, guardar_contacto, valida_celular, valida_correo,
)
from extensions import db


class DatosCita(unittest.TestCase):
    def test_valida_datos_de_contacto(self):
        self.assertEqual(valida_correo("  Ana+agenda@CLÍNICA.Example "), "Ana+agenda@xn--clnica-4va.example")
        for invalido in ("ana@@utp.edu.co", "ana@-utp.co", "ana..p@utp.co", "ana@mail", "a b@utp.co", None):
            with self.subTest(invalido=invalido), self.assertRaises(ValueError):
                valida_correo(invalido)
        for numero in ("300 123 4567", "57 300 123 4567", "+57 (300) 123-4567", "0057 300 123 4567"):
            self.assertEqual(valida_celular(numero), "+573001234567")
        self.assertEqual(valida_celular("+1 (202) 555-0143"), "+12025550143")
        for invalido in ("0000", "+57 1234567890", "+57 300123456", "abc3001234567", "300+1234567", None):
            with self.subTest(invalido=invalido), self.assertRaises(ValueError):
                valida_celular(invalido)

    def test_contacto_cifrado_por_cita_y_acceso_restringido(self):
        app = create_app({"TESTING": True})
        with app.app_context():
            db.create_all()
            ddl = str(CreateTable(db.metadata.tables["appointment_contact"]).compile(dialect=mysql.dialect()))
            self.assertIn("FOREIGN KEY(appointment_id) REFERENCES appointment (id)", ddl)
            c.seed_demo()
            recepcion = User(username="recepcion", role="recepcion", password_hash="fixture", enabled=True)
            db.session.add(recepcion)
            db.session.commit()
            servicio = c.active_services()[0]
            fecha = c.local_today() + timedelta(days=5)
            for _ in range(7):
                franjas = c.availability(servicio.id, fecha)
                if franjas:
                    break
                fecha += timedelta(days=1)
            franja = franjas[0]
            cita = c.book("web:" + "a" * 32, "Ana Pérez", servicio.id, franja["professional_id"], franja["start"])
            db.session.commit()
            self.assertIsNone(contacto_de(cita))
            correo, celular = "ana@example.org", "+573001234567"
            contacto = guardar_contacto(cita, correo, celular)
            self.assertNotIn(correo, contacto.email_cipher)
            self.assertNotIn(celular, contacto.cellphone_cipher)
            db.session.rollback()
            self.assertIsNone(contacto_de(cita))
            guardar_contacto(cita, correo, celular)
            guardar_contacto(cita, correo, "300 123 4567")
            with self.assertRaises(ValueError):
                guardar_contacto(cita, "otra@example.org", celular)
            db.session.commit()
            self.assertEqual(AppointmentContact.query.count(), 1)
            self.assertEqual(contacto_de(cita).correo, correo)
            self.assertEqual(contacto_de(cita).celular, celular)
            self.assertEqual(cita.patient.identity, "web:" + "a" * 32)
            client = app.test_client()
            url = f"/agenda/cita/{cita.code}"
            self.assertEqual(client.get(url).status_code, 302)
            with client.session_transaction() as session:
                session.update(uid=recepcion.id, rev=recepcion.revision)
            respuesta = client.get(url)
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn(correo, respuesta.get_data(as_text=True))
            self.assertIn(celular, respuesta.get_data(as_text=True))
            db.session.remove()
            db.engine.dispose()
