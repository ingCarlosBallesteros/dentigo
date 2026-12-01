"""Vinculación explícita de una sola cita de recepción o WhatsApp a una cuenta web."""
import base64
import re
import secrets
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import exists, or_, select, update
from sqlalchemy.exc import IntegrityError

import clinic
from auth import staff_required
from cuenta_paciente import current_account
from extensions import db
from portal import limited
from privacy import fingerprint

bp = Blueprint("vinculos", __name__)


class VinculoCita(db.Model):
    __tablename__ = "patient_appointment_link"
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id", ondelete="CASCADE"), primary_key=True)
    space_id = db.Column(db.String(32), db.ForeignKey("patient_account.space_id"), index=True)
    hash_token = db.Column(db.String(64), unique=True)
    vence = db.Column(db.DateTime)


def condicion_propiedad(identity):
    """Expresión para una consulta de Appointment con JOIN a Patient."""
    owner = clinic.normalize_phone(identity)
    original = clinic.Patient.phone_hash == clinic._hash(owner)
    if not owner.startswith("web:"):
        return original
    linked = exists().where(VinculoCita.appointment_id == clinic.Appointment.id,
                            VinculoCita.space_id == owner[4:])
    return or_(original, linked)


def display_token(chars):
    return "DGV-" + "-".join(chars[i:i+4] for i in range(0, len(chars), 4))


@bp.route("/agenda/cita/<code>/vinculo", methods=["GET", "POST"])
@staff_required
def gestion(code):
    query = select(clinic.Appointment).where(clinic.Appointment.code == code)
    if request.method == "POST":
        # Protege también la primera emisión, antes de que exista una fila de vínculo.
        query = query.with_for_update()
    cita = db.session.scalar(query)
    if not cita or cita.patient.channel not in {"desk", "wa"}:
        abort(404)
    item = db.session.get(VinculoCita, cita.id, with_for_update=request.method == "POST")
    code_to_show = None
    if request.method == "POST" and not (item and item.space_id):
        if not item:
            item = VinculoCita(appointment_id=cita.id)
            db.session.add(item)
        chars = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
        item.hash_token = fingerprint("patient-visit-link:" + chars)
        item.vence = clinic.utcnow() + timedelta(hours=24)
        clinic.audit("appointment.link.issue", f"staff:{g.user.id}", cita.code)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("El estado de la vinculación cambió. Revísalo antes de continuar.", "error")
            return redirect(url_for("vinculos.gestion", code=cita.code), 303)
        code_to_show = display_token(chars)
    return render_template("vinculo_recepcion.html", active="agenda", cita=cita, item=item,
                           codigo=code_to_show, ahora=clinic.utcnow())


@bp.route("/pacientes/vincular-cita", methods=["GET", "POST"])
def reclamar():
    cuenta = current_account()
    if not cuenta:
        return redirect(url_for("cuenta.ingresar"))
    if request.method == "GET":
        return render_template("vinculo_paciente.html", cuenta=cuenta)
    if response := limited("patient-visit-link", 16, 300):
        return render_template("vinculo_paciente.html", cuenta=cuenta, error="Espera unos minutos antes de volver a intentar."), 429, response[2]
    raw = request.form.get("clave", "")
    value = re.sub(r"[\s-]", "", raw.upper()) if len(raw) <= 80 else ""
    if re.fullmatch(r"DGV[A-Z2-7]{32}", value):
        digest = fingerprint("patient-visit-link:" + value[3:])
        # La revisión ya autenticada y el consumo del secreto convergen en una
        # actualización condicional; dos solicitantes no pueden recibir la misma cita.
        item = db.session.scalar(select(VinculoCita.appointment_id).where(VinculoCita.hash_token == digest))
        if item:
            result = db.session.execute(update(VinculoCita).where(
                VinculoCita.appointment_id == item, VinculoCita.hash_token == digest,
                VinculoCita.space_id.is_(None), VinculoCita.vence > clinic.utcnow(),
            ).values(space_id=cuenta.space_id, hash_token=None, vence=None))
            if result.rowcount == 1:
                cita = db.session.get(clinic.Appointment, item)
                clinic.audit("appointment.link.claim", "web:" + cuenta.space_id, cita.code)
                db.session.commit()
                flash("La cita quedó vinculada a tu cuenta.", "success")
                return redirect(url_for("paciente.mis_citas"), 303)
    db.session.rollback()
    return render_template("vinculo_paciente.html", cuenta=cuenta,
                           error="La clave no está disponible. Revísala o solicita otra a recepción."), 400
