"""Consultas escritas por pacientes: se prueban significados y límites de alcance."""
import unittest
from dataclasses import dataclass

from lenguaje import buscar_faq, interpretar


@dataclass
class Faq:
    question: str
    answer: str
    active: bool = True


class Lenguaje(unittest.TestCase):
    def test_preguntas_compuestas_y_variantes_de_chat(self):
        ejemplos = {
            'Buenas tardes! ¿Dnd quedan y a qué horas cierran?': ('greeting', 'location', 'hours'),
            '¿En cuánto sale una limpieza? ¿Y cuánto se demora?': ('price', 'duration'),
            '¿Cuál es el horario que manejan y el número de contacto?': ('hours','contact'),
            '¿Qué cuesta la valoración?': ('price',),
            '¿Quién me la puede hacer?': ('professionals',),
            '¿Qué servicios ofrecen y qué planes manejan?': ('services', 'plans'),
            'Gracias, hasta luego': ('thanks', 'bye'),
            '¿Ustedes atienden los sábados?': ('hours',),
            '¿Qué horarios tienen?': ('hours',),
            '¿Para cuándo tienen huecos?': ('availability',),
            '¿Qué horarios tienen para mañana?': ('availability',),
            'Quisiera pedir una limpieza, porfa': ('book',),
            '¿Podrías sacarme una cita?': ('book',),
            'Sácame una cita': ('book',),
            '¿Para cuándo quedó mi cita?': ('mine',),
            '¿Reciben Nequi?': ('payments',),
            '¿Puedo pagar a cuotas?': ('financing',),
            '¿Trabajan con EPS?': ('coverage',),
            '¿Cómo protegen mis datos?': ('privacy',),
        }
        for mensaje, esperado in ejemplos.items():
            with self.subTest(mensaje=mensaje):
                self.assertEqual(interpretar(mensaje), esperado)

    def test_una_peticion_negada_o_hipotetica_no_se_convierte_en_una_accion(self):
        ejemplos = {
            'No quiero cancelar': ('negated',),
            'No necesito hablar con un asesor': ('negated',),
            'No quiero cancelar, mejor cambiémosla para el viernes': ('move',),
            'No quiero agendar, solo quiero saber la tarifa': ('price',),
            '¿Cómo hago para cancelarla?': ('cancel_policy',),
            '¿Cómo cambio una cita?': ('move_policy',),
            '¿Si confirmo me cobran?': ('booking_fee',),
            '¿Cómo hago para cancelar una cita?': ('cancel_policy',),
            'Si cancelo, ¿hasta cuándo puedo avisar?': ('cancel_policy',),
            'Si me toca reprogramar, ¿con cuánto tiempo debo avisar?': ('move_policy',),
            'No sé cómo cancelar': ('cancel_policy',),
            '¿Cuánto antes debo reprogramar?': ('move_policy',),
            '¿Me puedes pasar con recepción?': ('human',),
        }
        for mensaje, esperado in ejemplos.items():
            with self.subTest(mensaje=mensaje):
                self.assertEqual(interpretar(mensaje), esperado)

    def test_faq_aprobadas_e_identificacion_de_calificadores(self):
        pago = Faq('¿Cuáles son los medios de pago?', 'El pago se realiza en recepción.')
        documentos = Faq('¿Qué debo llevar a mi cita?', 'Lleva el código de tu cita.')
        carros = Faq('¿Se puede estacionar el carro?', 'Hay espacio para un carro.')
        inactiva = Faq('¿Aceptan Nequi?', 'El convenio está en revisión.', False)
        faqs = [pago, documentos, carros, inactiva]
        self.assertIs(buscar_faq('¿Qué formas de pago manejan?', faqs), pago)
        self.assertIs(buscar_faq('¿Qué tengo que traer a la consulta?', faqs), documentos)
        self.assertIsNone(buscar_faq('¿Aceptan Nequi?', faqs))
        self.assertIsNone(buscar_faq('¿Puedo parquear una moto?', faqs))
        self.assertIsNone(buscar_faq('¿Tengo que tomar un antibiótico antes de la cita?', faqs))
        self.assertIsNone(buscar_faq('¿Puedo pagar con tarjeta?', faqs))
        con_tarjeta = Faq('¿Cuáles son los medios de pago?', 'En recepción puedes pagar con tarjeta.')
        self.assertIs(buscar_faq('¿Aceptan tarjetas?', [con_tarjeta]), con_tarjeta)
        self.assertIsNone(buscar_faq('¿Cómo pago?', [pago, con_tarjeta]))

    def test_preguntas_clinicas_no_activan_respuestas_faq(self):
        for mensaje in ('¿Qué puedo tomar para el dolor?', 'Me duele una muela y quiero agendar',
                        '¿Cuánta amoxicilina puedo tomar?', '¿Es normal que me sangre?'):
            with self.subTest(mensaje=mensaje):
                self.assertIn('clinical', interpretar(mensaje))
        self.assertNotIn('clinical', interpretar('¿Qué debo llevar a mi cita?'))
