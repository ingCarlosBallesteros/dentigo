import unittest

from texto_interfaz import AVISO_ANTERIOR, AVISO_PRIVACIDAD, aviso_reserva, presentar_mensaje


class AvisosDelConsultorio(unittest.TestCase):
    def test_el_aviso_refleja_el_canal_y_respeta_el_texto_configurado(self):
        for antigua in (None, AVISO_ANTERIOR, AVISO_PRIVACIDAD):
            with self.subTest(aviso=antigua):
                self.assertNotIn("número", aviso_reserva(antigua, "web"))
                for canal in ("web", "whatsapp"):
                    self.assertIn("un código por correo", aviso_reserva(antigua, canal))
                    self.assertIn("celular se guarda como dato de contacto", aviso_reserva(antigua, canal))
                self.assertNotIn("fictici", aviso_reserva(antigua, "demo"))
        propio = "Para tratar tus datos aplicamos el aviso que te enviamos en recepción."
        self.assertEqual(aviso_reserva(propio, "web"), propio)

    def test_las_respuestas_historicas_se_presentan_sin_tocar_textos_personales(self):
        original = "Cita con el equipo\n\nPrivacidad: " + AVISO_ANTERIOR + "\n\nIndica tu nombre."
        visible = presentar_mensaje("assistant", original, "web")
        self.assertIn("Cita con el equipo", visible)
        self.assertIn("Indica tu nombre.", visible)
        self.assertNotIn("Demostración", visible)
        self.assertNotIn("número", visible)
        for role in ("patient", "staff"):
            self.assertEqual(presentar_mensaje(role, original, "web"), original)
        personalizado = "Privacidad: " + AVISO_ANTERIOR + " Consulta además con la coordinación."
        self.assertEqual(presentar_mensaje("assistant", personalizado, "web"), personalizado)
        self.assertEqual(presentar_mensaje("assistant", "¡Hola! Nos encuentras en Sede de demostración · Pereira.", "web"), "¡Hola! Nos encuentras en Pereira.")
        codigo_antiguo = "Escribe 0000 para confirmar tu cita. Es un código de simulación y no se envía por correo ni por SMS."
        self.assertNotIn("0000", presentar_mensaje("assistant", codigo_antiguo, "web"))
        self.assertEqual(presentar_mensaje("patient", codigo_antiguo, "web"), codigo_antiguo)

    def test_el_portal_formatea_la_vista_sin_modificar_el_registro_cifrado(self):
        from app import create_app
        from extensions import db
        from portal import PortalSpace, append_message
        from privacy import open_text

        app = create_app({"TESTING": True})
        with app.app_context():
            try:
                db.create_all()
                client = app.test_client()
                self.assertEqual(client.post("/pacientes/iniciar", json={}).status_code, 200)
                espacio = PortalSpace.query.one()
                anterior = "Privacidad: " + AVISO_ANTERIOR
                copia = append_message(espacio.identity, "assistant", anterior)
                append_message(espacio.identity, "staff", anterior)
                append_message(espacio.identity, "patient", anterior)
                db.session.commit()

                mensajes = client.get("/pacientes/estado").get_json()["messages"][-3:]
                self.assertNotIn("ficticios", mensajes[0]["text"])
                self.assertEqual([mensaje["text"] for mensaje in mensajes[1:]], [anterior, anterior])
                self.assertEqual(open_text(copia.text_cipher), anterior)
            finally:
                db.session.remove()
                db.engine.dispose()

    def test_las_indicaciones_de_whatsapp_antiguas_muestran_el_flujo_de_correo(self):
        anterior = ("El envío de códigos por WhatsApp y correo aún no está disponible. La cita no se ha reservado. Inténtalo más tarde o contacta al consultorio.\n"
                    "Tu cita todavía no está agendada. Escribe ENVIAR CÓDIGOS para volver a intentarlo o CAMBIAR CORREO / CAMBIAR CELULAR para corregir tus datos.\n"
                    "Escribe el código de 6 dígitos de WhatsApp. Validaremos WhatsApp y correo antes de agendar. Los códigos vencen en 10 minutos.\n"
                    "¿Cuál es tu número de celular con WhatsApp? Enviaremos otro código a ese número. Si es de otro país, incluye el indicativo.\n"
                    "Escribe únicamente los 6 dígitos del código de WhatsApp. La cita requiere validar ambos medios.")
        result = presentar_mensaje("assistant", anterior, "web")
        self.assertNotIn("WhatsApp", result)
        self.assertIn("ENVIAR CÓDIGO", result)
        self.assertIn("correo electrónico", result)
        self.assertIn("celular de contacto", result)
        self.assertNotIn("ambos medios", result)
        self.assertEqual(presentar_mensaje("patient", anterior, "web"), anterior)
        self.assertEqual(presentar_mensaje("staff", anterior, "web"), anterior)
