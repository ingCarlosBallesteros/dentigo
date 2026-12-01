"""Confirmación del correo antes de reservar, con entrega duradera.

Las funciones públicas de verificación participan en la transacción del llamador.
Sólo work_once confirma sus propias transacciones. Los códigos nunca se escriben
en registros ni respuestas públicas; el modo simulado sólo existe bajo TESTING.
"""
from datetime import datetime, timedelta, timezone
import hmac
import json
import re
import secrets
import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from datos_cita import valida_celular, valida_correo
from extensions import db
from privacy import fingerprint, open_text, seal

CHANNELS = ("email",)
TTL = 600
COOLDOWN = 60
MAX_ATTEMPTS = 5


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class VerificationError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


class BookingChallenge(db.Model):
    __tablename__ = "booking_challenge"
    id = db.Column(db.String(32), primary_key=True)
    owner_hash = db.Column(db.String(64), nullable=False, index=True)
    binding_hash = db.Column(db.String(64), nullable=False)
    email_cipher = db.Column(db.Text, nullable=False)
    cellphone_cipher = db.Column(db.Text, nullable=False)
    simulated = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    consumed_at = db.Column(db.DateTime)
    cancelled_at = db.Column(db.DateTime)


class BookingCode(db.Model):
    __tablename__ = "booking_code"
    challenge_id = db.Column(db.String(32), db.ForeignKey("booking_challenge.id"), primary_key=True)
    channel = db.Column(db.String(10), primary_key=True)
    code_hash = db.Column(db.String(64), nullable=False)
    generation = db.Column(db.Integer, nullable=False, default=1)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    verified_at = db.Column(db.DateTime)
    sent_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    delivery_status = db.Column(db.String(20), nullable=False, default="queued")


class BookingDelivery(db.Model):
    __tablename__ = "booking_delivery"
    id = db.Column(db.String(32), primary_key=True)
    challenge_id = db.Column(db.String(32), db.ForeignKey("booking_challenge.id"), nullable=False, index=True)
    channel = db.Column(db.String(10), nullable=False)
    generation = db.Column(db.Integer, nullable=False)
    recipient_cipher = db.Column(db.Text, nullable=False)
    code_cipher = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="queued", index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    retry_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    claimed_at = db.Column(db.DateTime)
    provider_id = db.Column(db.String(255))
    error_code = db.Column(db.String(48))


class BookingRate(db.Model):
    __tablename__ = "booking_verification_rate"
    key = db.Column(db.String(64), primary_key=True)
    count = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)


def _config(name, default=""):
    # El panel guarda secretos cifrados; las variables siguen siendo el respaldo.
    try:
        from sender_settings import get_setting
    except ImportError:
        value = current_app.config.get(name, default)
    else:
        value = get_setting(name, default)
    return str(value or default).strip()


def _simulation():
    mode = _config("BOOKING_VERIFICATION_MODE", "live")
    if mode == "simulation":
        if not current_app.testing:
            raise VerificationError("unsafe_mode", "La confirmación requiere un correo de envío real.")
        return True
    if mode != "live":
        raise VerificationError("invalid_mode", "La confirmación del correo no está configurada.")
    return False


def configuration_status():
    """Estado sin direcciones, claves ni secretos, apto para el panel administrativo."""
    if _simulation():
        return {"ready": True, "simulation": True, "email": True, "whatsapp": False}
    smtp_mode = _config("BOOKING_SMTP_SECURITY", "ssl")
    email = bool(_config("BOOKING_SMTP_HOST") and _config("BOOKING_SMTP_FROM")
                 and _config("BOOKING_SMTP_USERNAME") and _config("BOOKING_SMTP_PASSWORD")
                 and smtp_mode in {"ssl", "starttls"})
    return {"ready": email, "simulation": False, "email": email, "whatsapp": False}


def _ready():
    status = configuration_status()
    if not status["ready"]:
        raise VerificationError("delivery_unavailable", "El envío del código por correo aún no está disponible. La cita no se ha reservado. Inténtalo más tarde o contacta al consultorio.")
    return status["simulation"]


def _owner(owner):
    if not isinstance(owner, str) or not 1 <= len(owner) <= 512:
        raise VerificationError("invalid_owner", "No se pudo identificar esta solicitud. Inicia de nuevo.")
    return fingerprint("booking-owner:" + owner)


def _binding(binding, email, cellphone):
    try:
        value = json.dumps([binding, email, cellphone], ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False)
    except (ValueError, TypeError):
        raise VerificationError("invalid_binding", "No se pudo validar el resumen de la cita.") from None
    if len(value) > 10000:
        raise VerificationError("invalid_binding", "El resumen de la cita es demasiado largo.")
    return fingerprint("booking-intent:" + value)


def _code_digest(challenge_id, channel, generation, code):
    return fingerprint(f"booking-code:{challenge_id}:{channel}:{generation}:{code}")


def _new_code(channel, simulation):
    if simulation:
        default = "123456"
        code = _config("BOOKING_SIM_" + channel.upper() + "_CODE", default)
        if not re.fullmatch(r"[0-9]{6}", code):
            raise VerificationError("invalid_simulation", "El código de prueba debe tener seis dígitos.")
        return code
    return f"{secrets.randbelow(1_000_000):06d}"


def _rate_locks(owner_hash, destinations):
    now = utcnow()
    hour = now.replace(minute=0, second=0, microsecond=0)
    day = hour.replace(hour=0)
    specifications = []
    for kind, value in [("owner", owner_hash), *destinations]:
        for period, start, limit, duration in (("hour", hour, 5, timedelta(hours=1)), ("day", day, 20, timedelta(days=1))):
            key = fingerprint(f"booking-rate:{kind}:{value}:{period}:{start.isoformat()}")
            specifications.append((key, limit, start + duration))
    locked = []
    for key, limit, expiry in sorted(set(specifications)):
        values = {"key": key, "count": 0, "expires_at": expiry}
        dialect = db.session.get_bind().dialect.name
        if dialect == "mysql":
            stmt = mysql_insert(BookingRate).values(**values)
            db.session.execute(stmt.on_duplicate_key_update(key=stmt.inserted.key))
        elif dialect == "sqlite":
            db.session.execute(sqlite_insert(BookingRate).values(**values).on_conflict_do_nothing())
        else:
            raise VerificationError("unsupported_database", "No se pudo preparar la verificación.")
        row = db.session.scalar(select(BookingRate).where(BookingRate.key == key).with_for_update().execution_options(populate_existing=True))
        locked.append((row, limit))
    return locked


def _charge_rates(locked):
    if any(row.count >= limit for row, limit in locked):
        raise VerificationError("rate_limited", "Se alcanzó el límite de envíos. Espera una hora antes de solicitar otro código.")
    for row, _ in locked:
        row.count += 1


def _load(owner, challenge_id, *, lock=False):
    if not isinstance(challenge_id, str) or not re.fullmatch(r"[0-9a-f]{32}", challenge_id):
        raise VerificationError("not_found", "La solicitud de confirmación no existe. Inicia de nuevo.")
    statement = select(BookingChallenge).where(BookingChallenge.id == challenge_id, BookingChallenge.owner_hash == _owner(owner))
    if lock:
        statement = statement.with_for_update()
    row = db.session.scalar(statement.execution_options(populate_existing=True))
    if not row:
        raise VerificationError("not_found", "La solicitud de confirmación no existe. Inicia de nuevo.")
    return row


def _channels(challenge_id, lock=False):
    stmt = select(BookingCode).where(BookingCode.challenge_id == challenge_id, BookingCode.channel.in_(CHANNELS)).order_by(BookingCode.channel)
    if lock:
        stmt = stmt.with_for_update()
    return {r.channel: r for r in db.session.scalars(stmt.execution_options(populate_existing=True))}


def _active(challenge):
    if challenge.consumed_at:
        raise VerificationError("consumed", "Esta verificación ya se utilizó para una cita.")
    if challenge.cancelled_at or challenge.expires_at <= utcnow():
        raise VerificationError("expired", "El código venció. Vuelve a solicitar la confirmación de tu cita.")
    if challenge.simulated and not _simulation():
        raise VerificationError("invalid_mode", "Esta solicitud de prueba no permite reservar una cita real.")


def _masked(channel, value):
    if channel == "whatsapp":
        return "+" + "•" * max(0, len(value) - 5) + value[-4:]
    local, domain = value.rsplit("@", 1)
    return local[0] + "•••@" + domain


def _status(challenge, codes=None):
    codes = codes or _channels(challenge.id)
    now = utcnow()
    state = "pending"
    if challenge.consumed_at:
        state = "consumed"
    elif challenge.cancelled_at or challenge.expires_at <= now:
        state = "expired"
    elif any(r.attempts >= MAX_ATTEMPTS and not r.verified_at for r in codes.values()):
        state = "locked"
    elif all(codes.get(channel) and codes[channel].verified_at for channel in CHANNELS):
        state = "verified"
    result = {"id": challenge.id, "status": state, "simulation": challenge.simulated,
              "expires_in": max(0, int((challenge.expires_at - now).total_seconds()))}
    for channel in CHANNELS:
        row = codes[channel]
        destination = open_text(challenge.email_cipher if channel == "email" else challenge.cellphone_cipher)
        value = {"status": "verified" if row.verified_at else row.delivery_status,
                 "verified": bool(row.verified_at), "destination": _masked(channel, destination),
                 "retry_after": max(0, int((row.sent_at + timedelta(seconds=COOLDOWN) - now).total_seconds()) + 1)}
        if challenge.simulated and current_app.testing and _simulation():
            value["simulation_code"] = _new_code(channel, True)
        result[channel] = value
    return result


def _enqueue(challenge, row, destination):
    code = _new_code(row.channel, challenge.simulated)
    row.code_hash = _code_digest(challenge.id, row.channel, row.generation, code)
    row.sent_at = utcnow()
    row.delivery_status = "simulated" if challenge.simulated else "queued"
    if not challenge.simulated:
        db.session.add(BookingDelivery(id=secrets.token_hex(16), challenge_id=challenge.id,
            channel=row.channel, generation=row.generation, recipient_cipher=seal(destination),
            code_cipher=seal(code), expires_at=challenge.expires_at))


def start_challenge(owner, binding, email, cellphone):
    simulation = _ready()
    email, cellphone = valida_correo(email), valida_celular(cellphone)
    owner_hash = _owner(owner)
    binding_hash = _binding(binding, email, cellphone)
    # Serializa inicios y reenvíos concurrentes sobre los mismos destinatarios.
    rates = _rate_locks(owner_hash, [("email", email.casefold())])
    previous = db.session.scalars(select(BookingChallenge).where(
        BookingChallenge.owner_hash == owner_hash, BookingChallenge.consumed_at.is_(None),
        BookingChallenge.cancelled_at.is_(None), BookingChallenge.expires_at > utcnow()
    ).order_by(BookingChallenge.id).with_for_update()).all()
    for old in previous:
        if (old.binding_hash == binding_hash and old.simulated == simulation
                and old.expires_at > utcnow() + timedelta(seconds=COOLDOWN)):
            # No correo se vuelve a enviar por repetir un POST de la misma intención.
            return _status(old)
    _charge_rates(rates)
    for old in previous:
        old.cancelled_at = utcnow()
    challenge = BookingChallenge(id=secrets.token_hex(16), owner_hash=owner_hash,
        binding_hash=binding_hash, email_cipher=seal(email), cellphone_cipher=seal(cellphone),
        simulated=simulation, expires_at=utcnow() + timedelta(seconds=TTL))
    db.session.add(challenge)
    db.session.flush()
    for channel, destination in (("email", email),):
        row = BookingCode(challenge_id=challenge.id, channel=channel, generation=1, attempts=0, code_hash="")
        db.session.add(row)
        _enqueue(challenge, row, destination)
    db.session.flush()
    return _status(challenge)


def challenge_status(owner, challenge_id):
    return _status(_load(owner, challenge_id))


def verify_channel(owner, challenge_id, channel, code):
    if channel not in CHANNELS:
        raise VerificationError("invalid_channel", "El canal de confirmación no es válido.")
    # Un código correcto puede ir seguido de consume+book en esta transacción.
    import clinic
    clinic.lock_rules()
    challenge = _load(owner, challenge_id, lock=True)
    _active(challenge)
    rows = _channels(challenge.id, lock=True)
    row = rows[channel]
    if row.verified_at:
        return _status(challenge, rows)
    if row.attempts >= MAX_ATTEMPTS:
        result = _status(challenge, rows)
        result.update(error="locked", message="Se agotaron los intentos de este código. Solicita uno nuevo.")
        return result
    if row.delivery_status in {"queued", "sending", "failed"}:
        result = _status(challenge, rows)
        result.update(error="not_sent", message="El código todavía no se ha enviado. Espera un momento o solicita reenviarlo.")
        return result
    normalized = code.strip() if isinstance(code, str) else ""
    row.attempts += 1
    valid = bool(re.fullmatch(r"[0-9]{6}", normalized)) and hmac.compare_digest(
        row.code_hash, _code_digest(challenge.id, channel, row.generation, normalized))
    if valid:
        row.verified_at = utcnow()
    db.session.flush()
    result = _status(challenge, rows)
    if not valid:
        result.update(error="locked" if row.attempts >= MAX_ATTEMPTS else "incorrect_code",
                      message="Se agotaron los intentos de este código. Solicita uno nuevo." if row.attempts >= MAX_ATTEMPTS else "El código no coincide. Revisa los seis dígitos e inténtalo de nuevo.")
    return result


def resend_channel(owner, challenge_id, channel):
    if channel not in CHANNELS:
        raise VerificationError("invalid_channel", "El canal de confirmación no es válido.")
    _ready()
    # Leer sin lock antes de tomar los mismos rate locks que usa start_challenge.
    challenge = _load(owner, challenge_id)
    email, cellphone = open_text(challenge.email_cipher), open_text(challenge.cellphone_cipher)
    destination = email if channel == "email" else cellphone
    rates = _rate_locks(challenge.owner_hash, [(channel, destination.casefold() if channel == "email" else destination)])
    challenge = _load(owner, challenge_id, lock=True)
    _active(challenge)
    row = _channels(challenge.id, lock=True)[channel]
    if row.verified_at:
        raise VerificationError("already_verified", "Este contacto ya fue verificado.")
    if row.sent_at + timedelta(seconds=COOLDOWN) > utcnow():
        raise VerificationError("cooldown", "Espera un minuto entre solicitudes de código.")
    if challenge.expires_at <= utcnow() + timedelta(seconds=COOLDOWN):
        raise VerificationError("expired", "Esta solicitud está por vencer. Inicia de nuevo para recibir otro código.")
    _charge_rates(rates)
    row.generation += 1
    row.attempts = 0
    _enqueue(challenge, row, destination)
    db.session.flush()
    return _status(challenge)


def consume_verified(owner, challenge_id, binding):
    # La reserva toma este mismo cerrojo: se conserva el orden global→challenge.
    import clinic
    clinic.lock_rules()
    challenge = _load(owner, challenge_id, lock=True)
    _active(challenge)
    expected = _binding(binding, open_text(challenge.email_cipher), open_text(challenge.cellphone_cipher))
    if not hmac.compare_digest(challenge.binding_hash, expected):
        raise VerificationError("intent_changed", "Los datos de la cita cambiaron. Confirma de nuevo tu correo.")
    codes = _channels(challenge.id, lock=True)
    if not all(codes.get(channel) and codes[channel].verified_at for channel in CHANNELS):
        raise VerificationError("not_verified", "Debes validar el código del correo antes de reservar.")
    challenge.consumed_at = utcnow()
    for row in codes.values():
        row.code_hash = ""
    db.session.flush()


def _send_whatsapp(destination, code):
    """Compatibilidad: el canal dejó de utilizarse para confirmar reservas."""
    return "failed", "channel_disabled", None


def _send_email(destination, code):
    sender = valida_correo(_config("BOOKING_SMTP_FROM"))
    message = EmailMessage()
    message["From"] = "DentiGO <" + sender + ">"
    message["To"] = destination
    message["Subject"] = "Código para confirmar tu cita en DentiGO"
    message.set_content(f"Tu código de confirmación es: {code}\n\nVence 10 minutos después de solicitarlo. Escríbelo en DentiGO para validar tu correo y confirmar tu cita si el horario sigue disponible.\n\nSi no solicitaste este código, ignora este mensaje. No lo compartas.")
    security = _config("BOOKING_SMTP_SECURITY", "ssl")
    port = int(_config("BOOKING_SMTP_PORT", "465" if security == "ssl" else "587"))
    if not 1 <= port <= 65535 or security not in {"ssl", "starttls"}:
        return "failed", "configuration_required", None
    context = ssl.create_default_context()
    constructor = smtplib.SMTP_SSL if security == "ssl" else smtplib.SMTP
    kwargs = {"host": _config("BOOKING_SMTP_HOST"), "port": port, "timeout": 15}
    if security == "ssl":
        kwargs["context"] = context
    with constructor(**kwargs) as client:
        if security == "starttls":
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        client.login(_config("BOOKING_SMTP_USERNAME"), _config("BOOKING_SMTP_PASSWORD"))
        refused = client.send_message(message)
        if refused:
            return "failed", "recipient_rejected", None
    return "accepted", None, None


def deliver_one():
    now = utcnow()
    row = db.session.scalar(select(BookingDelivery).where(BookingDelivery.status == "queued", BookingDelivery.retry_at <= now)
        .order_by(BookingDelivery.created_at, BookingDelivery.id).limit(1).with_for_update(skip_locked=True))
    if row is None:
        db.session.commit()
        return False
    if row.channel not in CHANNELS:
        # Las entregas antiguas de WhatsApp quedan anuladas sin enviarse.
        row.status, row.error_code, row.code_cipher, row.recipient_cipher = "cancelled", "channel_disabled", "", ""
        db.session.commit()
        return True
    challenge = db.session.scalar(select(BookingChallenge).where(BookingChallenge.id == row.challenge_id)
        .with_for_update().execution_options(populate_existing=True))
    code = _channels(row.challenge_id, lock=True).get(row.channel)
    if (not challenge or not code or row.expires_at <= now or challenge.cancelled_at or challenge.consumed_at
            or code.generation != row.generation or code.verified_at):
        row.status, row.code_cipher = "cancelled", ""
        db.session.commit()
        return True
    if not configuration_status()["ready"] or challenge.simulated:
        row.status, row.error_code, row.code_cipher = "failed", "configuration_required", ""
        code.delivery_status = "failed"
        db.session.commit()
        return True
    row.status, row.claimed_at = "sending", now
    row.attempts += 1
    code.delivery_status = "sending"
    delivery_id, channel = row.id, row.channel
    destination, plaintext = open_text(row.recipient_cipher), open_text(row.code_cipher)
    db.session.commit()  # No se mantiene transacción durante la llamada al proveedor.
    try:
        status, error, provider = _send_email(destination, plaintext)
    except smtplib.SMTPAuthenticationError:
        status, error, provider = "failed", "smtp_authentication_failed", None
    except (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError):
        status, error, provider = "failed", "smtp_rejected", None
    except smtplib.SMTPDataError as exc:
        status, error, provider = ("queued" if 400 <= exc.smtp_code < 500 else "failed"), "smtp_data_rejected", None
    except (smtplib.SMTPException, OSError):
        status, error, provider = "uncertain", "network_ambiguous", None
    except (ValueError, TypeError):
        status, error, provider = "failed", "configuration_required", None
    row = db.session.scalar(select(BookingDelivery).where(BookingDelivery.id == delivery_id).with_for_update().execution_options(populate_existing=True))
    if row.status == "sending":
        # Un reenvío puede haber rotado la generación durante la llamada de red.
        db.session.scalar(select(BookingChallenge).where(BookingChallenge.id == row.challenge_id)
            .with_for_update().execution_options(populate_existing=True))
        code = _channels(row.challenge_id, lock=True).get(row.channel)
        row.status, row.error_code, row.provider_id = status, error, provider
        if status == "queued":
            if row.attempts >= 3:
                row.status = "failed"
            else:
                row.retry_at = utcnow() + timedelta(seconds=15 * 2 ** row.attempts)
        if row.status != "queued":
            row.code_cipher = ""
        if code and code.generation == row.generation and not code.verified_at:
            code.delivery_status = row.status
    db.session.commit()
    return True


def work_once():
    """Envía hasta diez códigos y elimina secretos transitorios ya vencidos."""
    now = utcnow()
    stale = db.session.scalars(select(BookingDelivery).where(BookingDelivery.status == "sending",
        BookingDelivery.claimed_at < now - timedelta(minutes=2)).with_for_update(skip_locked=True).limit(50)).all()
    for row in stale:
        row.status, row.error_code, row.code_cipher = "uncertain", "interrupted", ""
        db.session.scalar(select(BookingChallenge).where(BookingChallenge.id == row.challenge_id)
            .with_for_update().execution_options(populate_existing=True))
        code = _channels(row.challenge_id, lock=True).get(row.channel)
        if code and code.generation == row.generation and not code.verified_at:
            code.delivery_status = "uncertain"
    # Liberar los locks challenge/code antes del mantenimiento general de la cola.
    db.session.commit()
    BookingDelivery.query.filter(BookingDelivery.expires_at <= now).update({BookingDelivery.code_cipher: "", BookingDelivery.recipient_cipher: ""}, synchronize_session=False)
    BookingRate.query.filter(BookingRate.expires_at < now - timedelta(days=1)).delete(synchronize_session=False)
    db.session.commit()
    count = 0
    for _ in range(10):
        if not deliver_one():
            break
        count += 1
    return count
