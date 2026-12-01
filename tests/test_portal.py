"""Flujos del portal por HTTP con dos navegadores independientes."""
import os
import re
import unittest
from datetime import time, timedelta
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import inspect
from sqlalchemy.engine import make_url

import clinic
from app import create_app
from auth import User
from conversation import InboundEvent, Outbox, identity, utc
from datos_cita import AppointmentContact, contacto_de
from extensions import db
from portal import MAX_MESSAGES, PortalMessage, PortalSession, PortalSpace, append_message
from whatsapp import ticket_thread, work_once


class PortalTests(unittest.TestCase):
    def setUp(self):
        config = {"TESTING": True, "BOOKING_VERIFICATION_MODE": "simulation"}
        if os.environ.get("DENTIGO_BOT_TEST_URL"):
            url = make_url(os.environ["DENTIGO_BOT_TEST_URL"])
            if url.get_backend_name() != "mysql" or not re.fullmatch(r"dentigo_bt_[a-f0-9]{16}", url.database or ""):
                raise RuntimeError("Las pruebas requieren un esquema temporal dedicado.")
            config["SQLALCHEMY_DATABASE_URI"] = url
        self.app = create_app(config)
        self.context = self.app.app_context()
        self.context.push()
        if inspect(db.engine).get_table_names():
            raise RuntimeError("El esquema de pruebas debe estar vacío.")
        db.create_all()
        clinic.seed_demo()
        db.session.commit()
        self.browser = self.app.test_client()
        self.other = self.app.test_client()
        day = clinic.local_today() + timedelta(days=4)
        self.monday = day + timedelta(days=(7 - day.weekday()) % 7)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def post(self, path, data=None, browser=None, status=200):
        result = (browser or self.browser).post("/pacientes/" + path, json=data or {})
        self.assertEqual(result.status_code, status, result.get_data(as_text=True))
        return result.get_json()

    def state(self, browser=None):
        return (browser or self.browser).get("/pacientes/estado").get_json()

    def say(self, text, event=None, browser=None):
        return self.post("mensaje", {"text": text, "id": event or uuid4().hex}, browser)

    def prepare_booking(self):
        service = clinic.active_services()[0]
        stage = self.say(f"AGENDAR SERVICIO {service.id}")
        self.assertEqual(stage["stage"], "professional")
        self.assertEqual(stage["options"][0]["value"], "ELEGIR PROFESIONAL 0")
        for cmd in ("1", self.monday.isoformat(), "1", "Persona de prueba", "prueba@example.org", "3112223344"):
            stage = self.say(cmd)
        self.assertEqual(stage["stage"], "verify_email")
        self.assertFalse(stage["appointments"])

    def test_privacidad_publica_y_enlace_sin_crear_datos(self):
        response = self.browser.get("/pacientes/privacidad")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Privacidad en DentiGO", "Google Calendar", "c.ballesteros@utp.edu.co",
                     "tokens de acceso", "requisitos de uso limitado", "conexiones de su cuenta de Google"):
            self.assertIn(text, html)
        self.assertIn('href="/pacientes/privacidad"', self.browser.get("/pacientes").get_data(as_text=True))
        self.assertEqual(PortalSpace.query.count(), 0)
        self.assertEqual(PortalSession.query.count(), 0)
        self.assertEqual(clinic.Appointment.query.count(), 0)

    def test_lista_de_doctores_se_actualiza_en_un_chat_abierto(self):
        self.post("iniciar")
        servicio = clinic.active_services()[0]
        anterior = self.say(f"AGENDAR SERVICIO {servicio.id}")
        self.assertEqual(anterior["stage"], "professional")
        elegidos = {o["label"]: o["value"] for o in anterior["options"]}
        nuevo = clinic.Professional(name="Dra. Amelia Luna", specialty="Odontología", services=[servicio])
        db.session.add(nuevo)
        db.session.commit()
        actualizado = {o["label"]: o["value"] for o in self.state()["options"]}
        self.assertEqual(actualizado[nuevo.name], f"ELEGIR PROFESIONAL {nuevo.id}")
        for nombre, comando in elegidos.items():
            self.assertEqual(actualizado[nombre], comando)
        siguiente = self.say(actualizado[nuevo.name])
        self.assertEqual(siguiente["stage"], "date")
        self.assertFalse(siguiente["appointments"])

    def test_session_recovery_logout_and_private_state(self):
        self.assertFalse(self.state()["active"])
        self.post("mensaje", {"text": "MENÚ", "id": uuid4().hex}, status=401)
        key = self.post("iniciar")["recovery_code"]
        self.assertEqual(self.post("clave")["recovery_code"], key)
        self.assertIsNone(self.state()["recovery_code"])
        self.say("RECORDATORIOS")
        self.post("recuperar", {"code": "573009998877"}, self.other, 403)
        self.assertFalse(self.state(self.other)["active"])
        self.assertEqual(self.post("recuperar", {"code": key.lower()}, self.other)["stage"], "preference")
        self.assertEqual(self.state(self.other)["messages"], self.state()["messages"])
        cookie = self.browser.get_cookie("session").value
        self.post("salir")
        self.browser.set_cookie("session", cookie)
        self.assertFalse(self.state()["active"])
        self.assertTrue(self.state(self.other)["active"])
        space = PortalSpace.query.one()
        self.assertNotIn(key, space.key_cipher)
        self.assertNotIn(key, space.key_hash)
        self.assertEqual(PortalSession.query.count(), 1)

    def test_lifecycle_owner_checks_and_repeated_confirmations(self):
        self.post("iniciar")
        self.post("iniciar", browser=self.other)
        self.prepare_booking()
        ident = uuid4().hex
        saved = self.say("123456", ident)
        appointment = saved["appointments"][0]
        self.assertEqual(saved["messages"], self.say("123456", ident)["messages"])
        self.assertEqual(clinic.Appointment.query.count(), 1)
        self.assertFalse(self.state(self.other)["appointments"])
        code = appointment["code"]
        for verb in ("CANCELAR", "REPROGRAMAR"):
            denial = self.say(f"{verb} CITA {code}", browser=self.other)
            self.assertNotIn(code, denial["messages"][-1]["text"])
            self.assertEqual(denial["stage"], "menu")
        self.assertEqual(self.say("CANCELAR CITA " + code)["stage"], "cancel_confirm")
        self.assertEqual(self.say("NO")["appointments"], [appointment])
        self.say("REPROGRAMAR CITA " + code)
        self.say("1")
        self.say((self.monday + timedelta(days=1)).isoformat())
        stage = self.say("1")
        self.assertEqual(stage["stage"], "move_confirm")
        self.assertEqual(stage["appointments"], [appointment])
        new = self.say("SÍ")["appointments"][0]
        self.assertNotEqual(new["start"], appointment["start"])
        self.assertEqual(new["code"], code)
        self.say("CANCELAR CITA " + code)
        self.assertFalse(self.say("SÍ")["appointments"])
        self.assertFalse(clinic.own_appointments("573006666666"))
        row = clinic.Patient.query.filter_by(channel="web").one()
        self.assertTrue(row.identity.startswith("web:"))
        self.assertNotIn(row.identity, row.phone_cipher)
        with self.assertRaises(ValueError):
            identity(row.identity, "whatsapp")
        self.assertEqual(InboundEvent.query.filter(InboundEvent.reply.is_not(None)).count(), 0)

    def test_validacion_correcciones_y_codigo_explicito(self):
        self.post("iniciar")
        self.prepare_booking()
        self.assertEqual(self.say("CAMBIAR NOMBRE")["stage"], "name")
        self.assertEqual(self.say("Laura Sierra")["stage"], "verify_email")
        self.assertEqual(self.say("CAMBIAR CORREO")["stage"], "email")
        self.assertEqual(self.say("laura@")["stage"], "email")
        self.assertEqual(self.say("contacto+planes@example.org")["stage"], "verify_email")
        self.assertEqual(self.say("CAMBIAR CELULAR")["stage"], "mobile")
        self.assertEqual(self.say("0000")["stage"], "mobile")
        self.assertEqual(self.say("+57 310 555 0124")["stage"], "verify_email")
        for intento in ("SÍ", "00000", "0001", "¿0000?", "no me llegó el código"):
            estado = self.say(intento)
            self.assertEqual(estado["stage"], "verify_email")
            self.assertFalse(estado["appointments"])
            self.assertNotIn("Cita registrada", estado["messages"][-1]["text"])
        self.assertEqual(clinic.Occupied.query.count(), 0)
        self.assertEqual(AppointmentContact.query.count(), 0)
        self.assertFalse(self.say("654321")["appointments"])
        self.assertEqual(len(self.say("123456")["appointments"]), 1)
        self.say("123456")
        cita = clinic.Appointment.query.one()
        contacto = contacto_de(cita)
        self.assertEqual(contacto.correo, "contacto+planes@example.org")
        self.assertEqual(contacto.celular, "+573105550124")
        self.assertTrue(cita.patient.identity.startswith("web:"))

    def test_solo_codigo_de_correo_obligatorio_y_sin_confirmacion_0000(self):
        self.post("iniciar")
        self.prepare_booking()
        for intento in ("0000", "SÍ", "654321"):
            estado = self.say(intento)
            self.assertEqual(estado["stage"], "verify_email")
            self.assertFalse(estado["appointments"])
        self.assertEqual(clinic.Occupied.query.count(), 0)
        self.assertEqual(AppointmentContact.query.count(), 0)
        self.assertEqual(len(self.say("123456")["appointments"]), 1)

    def test_intentos_fallidos_persisten_entre_mensajes(self):
        self.post("iniciar")
        self.prepare_booking()
        for _ in range(5):
            estado = self.say("999999")
            self.assertFalse(estado["appointments"])
            self.assertEqual(estado["stage"], "verify_email")
        self.assertFalse(self.say("123456")["appointments"])
        self.assertEqual(self.state()["stage"], "verify_email")
        self.assertEqual(clinic.Appointment.query.count(), 0)

    def test_reserva_con_solo_smtp_y_codigo_entregado_por_correo(self):
        import booking_verification as verification
        self.app.config.update(BOOKING_VERIFICATION_MODE="live", WA_ENABLED="0",
            WA_ACCESS_TOKEN="", WA_PHONE_NUMBER_ID="", WA_OTP_TEMPLATE="",
            BOOKING_SMTP_HOST="smtp.example.org", BOOKING_SMTP_FROM="citas@example.org",
            BOOKING_SMTP_USERNAME="citas@example.org", BOOKING_SMTP_PASSWORD="smtp-test-secret",
            BOOKING_SMTP_SECURITY="ssl")
        self.post("iniciar")
        with patch("booking_verification._new_code", return_value="246810"):
            self.prepare_booking()
        self.assertEqual([r.channel for r in verification.BookingDelivery.query.all()], ["email"])
        self.assertFalse(self.say("246810")["appointments"])
        with patch("booking_verification._send_email", return_value=("accepted", None, None)) as send, \
             patch("booking_verification._send_whatsapp", side_effect=AssertionError("WhatsApp no debe enviarse")):
            verification.work_once()
        send.assert_called_once_with("prueba@example.org", "246810")
        result = self.say("246810")
        self.assertEqual(len(result["appointments"]), 1)
        self.assertIn("Correo verificado", result["messages"][-1]["text"])
        self.assertEqual(contacto_de(clinic.Appointment.query.one()).celular, "+573112223344")

    def test_borrador_de_whatsapp_anterior_continua_con_codigo_de_correo(self):
        import json
        from conversation import ChatState
        from privacy import open_text, seal
        self.post("iniciar")
        self.prepare_booking()
        state = ChatState.query.one()
        draft = json.loads(open_text(state.draft))
        draft["stage"] = "verify_whatsapp"
        state.draft = seal(json.dumps(draft))
        db.session.commit()
        self.assertEqual(self.state()["stage"], "verify_email")
        self.assertEqual(len(self.say("123456")["appointments"]), 1)

    def test_corregir_celular_exige_codigo_de_correo_para_la_nueva_reserva(self):
        import json
        from conversation import ChatState
        from privacy import open_text
        self.post("iniciar")
        self.prepare_booking()
        primero = json.loads(open_text(ChatState.query.one().draft))["verification_id"]
        self.app.config["BOOKING_SIM_EMAIL_CODE"] = "246810"
        self.say("CAMBIAR CELULAR")
        estado = self.say("3125557890")
        self.assertEqual(estado["stage"], "verify_email")
        segundo = json.loads(open_text(ChatState.query.one().draft))["verification_id"]
        self.assertNotEqual(primero, segundo)
        self.assertEqual(self.say("123456")["stage"], "verify_email")
        self.assertEqual(clinic.Appointment.query.count(), 0)
        self.assertEqual(len(self.say("246810")["appointments"]), 1)
        self.assertEqual(contacto_de(clinic.Appointment.query.one()).celular, "+573125557890")

    def test_reenvio_expirado_reinicia_la_verificacion_del_correo(self):
        import booking_verification as verification
        self.post("iniciar")
        self.prepare_booking()
        anterior = verification.BookingChallenge.query.one()
        anterior.expires_at = utc() - timedelta(seconds=1)
        anterior_id = anterior.id
        db.session.commit()
        estado = self.say("REENVIAR CÓDIGO")
        self.assertEqual(estado["stage"], "verify_email")
        self.assertEqual(verification.BookingChallenge.query.count(), 2)
        self.assertFalse(estado["appointments"])
        self.assertFalse(self.say("654321")["appointments"])
        self.assertEqual(len(self.say("123456")["appointments"]), 1)
        self.assertIsNone(db.session.get(verification.BookingChallenge, anterior_id).consumed_at)

    def test_sin_proveedores_reales_no_agenda_ni_simula_envio(self):
        self.app.config["BOOKING_VERIFICATION_MODE"] = "live"
        self.post("iniciar")
        service = clinic.active_services()[0]
        for cmd in (f"AGENDAR SERVICIO {service.id}", "1", self.monday.isoformat(), "1",
                    "Persona de prueba", "prueba@example.org", "3112223344"):
            estado = self.say(cmd)
        self.assertEqual(estado["stage"], "book_confirm")
        self.assertNotIn("654321", estado["messages"][-1]["text"])
        for intento in ("0000", "654321", "123456", "SÍ"):
            self.assertFalse(self.say(intento)["appointments"])
        self.assertEqual(clinic.Appointment.query.count(), 0)

    def test_perfil_registrado_rellena_datos_pero_no_omite_codigo_de_correo(self):
        response = self.browser.post("/pacientes/cuenta/registro", data={
            "nombre": "Ana Luna", "correo": "ana@example.org", "celular": "3105550123",
            "password": "ClaveLocalSoloParaPrueba", "confirmar": "ClaveLocalSoloParaPrueba",
        })
        self.assertEqual(response.status_code, 303)
        service = clinic.active_services()[0]
        for cmd in (f"AGENDAR SERVICIO {service.id}", "1", self.monday.isoformat(), "1"):
            estado = self.say(cmd)
        self.assertEqual(estado["stage"], "name")
        self.assertTrue(any(option["value"] == "USAR MIS DATOS" for option in estado["options"]))
        estado = self.say("USAR MIS DATOS")
        self.assertEqual(estado["stage"], "verify_email")
        self.assertEqual(clinic.Appointment.query.count(), 0)
        self.assertFalse(self.say("654321")["appointments"])
        self.assertEqual(len(self.say("123456")["appointments"]), 1)

    def test_borrador_anterior_solicita_contacto_y_compite_por_el_mismo_horario(self):
        import json
        from conversation import ChatState
        from privacy import open_text, seal

        self.post("iniciar")
        self.prepare_booking()
        estado = ChatState.query.one()
        borrador = json.loads(open_text(estado.draft))
        del borrador["correo"], borrador["celular"]
        borrador["stage"] = "book_confirm"
        borrador.pop("verification_id", None)
        estado.draft = seal(json.dumps(borrador))
        db.session.commit()
        self.assertEqual(self.say("sí")["stage"], "email")
        self.assertEqual(self.say("ana@example.org")["stage"], "mobile")
        self.assertEqual(self.say("3112223344")["stage"], "verify_email")

        self.post("iniciar", browser=self.other)
        for msg in ("AGENDAR", "1", "1", self.monday.isoformat(), "1", "Otra Persona",
                    "otra@example.org", "3001112233", "123456"):
            otro = self.say(msg, browser=self.other)
        self.assertEqual(len(otro["appointments"]), 1)
        intento = self.say("123456")
        self.assertFalse(intento["appointments"])
        self.assertIn("disponible", intento["messages"][-1]["text"])
        self.assertEqual(AppointmentContact.query.one().correo, "otra@example.org")

    def test_reminders_and_staff_replies_stay_inside_web_channel(self):
        self.post("iniciar")
        self.say("RECORDATORIOS")
        self.say("ACTIVAR")
        self.prepare_booking()
        code = self.say("123456")["appointments"][0]["code"]
        reminder = clinic.Reminder.query.filter_by(status="pending").one()
        reminder.due_at = utc() - timedelta(seconds=1)
        db.session.commit()
        with patch("whatsapp.requests.post", side_effect=AssertionError("envío externo")):
            work_once()
            work_once()
        messages = self.state()["messages"]
        self.assertEqual(sum("Recordatorio de tu cita" in m["text"] for m in messages), 1)
        self.assertIn(code, messages[-1]["text"])
        self.assertEqual(reminder.status, "delivered")
        self.say("HUMANO")
        self.say("SÍ")
        who = PortalSpace.query.one().identity
        ticket = clinic.current_ticket(who)
        staff = User(username="recepcion-test", password_hash="solo-pruebas", role="recepcion", enabled=True)
        db.session.add(staff)
        db.session.commit()
        with self.other.session_transaction() as session:
            session.update(uid=staff.id, rev=staff.revision)
        self.other.post(f"/atencion/{ticket.id}/estado", data={"status": "active"})
        active = self.say("¿Pueden verificar el horario?")
        self.assertEqual(active["stage"], "human")
        self.assertEqual(active["messages"][-1]["role"], "patient")
        self.other.post(f"/atencion/{ticket.id}/responder", data={"message": "Claro, revisemos tu horario."})
        self.assertEqual(self.state()["messages"][-1]["role"], "staff")
        self.assertIn("Claro, revisemos tu horario.", self.other.get(f"/atencion/{ticket.id}").get_data(as_text=True))
        self.assertEqual([r["sender"] for r in ticket_thread(ticket.id)], ["patient", "staff"])
        self.assertEqual(self.say("RETOMAR")["stage"], "menu")
        self.assertEqual(Outbox.query.count(), 0)

    def test_directorio_respeta_agenda_y_no_reserva_durante_la_consulta(self):
        service = next(s for s in clinic.active_services() if s.name == "Higiene oral")
        professional = clinic.professionals(service.id)[0]
        other = next(p for p in clinic.professionals() if service not in p.services)
        iso = self.monday.isoformat()
        def get_day(person, day):
            return self.browser.get("/pacientes/disponibilidad", query_string={
                "profesional":person.id, "servicio":service.id, "fecha":day})

        sunday = (self.monday - timedelta(days=1)).isoformat()
        empty = get_day(professional, sunday)
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json["horarios"], [])
        self.assertEqual(empty.json["siguiente_fecha"], iso)
        self.assertEqual(get_day(other, iso).status_code, 404)
        self.assertEqual(get_day(professional, "2025-99-99").status_code, 400)
        slot = get_day(professional, iso).json["horarios"][0]
        self.assertEqual(set(slot), {"hora","inicio"})
        cmd = f"AGENDAR PROFESIONAL {professional.id} SERVICIO {service.id} HORA {slot['inicio']}"
        self.post("iniciar")
        state = self.say(cmd)
        self.assertEqual(state["stage"], "name")
        self.assertIn(professional.name, state["messages"][-1]["text"])
        self.assertFalse(state["appointments"])
        clinic.book("sim:573000000009", "Segundo contacto", service.id, professional.id, slot["inicio"])
        db.session.commit()
        self.assertNotIn(slot, get_day(professional, iso).json["horarios"])
        state = self.say(cmd)
        self.assertIn("ya no está disponible",state["messages"][-1]["text"])
        self.assertEqual(state["stage"], "slot")
        self.assertFalse(state["appointments"])

    def test_ficha_principal_y_agenda_externa(self):
        from contenido_consultorio import aplicar_contenido
        from perfil_principal import principal_actual

        aplicar_contenido()
        perfil = principal_actual()
        profesional = perfil.profesional
        servicio = profesional.services[0]
        db.session.add(clinic.Schedule(professional=profesional, weekday=self.monday.weekday(),
                                       start_time=time(8), end_time=time(12)))
        db.session.commit()

        for ruta in ("/pacientes", "/pacientes/ubicacion"):
            html = self.browser.get(ruta).get_data(as_text=True)
            self.assertIn('id="doctora-principal"', html)
            self.assertIn(perfil.direccion, html)
            self.assertIn("mailto:" + perfil.correo, html)
            self.assertIn("tel:" + perfil.telefono.replace(" ", ""), html)
            self.assertIn("Sede del proyecto DentiGO", html)
        api = self.browser.get("/pacientes/disponibilidad", query_string=dict(
            profesional=profesional.id, servicio=servicio.id, fecha=self.monday.isoformat()))
        self.assertEqual(api.status_code, 409)
        self.assertEqual(api.json["telefono"], perfil.telefono)
        self.assertFalse(clinic.availability(servicio.id, self.monday, profesional.id))
        self.assertNotIn(profesional.id, {s["professional_id"] for s in clinic.availability(servicio.id, self.monday)})
        with self.assertRaises(ValueError):
            clinic.book("sim:573000000009", "Paciente", servicio.id, profesional.id, f"{self.monday}T09:00")
        self.assertEqual(clinic.Appointment.query.count(), 0)

    def test_elegir_profesional_conserva_su_servicio_y_su_identidad(self):
        self.post("iniciar")
        prof = clinic.professionals()[0]
        state = self.say(f"AGENDAR PROFESIONAL {prof.id}")
        self.assertEqual("service_booking", state["stage"])
        self.assertEqual("date",self.say("1")["stage"])
        state = self.say(self.monday.isoformat())
        self.assertEqual("slot",state["stage"])
        rows = [o["label"] for o in state["options"] if o["value"].isdigit()]
        self.assertTrue(rows)
        self.assertTrue(all(prof.name in label for label in rows))

    def test_history_retention_and_input_limits(self):
        key = self.post("iniciar")["recovery_code"]
        who = PortalSpace.query.one().identity
        for i in range(MAX_MESSAGES + 3):
            append_message(who, "assistant", f"Mensaje privado {i}")
        db.session.commit()
        self.assertEqual(PortalMessage.query.count(), MAX_MESSAGES)
        sample = PortalMessage.query.order_by(PortalMessage.id).first()
        self.assertNotIn("privado", sample.text_cipher)
        sample.at = utc() - timedelta(hours=25)
        db.session.commit()
        self.assertEqual(len(self.state()["messages"]), MAX_MESSAGES - 1)
        work_once()
        self.assertEqual(PortalMessage.query.count(), MAX_MESSAGES - 1)
        self.post("mensaje", {"text": key, "id": uuid4().hex}, status=400)
        self.post("mensaje", {"text": "hola", "id": "inválido"}, status=400)
        self.post("mensaje", {"text": "x" * 1001, "id": uuid4().hex}, status=400)
        for _ in range(10):
            self.post("recuperar", {"code": "mala"}, self.other, 403)
        self.post("recuperar", {"code": key}, self.other, 429)
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.assertEqual(self.other.post("/pacientes/iniciar", json={}).status_code, 400)
        html = self.other.get("/pacientes").get_data(as_text=True)
        token = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)
        self.assertEqual(self.other.post("/pacientes/iniciar", json={}, headers={"X-CSRFToken": token}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
