"""Cuentas de pacientes sobre los espacios privados y sesiones revocables del portal."""
import base64
import hmac
import re
import secrets

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from conversation import utc
from datos_cita import valida_celular, valida_correo
from extensions import db
from portal import PortalSession, PortalSpace, create_space, current_space, grant, limited, rotate_guest_key, unlink
from privacy import fingerprint, open_text, seal

bp = Blueprint("cuenta", __name__, url_prefix="/pacientes/cuenta")
DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))


class PatientAccount(db.Model):
    __tablename__ = "patient_account"
    space_id = db.Column(db.String(32), db.ForeignKey("portal_space.id"), primary_key=True)
    email_index = db.Column(db.String(64), nullable=False, unique=True)
    email_cipher = db.Column(db.Text, nullable=False)
    name_cipher = db.Column(db.Text, nullable=False)
    mobile_cipher = db.Column(db.Text, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    recovery_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utc)

    @property
    def nombre(self):
        return open_text(self.name_cipher)

    @property
    def correo(self):
        return open_text(self.email_cipher)

    @property
    def celular(self):
        return open_text(self.mobile_cipher)


def current_account():
    space = current_space()
    return db.session.get(PatientAccount, space.id) if space else None


def email_index(email):
    return fingerprint("patient-email:" + email.casefold())


def contact_from_form():
    name = " ".join(request.form.get("nombre", "").split())
    if not 2 <= len(name) <= 80 or not any(ch.isalpha() for ch in name) or not all(
            ch.isalpha() or ch in " .’'-" for ch in name):
        raise ValueError("Escribe tu nombre y apellido con un máximo de 80 caracteres.")
    return name, valida_correo(request.form.get("correo")), valida_celular(request.form.get("celular"))


def set_contact(account, name, email, mobile):
    account.name_cipher = seal(name)
    account.email_cipher = seal(email)
    account.email_index = email_index(email)
    account.mobile_cipher = seal(mobile)


def new_password():
    value = request.form.get("password", "")
    if not 12 <= len(value) <= 200:
        raise ValueError("La contraseña debe tener entre 12 y 200 caracteres.")
    if value != request.form.get("confirmar"):
        raise ValueError("Las dos contraseñas deben coincidir.")
    return generate_password_hash(value)


def same_password(account, field):
    supplied = request.form.get(field, "")
    return len(supplied) <= 200 and check_password_hash(account.password_hash if account else DUMMY_PASSWORD_HASH, supplied)


def from_email():
    email = request.form.get("correo", "").strip()
    try:
        email = valida_correo(email)
    except ValueError:
        return None
    return db.session.scalar(select(PatientAccount).where(PatientAccount.email_index == email_index(email))
                             .with_for_update().execution_options(populate_existing=True))


def revoke_sessions(space_id):
    PortalSession.query.filter_by(space_id=space_id).delete(synchronize_session=False)

def grant_patient(space):
    grant(space)
    # Las credenciales del consultorio y las del paciente tienen ámbitos distintos.
    session.pop("uid", None)
    session.pop("rev", None)


def auth_page(mode, error=None, status=200):
    return render_template("cuenta_auth.html", modo=mode, error=error, cuenta=None), status


def destino_del_paciente():
    destinos = {"citas": "paciente.mis_citas", "pagos": "pagos.mis_pagos"}
    return url_for(destinos.get(request.args.get("seccion"), "paciente.inicio"))


def limit_auth(mode, count, seconds):
    response = limited("patient-account:" + mode, count, seconds)
    if response:
        page, status = auth_page(mode, "Demasiados intentos. Espera unos minutos antes de volver a intentar.", 429)
        return page, status, response[2]
    return None


@bp.route("/registro", methods=["GET", "POST"])
def registro():
    if current_account():
        return redirect(destino_del_paciente())
    if request.method == "GET":
        return auth_page("registro")
    if restricted := limit_auth("registro", 12, 3600):
        return restricted
    try:
        name, email, mobile = contact_from_form()
        password_hash = new_password()
        space = current_space()
        if space:
            # Serializa con la recuperación de invitado y otras conversiones concurrentes.
            space = db.session.scalar(select(PortalSpace).where(PortalSpace.id == space.id).with_for_update())
            if db.session.get(PatientAccount, space.id) or current_space() is None:
                raise ValueError("Este espacio cambió de sesión. Vuelve a ingresar.")
            revoke_sessions(space.id)
            rotate_guest_key(space)
        else:
            space = create_space()
        account = PatientAccount(space_id=space.id, password_hash=password_hash)
        set_contact(account, name, email, mobile)
        db.session.add(account)
        db.session.flush()
        grant_patient(space)
    except IntegrityError:
        db.session.rollback()
        return auth_page("registro", "No se pudo crear la cuenta con esos datos. Si ya tienes cuenta, inicia sesión.", 409)
    except ValueError as exc:
        db.session.rollback()
        return auth_page("registro", str(exc), 400)
    flash("Tu cuenta de paciente está lista.", "success")
    return redirect(destino_del_paciente(), 303)


@bp.route("/ingresar", methods=["GET", "POST"])
def ingresar():
    if current_account():
        return redirect(destino_del_paciente())
    if request.method == "GET":
        return auth_page("ingresar")
    if restricted := limit_auth("ingresar", 12, 300):
        return restricted
    account = from_email()
    if not same_password(account, "password") or not account:
        return auth_page("ingresar", "Revisa tu correo y contraseña e inténtalo otra vez.", 401)
    grant_patient(db.session.get(PortalSpace, account.space_id))
    return redirect(destino_del_paciente(), 303)


@bp.post("/salir")
def salir():
    unlink()
    db.session.commit()
    return redirect(url_for("portal.home"), 303)


@bp.route("/perfil", methods=["GET", "POST"])
def perfil():
    cuenta = current_account()
    if not cuenta:
        return redirect(url_for("cuenta.ingresar"))
    if request.method == "GET":
        return render_template("cuenta_perfil.html", cuenta=cuenta)
    if response := limited("patient-account:perfil", 18, 300):
        return render_template("cuenta_perfil.html", cuenta=cuenta, error="Espera unos minutos antes de volver a intentarlo."), 429, response[2]
    space_id = cuenta.space_id
    cuenta = db.session.scalar(select(PatientAccount).where(PatientAccount.space_id == space_id)
                               .with_for_update().execution_options(populate_existing=True))
    if not same_password(cuenta, "password_actual"):
        return render_template("cuenta_perfil.html", cuenta=cuenta, error="Revisa tu contraseña actual."), 403
    accion = request.form.get("accion")
    try:
        if accion == "contacto":
            set_contact(cuenta, *contact_from_form())
            db.session.commit()
            flash("Guardamos tus datos de contacto.", "success")
        elif accion == "password":
            cuenta.password_hash = new_password()
            cuenta.recovery_hash = None
            revoke_sessions(space_id)
            grant_patient(db.session.get(PortalSpace, space_id))
            flash("Contraseña actualizada. Se cerraron las otras sesiones. Puedes generar una nueva clave de recuperación.", "success")
        elif accion == "clave":
            chars = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
            cuenta.recovery_hash = fingerprint("patient-recovery:" + chars)
            db.session.commit()
            display = "DGR-" + "-".join(chars[i:i+4] for i in range(0, len(chars), 4))
            return render_template("cuenta_perfil.html", cuenta=cuenta, recovery_code=display)
        else:
            raise ValueError("Elige qué dato quieres actualizar.")
    except IntegrityError:
        db.session.rollback()
        return render_template("cuenta_perfil.html", cuenta=cuenta, error="Ese correo no está disponible."), 409
    except ValueError as exc:
        db.session.rollback()
        return render_template("cuenta_perfil.html", cuenta=cuenta, error=str(exc)), 400
    return redirect(url_for("cuenta.perfil"), 303)


@bp.route("/recuperar", methods=["GET", "POST"])
def recuperar():
    if current_account():
        return redirect(url_for("cuenta.perfil"))
    if request.method == "GET":
        return auth_page("recuperar")
    if restricted := limit_auth("recuperar", 10, 300):
        return restricted
    key = re.sub(r"[\s-]", "", request.form.get("clave", "")[:80].upper())
    account = from_email()
    if not (re.fullmatch(r"DGR[A-Z2-7]{32}", key) and account and account.recovery_hash and
            hmac.compare_digest(account.recovery_hash, fingerprint("patient-recovery:" + key[3:]))):
        return auth_page("recuperar", "Revisa el correo y la clave personal de recuperación.", 403)
    try:
        account.password_hash = new_password()
    except ValueError as exc:
        return auth_page("recuperar", str(exc), 400)
    account.recovery_hash = None
    revoke_sessions(account.space_id)
    db.session.commit()
    flash("Contraseña actualizada. Ya puedes ingresar con ella.", "success")
    return redirect(url_for("cuenta.ingresar"), 303)
