"""Recorridos de mensajes libres a través de los canales normales."""
import os
import re
import unittest
from datetime import timedelta
from uuid import uuid4

from sqlalchemy.engine import make_url

from app import create_app
from clinic import Appointment, FAQ, local_today, seed_demo
from conversation import Outbox, process_message
from extensions import db

class ConversacionNatural(unittest.TestCase):
    def setUp(self):
        config = {"TESTING": True, "BOOKING_VERIFICATION_MODE": "simulation"}
        if url := os.environ.get("DENTIGO_BOT_TEST_URL"):
            parsed = make_url(url)
            if parsed.get_backend_name() != "mysql" or not re.fullmatch(r"dentigo_bt_[a-f0-9]{16}", parsed.database or ""):
                raise RuntimeError("Se requiere un esquema efímero dedicado.")
            config["SQLALCHEMY_DATABASE_URI"] = parsed
        self.app = create_app(config)
        self.context = self.app.app_context()
        self.context.push()
        from sqlalchemy import inspect
        if inspect(db.engine).get_table_names():
            raise RuntimeError("Se necesita una base de prueba vacía.")
        db.create_all()
        seed_demo()
        db.session.commit()
        self.browser = self.app.test_client()
        self.browser.post("/pacientes/iniciar", json={})
        day = local_today() + timedelta(days=7)
        self.day = day + timedelta(days=(2 - day.weekday()) % 7)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def say(self, text):
        result = self.browser.post("/pacientes/mensaje", json={"text":text,"id":uuid4().hex})
        self.assertEqual(result.status_code, 200)
        snap = result.get_json()
        self.assertTrue(snap["active"])
        return snap

    def test_precio_y_duracion_por_sujeto_y_duda_posterior(self):
        state = self.say("¿Cuánto cuesta la valoración y cuánto dura la limpieza?")
        reply = state["messages"][-1]["text"]
        self.assertIn("60.000",reply)
        self.assertIn("45 minutos",reply)
        self.assertIn("95.000",self.say("¿Y cuánto vale?")["messages"][-1]["text"])
        self.assertIn("Sofía",self.say("¿Y quién me la puede hacer?")["messages"][-1]["text"])
        other = process_message("573105550091", "¿Y cuánto vale?", uuid4().hex, "whatsapp")
        self.assertNotIn("95.000",other)
        self.assertEqual(Outbox.query.count(),1)

    def test_reserva_en_una_frase_pregunta_intercalada_y_confirmacion(self):
        state = self.say(f"Quisiera una cita de limpieza el {self.day:%d/%m/%Y} a las tres de la tarde")
        self.assertEqual("slot",state["stage"])
        rows = [o["label"] for o in state["options"] if o["value"].isdigit()]
        self.assertTrue(rows)
        self.assertTrue(all("15:00" in row for row in rows))
        self.assertEqual(self.say("la primera")["stage"],"name")
        self.assertIn("código de confirmación",self.say("¿Qué debo llevar?")["messages"][-1]["text"])
        self.assertEqual(self.say("Me llamo Elena Ruiz")["stage"],"email")
        self.assertEqual(self.say("elena@example.org")["stage"],"mobile")
        self.assertEqual(self.say("3112223344")["stage"],"verify_email")
        state = self.say("¿Si confirmo me cobran?")
        self.assertEqual(state["stage"],"verify_email")
        self.assertIn("cobros",state["messages"][-1]["text"])
        self.assertEqual(Appointment.query.count(),0)
        self.assertEqual(self.say("Sí, agéndala por favor")["stage"],"verify_email")
        state = self.say("123456")
        self.assertEqual(len(state["appointments"]),1)
        self.assertIn("15:00",state["appointments"][0]["start"])
        self.assertEqual(Appointment.query.count(),1)

    def test_preguntas_frecuentes_de_la_clinica_y_doble_consulta(self):
        db.session.add(FAQ(question="¿Hay parqueadero?",answer="El parqueadero está al lado de recepción.",active=True))
        db.session.commit()
        state = self.say("¿Dónde quedan? ¿Tienen parqueadero?")
        text = state["messages"][-1]["text"]
        self.assertIn("Pereira",text)
        self.assertIn("al lado de recepción",text)
        self.assertIn("recepción",self.say("¿Tienen implantes?")["messages"][-1]["text"].lower())

    def test_solicitud_primer_cupo_y_rechazo_de_consentimientos_condicionales(self):
        state = self.say("Necesito una cita para limpieza lo antes posible")
        self.assertEqual(state["stage"],"slot")
        self.assertTrue(any(o["value"].isdigit() for o in state["options"]))
        self.say("recordatorios")
        self.assertEqual(self.say("¿Sí?")["stage"],"preference")
        self.assertEqual(self.say("activar")["stage"],"menu")
        self.assertEqual(Appointment.query.count(),0)

    def test_saludo_y_pregunta_sin_perder_una_reserva(self):
        self.say(f"Quisiera una cita de limpieza el {self.day:%d/%m/%Y}")
        state = self.say("Hola, ¿con cuánta anticipación puedo cancelar?")
        self.assertEqual(state["stage"],"slot")
        self.assertIn("2 horas",state["messages"][-1]["text"])
        state = self.say("mejor el " + (self.day+timedelta(days=1)).isoformat())
        self.assertEqual(state["stage"],"slot")
        self.assertIn((self.day+timedelta(days=1)).isoformat(),state["options"][0]["label"])

    def test_guia_del_consultorio_en_las_preguntas_del_chat(self):
        from contenido_consultorio import aplicar_contenido
        from datos_consultorio import GUIA

        aplicar_contenido()
        db.session.commit()
        consultas = {
            "¿Puedo pagar con tarjeta?": "payments",
            "¿Qué llevo?": "preparation",
            "¿Puedo llevar a mi hijo?": "minors",
            "¿Puedo llegar en moto?": "parking",
            "¿Hay acceso con silla de ruedas?": "access_building",
            "¿Atienden con EPS?": "coverage",
            "¿Puedo pagar en cuotas?": "financing",
            "¿Cómo descargo la factura?": "invoice",
            "¿Dónde imprimo mi recibo de pago?": "receipt",
            "¿Tengo que reportar la transferencia?": "reported_payment",
            "¿Tengo que pagar un anticipo para reservar?": "booking_cost",
            "¿Me cobran si cancelo?": "cancel_fee",
            "¿Cómo uso el plan familiar?": "plans",
            "¿Cómo sé si mi cita quedó confirmada?": "confirmation",
        }
        for pregunta, tema in consultas.items():
            with self.subTest(pregunta=pregunta):
                state = self.say(pregunta)
                self.assertIn(GUIA[tema][1], state["messages"][-1]["text"])
                self.assertEqual(state["stage"], "menu")
        respuesta = self.say("¿Cuáles son los medios de pago y qué debo llevar?")["messages"][-1]["text"]
        self.assertIn(GUIA["payments"][1], respuesta)
        self.assertIn(GUIA["preparation"][1], respuesta)
        self.assertEqual(Appointment.query.count(), 0)

    def test_el_chat_respeta_el_texto_editado_y_retirado_del_portal(self):
        from contenido_consultorio import aplicar_contenido
        from datos_consultorio import PREGUNTAS_POR_TEMA

        aplicar_contenido()
        faq = FAQ.query.filter_by(question=PREGUNTAS_POR_TEMA["payments"]).one()
        faq.answer = "Pago únicamente en efectivo en la sede."
        db.session.commit()
        self.assertEqual(self.say("¿Con qué puedo pagar?")["messages"][-1]["text"], faq.answer)
        faq.active = False
        db.session.commit()
        self.assertNotIn(faq.answer, self.say("¿Con qué puedo pagar?")["messages"][-1]["text"])
