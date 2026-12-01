"""Autorización individual de Google Calendar para los odontólogos."""
import base64
from datetime import timedelta
import hashlib
import hmac
import os
import secrets
from urllib.parse import quote, urlencode, urlsplit

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for
import requests
from sqlalchemy import select

from auth import admin_required
import clinic
from datos_cita import valida_correo
from extensions import db
from google_calendar_sync import GoogleCalendarConnection, GoogleCalendarEvent, enqueue_existing
from privacy import fingerprint, open_text, seal

bp = Blueprint("google_calendar", __name__, url_prefix="/google-calendar")
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.app.created"
SCOPES = "openid email " + CALENDAR_SCOPE
STATUS = {
    "pending": "Pendiente de autorización",
    "connected": "Google conectado",
    "reconnect_required": "Necesita reconectar",
    "disconnected": "Desconectado",
}
SYNC_ERRORS = {
    "authorization_required": "Google solicita una nueva autorización. Vuelve a conectar la cuenta.",
    "calendar_permission_required": "Vuelve a conectar Google y autoriza el calendario de DentiGO.",
    "calendar_missing": "El calendario se retiró de Google. Vuelve a conectar para crearlo de nuevo.",
    "connection_changed": "La cuenta cambió durante la actualización. Vuelve a sincronizar.",
    "network_unavailable": "La conexión con Google se interrumpió. DentiGO volverá a intentarlo.",
    "google_unavailable": "Google está temporalmente ocupado. DentiGO volverá a intentarlo.",
    "google_rate_limit": "Google limitó las solicitudes temporalmente. La actualización se reintentará.",
    "configuration_required": "Completa la configuración de Google Cloud para habilitar la conexión.",
    "event_delete_failed": "Queda pendiente retirar el evento de Google Calendar.",
    "event_write_failed": "Queda pendiente actualizar el evento en Google Calendar.",
}


class GoogleOAuthAttempt(db.Model):
    state_hash = db.Column(db.String(64), primary_key=True)
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), nullable=False)
    staff_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=False)
    staff_revision = db.Column(db.Integer, nullable=False)
    browser_hash = db.Column(db.String(64), nullable=False)
    binding_hash = db.Column(db.String(64), nullable=False)
    verifier_cipher = db.Column(db.Text, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    used = db.Column(db.Boolean, nullable=False, default=False)


def config_value(name):
    return current_app.config.get(name) or os.environ.get(name, "")


def configured():
    return all(config_value(key) for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI"))


def connection_status(connection):
    return STATUS.get(connection.status, "Revisar conexión") if connection else "Sin cuenta asociada"


def sync_error_message(code):
    return SYNC_ERRORS.get(code, "Revisa la conexión y vuelve a sincronizar las citas.")


def binding_hash(connection):
    values = (connection.email or "", connection.google_sub or "", connection.calendar_id or "",
              connection.status or "", connection.refresh_token_cipher or "")
    return fingerprint("google-binding:" + "\n".join(values))


def save_email(professional, email):
    """Guarda el correo esperado dentro de la transacción del formulario."""
    value = valida_correo(email).casefold() if email else ""
    connection = db.session.scalar(select(GoogleCalendarConnection).where(
        GoogleCalendarConnection.professional_id == professional.id
    ).with_for_update().execution_options(populate_existing=True))
    if connection and value != connection.email:
        if connection.refresh_token_cipher or connection.status == "connected":
            raise ValueError("Desconecta Google Calendar antes de cambiar la cuenta del odontólogo.")
        connection.google_sub = None
        connection.calendar_id = None
        connection.access_token_cipher = None
        connection.expires_at = None
        connection.status = "pending"
        connection.last_error = None
    if not connection and value:
        connection = GoogleCalendarConnection(professional_id=professional.id, status="pending")
        db.session.add(connection)
    if connection:
        connection.email = value
        connection.updated_at = clinic.utcnow()
    return connection


def get_professional(professional_id, require_active=True):
    from professional_registry import ProfessionalArchive
    professional = db.session.get(clinic.Professional, professional_id)
    if not professional or (require_active and not professional.active) or db.session.get(ProfessionalArchive, professional_id):
        abort(404)
    return professional


def settings():
    if not configured():
        raise ValueError("Falta configurar la conexión de DentiGO con Google Cloud.")
    redirect_uri = config_value("GOOGLE_REDIRECT_URI")
    parsed = urlsplit(redirect_uri)
    local = parsed.hostname in {"localhost", "127.0.0.1"} and not current_app.config.get("SESSION_COOKIE_SECURE")
    if (parsed.scheme != "https" and not (local and parsed.scheme == "http")) or (
        not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
        or parsed.path != "/google-calendar/callback"
    ):
        raise ValueError("Revisa la dirección de retorno configurada para Google Calendar.")
    return config_value("GOOGLE_CLIENT_ID"), config_value("GOOGLE_CLIENT_SECRET"), redirect_uri


def json_response(response):
    if response.status_code >= 400:
        raise ValueError("Google no pudo completar la conexión. Revisa el permiso de Calendar y vuelve a conectar.")
    try:
        payload = response.json()
    except ValueError:
        raise ValueError("Google devolvió una respuesta incompleta. Vuelve a conectar.") from None
    if not isinstance(payload, dict):
        raise ValueError("Google devolvió una respuesta incompleta. Vuelve a conectar.")
    return payload


@bp.get("/<int:professional_id>")
@admin_required
def detail(professional_id):
    professional = get_professional(professional_id, require_active=False)
    connection = db.session.get(GoogleCalendarConnection, professional_id)
    rows = db.session.execute(
        select(GoogleCalendarEvent, clinic.Appointment.code, clinic.Service.name)
        .join(clinic.Appointment, clinic.Appointment.id == GoogleCalendarEvent.appointment_id)
        .join(clinic.Service, clinic.Service.id == clinic.Appointment.service_id)
        .where(GoogleCalendarEvent.professional_id == professional_id)
        .order_by(clinic.Appointment.start_at.desc()).limit(30)
    ).all()
    return render_template(
        "google_calendar.html", active="operacion", professional=professional, connection=connection,
        connection_label=connection_status(connection), ready=configured(),
        sync_error_message=sync_error_message,
        events=[dict(event=row[0], code=row[1], service=row[2]) for row in rows],
    )


@bp.post("/<int:professional_id>/connect")
@admin_required
def connect(professional_id):
    get_professional(professional_id)
    try:
        client_id, _, redirect_uri = settings()
        connection = db.session.get(GoogleCalendarConnection, professional_id)
        if not connection or not connection.email:
            raise ValueError("Guarda primero el correo de Google del odontólogo.")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        browser = session.setdefault("google_oauth_browser", secrets.token_urlsafe(32))
        db.session.add(GoogleOAuthAttempt(
            state_hash=fingerprint("google-state:" + state), professional_id=professional_id,
            staff_id=g.user.id, staff_revision=g.user.revision,
            browser_hash=fingerprint("google-browser:" + browser), binding_hash=binding_hash(connection),
            verifier_cipher=seal(verifier), expires_at=clinic.utcnow() + timedelta(minutes=10),
        ))
        db.session.commit()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(dict(
            client_id=client_id, redirect_uri=redirect_uri, response_type="code", scope=SCOPES,
            state=state, code_challenge=challenge, code_challenge_method="S256",
            access_type="offline", prompt="consent", login_hint=connection.email,
        )))
    except ValueError as error:
        db.session.rollback()
        flash(str(error), "error")
        return redirect(url_for(".detail", professional_id=professional_id))


def claim_attempt():
    state = request.args.get("state", "")
    if not state or len(state) > 256:
        abort(400)
    attempt = db.session.scalar(select(GoogleOAuthAttempt).where(
        GoogleOAuthAttempt.state_hash == fingerprint("google-state:" + state)
    ).with_for_update())
    browser_hash = fingerprint("google-browser:" + session.get("google_oauth_browser", ""))
    if (not attempt or attempt.used or attempt.expires_at <= clinic.utcnow()
        or attempt.staff_id != g.user.id or attempt.staff_revision != g.user.revision
        or not hmac.compare_digest(attempt.browser_hash, browser_hash)):
        db.session.rollback()
        abort(400)
    attempt.used = True
    db.session.commit()
    return attempt


@bp.get("/callback")
@admin_required
def callback():
    attempt = claim_attempt()
    professional_id = attempt.professional_id
    professional = get_professional(professional_id)
    try:
        if request.args.get("error"):
            raise ValueError("La autorización de Google se canceló. Puedes intentarlo de nuevo.")
        code = request.args.get("code", "")
        if not code or len(code) > 4096:
            raise ValueError("La autorización de Google está incompleta. Vuelve a conectar.")
        client_id, client_secret, redirect_uri = settings()
        token = json_response(requests.post(
            "https://oauth2.googleapis.com/token", data=dict(
                grant_type="authorization_code", client_id=client_id, client_secret=client_secret,
                redirect_uri=redirect_uri, code=code, code_verifier=open_text(attempt.verifier_cipher),
            ), timeout=15,
        ))
        access = token.get("access_token")
        if not isinstance(access, str) or not access or len(access) > 8192:
            raise ValueError("Google no entregó el acceso necesario. Vuelve a conectar.")
        if CALENDAR_SCOPE not in str(token.get("scope", "")).split():
            raise ValueError("Selecciona el permiso para crear el calendario de DentiGO al conectar Google.")
        headers = {"Authorization": "Bearer " + access}
        identity = json_response(requests.get("https://openidconnect.googleapis.com/v1/userinfo", headers=headers, timeout=15))
        email = str(identity.get("email", "")).casefold()
        subject = identity.get("sub")
        if identity.get("email_verified") is not True or not isinstance(subject, str) or not 1 <= len(subject) <= 255:
            raise ValueError("Google no confirmó la cuenta. Selecciona una cuenta con correo verificado.")
        professional = db.session.scalar(select(clinic.Professional).where(
            clinic.Professional.id == professional_id
        ).with_for_update().execution_options(populate_existing=True))
        if not professional or not professional.active:
            raise ValueError("Este odontólogo fue retirado durante la autorización.")
        connection = db.session.scalar(select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.professional_id == professional_id
        ).with_for_update().execution_options(populate_existing=True))
        if not connection or not hmac.compare_digest(attempt.binding_hash, binding_hash(connection)):
            raise ValueError("La asociación cambió durante la autorización. Revisa la cuenta y vuelve a conectar.")
        if email != connection.email:
            raise ValueError("Selecciona en Google la misma cuenta de correo guardada para este odontólogo.")
        if connection.google_sub and connection.google_sub != subject:
            raise ValueError("La identidad de Google cambió. Desconecta la cuenta antes de asociarla de nuevo.")
        refresh = token.get("refresh_token")
        if not refresh and connection.google_sub == subject and connection.refresh_token_cipher:
            refresh = open_text(connection.refresh_token_cipher)
        if not isinstance(refresh, str) or not refresh or len(refresh) > 8192:
            raise ValueError("Google necesita autorizar el acceso sin conexión. Vuelve a conectar y acepta el permiso.")
        try:
            expires = int(token.get("expires_in", 3600))
        except (TypeError, ValueError):
            raise ValueError("Google devolvió una vigencia de acceso inválida. Vuelve a conectar.") from None
        if not 60 <= expires <= 86400:
            raise ValueError("Google devolvió una vigencia de acceso inválida. Vuelve a conectar.")
        if connection.calendar_id:
            previous = requests.get(
                "https://www.googleapis.com/calendar/v3/calendars/" + quote(connection.calendar_id, safe=""),
                headers=headers, timeout=15,
            )
            if previous.status_code in (404, 410):
                connection.calendar_id = None
            else:
                json_response(previous)
        if not connection.calendar_id:
            calendar = json_response(requests.post(
                "https://www.googleapis.com/calendar/v3/calendars", headers=headers,
                json={"summary": "DentiGO · " + professional.name, "timeZone": clinic.settings().timezone,
                      "description": "Agenda de citas programadas desde DentiGO."}, timeout=15,
            ))
            if not isinstance(calendar.get("id"), str) or not 1 <= len(calendar["id"]) <= 512:
                raise ValueError("Google no entregó el calendario. Vuelve a conectar.")
            connection.calendar_id = calendar["id"]
        connection.google_sub = subject
        connection.access_token_cipher = seal(access)
        connection.refresh_token_cipher = seal(refresh)
        connection.expires_at = clinic.utcnow() + timedelta(seconds=expires)
        connection.status = "connected"
        connection.last_error = None
        connection.updated_at = clinic.utcnow()
        enqueue_existing(professional_id)
        clinic.audit("google.connect", f"staff:{g.user.id}", str(professional_id))
        db.session.commit()
        flash("Google Calendar conectado. Las citas se actualizarán automáticamente en su calendario DentiGO.", "success")
    except (ValueError, requests.RequestException) as error:
        db.session.rollback()
        message = str(error) if isinstance(error, ValueError) else "Google tardó en responder. Vuelve a conectar la cuenta."
        flash(message, "error")
    return redirect(url_for(".detail", professional_id=professional_id))


@bp.post("/<int:professional_id>/disconnect")
@admin_required
def disconnect(professional_id):
    get_professional(professional_id, require_active=False)
    connection = db.session.scalar(select(GoogleCalendarConnection).where(
        GoogleCalendarConnection.professional_id == professional_id
    ).with_for_update().execution_options(populate_existing=True))
    if connection:
        connection.status = "disconnected"
        connection.access_token_cipher = None
        connection.refresh_token_cipher = None
        connection.expires_at = None
        connection.last_error = None
        connection.updated_at = clinic.utcnow()
        clinic.audit("google.disconnect", f"staff:{g.user.id}", str(professional_id))
        db.session.commit()
    flash("Cuenta desconectada. Puedes gestionar los eventos ya publicados desde Google Calendar.", "success")
    return redirect(url_for(".detail", professional_id=professional_id))


@bp.post("/<int:professional_id>/retry")
@admin_required
def retry(professional_id):
    get_professional(professional_id)
    connection = db.session.get(GoogleCalendarConnection, professional_id)
    if not connection or connection.status != "connected":
        flash("Conecta Google para sincronizar las citas.", "error")
    else:
        enqueue_existing(professional_id)
        db.session.commit()
        flash("Las citas quedaron en la cola de sincronización. Actualiza esta página en unos segundos.", "success")
    return redirect(url_for(".detail", professional_id=professional_id))
