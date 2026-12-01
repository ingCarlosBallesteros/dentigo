"""Correo transaccional de una cita ya reservada.

La cola se crea en la misma transacción que la cita y su contacto. El worker
confirma la reclamación antes de conectar con SMTP. Una respuesta de entrega
ambigua nunca se reintenta automáticamente para no duplicar recordatorios.
"""
from datetime import timedelta
import secrets
import smtplib
import ssl

from flask import current_app
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from clinic import Appointment, utcnow
from datos_cita import contacto_de, valida_correo
from extensions import db

MAX_ATTEMPTS = 3


class AppointmentEmail(db.Model):
    __tablename__ = "appointment_email"

    id = db.Column(db.String(32), primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id", ondelete="CASCADE"),
                               nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default="queued")
    attempts = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    retry_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    claimed_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    error_code = db.Column(db.String(48))
    __table_args__ = (db.Index("ix_appointment_email_due", "status", "retry_at"),)


def enqueue_confirmation(appointment):
    """Sin commits ni tráfico externo; participar en la transacción de reserva."""
    if (appointment.status != "confirmed" or appointment.start_at <= utcnow()
            or appointment.patient.channel == "sim"):
        return None
    if contacto_de(appointment) is None:
        raise ValueError("La cita necesita un correo de contacto antes de preparar su confirmación.")
    now = utcnow()
    values = dict(id=secrets.token_hex(16), appointment_id=appointment.id, status="queued",
                  attempts=0, created_at=now, retry_at=now)
    dialect = db.session.get_bind().dialect.name
    if dialect == "mysql":
        stmt = mysql_insert(AppointmentEmail).values(**values)
        db.session.execute(stmt.on_duplicate_key_update(appointment_id=stmt.inserted.appointment_id))
    elif dialect == "sqlite":
        db.session.execute(sqlite_insert(AppointmentEmail).values(**values).on_conflict_do_nothing())
    else:
        raise RuntimeError("La cola de confirmación requiere MySQL.")
    return db.session.scalar(select(AppointmentEmail).where(AppointmentEmail.appointment_id == appointment.id))


def _smtp_config():
    from sender_settings import get_setting
    def value(name, default=""):
        return str(get_setting("BOOKING_SMTP_" + name, default) or default).strip()
    security = value("SECURITY", "ssl")
    config = {"host": value("HOST"), "security": security, "username": value("USERNAME"),
              "password": value("PASSWORD"), "sender": valida_correo(value("FROM")),
              "port": int(value("PORT", "465" if security == "ssl" else "587"))}
    if (not all(config[key] for key in ("host", "username", "password"))
            or security not in {"ssl", "starttls"} or not 1 <= config["port"] <= 65535):
        raise ValueError("Conexión de correo incompleta.")
    return config


def _rejected(code):
    return "queued" if 400 <= int(code) < 500 else "failed"


def _send_message(message, config):
    """Usa sólo datos en memoria; los errores contienen códigos, nunca contactos."""
    client, sending = None, False
    try:
        context = ssl.create_default_context()
        constructor = smtplib.SMTP_SSL if config["security"] == "ssl" else smtplib.SMTP
        kwargs = {"host": config["host"], "port": config["port"], "timeout": 15}
        if config["security"] == "ssl":
            kwargs["context"] = context
        client = constructor(**kwargs)
        if config["security"] == "starttls":
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        client.login(config["username"], config["password"])
        sending = True
        refused = client.send_message(message)
        return ("failed", "recipient_rejected") if refused else ("accepted", None)
    except smtplib.SMTPAuthenticationError:
        return "failed", "smtp_authentication_failed"
    except smtplib.SMTPRecipientsRefused as exc:
        transient = bool(exc.recipients) and all(400 <= code < 500 for code, _ in exc.recipients.values())
        return ("queued" if transient else "failed"), "smtp_recipient_rejected"
    except (smtplib.SMTPDataError, smtplib.SMTPSenderRefused, smtplib.SMTPConnectError) as exc:
        return _rejected(exc.smtp_code), "smtp_rejected"
    except smtplib.SMTPNotSupportedError:
        return "failed", "smtp_security_required"
    except (smtplib.SMTPException, OSError):
        return ("uncertain", "network_ambiguous") if sending else ("queued", "connection_unavailable")
    finally:
        if client is not None:
            # Una caída al cerrar no altera el 250 de aceptación ya recibido.
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                try:
                    client.close()
                except (smtplib.SMTPException, OSError):
                    pass


def deliver_one():
    now = utcnow()
    row = db.session.scalar(select(AppointmentEmail).where(
        AppointmentEmail.status == "queued", AppointmentEmail.retry_at <= now
    ).order_by(AppointmentEmail.created_at, AppointmentEmail.id).limit(1)
        .with_for_update(skip_locked=True).execution_options(populate_existing=True))
    if row is None:
        db.session.commit()
        return False
    appointment = db.session.scalar(select(Appointment).where(Appointment.id == row.appointment_id)
        .with_for_update().execution_options(populate_existing=True))
    contact = contacto_de(appointment) if appointment else None
    if (not appointment or not contact or appointment.status != "confirmed"
            or appointment.start_at <= now or appointment.patient.channel == "sim"):
        row.status, row.error_code, row.completed_at = "cancelled", "appointment_unavailable", now
        db.session.commit()
        return True
    from sender_settings import get_setting
    if get_setting("BOOKING_VERIFICATION_MODE", "live") == "simulation":
        row.status = "simulated" if current_app.testing else "failed"
        row.error_code, row.completed_at = "simulation_mode", now
        db.session.commit()
        return True
    try:
        from appointment_email_content import build_message
        config = _smtp_config()
        message = build_message(appointment, valida_correo(contact.correo), config["sender"],
                                "<" + row.id + "@dentigo.online>")
    except (ValueError, TypeError):
        row.status, row.error_code, row.completed_at = "failed", "configuration_required", now
        db.session.commit()
        return True
    row.status, row.claimed_at = "sending", now
    row.attempts += 1
    delivery_id = row.id
    db.session.commit()
    # Ni la plantilla ni el transporte leen la BD a partir de este punto.
    try:
        status, error = _send_message(message, config)
    except Exception:
        # Conservador ante un fallo inesperado después de reclamar la entrega.
        status, error = "uncertain", "delivery_interrupted"
    row = db.session.scalar(select(AppointmentEmail).where(AppointmentEmail.id == delivery_id)
        .with_for_update().execution_options(populate_existing=True))
    if row is not None and row.status == "sending":
        row.status, row.error_code = status, error
        if status == "queued":
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
            else:
                row.retry_at = utcnow() + timedelta(seconds=30 * 2 ** (row.attempts - 1))
        if row.status != "queued":
            row.completed_at = utcnow()
    db.session.commit()
    return True


def work_once(limit=10):
    """Reanuda entregas seguras; nunca vuelve a enviar una entrega ambigua."""
    now = utcnow()
    stale = db.session.scalars(select(AppointmentEmail).where(
        AppointmentEmail.status == "sending",
        AppointmentEmail.claimed_at < now - timedelta(minutes=5)
    ).limit(50).with_for_update(skip_locked=True)).all()
    for row in stale:
        row.status, row.error_code, row.completed_at = "uncertain", "interrupted", now
    db.session.commit()
    count = 0
    for _ in range(limit):
        if not deliver_one():
            break
        count += 1
    return count
