"""Agenda del personal del consultorio y confirmación de cambios de recepción."""

import json
import secrets
from datetime import date, datetime, time, timedelta, timezone
from time import time as unix_time

from cryptography.fernet import InvalidToken
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

import clinic as c
from auth import staff_required
from extensions import db
from privacy import open_text, seal
from datos_cita import contacto_de, guardar_contacto, valida_celular, valida_correo
import booking_verification as verification

bp = Blueprint("ops", __name__)
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


class DeskContact(db.Model):
    __tablename__ = "desk_contact"

    patient_id = db.Column(db.Integer, db.ForeignKey("patient.id"), primary_key=True)
    number_cipher = db.Column(db.Text, nullable=False)


class DeskReceipt(db.Model):
    __tablename__ = "desk_receipt"

    nonce = db.Column(db.String(32), primary_key=True)
    staff_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"), nullable=False)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=c.utcnow)


@bp.app_template_filter("opdate")
def opdate(value):
    return f"{DAYS[value.weekday()].capitalize()} {value.day} de {MONTHS[value.month - 1]} de {value.year}"


def integer(value):
    try:
        number = int(value)
        if not 0 < number <= 2_147_483_647:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Elige una opción válida.") from None
    return number


def day_arg(value):
    try:
        day = date.fromisoformat(value) if value else c.local_today()
        if not 1900 <= day.year <= 2200:
            raise ValueError
    except ValueError:
        raise ValueError("La fecha indicada no es válida.") from None
    return day


def appointment(code):
    row = c.Appointment.query.filter_by(code=code).populate_existing().first()
    if row is None:
        abort(404)
    return row


def previous_state(visit):
    return [
        visit.status, visit.service_id, visit.professional_id,
        visit.start_at.isoformat(), visit.end_at.isoformat(),
    ]


def warning(message, endpoint, **params):
    return render_template(
        "ops_problem.html", active="agenda", message=message, back=url_for(endpoint, **params),
    ), 409


def eligibility(visit, action):
    try:
        c.policy_check(visit, action)
    except ValueError as error:
        return str(error)
    return ""


@bp.get("/agenda/semana")
@staff_required
def week():
    try:
        day = day_arg(request.args.get("fecha"))
        pid = integer(request.args["profesional"]) if request.args.get("profesional") else None
        state = request.args.get("estado", "")
        if state not in ("", "confirmed", "cancelled"):
            raise ValueError
    except ValueError:
        abort(400)

    monday = day - timedelta(days=day.weekday())
    next_monday = monday + timedelta(days=7)
    days = [monday + timedelta(days=offset) for offset in range(7)]
    tz = c.zone()
    lower = datetime.combine(monday, time(), tz).astimezone(timezone.utc).replace(tzinfo=None)
    upper = datetime.combine(next_monday, time(), tz).astimezone(timezone.utc).replace(tzinfo=None)
    query = select(c.Appointment).options(
        joinedload(c.Appointment.patient),
        joinedload(c.Appointment.service),
        joinedload(c.Appointment.professional),
    ).where(c.Appointment.start_at >= lower, c.Appointment.start_at < upper)
    if pid:
        query = query.where(c.Appointment.professional_id == pid)
    if state:
        query = query.where(c.Appointment.status == state)
    rows = db.session.scalars(query.order_by(c.Appointment.start_at, c.Appointment.id)).all()
    by_day = {date_key: [] for date_key in days}
    for row in rows:
        by_day[row.local_start.date()].append(row)

    return render_template(
        "ops_week.html", active="agenda", days=days, start=monday, end=days[-1],
        day=day.isoformat(), pid=pid, state=state, by_day=by_day, total=len(rows),
        today=c.local_today(), clinicians=c.Professional.query.order_by(c.Professional.name).all(),
        prev=(monday - timedelta(days=7)).isoformat(), nxt=next_monday.isoformat(), zone=tz.key,
    )


@bp.get("/agenda/cita/<code>")
@staff_required
def detail(code):
    visit = appointment(code)
    contacto = contacto_de(visit)
    phone = None
    if contacto is None and visit.patient.channel == "desk":
        entry = db.session.get(DeskContact, visit.patient_id)
        phone = open_text(entry.number_cipher) if entry else None
    return render_template(
        "ops_detail.html", active="agenda", a=visit, phone=phone, contacto=contacto, zone=c.settings().timezone,
        cancel_reason=eligibility(visit, "cancel"), move_reason=eligibility(visit, "reschedule"),
    )


def slot_page(visit=None, field_error=None):
    try:
        requested_date = request.args.get("fecha") or (visit.local_start.date().isoformat() if visit else None)
        if field_error and not requested_date and "|" in request.form.get("slot", ""):
            requested_date = c.local_value(request.form["slot"].split("|", 1)[1]).date().isoformat()
        day = day_arg(requested_date)
        sid = visit.service_id if visit else None
        selected_service = request.form.get("service") if field_error else request.args.get("servicio")
        if not visit and selected_service:
            sid = integer(selected_service)
        pid = integer(request.args["profesional"]) if request.args.get("profesional") else None
        service = db.session.get(c.Service, sid) if sid else None
        if sid and (not service or not service.active):
            raise ValueError("El servicio ya no está disponible.")
        professionals = c.professionals(sid)
        if pid and not any(p.id == pid for p in professionals):
            raise ValueError("El profesional seleccionado no ofrece este servicio.")
        slots = c.availability(sid, day, pid, visit.code if visit else None) if sid else []
        if visit:
            original = (visit.professional_id, visit.local_start.isoformat(timespec="minutes"))
            slots = [s for s in slots if (s["professional_id"], s["start"]) != original]
    except ValueError as error:
        return warning(str(error), "panel.agenda")
    return render_template(
        "ops_slot.html", active="agenda", a=visit, day=day.isoformat(), sid=sid, pid=pid,
        svc=service, services=c.active_services(), pros=professionals, slots=slots,
        zone=c.settings().timezone, today=c.local_today().isoformat(),
        latest=(c.local_today() + timedelta(days=366)).isoformat(), field_error=field_error,
    ), 409 if field_error else 200


def desk_contact():
    name = " ".join(request.form.get("name", "").split())
    if not 2 <= len(name) <= 100 or not any(letter.isalpha() for letter in name):
        raise ValueError("Introduce un nombre de contacto válido.")
    email = valida_correo(request.form.get("email"))
    phone = valida_celular(request.form.get("phone"))
    return name, email, phone


def verification_owner(draft):
    return f"desk:{draft['user']}:{draft['nonce']}"


def verification_binding(draft):
    return {key: draft[key] for key in ("name", "email", "phone", "sid", "pid", "start", "end")}


def read_intent():
    token = request.form.get("intent", "")
    if not token or len(token) > 4096:
        raise ValueError
    draft = json.loads(open_text(token))
    if draft["scope"] != "desk-operation-v1" or draft["exp"] < unix_time():
        raise ValueError
    if (draft["user"], draft["rev"]) != (g.user.id, g.user.revision):
        raise ValueError
    if draft["op"] not in {"create", "move", "cancel"}:
        raise ValueError
    if draft["op"] == "create" and not (draft.get("email") and draft.get("phone") and draft.get("verification_id")):
        raise ValueError
    return draft, token


def review(draft, token, visit=None, code_error=None, verification_state=None):
    service = visit.service if visit else db.session.get(c.Service, draft["sid"])
    professional = db.session.get(c.Professional, draft["pid"]) if "pid" in draft else None
    if not service or ("pid" in draft and not professional):
        return warning("El servicio o el profesional ya no está disponible.", "panel.agenda")
    if draft["op"] == "create" and verification_state is None:
        try:
            verification_state = verification.challenge_status(verification_owner(draft), draft["verification_id"])
        except (verification.VerificationError, KeyError):
            return warning("Esta verificación ya no está disponible. Revisa la reserva de nuevo.", "ops.new")
    return render_template(
        "ops_review.html", active="agenda", op=draft["op"], a=visit,
        name=visit.patient.name if visit else draft["name"], phone=draft.get("phone"), email=draft.get("email"),
        svc=service, pro=professional, start=c.local_value(draft["start"]) if "start" in draft else None,
        end=c.to_local(datetime.fromisoformat(draft["end"])) if "end" in draft else None,
        token=token, zone=c.settings().timezone, verification=verification_state, code_error=code_error,
    ), 422 if code_error else 200


def preview(action, visit=None):
    try:
        draft = {
            "scope": "desk-operation-v1", "op": action, "user": g.user.id, "rev": g.user.revision,
            "exp": int(unix_time()) + 600, "nonce": secrets.token_hex(16),
        }
        if visit:
            c.policy_check(visit, "cancel" if action == "cancel" else "reschedule")
            draft.update(code=visit.code, original=previous_state(visit))
            service = visit.service
        else:
            name, email, phone = desk_contact()
            draft.update(name=name, email=email, phone=phone)
            service = db.session.get(c.Service, integer(request.form.get("service")))
        if not service:
            raise ValueError("Servicio no disponible.")
        if action != "cancel":
            slot = request.form.get("slot", "").split("|", 1)
            if len(slot) != 2:
                raise ValueError("Selecciona un horario.")
            pid, start = integer(slot[0]), c.local_value(slot[1])
            utc_start, utc_end = c._check_slot(service.id, pid, start, visit.code if visit else None)
            if visit and (visit.start_at, visit.professional_id) == (utc_start, pid):
                raise ValueError("Selecciona un horario diferente al actual.")
            draft.update(sid=service.id, pid=pid, start=start.isoformat(timespec="minutes"), end=utc_end.isoformat())
        if action == "create":
            challenge = verification.start_challenge(
                verification_owner(draft), verification_binding(draft), draft["email"], draft["phone"],
            )
            draft["verification_id"] = challenge["id"]
            # El worker sólo puede enviar el código tras confirmar su cola.
            db.session.commit()
        return review(draft, seal(json.dumps(draft)), visit)
    except ValueError as error:
        db.session.rollback()
        if visit:
            return warning(str(error), "ops.detail", code=visit.code)
        return slot_page(field_error=str(error))


@bp.route("/agenda/nueva", methods=["GET", "POST"])
@staff_required
def new():
    return preview("create") if request.method == "POST" else slot_page()


@bp.route("/agenda/cita/<code>/cambiar", methods=["GET", "POST"])
@staff_required
def move(code):
    visit = appointment(code)
    reason = eligibility(visit, "reschedule")
    if reason:
        return warning(reason, "ops.detail", code=code)
    return preview("move", visit) if request.method == "POST" else slot_page(visit)


@bp.get("/agenda/cita/<code>/cancelar")
@staff_required
def cancel(code):
    return preview("cancel", appointment(code))


def apply_draft(draft, actor):
    action = draft["op"]
    if action == "create":
        visit = c.book(
            "desk:" + draft["nonce"], draft["name"], draft["sid"], draft["pid"], draft["start"],
            actor=actor,
        )
        guardar_contacto(visit, draft["email"], draft["phone"])
    else:
        visit = appointment(draft["code"])
        if previous_state(visit) != draft["original"]:
            raise ValueError("La cita cambió después de la revisión. Abre la ficha y revisa el horario actual.")
        if action == "move":
            visit = c.reschedule(visit.patient.identity, visit.code, draft["pid"], draft["start"], actor=actor)
        elif action == "cancel":
            visit = c.cancel(visit.patient.identity, visit.code, actor=actor)
        else:
            raise ValueError("Operación no disponible.")
    if action != "cancel" and visit.end_at.isoformat() != draft["end"]:
        raise ValueError("El horario o la duración del servicio cambió. Revisa la cita de nuevo.")
    return visit


@bp.post("/agenda/confirmar")
@staff_required
def confirm():
    try:
        if request.form.get("confirmar") != "si":
            raise ValueError
        draft, token = read_intent()
    except (ValueError, KeyError, TypeError, InvalidToken):
        return warning("Esta confirmación no es válida o ha vencido. Revisa los datos de nuevo.", "panel.agenda")

    try:
        # Read the receipt and the current appointment only after acquiring the shared clinic lock.
        c.lock_rules()
        receipt = db.session.get(DeskReceipt, draft["nonce"])
        if receipt:
            if receipt.staff_id != g.user.id:
                abort(403)
            visit = db.session.get(c.Appointment, receipt.appointment_id)
            return redirect(url_for("ops.detail", code=visit.code))

        if draft["op"] == "create":
            owner, challenge_id = verification_owner(draft), draft["verification_id"]
            state = verification.challenge_status(owner, challenge_id)
            for channel in ("email",):
                if state[channel]["verified"]:
                    continue
                code = request.form.get("codigo_" + channel, "").strip()
                if code:
                    state = verification.verify_channel(owner, challenge_id, channel, code)
                    if state.get("error"):
                        # Los intentos fallidos son durables aunque no se cree una cita.
                        db.session.commit()
                        return review(draft, token, code_error=state["message"], verification_state=state)
            if not all(state[channel]["verified"] for channel in ("email",)):
                db.session.commit()
                return review(draft, token, code_error="Valida el código del correo antes de confirmar la cita.", verification_state=state)
            verification.consume_verified(owner, challenge_id, verification_binding(draft))

        visit = apply_draft(draft, f"staff:{g.user.id}")
        db.session.add(DeskReceipt(nonce=draft["nonce"], staff_id=g.user.id, appointment_id=visit.id))
        db.session.commit()
    except (ValueError, IntegrityError) as error:
        db.session.rollback()
        message = str(error) if isinstance(error, ValueError) else "El horario acaba de ocuparse. Selecciona otro."
        return warning(message, "panel.agenda")

    messages = {
        "create": "Cita registrada en recepción.", "move": "Cita reprogramada.",
        "cancel": "Cita cancelada. El horario vuelve a estar disponible.",
    }
    flash(messages[draft["op"]], "success")
    return redirect(url_for("ops.detail", code=visit.code))


@bp.post("/agenda/codigo")
@staff_required
def verification_code():
    """Consulta/reenvía el código del mismo intento sellado, sin crear reservas."""
    try:
        draft, token = read_intent()
        if draft["op"] != "create":
            raise ValueError
        channel = request.form.get("canal")
        if channel not in {"email", "estado"}:
            raise ValueError
    except (ValueError, KeyError, TypeError, InvalidToken):
        return warning("Esta verificación no es válida o ha vencido. Revisa la reserva de nuevo.", "ops.new")
    try:
        owner = verification_owner(draft)
        state = (verification.challenge_status(owner, draft["verification_id"]) if channel == "estado"
                 else verification.resend_channel(owner, draft["verification_id"], channel))
        db.session.commit()
        return review(draft, token, code_error=state.get("message") if state.get("error") else None,
                      verification_state=state)
    except verification.VerificationError as error:
        db.session.rollback()
        return review(draft, token, code_error=str(error))
