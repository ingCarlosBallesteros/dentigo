"""El directorio del chat y la reserva comparten el catálogo del consultorio."""
import os
import re
import unittest
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.engine import make_url

import clinic
from app import create_app
from conversation import PAGE, process_message, respond
from extensions import db


class DirectorioChat(unittest.TestCase):
    def setUp(self):
        config = {"TESTING": True}
        if raw := os.getenv("DENTIGO_BOT_TEST_URL"):
            url = make_url(raw)
            if url.get_backend_name() != "mysql" or not re.fullmatch(r"dentigo_bt_[a-f0-9]{16}", url.database or ""):
                raise RuntimeError("Se requiere una base de pruebas dedicada.")
            config["SQLALCHEMY_DATABASE_URI"] = url
        self.app = create_app(config)
        self.ctx = self.app.app_context()
        self.ctx.push()
        if inspect(db.engine).get_table_names():
            raise RuntimeError("La base de pruebas debe estar vacía.")
        db.create_all()
        clinic.seed_demo()
        self.servicio = clinic.Service(name="Endodoncia de prueba", duration=30)
        self.andres = clinic.Professional(name="Dr. Andrés López", specialty="Endodoncia", services=[self.servicio])
        db.session.add(self.andres)
        db.session.commit()
        self.numero = "573114445555"

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()

    def test_directorio_por_nombre_numero_y_especialidad_en_los_canales(self):
        general = clinic.active_services()[0]
        for i in range(PAGE):
            db.session.add(clinic.Professional(name=f"Dra. Especialista {i}", specialty="General", services=[general]))
        db.session.add(clinic.Professional(name="Dr. Retirado", active=False, services=[general]))
        db.session.add(clinic.Professional(name="Dra. Sin oferta"))
        db.session.commit()

        def decir(t):
            return process_message(self.numero, t, uuid4().hex, "whatsapp")

        respuesta = decir("¿Qué doctores tienen?")
        self.assertIn("Directorio del consultorio", respuesta)
        self.assertIn("Endodoncia", respuesta)
        self.assertIn("MÁS", respuesta)
        pagina_dos = decir("MÁS")
        self.assertIn("ATRÁS", pagina_dos)
        self.assertNotIn("Retirado", respuesta + pagina_dos)
        self.assertNotIn("Sin oferta", respuesta + pagina_dos)
        self.assertIn("Endodoncia de prueba", decir("Con Andrés López"))
        self.assertEqual(clinic.Appointment.query.count(), 0)
        self.assertIn("Directorio", decir("drs"))
        self.assertIn("Directorio", decir("VER TODOS LOS DOCTORES"))
        self.assertIn("Endodoncia", decir("1"))

    def test_borrador_antiguo_doctores_nuevos_y_opcion_desactivada(self):
        estado = {"stage": "professional", "service": self.servicio.id, "service_name": self.servicio.name,
                  "rows": [[0,"Cualquier profesional"],[self.andres.id,self.andres.name]], "page": 0,
                  "prompt": "¿Con quién te gustaría atenderte?"}
        nueva = clinic.Professional(name="Dra. Ana Ruiz", specialty="Endodoncia", services=[self.servicio])
        db.session.add(nueva)
        db.session.commit()
        previo = dict(estado)
        respond(self.numero, "2", estado)
        self.assertEqual(estado["professional"], self.andres.id)
        self.andres.active = False
        db.session.commit()
        mensaje = respond(self.numero, "2", previo)
        self.assertIn("ya no está disponible", mensaje)
        self.assertIn(nueva.name, mensaje)
        self.assertNotIn(self.andres.name, mensaje)
        self.assertEqual(previo["stage"], "professional")
        respond(self.numero, f"ELEGIR PROFESIONAL {nueva.id}", previo)
        self.assertEqual(previo["professional"], nueva.id)

    def test_directorio_en_reprogramacion_preserva_cita_y_servicio(self):
        servicio = next(s for s in clinic.active_services() if s.id != self.servicio.id)
        prof = clinic.professionals(servicio.id)[0]
        dia = clinic.local_today() + timedelta(days=7)
        lunes = dia + timedelta(days=(7 - dia.weekday()) % 7)
        slot = clinic.availability(servicio.id, lunes, prof.id)[0]
        original = clinic.book(self.numero, "Ana Vélez", servicio.id, prof.id, slot["start"])
        db.session.commit()
        estado = {}
        for msg in ("reprogramar", "1", "ver todos los doctores"):
            respond(self.numero, msg, estado)
        self.assertEqual(estado["stage"], "doctor_directory")
        self.assertIn(self.andres.name, respond(self.numero, "ver todos los doctores", estado))
        respuesta = respond(self.numero, f"VER DOCTOR {self.andres.id}", estado)
        self.assertIn("Para reprogramar", respuesta)
        self.assertEqual(estado["stage"], "professional")
        self.assertEqual(estado["code"], original.code)
        respond(self.numero, "ver todos los doctores", estado)
        respond(self.numero, "volver a mi servicio", estado)
        respond(self.numero, f"ELEGIR PROFESIONAL {prof.id}", estado)
        self.assertEqual(estado["stage"], "date")
        self.assertEqual(estado["service"], servicio.id)
        self.assertEqual(original.status, "confirmed")

    def test_nueva_reserva_incompatible_requiere_elegir_servicio_del_doctor(self):
        servicio = next(s for s in clinic.active_services() if s.id != self.servicio.id)
        estado = {"stage":"professional", "service":servicio.id, "service_name":servicio.name}
        respond(self.numero, "doctores", estado)
        respuesta = respond(self.numero, f"VER DOCTOR {self.andres.id}", estado)
        self.assertIn("no atiende", respuesta)
        self.assertEqual(estado["rows"], [[self.servicio.id, self.servicio.name]])
        respond(self.numero, "1", estado)
        self.assertEqual(estado["professional"], self.andres.id)
        self.assertEqual(estado["service"], self.servicio.id)
        self.assertEqual(estado["stage"], "date")
