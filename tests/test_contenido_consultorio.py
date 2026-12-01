"""La ampliación del catálogo se aplica sin reemplazar el trabajo de recepción."""
import unittest
from datetime import timedelta

import clinic
from app import create_app
from contenido_consultorio import aplicar_contenido, AVISO_PRIVACIDAD, ENDODONCIA, ORTODONCIA, PEDIATRIA, REHABILITACION
from extensions import db
from datos_consultorio import CONTACTO, GUIA, PAGO, PREGUNTAS_POR_TEMA, PREPARACION, SEDE, faqs_por_tema
from perfil_principal import PerfilPrincipal, principal_actual


class CatalogoAmpliado(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def test_instalacion_vacia_o_manual_no_recibe_contenido(self):
        self.assertFalse(aplicar_contenido())
        self.assertEqual(clinic.Settings.query.count(), 0)
        db.session.add(clinic.Service(name="Servicio existente"))
        db.session.commit()
        clinic.seed_demo()
        self.assertFalse(aplicar_contenido())
        self.assertEqual(clinic.Service.query.count(), 1)
        self.assertEqual(clinic.Professional.query.count(), 0)

    def test_actualiza_una_vez_y_respeta_los_valores_editados(self):
        clinic.seed_demo()
        servicio = clinic.Service.query.filter_by(name="Higiene oral").one()
        servicio.description = "Descripción acordada con recepción."
        servicio.price = 123400
        servicio.active = False
        clinic.settings().address = "Dirección elegida por el consultorio"
        pregunta = clinic.FAQ.query.filter_by(question="¿Cuáles son los medios de pago?").one()
        pregunta.answer = "Respuesta local de recepción."
        existente = clinic.Professional(name="Dr. Felipe Ocampo", specialty="Especialidad editada",
                                        active=False, services=[])
        db.session.add(existente)
        db.session.commit()
        self.assertTrue(aplicar_contenido())
        db.session.commit()
        self.assertEqual(clinic.settings().address, "Dirección elegida por el consultorio")
        self.assertEqual(clinic.settings().privacy_notice, AVISO_PRIVACIDAD)
        self.assertEqual(servicio.description, "Descripción acordada con recepción.")
        self.assertEqual(servicio.price, 123400)
        self.assertFalse(servicio.active)
        self.assertEqual(pregunta.answer, "Respuesta local de recepción.")
        self.assertFalse(existente.active)
        self.assertEqual(existente.services, [])
        self.assertEqual(clinic.Schedule.query.filter_by(professional_id=existente.id).count(), 0)
        retirado = clinic.Service.query.filter_by(name=ORTODONCIA).one()
        retirado.name = "Especialidad editada por el equipo"
        retirado.active = False
        db.session.commit()
        self.assertFalse(aplicar_contenido())
        self.assertIsNone(clinic.Service.query.filter_by(name=ORTODONCIA).first())
        self.assertFalse(retirado.active)

    def test_publicacion_turnos_de_especialidad_y_conservacion_de_citas(self):
        clinic.seed_demo()
        inicial = clinic.Service.query.filter_by(name="Higiene oral").one()
        titular = clinic.professionals(inicial.id)[0]
        primero = clinic.local_today() + timedelta(days=1)
        lunes = primero + timedelta(days=(7 - primero.weekday()) % 7)
        franja = clinic.availability(inicial.id, lunes, titular.id)[0]
        cita = clinic.book("sim:573010000001", "Paciente prueba", inicial.id, titular.id, franja["start"])
        db.session.commit()

        self.assertTrue(aplicar_contenido())
        self.assertEqual([len(clinic.professionals()), len(clinic.active_services()), len(clinic.active_plans()),
                          len(clinic.active_faqs())], [17, 10, 5, len(GUIA)])
        self.assertEqual(cita.professional_id, titular.id)
        self.assertEqual(cita.local_start.isoformat(timespec="minutes"), franja["start"])
        self.assertNotIn(franja, clinic.availability(inicial.id, lunes, titular.id))

        principal_id = principal_actual().profesional_id
        for servicio in clinic.active_services():
            with self.subTest(servicio=servicio.name):
                profesionales = clinic.professionals(servicio.id)
                self.assertGreaterEqual(len(profesionales), 2)
                turnos = {
                    franja["professional_id"]
                    for delta in range(6)
                    for franja in clinic.availability(servicio.id, lunes + timedelta(days=delta))
                }
                self.assertEqual(turnos, {p.id for p in profesionales if p.id != principal_id})
        endodoncia = clinic.Service.query.filter_by(name=ENDODONCIA).one()
        especialistas = clinic.professionals(endodoncia.id)
        self.assertEqual(len(especialistas), 3)
        self.assertEqual({p.specialty for p in especialistas}, {"Endodoncia"})
        ortodoncia = clinic.Service.query.filter_by(name=ORTODONCIA).one()
        lunes_especialistas = {s["professional_id"] for s in clinic.availability(ortodoncia.id, lunes)}
        self.assertEqual(len(lunes_especialistas), 2)
        self.assertTrue(clinic.availability(ortodoncia.id, lunes+timedelta(days=5)))

    def test_catalogo_y_marca_participan_en_el_rollback(self):
        clinic.seed_demo()
        db.session.commit()
        self.assertTrue(aplicar_contenido())
        db.session.rollback()
        self.assertEqual(clinic.Professional.query.count(), 2)
        self.assertIsNone(db.session.get(clinic.DemoSeed, 2))
        self.assertIsNone(db.session.get(clinic.DemoSeed, 3))
        self.assertIsNone(db.session.get(clinic.DemoSeed, 4))
        self.assertIsNone(db.session.get(clinic.DemoSeed, 5))
        self.assertIsNone(principal_actual())
        self.assertTrue(aplicar_contenido())

    def test_actualizacion_desde_catalogo_dos_sin_reponer_ediciones(self):
        clinic.seed_demo()
        clinic.settings().address = "Dirección vigente del consultorio"
        endodoncia = clinic.Service(name=ENDODONCIA, duration=50, active=True)
        pediatria = clinic.Service(name=PEDIATRIA, active=False)
        reservado = clinic.Professional(name="Dr. Samuel Patiño", specialty="Retirado", active=False)
        db.session.add_all([endodoncia, pediatria, reservado, clinic.DemoSeed(id=2)])
        db.session.commit()
        self.assertTrue(aplicar_contenido())
        db.session.commit()
        especialistas = clinic.professionals(endodoncia.id)
        self.assertEqual([p.name for p in especialistas], ["Dra. Laura Benítez"])
        self.assertFalse(clinic.Professional.query.filter_by(specialty="Odontopediatría").count())
        self.assertFalse(clinic.Schedule.query.filter_by(professional_id=reservado.id).count())
        self.assertFalse(reservado.active)
        self.assertEqual(clinic.settings().address, "Dirección vigente del consultorio")
        self.assertIsNone(clinic.Service.query.filter_by(name=ORTODONCIA).first())
        turnos = clinic.Schedule.query.count()
        self.assertFalse(aplicar_contenido())
        self.assertEqual(clinic.Schedule.query.count(), turnos)

    def test_guia_administrativa_completa_sin_cargos(self):
        from pagos_paciente import CargoCita, MovimientoPago
        clinic.seed_demo()
        self.assertTrue(aplicar_contenido())
        db.session.commit()
        self.assertEqual(clinic.settings().address, SEDE)
        self.assertEqual(clinic.settings().contact, CONTACTO)
        for item in [*clinic.active_services(), *clinic.active_plans()]:
            self.assertTrue(item.publish_price, item.name)
            self.assertGreater(item.price, 0)
        for plan in clinic.active_plans():
            self.assertIn("días", plan.conditions)
        faq = faqs_por_tema("payments", "preparation", "access_building", "parking", "unknown")
        self.assertEqual(set(faq), {"payments", "preparation", "access_building", "parking"})
        self.assertEqual(faq["payments"].answer, PAGO)
        self.assertIn("QR", faq["payments"].answer)
        self.assertEqual(faq["preparation"].answer, PREPARACION)
        self.assertEqual(CargoCita.query.count(), 0)
        self.assertEqual(MovimientoPago.query.count(), 0)
        self.assertEqual(clinic.Patient.query.count(), 0)
        faq["payments"].active = False
        faq["parking"].answer = "La sede ahora tiene un convenio particular."
        db.session.commit()
        self.assertNotIn("payments", faqs_por_tema("payments"))
        self.assertEqual(faqs_por_tema("parking")["parking"].answer, faq["parking"].answer)
        self.assertFalse(aplicar_contenido())

    def test_actualizacion_tres_a_cuatro_conserva_contenido_local(self):
        from contenido_consultorio import RESPUESTA_PAGO
        clinic.seed_demo()
        datos = clinic.settings()
        datos.address = "Dirección personalizada"
        datos.opening_text = "Viernes por la tarde"
        datos.contact = "Contacto del equipo"
        pago = clinic.FAQ.query.filter_by(question=PREGUNTAS_POR_TEMA["payments"]).one()
        pago.answer = RESPUESTA_PAGO
        preparacion = clinic.FAQ.query.filter_by(question=PREGUNTAS_POR_TEMA["preparation"]).one()
        preparacion.question = "Preparación personalizada"
        preparacion.answer = "Otra respuesta"
        control = clinic.Service.query.filter_by(name="Control de seguimiento").one()
        control.price = 40000
        control.publish_price = False
        familiar = clinic.Plan.query.filter_by(name="Plan Familiar").one()
        familiar.conditions = "Condiciones propias"
        propia = clinic.FAQ(question=PREGUNTAS_POR_TEMA["parking"], answer="Respuesta propia", active=False)
        db.session.add_all([clinic.DemoSeed(id=2), clinic.DemoSeed(id=3), propia])
        db.session.commit()
        self.assertTrue(aplicar_contenido())
        db.session.commit()
        self.assertEqual(pago.answer, PAGO)
        self.assertEqual(preparacion.answer, "Otra respuesta")
        self.assertNotIn("preparation", faqs_por_tema("preparation"))
        self.assertNotIn("parking", faqs_por_tema("parking"))
        self.assertEqual(propia.answer, "Respuesta propia")
        self.assertEqual(familiar.price, 200000)
        self.assertEqual(familiar.conditions, "Condiciones propias")
        self.assertFalse(control.publish_price)
        self.assertEqual(control.price, 40000)
        self.assertEqual((datos.address, datos.opening_text, datos.contact),
                         ("Dirección personalizada", "Viernes por la tarde", "Contacto del equipo"))
        self.assertEqual(clinic.Professional.query.count(), 3)
        self.assertIsNotNone(db.session.get(clinic.DemoSeed, 4))
        self.assertFalse(aplicar_contenido())

    def test_desde_cuatro_publica_perfil_sin_asignar_turnos_ni_tarifas(self):
        clinic.seed_demo()
        servicio = clinic.Service(name=REHABILITACION, price=75000, publish_price=False)
        db.session.add_all([servicio, *(clinic.DemoSeed(id=i) for i in (2, 3, 4))])
        sede = clinic.settings().address
        db.session.commit()
        self.assertTrue(aplicar_contenido())
        db.session.commit()
        ficha = principal_actual()
        self.assertEqual(ficha.profesional.name, "Dra. Karen Virginia Porras Amaya")
        self.assertEqual(ficha.profesional.specialty, "Rehabilitación oral")
        self.assertEqual(clinic.professionals(servicio.id), [ficha.profesional])
        self.assertEqual(ficha.profesional.services, [servicio])
        self.assertEqual(ficha.telefono, "+57 300 610 6206")
        self.assertEqual(ficha.correo, "consultoriokarenyandres@gmail.com")
        self.assertEqual(clinic.Schedule.query.filter_by(professional_id=ficha.profesional_id).count(), 0)
        self.assertEqual(clinic.settings().address, sede)
        self.assertFalse(servicio.publish_price)
        self.assertEqual(servicio.price, 75000)
        ficha.profesional.active = False
        db.session.commit()
        self.assertIsNone(principal_actual())
        self.assertFalse(aplicar_contenido())
        self.assertEqual(PerfilPrincipal.query.count(), 1)
