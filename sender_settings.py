"""Configuración privada del correo de confirmación, exclusiva del administrador."""
import os
import re

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

import clinic
from auth import admin_required
from datos_cita import valida_correo
from extensions import db
from privacy import open_text, seal

bp = Blueprint("senders", __name__)


class SenderSetting(db.Model):
    __tablename__ = "booking_sender_setting"
    key = db.Column(db.String(64), primary_key=True)
    value_cipher = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=clinic.utcnow)


def get_setting(key, default=""):
    """Nunca devuelve secretos al navegador; los adaptadores leen dentro del servidor."""
    entry = db.session.get(SenderSetting, key, populate_existing=True)
    if entry is not None:
        return open_text(entry.value_cipher)
    return current_app.config.get(key, os.getenv(key, default))


def put_setting(key, value):
    entry = db.session.get(SenderSetting, key)
    if entry is None:
        entry = SenderSetting(key=key)
        db.session.add(entry)
    entry.value_cipher = seal(value)
    entry.updated_at = clinic.utcnow()


def public_values():
    return {"BOOKING_SMTP_FROM": get_setting("BOOKING_SMTP_FROM") or "carlos980316@gmail.com"}


@bp.route("/configuracion/verificacion", methods=["GET", "POST"])
@admin_required
def settings():
    error = None
    if request.method == "POST":
        try:
            clinic.lock_rules()
            kind = request.form.get("channel")
            if kind == "email":
                sender = valida_correo(request.form.get("email")).lower()
                if not sender.endswith("@gmail.com"):
                    raise ValueError("Esta conexión utiliza Gmail. Escribe la cuenta de Gmail remitente.")
                password = request.form.get("app_password", "").replace(" ", "")
                if password and not re.fullmatch(r"[A-Za-z0-9]{16}", password):
                    raise ValueError("La contraseña de aplicación de Google debe tener 16 caracteres.")
                previous = str(get_setting("BOOKING_SMTP_USERNAME") or "").lower()
                if not password and (previous != sender or not get_setting("BOOKING_SMTP_PASSWORD")):
                    raise ValueError("Introduce la contraseña de aplicación de esta cuenta de Gmail.")
                values = {"BOOKING_SMTP_HOST": "smtp.gmail.com", "BOOKING_SMTP_PORT": "465",
                          "BOOKING_SMTP_SECURITY": "ssl", "BOOKING_SMTP_USERNAME": sender,
                          "BOOKING_SMTP_FROM": sender}
                if password:
                    values["BOOKING_SMTP_PASSWORD"] = password
            else:
                raise ValueError("La confirmación de citas se configura únicamente por correo electrónico.")
            for key, value in values.items():
                put_setting(key, value)
            clinic.audit("booking.sender.configure", f"staff:{g.user.id}", kind)
            db.session.commit()
            flash("Conexión de correo guardada. La cita se confirma con el código enviado al paciente.", "success")
            return redirect(url_for("senders.settings"))
        except ValueError as exc:
            db.session.rollback()
            error = str(exc)
    return render_template("sender_settings.html", active="operacion", values=public_values(), error=error,
                           smtp_secret=bool(get_setting("BOOKING_SMTP_PASSWORD"))), 422 if error else 200
