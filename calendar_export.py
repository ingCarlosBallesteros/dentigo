"""Descarga privada de una copia de la cita en formato iCalendar (RFC 5545)."""
import re
from flask import Blueprint, Response, abort
from auth import staff_required
from clinic import Appointment, owned, settings, utcnow
from portal import current_space
from privacy import fingerprint

bp = Blueprint("calendar_export", __name__)

def escape(value):
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value or ""))
    return clean.replace("\\", "\\\\").replace("\r\n","\n").replace("\r","\n").replace("\n","\\n").replace(";", "\\;").replace(",", "\\,")

def fold(line):
    parts, buf, size = [], [], 0
    for char in line:
        n = len(char.encode("utf-8"))
        if size + n > 75:
            parts.append("".join(buf)); buf, size = [" "], 1
        buf.append(char); size += n
    return "\r\n".join([*parts, "".join(buf)])

def event_file(a):
    cfg = settings()
    stamp = lambda d: d.strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//DentiGO//Agenda//ES","CALSCALE:GREGORIAN","BEGIN:VEVENT",
             "UID:"+fingerprint("ical:"+a.code)[:32]+"@dentigo.local","DTSTAMP:"+stamp(utcnow()),
             "DTSTART:"+stamp(a.start_at),"DTEND:"+stamp(a.end_at),"SUMMARY:"+escape("Cita en "+cfg.clinic_name),
             "LOCATION:"+escape(cfg.address),"CLASS:PRIVATE","STATUS:CONFIRMED","TRANSP:OPAQUE","END:VEVENT","END:VCALENDAR"]
    return Response("\r\n".join(map(fold,lines))+"\r\n", content_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition":'attachment; filename="cita-dentigo.ics"'})

@bp.get("/pacientes/citas/<code>/calendario.ics")
def for_patient(code):
    space=current_space()
    if not space:abort(404)
    try: a=owned(space.identity,code)
    except ValueError: abort(404)
    if a.status!="confirmed" or a.start_at<=utcnow():abort(404)
    return event_file(a)

@bp.get("/agenda/cita/<code>/calendario.ics")
@staff_required
def for_staff(code):
    a=Appointment.query.filter_by(code=code,status="confirmed").first_or_404()
    return event_file(a)
