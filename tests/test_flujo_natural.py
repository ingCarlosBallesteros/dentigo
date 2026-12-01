"""Decisiones de agenda expresadas con frases, sin autorizar acciones ambiguas."""
import unittest
from datetime import date
from flujo_natural import AmbiguousOption, confirmation, contact_name, mentioned_date, parse_date, select_option


class NaturalFlow(unittest.TestCase):
    monday = date(2026, 11, 9)

    def test_dates_inside_complete_sentences(self):
        cases = {
            "Me sirve mañana por la mañana": date(2026, 11, 10),
            "¿Y para pasado mañana?": date(2026, 11, 11),
            "Quisiera una limpieza el próximo miércoles por la tarde": date(2026, 11, 11),
            "¿La podemos dejar para el lunes de la próxima semana?": date(2026, 11, 16),
            "Este lunes": self.monday,
            "El próximo lunes": date(2026, 11, 16),
            "En ocho días": date(2026, 11, 17),
            "De hoy en ocho": date(2026, 11, 16),
            "Dentro de dos semanas": date(2026, 11, 23),
            "El martes 24 de noviembre": date(2026, 11, 24),
            "El primero de enero": date(2027, 1, 1),
            "El 24/11/2026": date(2026, 11, 24),
            "2026-11-24": date(2026, 11, 24),
        }
        for utterance, expected in cases.items():
            with self.subTest(utterance=utterance):
                self.assertEqual(parse_date(utterance, self.monday), expected)

    def test_unknown_multiple_or_contradictory_dates_request_clarification(self):
        for utterance in ["por la mañana", "para la tarde", "mañana o pasado mañana", "el martes y el jueves",
                          "martes 25 de noviembre", "31/02/2027", "no el viernes", "17/11 o 18/11", "hola"]:
            with self.subTest(utterance=utterance):
                self.assertIsNone(mentioned_date(utterance, self.monday))
                with self.assertRaises(ValueError):
                    parse_date(utterance, self.monday)

    def test_option_by_name_alias_and_ambiguity(self):
        professionals = {"stage":"professional","rows":[[0,"Cualquier profesional"],[5,"Dra. Sofía Ramírez"],
                                                        [8,"Dr. Mateo Ramírez"]]}
        self.assertEqual(select_option(professionals,"Con la doctora Sofía, por favor"),5)
        self.assertEqual(select_option(professionals,"no tengo preferencia"),0)
        with self.assertRaisesRegex(AmbiguousOption,"2.*Sofía"):
            select_option(professionals,"Ramírez")
        self.assertIsNone(select_option(professionals,"con el doctor Carlos"))
        self.assertIsNone(select_option(professionals,"con cualquiera menos Sofía"))
        services = {"stage":"service_booking","rows":[[13,"Higiene oral"],[25,"Valoración odontológica"]]}
        self.assertEqual(select_option(services,"Quiero una limpieza dental"),13)
        self.assertEqual(select_option(services,"La opción número 2"),25)
        self.assertEqual(select_option(services,"Prefiero la segunda"),25)

    def test_slot_selection_preserves_existing_numbers_and_resolves_professional(self):
        rows = []
        for ident, hour, name in [(8,"08:30","Dra. Sofía"),(9,"08:30","Dr. Mateo"),(8,"13:15","Dra. Sofía"),
                                  (9,"20:30","Dr. Mateo")]:
            rows.append(([ident,"2026-11-11T"+hour,name],f"{hour} · {name}"))
        draft = {"stage":"slot","rows":rows}
        self.assertEqual(select_option(draft,"la de las ocho y media de la mañana con Mateo"),rows[1][0])
        self.assertEqual(select_option(draft,"a la una y cuarto de la tarde"),rows[2][0])
        self.assertEqual(select_option(draft,"a las ocho y media p. m."),rows[3][0])
        self.assertEqual(select_option(draft,"2"),rows[1][0])
        with self.assertRaises(AmbiguousOption):
            select_option(draft,"a las 8:30")
        for lookup in range(2):  # El enrutador puede verificar la opción antes de consumirla.
            self.assertEqual(select_option(draft,"con la doctora Sofía"),rows[0][0])
        with self.assertRaises(AmbiguousOption):
            select_option(draft,"a las ocho y media")
        self.assertEqual(select_option(draft,"por la noche"),rows[3][0])
        self.assertIsNone(select_option(draft,"a las 8:30 con la doctora María"))
        self.assertIsNone(select_option(draft,"a las 13:15 o a las 20:30"))
        self.assertIsNone(select_option(draft,"a las ocho si me hacen descuento"))

    def test_confirmations_preserve_intent_and_questions(self):
        self.assertIs(confirmation("Sí, agéndala por favor","book_confirm"),True)
        self.assertIs(confirmation("Sí, confirmo el nuevo horario","move_confirm"),True)
        self.assertIs(confirmation("Mejor no la canceles, gracias","cancel_confirm"),False)
        self.assertIs(confirmation("Sí, confirmo la cancelación","cancel_confirm"),True)
        self.assertIs(confirmation("No quiero recibir recordatorios","preference"),False)
        self.assertIs(confirmation("De acuerdo, confirmo","human_confirm"),True)
        for utterance in ["¿sí?", "si confirmo, ¿me cobran?", "sí pero después", "si hay cupo", "ok",
                          "reprográmala", "confirmo la reserva", "si no hay multa la cancelo", "no sé"]:
            with self.subTest(utterance=utterance):
                self.assertIsNone(confirmation(utterance,"cancel_confirm"))

    def test_name_preserves_original_and_rejects_questions(self):
        self.assertEqual(contact_name("Hola, me llamo Ángela del Río."),"Ángela del Río")
        self.assertEqual(contact_name("A nombre de Juan Pablo D’Angelo"),"Juan Pablo D’Angelo")
        self.assertEqual(contact_name("Luz María, gracias."),"Luz María")
        for text in ("Cuánto cuesta", "¿Qué debo llevar?", "3214561234", "Necesito otra hora", "no sé", "Hola", "Me puedes ayudar", "Mi nombre es"):
            self.assertIsNone(contact_name(text))
