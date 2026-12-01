"""Sincronización durable de citas hacia el calendario creado por DentiGO."""
from datetime import timedelta
import os
from urllib.parse import quote
from uuid import uuid4

import requests
from flask import current_app
from sqlalchemy import select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

import clinic
from extensions import db
from privacy import open_text, seal

CALENDAR_API = "https://www.googleapis.com/calendar/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REQUEST_TIMEOUT = (5, 15)
LEASE_TIME = timedelta(minutes=3)


class GoogleCalendarConnection(db.Model):
    __tablename__ = "google_calendar_connection"
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), primary_key=True)
    professional = db.relationship("Professional")
    email = db.Column(db.String(254), nullable=False)
    google_sub = db.Column(db.String(255))
    calendar_id = db.Column(db.String(512))
    access_token_cipher = db.Column(db.Text)
    refresh_token_cipher = db.Column(db.Text)
    expires_at = db.Column(db.DateTime)
    status = db.Column(db.String(32), nullable=False, default="pending")
    last_error = db.Column(db.String(80))
    updated_at = db.Column(db.DateTime, nullable=False, default=clinic.utcnow)


class GoogleCalendarEvent(db.Model):
    __tablename__ = "google_calendar_event"
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id"), primary_key=True)
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), primary_key=True)
    calendar_id = db.Column(db.String(512))
    event_id = db.Column(db.String(64))
    remote_present = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=1)
    pending = db.Column(db.Boolean, nullable=False, default=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    next_attempt_at = db.Column(db.DateTime, nullable=False, default=clinic.utcnow, index=True)
    last_error = db.Column(db.String(80))
    synced_at = db.Column(db.DateTime)
    lease_id = db.Column(db.String(32))
    lease_until = db.Column(db.DateTime)

    @property
    def status(self):
        if self.pending:
            return "error" if self.last_error else "pending"
        return "synced" if self.remote_present else "deleted"


def _enqueue(appointment_id, professional_id):
    """La cita y su solicitud de sincronización se confirman en la misma transacción."""
    values = dict(appointment_id=appointment_id, professional_id=professional_id,
                  revision=1, pending=True, attempts=0, next_attempt_at=clinic.utcnow(), remote_present=False)
    changes = dict(revision=GoogleCalendarEvent.revision + 1, pending=True,
                   attempts=0, next_attempt_at=values["next_attempt_at"], last_error=None)
    if db.engine.dialect.name == "mysql":
        statement = mysql_insert(GoogleCalendarEvent).values(**values).on_duplicate_key_update(**changes)
    else:
        statement = sqlite_insert(GoogleCalendarEvent).values(**values).on_conflict_do_update(
            index_elements=["appointment_id", "professional_id"], set_=changes)
    db.session.execute(statement)


def enqueue_appointment(appointment):
    """Invocar tras flush de book/cancel/reschedule y antes del commit del llamador."""
    owners = set(db.session.scalars(select(GoogleCalendarEvent.professional_id).where(
        GoogleCalendarEvent.appointment_id == appointment.id)))
    if db.session.get(GoogleCalendarConnection, appointment.professional_id):
        owners.add(appointment.professional_id)
    for professional_id in sorted(owners):
        _enqueue(appointment.id, professional_id)


def enqueue_existing(professional_id):
    """Después de conectar, publica citas futuras y resuelve cambios pendientes."""
    appointments = set(db.session.scalars(select(clinic.Appointment.id).where(
        clinic.Appointment.professional_id == professional_id,
        clinic.Appointment.status == "confirmed", clinic.Appointment.end_at > clinic.utcnow())))
    appointments.update(db.session.scalars(select(GoogleCalendarEvent.appointment_id).where(
        GoogleCalendarEvent.professional_id == professional_id)))
    for appointment_id in sorted(appointments):
        _enqueue(appointment_id, professional_id)


class SyncFailure(Exception):
    def __init__(self, code, reconnect=False):
        self.code = code
        self.reconnect = reconnect
        super().__init__(code)


def _json(response):
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _access_token(connection, force=False):
    if not force and connection["access"] and connection["expires"] and connection["expires"] > clinic.utcnow() + timedelta(seconds=45):
        return open_text(connection["access"])
    client_id = current_app.config.get("GOOGLE_CLIENT_ID") or os.getenv("GOOGLE_CLIENT_ID")
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET") or os.getenv("GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise SyncFailure("configuration_required")
    if not connection["refresh"]:
        raise SyncFailure("authorization_required", reconnect=True)
    response = requests.post(TOKEN_URL, data={
        "client_id": client_id, "client_secret": client_secret,
        "refresh_token": open_text(connection["refresh"]), "grant_type": "refresh_token",
    }, timeout=REQUEST_TIMEOUT, allow_redirects=False)
    payload = _json(response)
    if response.status_code in (400, 401):
        if payload.get("error") == "invalid_grant":
            raise SyncFailure("authorization_required", reconnect=True)
        raise SyncFailure("configuration_required")
    token = payload.get("access_token")
    if response.status_code != 200 or not isinstance(token, str) or not token:
        raise SyncFailure("google_unavailable")
    try:
        expiry = clinic.utcnow() + timedelta(seconds=max(30, min(int(payload.get("expires_in", 3600)), 86400)))
    except (ValueError, TypeError):
        raise SyncFailure("google_unavailable") from None
    encrypted = seal(token)
    result = db.session.execute(update(GoogleCalendarConnection).where(
        GoogleCalendarConnection.professional_id == connection["professional_id"],
        GoogleCalendarConnection.status == "connected",
        GoogleCalendarConnection.calendar_id == connection["calendar_id"],
        GoogleCalendarConnection.refresh_token_cipher == connection["refresh"],
    ).values(access_token_cipher=encrypted, expires_at=expiry))
    db.session.commit()
    if not result.rowcount:
        raise SyncFailure("connection_changed")
    connection["access"], connection["expires"] = encrypted, expiry
    return token


def _request(connection, method, path, payload=None):
    token = _access_token(connection)
    response = requests.request(method, CALENDAR_API + path, json=payload,
                                params={"sendUpdates": "none"}, headers={"Authorization": "Bearer " + token},
                                timeout=REQUEST_TIMEOUT, allow_redirects=False)
    if response.status_code == 401:
        token = _access_token(connection, force=True)
        response = requests.request(method, CALENDAR_API + path, json=payload,
                                    params={"sendUpdates": "none"}, headers={"Authorization": "Bearer " + token},
                                    timeout=REQUEST_TIMEOUT, allow_redirects=False)
    if response.status_code == 401:
        raise SyncFailure("authorization_required", reconnect=True)
    if response.status_code == 403:
        error = _json(response).get("error", {})
        errors = error.get("errors", []) if isinstance(error, dict) else []
        reasons = [item.get("reason") for item in errors if isinstance(item, dict)]
        if any(reason in {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"} for reason in reasons):
            raise SyncFailure("google_rate_limit")
        if any(reason in {"accessNotConfigured", "serviceDisabled"} for reason in reasons):
            raise SyncFailure("configuration_required")
        raise SyncFailure("calendar_permission_required", reconnect=True)
    if response.status_code == 429:
        raise SyncFailure("google_rate_limit")
    if response.status_code >= 500:
        raise SyncFailure("google_unavailable")
    return response


def _claim():
    now = clinic.utcnow()
    connected = db.exists().where(
        GoogleCalendarConnection.professional_id == GoogleCalendarEvent.professional_id,
        GoogleCalendarConnection.status == "connected", GoogleCalendarConnection.calendar_id.is_not(None),
    )
    event = db.session.scalar(select(GoogleCalendarEvent).where(
        GoogleCalendarEvent.pending.is_(True), GoogleCalendarEvent.next_attempt_at <= now,
        db.or_(GoogleCalendarEvent.lease_until.is_(None), GoogleCalendarEvent.lease_until < now),
        connected,
    ).order_by(GoogleCalendarEvent.next_attempt_at, GoogleCalendarEvent.appointment_id,
               GoogleCalendarEvent.professional_id).limit(1).with_for_update(skip_locked=True)
        .execution_options(populate_existing=True))
    if not event:
        db.session.commit()
        return None
    connection = db.session.get(GoogleCalendarConnection, event.professional_id, populate_existing=True)
    if not connection or connection.status != "connected" or not connection.calendar_id:
        db.session.commit()
        return None
    appointment = db.session.get(clinic.Appointment, event.appointment_id, populate_existing=True)
    present = appointment.status == "confirmed" and appointment.professional_id == event.professional_id
    if event.calendar_id != connection.calendar_id:
        event.calendar_id = connection.calendar_id
        event.event_id = None
        event.remote_present = False
    if present and not event.event_id:
        event.event_id = "dg" + uuid4().hex
    event.lease_id = uuid4().hex
    event.lease_until = now + LEASE_TIME
    event.attempts += 1
    settings = clinic.settings()
    payload = {
        "id": event.event_id,
        "summary": f"DentiGO · {appointment.service.name} · {appointment.code}",
        "description": f"Cita {appointment.code}. Gestiona sus cambios desde DentiGO.",
        "location": settings.address,
        "start": {"dateTime": appointment.start_at.isoformat(timespec="seconds") + "Z", "timeZone": settings.timezone},
        "end": {"dateTime": appointment.end_at.isoformat(timespec="seconds") + "Z", "timeZone": settings.timezone},
        "visibility": "private",
        "extendedProperties": {"private": {"dentigoAppointment": appointment.code}},
    }
    snapshot = {
        "key": (event.appointment_id, event.professional_id), "revision": event.revision,
        "lease_id": event.lease_id, "event_id": event.event_id, "present": present,
        "remote_present": event.remote_present, "payload": payload,
        "connection": {"professional_id": connection.professional_id, "calendar_id": connection.calendar_id,
                       "access": connection.access_token_cipher, "refresh": connection.refresh_token_cipher,
                       "expires": connection.expires_at, "google_sub": connection.google_sub},
    }
    db.session.commit()
    return snapshot


def _apply(snapshot):
    connection = snapshot["connection"]
    collection = "/calendars/" + quote(connection["calendar_id"], safe="") + "/events"
    path = collection + "/" + str(snapshot["event_id"])
    if not snapshot["present"]:
        if snapshot["event_id"]:
            response = _request(connection, "DELETE", path)
            if response.status_code not in (200, 204, 404, 410):
                raise SyncFailure("event_delete_failed")
        return
    payload = snapshot["payload"]
    response = _request(connection, "PUT", path, payload)
    if response.status_code == 404:
        response = _request(connection, "POST", collection, payload)
        if response.status_code == 409:
            response = _request(connection, "PUT", path, payload)
    if response.status_code == 410:
        # Google conserva tombstones de IDs eliminados. La nueva ID se persiste antes de enviar.
        event = db.session.get(GoogleCalendarEvent, snapshot["key"], with_for_update=True, populate_existing=True)
        if not event or event.lease_id != snapshot["lease_id"]:
            db.session.rollback()
            raise SyncFailure("connection_changed")
        event.event_id = "dg" + uuid4().hex
        snapshot["event_id"] = event.event_id
        payload["id"] = event.event_id
        db.session.commit()
        response = _request(connection, "POST", collection, payload)
    if response.status_code == 404:
        raise SyncFailure("calendar_missing", reconnect=True)
    if response.status_code not in (200, 201):
        raise SyncFailure("event_write_failed")


def _finish(snapshot, failure=None):
    event = db.session.get(GoogleCalendarEvent, snapshot["key"], with_for_update=True, populate_existing=True)
    if not event or event.lease_id != snapshot["lease_id"]:
        db.session.rollback()
        return
    event.lease_id = None
    event.lease_until = None
    if failure:
        event.last_error = failure.code
        event.next_attempt_at = clinic.utcnow() + timedelta(seconds=min(3600, 5 * 2 ** min(event.attempts, 9)))
    else:
        event.remote_present = snapshot["present"]
        event.last_error = None
        event.synced_at = clinic.utcnow()
        event.pending = event.revision != snapshot["revision"]
        if not snapshot["present"]:
            event.event_id = None
        if event.pending:
            event.next_attempt_at = clinic.utcnow()
    db.session.commit()
    if failure and failure.reconnect:
        # Libera el evento antes de tocar la conexión para mantener el orden de bloqueos de OAuth.
        db.session.execute(update(GoogleCalendarConnection).where(
            GoogleCalendarConnection.professional_id == snapshot["connection"]["professional_id"],
            GoogleCalendarConnection.calendar_id == snapshot["connection"]["calendar_id"],
            GoogleCalendarConnection.refresh_token_cipher == snapshot["connection"]["refresh"],
            GoogleCalendarConnection.access_token_cipher == snapshot["connection"]["access"],
            GoogleCalendarConnection.status == "connected",
        ).values(status="reconnect_required", last_error=failure.code, updated_at=clinic.utcnow()))
        db.session.commit()


def work_once(limit=5):
    """Procesa un lote breve. Nunca realiza peticiones dentro de la reserva de cita."""
    processed = 0
    for _ in range(limit):
        snapshot = _claim()
        if snapshot is None:
            break
        failure = None
        try:
            _apply(snapshot)
        except SyncFailure as exc:
            failure = exc
        except requests.RequestException:
            failure = SyncFailure("network_unavailable")
        _finish(snapshot, failure)
        processed += 1
    return processed
