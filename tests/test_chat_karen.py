"""La ficha pública de la doctora tiene contacto y agenda directa desde ambos canales."""
import unittest

import clinic
from app import create_app
from contenido_consultorio import aplicar_contenido
from conversation import respond
from extensions import db
from perfil_principal import principal_actual


class ChatDoctoraPrincipal(unittest.TestCase):
    def setUp(self):
        self.ctx = create_app({"TESTING": True}).app_context()
        self.ctx.push()
        db.create_all()
        clinic.seed_demo()
        aplicar_contenido()
        db.session.commit()
        self.perfil = principal_actual()
        self.phone = "573115550001"

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()

    def test_consultas_publicas_en_whatsapp_y_portal(self):
        for phone in (self.phone, "web:" + "a" * 32):
            for pregunta in ("¿Quién es la doctora principal?", "¿Dónde atiende la Dra. Karen?",
                             "Contacto de Karen Virginia Porras Amaya", "Especialidad de la doctora Porras",
                             "Quiero agendar una cita con Karen Porras", "¿Cuánto cobra Karen Porras?"):
                with self.subTest(phone=phone, pregunta=pregunta):
                    estado = {}
                    respuesta = respond(phone, pregunta, estado)
                    for dato in (self.perfil.profesional.name, self.perfil.telefono,
                                 self.perfil.correo, self.perfil.direccion):
                        self.assertIn(dato, respuesta)
                    self.assertIn("rehabilitación oral", respuesta)
                    self.assertNotIn("$", respuesta)
                    self.assertNotIn("stage", estado)
        self.assertEqual(clinic.Appointment.query.count(), 0)

    def test_seguimiento_de_tarifa_y_cambio_de_tema(self):
        estado = {}
        respond(self.phone, "Quién es Karen Porras", estado)
        for frase in ("¿Y cuánto vale la consulta?", "¿Dónde queda su consultorio?", "Quiero cita con ella"):
            self.assertIn(self.perfil.telefono, respond(self.phone, frase, estado))
        respuesta = respond(self.phone, "¿Cuánto cuesta la limpieza?", estado)
        self.assertNotIn(self.perfil.telefono, respuesta)
        self.assertNotIn("perfil_consultado", estado)

    def test_directorio_orden_seleccion_y_retomar_con_otro_profesional(self):
        estado = {}
        respond(self.phone, "doctores", estado)
        titular, etiqueta = estado["rows"][0]
        self.assertEqual(titular, self.perfil.profesional_id)
        self.assertIn("Doctora principal", etiqueta)
        for seleccion in ("1", "la primera", f"VER DOCTOR {titular}"):
            self.assertIn(self.perfil.telefono, respond(self.phone, seleccion, estado))
            self.assertEqual(estado["stage"], "doctor_directory")
        otro_id = estado["rows"][1][0]
        respond(self.phone, f"VER DOCTOR {otro_id}", estado)
        self.assertIn(estado["stage"], {"date", "service_booking"})

    def test_reserva_pendiente_y_enlace_directo(self):
        servicio = self.perfil.profesional.services[0]
        estado = {}
        phone = "web:" + "b" * 32
        respond(phone, f"AGENDAR SERVICIO {servicio.id}", estado)
        fila = next(i for i, (opcion, _) in enumerate(estado["rows"], 1) if opcion == self.perfil.profesional_id)
        for opcion in ("Dra. Karen", str(fila), f"ELEGIR PROFESIONAL {self.perfil.profesional_id}",
                       f"AGENDAR PROFESIONAL {self.perfil.profesional_id} SERVICIO {servicio.id} HORA 2028-01-05T09:00"):
            self.assertIn(self.perfil.telefono, respond(phone, opcion, estado))
            self.assertEqual((estado["stage"], estado["service"]), ("professional", servicio.id))
            self.assertNotIn("start", estado)
        otro, _ = next(f for f in estado["rows"] if f[0] not in {0, self.perfil.profesional_id})
        respond(phone, f"ELEGIR PROFESIONAL {otro}", estado)
        self.assertEqual((estado["stage"], estado["professional"]), ("date", otro))
        self.assertEqual(clinic.Appointment.query.count(), 0)

    def test_una_paciente_puede_tener_el_mismo_nombre(self):
        for nombre in ("Karen Porras", "Me llamo Karen Porras"):
            estado = {"stage": "name"}
            respond(self.phone, nombre, estado)
            self.assertEqual(estado["name"], "Karen Porras")
            self.assertEqual(estado["stage"], "email")
