"""Datos de contacto facilitados para una cita concreta."""

import re

from extensions import db
from privacy import open_text, seal

DOMINIO_ETIQUETA = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
CORREO_LOCAL = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*")


def valida_correo(raw):
    mensaje = "Escribe un correo electrónico válido, por ejemplo nombre@correo.com."
    correo = raw.strip() if isinstance(raw, str) else ""
    if correo.count("@") != 1 or len(correo) > 254:
        raise ValueError(mensaje)
    local, dominio = correo.rsplit("@", 1)
    if len(local) > 64 or not CORREO_LOCAL.fullmatch(local):
        raise ValueError(mensaje)
    try:
        dominio = dominio.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError(mensaje) from None
    etiquetas = dominio.split(".")
    correo = f"{local}@{dominio}"
    if (len(correo) > 254 or len(etiquetas) < 2 or etiquetas[-1].isdigit()
            or not all(DOMINIO_ETIQUETA.fullmatch(etiqueta) for etiqueta in etiquetas)):
        raise ValueError(mensaje)
    return correo


def valida_celular(raw):
    mensaje = "Escribe un celular colombiano de 10 dígitos que empiece por 3, o incluye + y el indicativo de tu país."
    celular = raw.strip() if isinstance(raw, str) else ""
    if len(celular) > 50 or not re.fullmatch(r"\+?[0-9 ()\-.]+", celular):
        raise ValueError(mensaje)
    digitos = re.sub(r"[ ()\-.]", "", celular)
    if digitos.startswith("00"):
        digitos = "+" + digitos[2:]
    elif re.fullmatch(r"3[0-9]{9}", digitos):
        digitos = "+57" + digitos
    elif re.fullmatch(r"573[0-9]{9}", digitos):
        digitos = "+" + digitos
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", digitos):
        raise ValueError(mensaje)
    if digitos.startswith("+57") and not re.fullmatch(r"\+573[0-9]{9}", digitos):
        raise ValueError(mensaje)
    return digitos


class AppointmentContact(db.Model):
    __tablename__ = "appointment_contact"

    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id", ondelete="CASCADE"), primary_key=True)
    email_cipher = db.Column(db.Text, nullable=False)
    cellphone_cipher = db.Column(db.Text, nullable=False)

    @property
    def correo(self):
        return open_text(self.email_cipher)

    @property
    def celular(self):
        return open_text(self.cellphone_cipher)


def contacto_de(appointment):
    return db.session.get(AppointmentContact, appointment.id)


def guardar_contacto(appointment, correo, celular):
    """Guarda los datos junto con la nueva cita en la transacción del llamador."""
    correo = valida_correo(correo)
    celular = valida_celular(celular)
    if appointment.id is None:
        db.session.flush()
    existente = contacto_de(appointment)
    if existente is not None:
        if (existente.correo, existente.celular) != (correo, celular):
            raise ValueError("Esta cita ya tiene datos de contacto registrados.")
        return existente
    contacto = AppointmentContact(
        appointment_id=appointment.id, email_cipher=seal(correo), cellphone_cipher=seal(celular),
    )
    db.session.add(contacto)
    db.session.flush()
    from appointment_email import enqueue_confirmation
    enqueue_confirmation(appointment)
    return contacto
