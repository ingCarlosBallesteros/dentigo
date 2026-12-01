"""Regresiones de catálogo. Se ejecutan sobre un esquema independiente sin clientes reales."""
import unittest
from datetime import timedelta
from decimal import Decimal

import clinic
from app import create_app
from extensions import db
from respuestas import entidades, responder


class RespuestasPublicadas(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        clinic.seed_demo()
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()

    def test_alias_precio_duracion_y_cambio_de_referencia(self):
        answer, context = responder("price", "¿Cuánto cobran por la limpieza dental?")
        self.assertIn("95.000 COP", answer)
        self.assertIn("Higiene oral", answer)
        answer, context = responder("duration", "¿y cuánto tarda?", context)
        self.assertIn("45 minutos", answer)
        answer, context = responder("unknown", "¿y el control?", context)
        self.assertIn("30 minutos", answer)
        self.assertIn("Control", answer)
        answer, _ = responder("price", "¿y cuánto cuesta el implante?", context)
        self.assertNotIn("Control", answer)
        self.assertIn("nombre", answer)
        self.assertEqual(entidades("cuanto sale una limpiesa?"), entidades("limpieza"))

    def test_se_relee_el_catalogo_y_se_respeta_el_precio_autorizado(self):
        service = clinic.Service.query.filter_by(name="Higiene oral").one()
        answer, context = responder("price", "Higiene oral")
        self.assertIn("95.000", answer)
        service.publish_price = False
        service.price = Decimal("21837.50")
        db.session.commit()
        answer, _ = responder("price", "¿y cuánto cuesta?", context)
        self.assertIn("Recepción", answer)
        self.assertNotIn("21", answer)
        service.active = False
        db.session.commit()
        self.assertFalse(entidades("limpieza"))
        answer, _ = responder("price", "¿y cuánto cuesta?", context)
        self.assertNotIn("Higiene oral", answer)

    def test_comparacion_y_plan_retirado(self):
        answer, context = responder("compare", "¿Qué es más barato, Plan Familiar o Plan Esencial?")
        self.assertIn("Plan Familiar", answer)
        self.assertIn("Plan Esencial", answer)
        self.assertIn("130.000", answer)
        self.assertIn("tarifas pendientes", answer)
        self.assertNotIn("más baja", answer)
        answer, context = responder("benefits", "¿y qué incluye el segundo?", context)
        self.assertIn("Una valoración", answer)
        p = clinic.Plan.query.filter_by(name="Plan Esencial").one()
        p.valid_to = clinic.local_today() - timedelta(days=1)
        db.session.commit()
        answer, _ = responder("price", "¿y el precio?", context)
        self.assertNotIn("130.000", answer)
        self.assertFalse(entidades("Plan Esencial"))

    def test_aclara_el_plan_y_responde_la_pregunta_original(self):
        question, context = responder("price", "¿cuánto cuesta?")
        self.assertIn("nombre", question)
        answer, ctx = responder("unknown", "El Familiar", context)
        self.assertIn("cotizarte Plan Familiar", answer)
        answer, _ = responder("unknown", "¿y el Esencial?", ctx)
        self.assertIn("130.000", answer)
        prompt, ctx = responder("compare", "compara el Familiar", {})
        self.assertIn("otra opción", prompt)
        answer, _ = responder("unknown", "el Esencial", ctx)
        self.assertIn("Plan Familiar", answer)
        self.assertIn("Plan Esencial", answer)

    def test_politicas_reales_y_ausencia_de_configuracion(self):
        cfg = clinic.settings()
        cfg.cancel_hours = None
        cfg.reschedule_hours = 0
        cfg.opening_text = ""
        db.session.commit()
        self.assertIn("recepción", responder("cancel_policy", "¿Hasta cuándo puedo cancelar?")[0])
        self.assertIn("antes de que empiece", responder("move_policy", "¿Con cuánto tiempo puedo moverla?")[0])
        self.assertNotIn("17:00", responder("hours", "¿abren hoy?")[0])


    def test_preguntas_elipticas_despues_de_ver_todos_los_planes(self):
        _, ctx = responder("plans", "¿qué planes tienen?")
        answer, ctx = responder("unknown", "¿Y cuál es más económico?", ctx)
        self.assertIn("Plan Familiar", answer)
        self.assertIn("tarifas pendientes", answer)
        answer, ctx = responder("benefits", "¿Y qué incluye el familiar?", ctx)
        self.assertIn("grupo familiar", answer)
        answer, ctx = responder("validity", "¿Hasta cuándo sirve?", ctx)
        self.assertIn("vigencia", answer)
        self.assertNotIn("nombre", answer)


    def test_distingue_dato_publicado_de_consulta_a_recepcion(self):
        self.assertIn("Recepción", responder("unknown", "¿Puedo ir con mi perro?")[0])
        self.assertIn("servicios publicados", responder("unknown", "¿Hacen ortodoncia?")[0])
        faq = clinic.FAQ(question="¿Puedo entrar con mi perro o mascota?", answer="Consulta primero al llegar al edificio.", active=True)
        db.session.add(faq)
        db.session.commit()
        self.assertEqual(responder("unknown", faq.question)[0], faq.answer)
        faq.active = False
        db.session.commit()
        self.assertNotIn(faq.answer, responder("unknown", faq.question)[0])
        self.assertIsNone(responder("unknown", "asdfgh")[0])
