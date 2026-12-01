"""Regresiones de sincronización sin enviar datos a cuentas Google reales."""
from datetime import timedelta
import os
import re
import unittest
from unittest.mock import patch

import requests
from sqlalchemy import inspect
from sqlalchemy.engine import make_url

from app import create_app
import clinic
from extensions import db
from privacy import seal
from google_calendar_sync import (
    GoogleCalendarConnection, GoogleCalendarEvent, enqueue_appointment, enqueue_existing, work_once,
)


class Response:
    def __init__(self, status, payload=None):
        self.status_code = status
        self.payload = payload or {}

    def json(self):
        return self.payload


class GoogleDouble:
    def __init__(self):
        self.events = {}
        self.calls = []
        self.timeout_after_insert = False
        self.during_request = None
        self.failure = None
        self.tombstones = set()

    def request(self, method, url, **kwargs):
        payload = kwargs.get("json")
        self.calls.append((method, url, payload))
        if self.failure:
            return self.failure
        if self.during_request:
            action, self.during_request = self.during_request, None
            action()
        if method == "POST":
            key = url + "/" + payload["id"]
            if key in self.events:
                return Response(409)
            self.events[key] = dict(payload)
            if self.timeout_after_insert:
                self.timeout_after_insert = False
                raise requests.Timeout("respuesta perdida")
            return Response(200, payload)
        if method == "PUT":
            if url in self.tombstones:
                return Response(410)
            if url not in self.events:
                return Response(404)
            self.events[url] = dict(payload)
            return Response(200, payload)
        if method == "DELETE":
            self.events.pop(url, None)
            self.tombstones.add(url)
            return Response(204)
        raise AssertionError(method)


class CalendarSyncTests(unittest.TestCase):
    def setUp(self):
        config = {"TESTING": True, "GOOGLE_CLIENT_ID": "client", "GOOGLE_CLIENT_SECRET": "secret"}
        if os.environ.get("DENTIGO_BOT_TEST_URL"):
            url = make_url(os.environ["DENTIGO_BOT_TEST_URL"])
            if url.drivername != "mysql+pymysql" or not re.fullmatch(r"dentigo_bt_[a-f0-9]{16}", url.database or ""):
                raise RuntimeError("Las pruebas requieren un esquema temporal dedicado con mysql+pymysql.")
            config["SQLALCHEMY_DATABASE_URI"] = url
        self.app = create_app(config)
        self.context = self.app.app_context()
        self.context.push()
        if inspect(db.engine).get_table_names():
            db.session.remove()
            db.engine.dispose()
            self.context.pop()
            raise RuntimeError("El esquema de pruebas debe estar vacío.")
        db.create_all()
        clinic.settings()
        self.service = clinic.Service(name="Valoración", duration=30)
        self.doctors = [clinic.Professional(name=f"Profesional {n}", services=[self.service]) for n in (1, 2)]
        db.session.add_all(self.doctors)
        db.session.flush()
        self.connections = []
        for doctor in self.doctors:
            connection = GoogleCalendarConnection(
                professional=doctor, email=f"doctor{doctor.id}@example.com", google_sub=f"sub-{doctor.id}",
                calendar_id=f"calendar-{doctor.id}@google", status="connected",
                access_token_cipher=seal("access"), refresh_token_cipher=seal("refresh"),
                expires_at=clinic.utcnow() + timedelta(hours=1),
            )
            self.connections.append(connection)
            db.session.add(connection)
        patient = clinic._patient("sim:573001234567", "Nombre privado")
        start = clinic.utcnow() + timedelta(days=3)
        self.appointment = clinic.Appointment(
            code="DG-123456ABCDEF", professional=self.doctors[0], service=self.service, patient=patient,
            start_at=start, end_at=start+timedelta(minutes=30), status="confirmed",
        )
        db.session.add(self.appointment)
        db.session.commit()
        self.google = GoogleDouble()
        self.network = patch("google_calendar_sync.requests.request", side_effect=self.google.request)
        self.network.start()

    def tearDown(self):
        self.network.stop()
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def queue(self):
        enqueue_appointment(self.appointment)
        db.session.commit()

    def event(self, doctor=0):
        return db.session.get(GoogleCalendarEvent, (self.appointment.id, self.doctors[doctor].id), populate_existing=True)

    def test_reserva_reprogramacion_y_cancelacion_con_la_misma_identidad(self):
        self.queue()
        self.assertEqual(work_once(), 1)
        event_id = self.event().event_id
        self.assertEqual(self.event().status, "synced")
        payload = next(iter(self.google.events.values()))
        self.assertNotIn("Nombre privado", str(payload))
        self.assertNotIn("573001234567", str(payload))
        self.assertNotIn("attendees", payload)
        self.assertEqual(payload["visibility"], "private")
        self.appointment.start_at += timedelta(days=1)
        self.appointment.end_at += timedelta(days=1)
        self.queue()
        work_once()
        self.assertEqual(self.event().event_id, event_id)
        self.assertEqual(len(self.google.events), 1)
        self.assertEqual(next(iter(self.google.events.values()))["start"]["dateTime"], self.appointment.start_at.isoformat(timespec="seconds")+"Z")
        self.appointment.status = "cancelled"
        self.queue()
        work_once()
        self.assertEqual(self.event().status, "deleted")
        self.assertFalse(self.google.events)

    def test_cambio_de_odontologo_retiro_anterior_y_recreacion_al_volver(self):
        self.queue()
        work_once()
        original_id = self.event().event_id
        self.appointment.professional_id = self.doctors[1].id
        self.queue()
        work_once()
        self.assertEqual(self.event().status, "deleted")
        self.assertEqual(self.event(1).status, "synced")
        self.assertEqual(len(self.google.events), 1)
        self.appointment.professional_id = self.doctors[0].id
        self.queue()
        work_once()
        self.assertNotEqual(self.event().event_id, original_id)
        self.assertEqual(self.event(1).status, "deleted")
        self.assertEqual(len(self.google.events), 1)

    def test_respuesta_perdida_reintenta_sin_evento_duplicado(self):
        self.queue()
        self.google.timeout_after_insert = True
        work_once()
        event = self.event()
        event_id = event.event_id
        self.assertTrue(event.pending)
        self.assertEqual(event.last_error, "network_unavailable")
        self.assertEqual(len(self.google.events), 1)
        event.next_attempt_at = clinic.utcnow()
        db.session.commit()
        work_once()
        self.assertEqual(self.event().event_id, event_id)
        self.assertEqual(self.event().status, "synced")
        self.assertEqual(len(self.google.events), 1)

    def test_una_modificacion_durante_envio_no_se_pierde(self):
        self.queue()
        work_once()
        def modify():
            self.appointment.start_at += timedelta(hours=2)
            self.appointment.end_at += timedelta(hours=2)
            self.queue()
        self.google.during_request = modify
        self.queue()
        work_once(limit=1)
        self.assertTrue(self.event().pending)
        work_once()
        self.assertFalse(self.event().pending)
        self.assertEqual(next(iter(self.google.events.values()))["start"]["dateTime"], self.appointment.start_at.isoformat(timespec="seconds")+"Z")

    def test_autorizacion_revocada_pausa_hasta_reconexion(self):
        self.connections[0].expires_at = clinic.utcnow() - timedelta(minutes=1)
        self.queue()
        with patch("google_calendar_sync.requests.post", return_value=Response(400, {"error":"invalid_grant"})):
            work_once()
        self.assertEqual(db.session.get(GoogleCalendarConnection, self.doctors[0].id, populate_existing=True).status, "reconnect_required")
        self.assertEqual(work_once(), 0)
        self.assertTrue(self.event().pending)
        self.connections[0].status = "connected"
        self.connections[0].expires_at = clinic.utcnow() + timedelta(hours=1)
        enqueue_existing(self.doctors[0].id)
        db.session.commit()
        work_once()
        self.assertEqual(self.event().status, "synced")

    def test_refresh_se_guarda_cifrado_y_una_transaccion_fallida_no_envia(self):
        enqueue_appointment(self.appointment)
        db.session.rollback()
        self.assertEqual(work_once(), 0)
        self.connections[0].expires_at = clinic.utcnow()
        self.queue()
        with patch("google_calendar_sync.requests.post", return_value=Response(200, {"access_token":"renovado", "expires_in":3600})) as renew:
            work_once()
        self.assertEqual(renew.call_count, 1)
        connection = db.session.get(GoogleCalendarConnection, self.doctors[0].id, populate_existing=True)
        self.assertNotIn("renovado", connection.access_token_cipher)
        self.assertEqual(self.event().status, "synced")

    def test_calendario_nuevo_y_evento_borrado_en_google(self):
        self.queue()
        work_once()
        url = next(iter(self.google.events))
        previous_id = self.event().event_id
        self.google.events.pop(url)
        self.google.tombstones.add(url)
        self.queue()
        work_once()
        self.assertEqual(self.event().status, "synced")
        self.assertNotEqual(self.event().event_id, previous_id)
        previous_id = self.event().event_id
        self.connections[0].calendar_id = "nuevo@google"
        enqueue_existing(self.doctors[0].id)
        db.session.commit()
        work_once()
        self.assertNotEqual(self.event().event_id, previous_id)
        self.assertEqual(self.event().calendar_id, "nuevo@google")

    def test_limites_de_google_esperan_y_lease_impide_envios_simultaneos(self):
        self.queue()
        self.google.failure = Response(429)
        work_once()
        self.assertEqual(self.event().last_error, "google_rate_limit")
        self.assertEqual(work_once(), 0)
        self.google.failure = None
        event = self.event()
        event.next_attempt_at = clinic.utcnow()
        event.lease_until = clinic.utcnow() + timedelta(minutes=1)
        db.session.commit()
        self.assertEqual(work_once(), 0)
        event.lease_until = clinic.utcnow() - timedelta(seconds=1)
        db.session.commit()
        self.assertEqual(work_once(), 1)


if __name__ == "__main__":
    unittest.main()
