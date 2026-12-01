"""Ficha pública del consultorio de la profesional principal del proyecto."""
from sqlalchemy.orm import joinedload

import clinic
from extensions import db


class PerfilPrincipal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    profesional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), nullable=False, unique=True)
    profesional = db.relationship("Professional")
    direccion = db.Column(db.String(255), nullable=False)
    telefono = db.Column(db.String(32), nullable=False)
    correo = db.Column(db.String(180), nullable=False)
    fuente_centro = db.Column(db.String(255), nullable=False)
    fuente_directorio = db.Column(db.String(255), nullable=False)


def principal_actual():
    """Devuelve la ficha y su profesional mientras siga activo en el directorio."""
    ficha = db.session.get(PerfilPrincipal, 1, options=[joinedload(PerfilPrincipal.profesional)])
    return ficha if ficha and ficha.profesional.active else None


def registrar_principal(servicio):
    """Incorpora los datos de contacto publicados, sin generar turnos de agenda."""
    if db.session.get(PerfilPrincipal, 1):
        return
    nombre = "Dra. Karen Virginia Porras Amaya"
    profesional = clinic.Professional.query.filter_by(name=nombre).order_by(clinic.Professional.id).first()
    if profesional is None:
        profesional = clinic.Professional(name=nombre, specialty="Rehabilitación oral",
                                          services=[servicio] if servicio else [])
    db.session.add(PerfilPrincipal(
        id=1, profesional=profesional,
        direccion="Carrera 5 # 18-33, Centro de Especialistas de Risaralda, piso 8, consultorio 807, Pereira, Risaralda",
        telefono="+57 300 610 6206", correo="consultoriokarenyandres@gmail.com",
        fuente_centro="https://www.centrodeespecialistasrisaralda.com/piso-8",
        fuente_directorio="https://www.doctoralia.co/karen-virginia-porras-amaya/odontologo/pereira",
    ))
