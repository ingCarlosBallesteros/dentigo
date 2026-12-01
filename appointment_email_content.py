"""Contenido del correo que se envía después de confirmar una reserva."""

import os
import re
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlsplit

from flask import current_app

from clinic import settings
from datos_cita import valida_correo


_DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
           "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def portal_url():
    """Usar un origen explícito, nunca el Host de una petición del navegador."""
    fallback = "https://dentigo.online/pacientes/"
    raw = str(current_app.config.get("PUBLIC_BASE_URL") or
              os.getenv("PUBLIC_BASE_URL") or "").strip()
    if not raw or re.search(r"[\s\x00-\x1f\x7f\\]", raw):
        return fallback
    try:
        parsed = urlsplit(raw)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("", "/")
                or parsed.query or parsed.fragment or parsed.port not in (None, 443)):
            return fallback
        host = parsed.hostname.encode("idna").decode("ascii")
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host):
            return fallback
        return f"https://{host}/pacientes/"
    except (ValueError, UnicodeError):
        return fallback


def _policy(action, hours):
    if hours is None:
        return f"Para {action} tu cita, contacta al consultorio."
    if hours == 0:
        return f"Puedes {action} tu cita desde el portal antes de la hora programada."
    unit = "hora" if hours == 1 else "horas"
    return f"Para {action}, realiza el cambio con al menos {hours} {unit} de anticipación."


def build_message(appointment, destination, sender, message_id):
    """Construye el mensaje y su copia de calendario; no envía ni modifica datos."""
    destination, sender = valida_correo(destination), valida_correo(sender)
    if not isinstance(message_id, str) or not re.fullmatch(r"<[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+>", message_id):
        raise ValueError("Identificador de correo no válido.")
    cfg = settings()
    start, end = appointment.local_start, appointment.local_end
    date_label = f"{_DAYS[start.weekday()]}, {start.day} de {_MONTHS[start.month - 1]} de {start.year}"
    time_label = f"{start:%H:%M} a {end:%H:%M} ({cfg.timezone})"
    address = cfg.address.strip() or "Consulta la ubicación en el portal de pacientes."
    rows = [
        ("Código de la cita", appointment.code),
        ("Fecha", date_label),
        ("Hora", time_label),
        ("Servicio", appointment.service.name),
        ("Profesional", appointment.professional.name),
        ("Consultorio", cfg.clinic_name),
        ("Dirección", address),
    ]
    policies = [_policy("reprogramar", cfg.reschedule_hours), _policy("cancelar", cfg.cancel_hours)]
    url = portal_url()
    contact = (cfg.contact or "").strip()
    greeting = f"Hola, {appointment.patient.name}."
    intro = "Tu cita quedó confirmada. Guarda este correo como recordatorio de tu visita."
    manage = "Entra al portal de pacientes para consultar y gestionar tus citas."
    attachment = "Adjuntamos la cita en formato de calendario (.ics), para que puedas agregarla a tu agenda."

    msg = EmailMessage()
    msg["From"] = f"DentiGO <{sender}>"
    msg["To"] = destination
    msg["Subject"] = "Tu cita está confirmada · DentiGO"
    msg["Message-ID"] = message_id
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    plain = [greeting, "", intro, ""] + [f"{label}: {value}" for label, value in rows]
    plain += ["", manage, url, "", *policies, "", attachment]
    if contact:
        plain += ["", f"Contacto del consultorio: {contact}"]
    plain += ["", "DentiGO · Tu consultorio digital"]
    msg.set_content("\n".join(plain))

    table = "".join(
        '<tr><td style="padding:12px 16px;border-bottom:1px solid #e0ebe7;'
        'color:#526762;font-size:13px;vertical-align:top;width:32%">'
        f'{escape(str(label))}</td><td style="padding:12px 16px;border-bottom:1px solid #e0ebe7;'
        'font-size:15px;color:#153d36;font-weight:600">'
        f'{escape(str(value))}</td></tr>' for label, value in rows)
    policy_html = "".join(f'<p style="margin:6px 0">{escape(line)}</p>' for line in policies)
    contact_html = (f'<p style="margin:18px 0 0">Contacto del consultorio: {escape(contact)}</p>'
                    if contact else "")
    html = f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#f2f7f5;font-family:Arial,Helvetica,sans-serif;color:#153d36">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:30px 14px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#fff;border:1px solid #dbe9e3;border-radius:18px;overflow:hidden">
<tr><td style="padding:28px 30px;background:#154f45;color:#fff"><p style="margin:0 0 18px;color:#b8eed7;font-size:20px;font-weight:700">DentiGO</p>
<p style="margin:0 0 8px;color:#b8eed7;font-size:12px;letter-spacing:2px">CITA CONFIRMADA</p>
<h1 style="margin:0;font-size:29px;line-height:1.2">Tu próxima visita está agendada.</h1></td></tr>
<tr><td style="padding:28px 30px"><p style="margin:0 0 12px;font-size:17px;font-weight:700">{escape(greeting)}</p>
<p style="margin:0 0 24px;color:#526762;font-size:15px;line-height:1.6">{escape(intro)}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;background:#f6faf8">{table}</table>
<p style="margin:24px 0 18px;color:#526762;font-size:15px;line-height:1.6">{escape(manage)}</p>
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td bgcolor="#176b5b" style="border-radius:8px"><a href="{escape(url, quote=True)}" style="display:inline-block;padding:15px 24px;color:#fff;font-size:15px;font-weight:700;text-decoration:none">Gestionar mis citas</a></td></tr></table>
<div style="margin-top:25px;font-size:13px;line-height:1.6;color:#526762">{policy_html}<p style="margin:18px 0 0">{escape(attachment)}</p>{contact_html}</div>
</td></tr><tr><td style="padding:18px 30px;background:#f6faf8;font-size:12px;color:#60756e">DentiGO · Tu consultorio digital</td></tr></table>
</td></tr></table></body></html>'''
    msg.add_alternative(html, subtype="html")
    from calendar_export import event_file
    msg.add_attachment(event_file(appointment).get_data(), maintype="text", subtype="calendar",
                       filename="cita-dentigo.ics", params={"charset": "utf-8"})
    return msg
