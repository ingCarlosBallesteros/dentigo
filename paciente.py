"""Agenda personal, historial y preferencias para pacientes con cuenta."""
from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

import clinic
from cuenta_paciente import current_account
from extensions import db
from vinculos_paciente import condicion_propiedad

bp = Blueprint("paciente", __name__, url_prefix="/pacientes")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")
DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
FILTROS = {"proximas": "Próximas", "anteriores": "Anteriores", "canceladas": "Canceladas"}


@bp.app_template_filter("fecha_paciente")
def fecha_paciente(value):
    return f"{DIAS[value.weekday()]} {value.day} de {MESES[value.month - 1]} de {value.year}"


def citas_de(cuenta):
    return (clinic.Appointment.query.join(clinic.Patient).filter(condicion_propiedad("web:" + cuenta.space_id))
            .options(joinedload(clinic.Appointment.service), joinedload(clinic.Appointment.professional)))


def puede_modificar(cita, horas, ahora):
    return horas is not None and cita.status == "confirmed" and cita.start_at > ahora and cita.start_at >= ahora + timedelta(hours=horas)


@bp.get("/mi-panel")
def inicio():
    cuenta = current_account()
    if not cuenta:
        return redirect(url_for("cuenta.ingresar"))
    ahora = clinic.utcnow()
    agenda = citas_de(cuenta)
    proxima = (agenda.filter(clinic.Appointment.status == "confirmed", clinic.Appointment.start_at > ahora)
               .order_by(clinic.Appointment.start_at, clinic.Appointment.id).first())
    recientes = (agenda.filter(or_(clinic.Appointment.start_at <= ahora, clinic.Appointment.status == "cancelled"))
                 .order_by(clinic.Appointment.start_at.desc(), clinic.Appointment.id.desc()).limit(3).all())
    paciente = clinic.Patient.query.filter_by(phone_hash=clinic._hash("web:" + cuenta.space_id)).one_or_none()
    return render_template("paciente_inicio.html", cuenta=cuenta, proxima=proxima, recientes=recientes,
                           recordatorios=bool(paciente and paciente.opt_in), clinica=clinic.settings(),
                           ahora=ahora, puede_modificar=puede_modificar)


@bp.get("/mis-citas")
def mis_citas():
    cuenta = current_account()
    if not cuenta:
        return redirect(url_for("cuenta.ingresar", seccion="citas"))
    filtro = request.args.get("estado", "proximas")
    pagina = request.args.get("pagina", "1")
    if filtro not in FILTROS or not pagina.isascii() or not pagina.isdecimal() or len(pagina) > 6 or int(pagina) < 1:
        abort(400)
    ahora = clinic.utcnow()
    agenda = citas_de(cuenta)
    if filtro == "canceladas":
        agenda = agenda.filter(clinic.Appointment.status == "cancelled")
    elif filtro == "anteriores":
        agenda = agenda.filter(clinic.Appointment.status == "confirmed", clinic.Appointment.start_at <= ahora)
    else:
        agenda = agenda.filter(clinic.Appointment.status == "confirmed", clinic.Appointment.start_at > ahora)
    orden = clinic.Appointment.start_at.asc() if filtro == "proximas" else clinic.Appointment.start_at.desc()
    citas = agenda.order_by(orden, clinic.Appointment.id).paginate(page=int(pagina), per_page=10, error_out=False)
    if citas.page > 1 and not citas.items:
        abort(404)
    return render_template("paciente_citas.html", cuenta=cuenta, citas=citas, filtros=FILTROS, filtro=filtro,
                           clinica=clinic.settings(), ahora=ahora, puede_modificar=puede_modificar)


@bp.post("/mi-panel/recordatorios")
def recordatorios():
    cuenta = current_account()
    if not cuenta:
        return redirect(url_for("cuenta.ingresar"))
    eleccion = request.form.get("recibir")
    if eleccion not in {"si", "no"}:
        abort(400)
    clinic.set_preference("web:" + cuenta.space_id, eleccion == "si")
    db.session.commit()
    flash("Activaste los recordatorios en tu chat." if eleccion == "si" else "Desactivaste los recordatorios en tu chat.", "success")
    return redirect(url_for("paciente.inicio") + "#recordatorios", code=303)
