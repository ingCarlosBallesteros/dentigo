"""Canal del paciente con sesiones revocables, recuperación y bandeja privada."""
import base64
import json
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import timedelta
from uuid import UUID

from flask import Blueprint, current_app, jsonify, render_template, request, session
from flask_wtf.csrf import CSRFError
from sqlalchemy import select
from sqlalchemy.orm import selectinload

import clinic
from datos_consultorio import PREGUNTAS_POR_TEMA
from conversation import ChatState, PAGE, process_message, refrescar_doctores, utc
from extensions import db
from perfil_principal import principal_actual
from privacy import fingerprint, open_text, seal
from texto_interfaz import presentar_mensaje

bp = Blueprint("portal", __name__, url_prefix="/pacientes")
MAX_MESSAGES = 60
TOKEN_SLOT = "portal_ticket"
HISTORY_LIFETIME = timedelta(hours=24)
SESSION_LIFETIME = timedelta(hours=8)
_LIMITER_INIT = threading.Lock()


class PortalSpace(db.Model):
    __tablename__ = "portal_space"
    id = db.Column(db.String(32), primary_key=True)
    key_hash = db.Column(db.String(64), nullable=False, unique=True)
    key_cipher = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc)

    @property
    def identity(self):
        return "web:" + self.id


class PortalSession(db.Model):
    __tablename__ = "portal_session"
    key = db.Column(db.String(64), primary_key=True)
    space_id = db.Column(db.String(32), db.ForeignKey("portal_space.id"), nullable=False, index=True)
    expires = db.Column(db.DateTime, nullable=False, index=True)


class PortalMessage(db.Model):
    __tablename__ = "portal_message"
    id = db.Column(db.Integer, primary_key=True)
    space_id = db.Column(db.String(32), db.ForeignKey("portal_space.id"), nullable=False)
    role = db.Column(db.String(12), nullable=False)
    text_cipher = db.Column(db.Text, nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=utc, index=True)
    __table_args__ = (db.Index("ix_portal_history", "space_id", "id"),)


def append_message(who, role, text):
    """Participa en la transacción del mensaje, reserva o recordatorio que lo originó."""
    if not re.fullmatch(r"web:[0-9a-f]{32}", who) or role not in {"patient", "assistant", "staff"}:
        raise ValueError("Canal web no válido.")
    space_id = who[4:]
    # Una respuesta del consultorio y un recordatorio pueden llegar al mismo tiempo.
    db.session.execute(select(PortalSpace.id).where(PortalSpace.id == space_id).with_for_update()).scalar_one()
    message = PortalMessage(space_id=space_id, role=role, text_cipher=seal(text[:4096]))
    db.session.add(message)
    db.session.flush()
    first_removed = db.session.scalar(
        select(PortalMessage.id)
        .where(PortalMessage.space_id == space_id)
        .order_by(PortalMessage.id.desc())
        .offset(MAX_MESSAGES)
        .limit(1)
    )
    if first_removed is not None:
        PortalMessage.query.filter(
            PortalMessage.space_id == space_id, PortalMessage.id <= first_removed
        ).delete(synchronize_session=False)
    return message


def purge_portal():
    now = utc()
    PortalSession.query.filter(PortalSession.expires <= now).delete(synchronize_session=False)
    PortalMessage.query.filter(PortalMessage.at <= now - HISTORY_LIFETIME).delete(synchronize_session=False)


def limited(action, ceiling, seconds):
    """Aplica un límite común a los hilos de Waitress sin conservar direcciones IP."""
    with _LIMITER_INIT:
        if "portal_limits" not in current_app.extensions:
            current_app.extensions["portal_limits"] = (OrderedDict(), threading.Lock())
        buckets, lock = current_app.extensions["portal_limits"]
    actor = fingerprint("limit:" + (request.remote_addr or "local"))
    key = (action, actor)
    now = time.monotonic()
    with lock:
        window, count = buckets.get(key, (now, 0))
        if now - window >= seconds:
            window, count = now, 0
        blocked = count >= ceiling
        buckets[key] = (window, min(count + 1, ceiling))
        buckets.move_to_end(key)
        if len(buckets) > 10000:
            buckets.popitem(last=False)
    if blocked:
        retry_after = max(1, int(seconds - (now - window)) + 1)
        error = jsonify(error="Demasiadas solicitudes. Espera antes de volver a intentarlo.")
        return error, 429, {"Retry-After": str(retry_after)}
    return None


def current_space():
    token = session.get(TOKEN_SLOT)
    if not isinstance(token, str) or len(token) != 43:
        return None
    row = db.session.get(PortalSession, fingerprint("session:" + token))
    if not row or row.expires <= utc():
        session.pop(TOKEN_SLOT, None)
        return None
    return db.session.get(PortalSpace, row.space_id)


def unlink():
    token = session.pop(TOKEN_SLOT, None)
    if isinstance(token, str):
        PortalSession.query.filter_by(key=fingerprint("session:" + token)).delete(synchronize_session=False)


def grant(space):
    unlink()
    token = secrets.token_urlsafe(32)
    db.session.add(PortalSession(
        key=fingerprint("session:" + token), space_id=space.id, expires=utc() + SESSION_LIFETIME
    ))
    db.session.commit()
    session[TOKEN_SLOT] = token


def format_key(core):
    return "DGW-" + "-".join(core[i:i+4] for i in range(0, len(core), 4))

def rotate_guest_key(space):
    code = format_key(base64.b32encode(secrets.token_bytes(20)).decode("ascii"))
    space.key_hash = fingerprint("recovery:" + code)
    space.key_cipher = seal(code)


def create_space():
    space = PortalSpace(id=secrets.token_hex(16))
    rotate_guest_key(space)
    db.session.add(space)
    db.session.flush()
    append_message(space.identity, "assistant", "¡Hola! Soy el asistente de DentiGO. Cuéntame qué quieres saber del consultorio o qué cita necesitas.")
    return space


def registered_space(space):
    from cuenta_paciente import PatientAccount
    return space is not None and db.session.get(PatientAccount, space.id) is not None


def body():
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else {}


def denial():
    return jsonify(error="Abre tu espacio de paciente o recupera el acceso con tu clave."), 401


def quicks(stage, draft):
    if draft.get("rows") or stage in {"professional", "doctor_directory"}:
        rows = draft.get("rows", [])
        start = draft.get("page", 0) * PAGE
        options = []
        for i, row in enumerate(rows[start:start+PAGE], start):
            key, label = row
            if stage in {"professional", "doctor_directory"}:
                command = "ELEGIR PROFESIONAL" if stage == "professional" else "VER DOCTOR"
                options.append({"label": label, "value": f"{command} {key}", "display_index": i+1})
            else:
                options.append({"label": label, "value": str(i+1)})
        pairs = []
        if start + PAGE < len(rows):
            pairs.append(("Más opciones", "MÁS"))
        if start:
            pairs.append(("Anteriores", "ATRÁS"))
        if stage == "professional":
            pairs.append(("Ver todos los doctores", "VER TODOS LOS DOCTORES"))
        elif stage == "doctor_directory" and draft.get("service"):
            pairs.append(("Volver a mi servicio", "VOLVER A MI SERVICIO"))
        pairs.append(("Volver al menú", "MENÚ"))
        return options + [{"label": label, "value": command} for label, command in pairs]
    elif stage in {"book_confirm", "verify_whatsapp", "verify_email"}:
        pairs = ([("Enviar código", "ENVIAR CÓDIGO")] if stage == "book_confirm" else
                 [("Reenviar código", "REENVIAR CÓDIGO"), ("Verificar envío", "VERIFICAR ENVÍO")])
        pairs += [("Cambiar nombre", "CAMBIAR NOMBRE"), ("Cambiar correo", "CAMBIAR CORREO"),
                 ("Cambiar celular", "CAMBIAR CELULAR"), ("Abandonar reserva", "NO")]
    elif stage in {"cancel_confirm", "move_confirm", "human_confirm"}:
        pairs = [("Sí, confirmar", "SÍ"), ("No, volver", "NO")]
    elif stage == "preference":
        pairs = [("Recibir avisos aquí", "ACTIVAR"), ("Desactivar avisos", "DESACTIVAR")]
    elif stage == "offer":
        pairs = [("Reservar este servicio", "RESERVAR"), ("Ver servicios", "SERVICIOS")]
    elif stage == "date":
        pairs = [("Hoy", "HOY"), ("Mañana", "MAÑANA"), ("Pasado mañana", "PASADO MAÑANA"), ("Volver al menú", "MENÚ")]
    elif stage in {"name", "email", "mobile"}:
        pairs = [("Abandonar reserva", "MENÚ")]
    elif stage == "human":
        pairs = [("Retomar asistente", "RETOMAR")]
    else:
        pairs = [("Agendar cita", "AGENDAR"), ("Ver doctores", "DOCTORES"), ("Mis citas", "MIS CITAS"), ("Servicios", "SERVICIOS"),
                 ("Planes", "PLANES"), ("Recepción", "HUMANO"), ("Recordatorios", "RECORDATORIOS")]
    return [{"label": label, "value": command} for label, command in pairs]


def snapshot(space, show_key=False):
    if not space:
        return {"active": False, "registered": False, "messages": [], "options": [], "appointments": [], "recovery_code": None, "stage": "menu"}
    registered = registered_space(space)
    state = db.session.get(ChatState, fingerprint(space.identity))
    draft = {}
    if state and state.draft and state.last_seen > utc() - timedelta(minutes=30):
        draft = json.loads(open_text(state.draft))
    if draft.get("stage") == "verify_whatsapp":
        draft["stage"] = "verify_email"
    ticket = clinic.current_ticket(space.identity)
    if ticket and ticket.status == "active":
        draft = {"stage": "human"}
    if draft.get("stage") in {"professional", "doctor_directory"}:
        refrescar_doctores(draft)
    stage = draft.get("stage", "menu")
    messages = db.session.scalars(
        select(PortalMessage)
        .where(PortalMessage.space_id == space.id, PortalMessage.at > utc() - HISTORY_LIFETIME)
        .order_by(PortalMessage.id.desc()).limit(MAX_MESSAGES)
    ).all()
    options = quicks(stage, draft)
    if registered and stage == "name":
        options.insert(0, {"label": "Usar los datos de mi perfil", "value": "USAR MIS DATOS"})
    return {
        "active": True,
        "registered": registered,
        "stage": stage,
        "timezone": clinic.settings().timezone,
        "options": options,
        "messages": [
            {"id": m.id, "role": m.role, "text": presentar_mensaje(m.role, open_text(m.text_cipher), "web"), "at": m.at.isoformat() + "Z"}
            for m in reversed(messages)
        ],
        "appointments": [
            {"code": a.code, "service": a.service.name, "professional": a.professional.name,
             "start": a.local_start.isoformat(timespec="minutes"), "end": a.local_end.isoformat(timespec="minutes")}
            for a in clinic.own_appointments(space.identity)
        ],
        "recovery_code": open_text(space.key_cipher) if show_key and not registered else None,
    }


@bp.errorhandler(CSRFError)
def csrf_error(_):
    return jsonify(error="El acceso a esta página caducó. Recarga la página e inténtalo de nuevo."), 400


@bp.get("")
@bp.get("/")
def home():
    from cuenta_paciente import current_account
    today = clinic.local_today()
    principal = principal_actual()
    para_directorio = clinic.Professional.services.any(clinic.Service.active.is_(True))
    if principal:
        para_directorio |= clinic.Professional.id == principal.profesional_id
    staff = db.session.scalars(
        select(clinic.Professional)
        .where(clinic.Professional.active.is_(True), para_directorio)
        .options(selectinload(clinic.Professional.services))
        .order_by(clinic.Professional.name, clinic.Professional.id)
    ).all()
    if principal:
        staff.sort(key=lambda profesional: profesional.id != principal.profesional_id)
    return render_template(
        "portal.html", cuenta=current_account(), clinic=clinic.settings(), services=clinic.active_services(),
        plans=clinic.active_plans(), faqs=clinic.active_faqs(), profesionales=staff, principal=principal,
        temas_faq={titulo: tema for tema, titulo in PREGUNTAS_POR_TEMA.items()},
        hoy=today.isoformat(), limite_fecha=(today + timedelta(days=366)).isoformat()
    )


@bp.get("/privacidad")
def privacy_notice():
    from cuenta_paciente import current_account
    return render_template("paciente_privacidad.html", cuenta=current_account())


@bp.get("/disponibilidad")
def public_availability():
    if response := limited("schedule", 60, 60):
        return response
    try:
        professional_id = int(request.args.get("profesional", ""))
        service_id = int(request.args.get("servicio", ""))
        if not all(0 < key < 2**31 for key in (professional_id, service_id)):
            raise ValueError
        day = clinic.date_value(request.args.get("fecha"))
        today = clinic.local_today()
        last = today + timedelta(days=366)
        if not today <= day <= last:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify(error="Elige un servicio, un profesional y una fecha dentro del próximo año."), 400

    professional = clinic.Professional.query.filter(
        clinic.Professional.id == professional_id, clinic.Professional.active.is_(True),
        clinic.Professional.services.any((clinic.Service.id == service_id) & clinic.Service.active.is_(True)),
    ).first()
    if professional is None:
        return jsonify(error="Este profesional ya no ofrece ese servicio en la agenda."), 404
    principal = principal_actual()
    if principal and professional.id == principal.profesional_id:
        return jsonify(error=f"Consulta la agenda directamente con su consultorio al {principal.telefono}.",
                       telefono=principal.telefono), 409
    slots = clinic.availability(service_id, day, professional_id)
    next_day = None
    if not slots:
        for days_ahead in range(1, min(7, (last-day).days) + 1):
            candidate = day + timedelta(days=days_ahead)
            if clinic.availability(service_id, candidate, professional_id):
                next_day = candidate.isoformat()
                break
    return jsonify(fecha=day.isoformat(), zona=clinic.settings().timezone, siguiente_fecha=next_day,
                   horarios=[{"inicio":row["start"], "hora":row["start"][11:16]} for row in slots])


@bp.get("/estado")
def status():
    if response := limited("read", 180, 60):
        return response
    return jsonify(snapshot(current_space()))


@bp.post("/iniciar")
def start():
    if response := limited("start", 10, 3600):
        return response
    space = current_space()
    if not space:
        space = create_space()
        grant(space)
    return jsonify(snapshot(space, show_key=True))


@bp.post("/recuperar")
def recover():
    if response := limited("recover", 10, 300):
        return response
    if registered_space(current_space()):
        return jsonify(error="Cierra tu sesión de paciente antes de recuperar un espacio de invitado."), 409
    raw = body().get("code")
    raw = re.sub(r"[\s-]+", "", raw.upper()) if isinstance(raw, str) and len(raw) <= 80 else ""
    space = None
    if re.fullmatch(r"DGW[A-Z2-7]{32}", raw):
        space = PortalSpace.query.filter_by(key_hash=fingerprint("recovery:" + format_key(raw[3:]))).with_for_update().one_or_none()
    if not space or registered_space(space):
        return jsonify(error="No pudimos verificar esa clave. Revisa todos sus caracteres."), 403
    grant(space)
    return jsonify(snapshot(space))


@bp.post("/clave")
def key():
    if response := limited("key", 12, 60):
        return response
    space = current_space()
    if registered_space(space):
        return jsonify(error="Tu cuenta utiliza correo y contraseña. Gestiona la recuperación desde Mi perfil."), 403
    return jsonify(recovery_code=open_text(space.key_cipher)) if space else denial()


@bp.post("/salir")
def leave():
    unlink()
    db.session.commit()
    return jsonify(snapshot(None))


@bp.post("/mensaje")
def message():
    if response := limited("chat", 90, 60):
        return response
    space = current_space()
    if not space:
        return denial()
    payload = body()
    value = payload.get("text")
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 1000:
        return jsonify(error="Escribe un mensaje de entre 1 y 1000 caracteres."), 400
    try:
        event = UUID(str(payload.get("id")))
    except (ValueError, TypeError, AttributeError):
        return jsonify(error="Identificador de mensaje inválido."), 400
    if re.search(r"DG[WRV][- ]?[A-Z2-7-]{32,}", value, re.I):
        return jsonify(error="No compartas claves privadas en el chat. Utiliza la sección correspondiente del portal."), 400
    process_message(space.identity, value.strip(), f"{space.id}:{event.hex}", channel="web")
    return jsonify(snapshot(space))
