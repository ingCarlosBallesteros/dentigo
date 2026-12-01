"""Datos de la sede publicados por el consultorio."""
from urllib.parse import urlencode

from flask import Blueprint, render_template

import clinic
from cuenta_paciente import current_account
from datos_consultorio import faqs_por_tema
from perfil_principal import principal_actual

bp = Blueprint("paciente_info", __name__, url_prefix="/pacientes")


@bp.get("/ubicacion")
def sede():
    datos = clinic.settings()
    direccion = (datos.address or "").strip()
    mapa = ("https://www.google.com/maps/search/?" + urlencode({"api": "1", "query": direccion})
            if direccion else None)
    return render_template(
        "paciente_sede.html", cuenta=current_account(), clinic=datos, direccion=direccion, principal=principal_actual(),
        solo_ciudad=direccion.casefold() in {"pereira", "pereira, risaralda"}, mapa=mapa,
        guia=faqs_por_tema("preparation", "access_building", "parking", "companion"),
    )
