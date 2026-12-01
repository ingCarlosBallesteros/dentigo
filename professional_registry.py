"""Retiro de profesionales conservando las referencias de las citas anteriores."""
from extensions import db
import clinic


class ProfessionalArchive(db.Model):
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), primary_key=True)
    archived_at = db.Column(db.DateTime, nullable=False, default=clinic.utcnow)


def archive_professional(professional, actor):
    clinic.lock_rules()
    if db.session.get(ProfessionalArchive, professional.id):
        return 0
    upcoming = clinic.Appointment.query.filter(
        clinic.Appointment.professional_id == professional.id,
        clinic.Appointment.status == "confirmed",
        clinic.Appointment.start_at > clinic.utcnow(),
    ).count()
    professional.active = False
    clinic.Schedule.query.filter_by(professional_id=professional.id).update({"active": False})
    clinic.Block.query.filter_by(professional_id=professional.id).update({"active": False})
    from google_calendar_sync import GoogleCalendarConnection
    connection = db.session.get(GoogleCalendarConnection, professional.id)
    if connection:
        connection.status = "disconnected"
        connection.access_token_cipher = None
        connection.refresh_token_cipher = None
        connection.expires_at = None
        connection.last_error = None
    db.session.add(ProfessionalArchive(professional_id=professional.id))
    clinic.audit("professional.archive", actor, professional.id)
    db.session.flush()
    return upcoming
