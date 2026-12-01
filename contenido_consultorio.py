"""Contenido de DentiGO para las instalaciones que ya cargaron el catálogo inicial."""
from datetime import time

import clinic
from datos_consultorio import CONTACTO, GUIA, HORARIO, SEDE
from extensions import db
from perfil_principal import registrar_principal
from texto_interfaz import AVISO_PRIVACIDAD


NOMBRE_CONSULTORIO = "DentiGO"
DIRECCION = "Pereira, Risaralda"
CONDICIONES_ESENCIAL = "Las citas se programan por separado y están sujetas a disponibilidad."
RESPUESTA_PAGO = "El pago se gestiona en recepción. Puedes consultar con el equipo los medios disponibles antes de tu visita."
RESPUESTA_LLEVAR = "Ten a mano el código de confirmación de tu cita. Si el profesional necesita algo más, recepción te orientará antes de la visita."

# Los identificadores de estas entradas pertenecen a la base existente.
VALORACION = "Valoración odontológica"
HIGIENE = "Higiene oral"
CONTROL = "Control de seguimiento"

ORTODONCIA = "Consulta de ortodoncia"
PEDIATRIA = "Consulta de odontopediatría"
PERIODONCIA = "Consulta de periodoncia"
ENDODONCIA = "Consulta de endodoncia"
REHABILITACION = "Rehabilitación oral"
RESTAURACION = "Restauración dental"
CIRUGIA = "Consulta de cirugía oral"

# Precios del catálogo en COP. Una tarifa por cotizar no se publica.
SERVICIOS = (
    (ORTODONCIA, "Cita con ortodoncia para revisar la alineación dental y conversar sobre las opciones de atención.", 45, 85000),
    (PEDIATRIA, "Consulta para niños y niñas, con espacio para que su acompañante converse con el profesional.", 40, 75000),
    (PERIODONCIA, "Consulta dedicada al cuidado de las encías y de los tejidos que sostienen los dientes.", 45, 100000),
    (ENDODONCIA, "Consulta con endodoncia para que el especialista evalúe el caso y explique los pasos de atención.", 50, 110000),
    (REHABILITACION, "Consulta sobre opciones para recuperar o reemplazar estructuras dentales. La cotización depende del caso.", 60, None),
    (RESTAURACION, "Cita para revisar una pieza dental y planear su restauración. El profesional define el procedimiento en consulta.", 60, None),
    (CIRUGIA, "Encuentro con cirugía oral para revisar el motivo de consulta y planear la atención con el especialista.", 45, 110000),
)
PLANES = (
    ("Plan Infantil", "Una consulta de odontopediatría y un control de seguimiento.",
     "Recepción coordina la cita inicial y el control con el acompañante.", 125000),
    ("Plan de Seguimiento", "Dos controles de seguimiento con el equipo de odontología general.",
     "Cada control tiene una reserva independiente. Consulta la disponibilidad para elegir las fechas.", None),
    ("Plan de Mantenimiento", "Una sesión de higiene oral y un control de seguimiento.",
     "Los horarios de los dos servicios se eligen por separado.", 145000),
)
PREGUNTAS = (
    ("¿Cómo sé si mi cita quedó confirmada?",
     "Al confirmar verás el código de la cita junto al servicio, el profesional y la hora. Puedes consultarlo de nuevo en «Mis citas»."),
    ("¿Puedo elegir al odontólogo que me atiende?",
     "Sí. Selecciona un servicio para ver quiénes lo atienden. También puedes pedir un horario con cualquier profesional disponible."),
    ("¿Cómo busco un cupo los sábados?",
     "Al reservar, elige el servicio e indica el sábado que prefieres. Verás las horas disponibles ese día para ese servicio."),
    ("¿Cómo añado la cita a mi calendario?",
     "En el portal, abre «Mis citas» y selecciona «Añadir al calendario» en tu reserva. Si cambias el horario, descarga la cita actualizada."),
    ("¿Cómo recupero mis citas desde otro navegador?",
     "En el portal, abre «Mi acceso» y usa la clave privada que guardaste al iniciar la conversación. Escríbela únicamente en el formulario de recuperación."),
    ("¿Cómo funcionan los avisos de mis citas?",
     "Escribe «recordatorios» y elige si deseas activarlos. En el portal puedes leer los avisos en tu conversación."),
    ("¿Cómo hablo con recepción?",
     "Escribe «hablar con recepción» y confirma la solicitud. Cuando una persona del equipo tome el caso, podrá responderte en esta conversación."),
    ("¿Qué significa una tarifa por consultar?",
     "Recepción debe confirmar el valor antes de tu visita. Puedes pedirlo desde el chat indicando el nombre del servicio o del plan."),
)

# Día de la semana según datetime.weekday(). Horarios locales del consultorio.
EQUIPO = (
    ("Dra. Valentina Ríos", "Ortodoncia", (ORTODONCIA, CONTROL),
     (((0, 2, 4), 8, 12), ((1, 3), 13, 17), ((5,), 8, 12))),
    ("Dr. Andrés Londoño", "Endodoncia", (ENDODONCIA, VALORACION),
     (((0, 3), 8, 12), ((1, 2, 4), 13, 17))),
    ("Dra. Mariana Vélez", "Odontopediatría", (PEDIATRIA, CONTROL),
     (((0, 2, 4), 13, 17), ((1, 3), 8, 12), ((5,), 9, 12))),
    ("Dr. Felipe Ocampo", "Periodoncia", (PERIODONCIA, HIGIENE),
     (((0, 2), 8, 12), ((1, 3, 4), 13, 17), ((5,), 8, 11))),
    ("Dra. Juliana Cárdenas", "Rehabilitación oral", (REHABILITACION, RESTAURACION),
     (((0, 2, 4), 8, 12), ((1, 3), 13, 17))),
    ("Dr. Nicolás Vargas", "Cirugía oral", (CIRUGIA, VALORACION),
     (((1, 3, 4), 8, 12), ((0, 2), 13, 17), ((5,), 8, 12))),
    ("Dra. Camila Giraldo", "Odontología general", (VALORACION, HIGIENE, CONTROL, RESTAURACION),
     (((1, 2, 3), 8, 12), ((0, 4), 13, 17), ((5,), 8, 12))),
    ("Dr. Santiago Mejía", "Ortodoncia", (ORTODONCIA, CONTROL),
     (((1, 3), 8, 12), ((0, 2, 4), 13, 17))),
)

# Las consultas de especialidad se asignan únicamente a profesionales de esa área.
ESPECIALISTAS_ADICIONALES = (
    ("Dra. Laura Benítez", "Endodoncia", (ENDODONCIA,),
     (((0, 3), 13, 17), ((1, 2, 4), 8, 12), ((5,), 8, 12))),
    ("Dr. Samuel Patiño", "Endodoncia", (ENDODONCIA,),
     (((0, 2), 8, 12), ((1, 4), 13, 17), ((5,), 9, 12))),
    ("Dr. Daniel Montoya", "Odontopediatría", (PEDIATRIA,),
     (((0, 2, 4), 8, 12), ((1, 3), 13, 17))),
    ("Dra. Lucía Franco", "Periodoncia", (PERIODONCIA,),
     (((0, 2), 13, 17), ((1, 3, 4), 8, 12))),
    ("Dr. Tomás Arango", "Rehabilitación oral", (REHABILITACION,),
     (((0, 2, 4), 13, 17), ((1, 3), 8, 12), ((5,), 8, 12))),
    ("Dra. Sara Escobar", "Cirugía oral", (CIRUGIA,),
     (((1, 3, 4), 13, 17), ((0, 2), 8, 12))),
)


def _actualizar_textos(ajustes):
    originales = {
        "clinic_name": ("Consultorio DentiGO · Demostración", NOMBRE_CONSULTORIO),
        "address": ("Sede de demostración · Pereira", DIRECCION),
        "contact": ("recepcion@example.invalid", ""),
        "privacy_notice": (
            "Demostración académica: utiliza datos ficticios. Usamos nombre y número solo para administrar tus citas. No compartas datos clínicos.",
            AVISO_PRIVACIDAD,
        ),
    }
    for campo, (inicial, nuevo) in originales.items():
        if getattr(ajustes, campo) == inicial:
            setattr(ajustes, campo, nuevo)

    descripciones = (
        (VALORACION, "Primera cita presencial de valoración con el profesional del consultorio.",
         "Primera visita para conocer tu motivo de consulta y conversar sobre los próximos pasos con odontología general."),
        (HIGIENE, "Sesión presencial de higiene oral. Su pertinencia se confirma con el profesional.",
         "Sesión presencial de limpieza dental. El profesional revisa contigo las necesidades de cuidado e higiene."),
        (CONTROL, "Cita de seguimiento administrativo con el profesional asignado.",
         "Visita de revisión con el profesional que lleva tu seguimiento odontológico."),
    )
    for nombre, anterior, nueva in descripciones:
        servicio = clinic.Service.query.filter_by(name=nombre).first()
        if servicio and servicio.description == anterior:
            servicio.description = nueva

    plan = clinic.Plan.query.filter_by(name="Plan Esencial").first()
    if plan and plan.conditions == "Plan ficticio de muestra. Solicita los detalles a recepción.":
        plan.conditions = CONDICIONES_ESENCIAL

    for anterior, nueva in (
        ("En este consultorio de demostración puedes pagar en recepción. DentiGO no recibe pagos.", RESPUESTA_PAGO),
        ("Para la agenda de demostración basta con el código de confirmación; no envíes documentos por el chat.", RESPUESTA_LLEVAR),
    ):
        for pregunta in clinic.FAQ.query.filter_by(answer=anterior):
            if pregunta.answer == anterior:
                pregunta.answer = nueva


def _ampliar_catalogo():
    for nombre, descripcion, minutos, tarifa in SERVICIOS:
        if not clinic.Service.query.filter_by(name=nombre).first():
            db.session.add(clinic.Service(name=nombre, description=descripcion, duration=minutos,
                                          price=tarifa, publish_price=tarifa is not None))
    for nombre, beneficios, condiciones, tarifa in PLANES:
        if not clinic.Plan.query.filter_by(name=nombre).first():
            db.session.add(clinic.Plan(name=nombre, benefits=beneficios, conditions=condiciones,
                                       price=tarifa, publish_price=tarifa is not None))
    for texto, respuesta in PREGUNTAS:
        if not clinic.FAQ.query.filter_by(question=texto).first():
            db.session.add(clinic.FAQ(question=texto, answer=respuesta))


def _ampliar_equipo(equipo):
    for nombre, especialidad, nombres_servicios, turnos in equipo:
        if clinic.Professional.query.filter_by(name=nombre).first():
            continue
        servicios = clinic.Service.query.filter(clinic.Service.name.in_(nombres_servicios),
                                                clinic.Service.active.is_(True)).all()
        if not servicios:
            continue
        profesional = clinic.Professional(name=nombre, specialty=especialidad, services=servicios)
        db.session.add(profesional)
        for dias, desde, hasta in turnos:
            for dia in dias:
                db.session.add(clinic.Schedule(professional=profesional, weekday=dia,
                                               start_time=time(desde), end_time=time(hasta)))


# La actualización compara el contenido de fábrica, campo por campo, antes de escribir.
DESCRIPCIONES_BASE = {
    VALORACION: "Primera visita para conocer tu motivo de consulta y conversar sobre los próximos pasos con odontología general.",
    HIGIENE: "Sesión presencial de limpieza dental. El profesional revisa contigo las necesidades de cuidado e higiene.",
    CONTROL: "Visita de revisión con el profesional que lleva tu seguimiento odontológico.",
    **{nombre: descripcion for nombre, descripcion, _, _ in SERVICIOS},
}
DESCRIPCIONES_V4 = {
    VALORACION: "Primera consulta de odontología general. Incluye entrevista, revisión presencial y explicación de los pasos que recomienda el profesional. Las imágenes y los tratamientos adicionales se presupuestan por separado.",
    HIGIENE: "Sesión individual de limpieza dental con revisión de higiene y orientación personalizada. La tarifa corresponde a una sesión de higiene convencional.",
    CONTROL: "Cita para revisar la evolución de una atención anterior y acordar el seguimiento con el profesional. Lleva el comprobante de la visita previa si lo tienes.",
    ORTODONCIA: "Consulta inicial para revisar la alineación dental y la mordida. Incluye examen y explicación de las opciones de ortodoncia. Los aparatos, las imágenes y los controles se cotizan aparte.",
    PEDIATRIA: "Primera consulta dental para niños y adolescentes. Incluye tiempo de adaptación, revisión y conversación con el adulto responsable. Los procedimientos adicionales se presupuestan por separado.",
    PERIODONCIA: "Valoración presencial de encías y tejidos de soporte. Incluye revisión por un especialista y explicación del plan propuesto. Las sesiones de tratamiento se cotizan por separado.",
    ENDODONCIA: "Valoración de una pieza dental por el especialista en endodoncia. Incluye revisión y explicación de los hallazgos. Las radiografías y el tratamiento de conductos tienen presupuesto propio.",
    REHABILITACION: "Consulta para evaluar una pieza dañada o ausente y comparar opciones de rehabilitación. La tarifa cubre la valoración y el plan propuesto. Las coronas y prótesis se presupuestan aparte.",
    RESTAURACION: "Restauración simple en resina de una superficie de un diente, con acabado y ajuste. La tarifa corresponde a esa restauración. Para reconstrucciones más extensas, recibirás un presupuesto antes de iniciar.",
    CIRUGIA: "Consulta con cirugía oral para evaluar el motivo de la visita y revisar estudios previos. Incluye la explicación del procedimiento propuesto. Una extracción o intervención se presupuesta por separado.",
}

# Estos precios completan únicamente los campos que estaban vacíos en el catálogo original.
TARIFAS_NUEVAS_SERVICIO = {CONTROL: 55000, REHABILITACION: 105000, RESTAURACION: 150000}
TARIFAS_NUEVAS_PLAN = {"Plan Familiar": 200000, "Plan de Seguimiento": 100000}

PLANES_BASE = {
    "Plan Esencial": ("Una valoración y una sesión de higiene oral.", CONDICIONES_ESENCIAL),
    "Plan Familiar": ("Valoraciones programadas para el grupo familiar.", "Cotización personalizada a través de recepción."),
    **{nombre: (beneficios, condiciones) for nombre, beneficios, condiciones, _ in PLANES},
}
PLANES_V4 = {
    "Plan Esencial": (
        "Una valoración de odontología general y una sesión de higiene oral para una persona.",
        "Las dos citas se reservan por separado y pueden utilizarse dentro de los 90 días siguientes a la primera visita. Imágenes y tratamientos adicionales se cotizan aparte."),
    "Plan Familiar": (
        "Cuatro valoraciones de odontología general para cuatro integrantes de una familia.",
        "Cada integrante utiliza una valoración con su propia reserva. Las visitas se programan dentro de los 120 días siguientes a la primera. Las consultas de especialidad se pagan por separado."),
    "Plan Infantil": (
        "Una consulta de odontopediatría y un control presencial para el mismo menor.",
        "El control se utiliza dentro de los 60 días siguientes a la consulta inicial. Se requiere acompañamiento de un adulto responsable en ambas visitas. Los procedimientos adicionales se cotizan aparte."),
    "Plan de Seguimiento": (
        "Dos controles presenciales para una persona que ya cuenta con una valoración del consultorio.",
        "Programa cada control por separado. El segundo puede utilizarse dentro de los 90 días siguientes al primero. El plan cubre las revisiones y las orientaciones de seguimiento."),
    "Plan de Mantenimiento": (
        "Una sesión de higiene oral y un control de seguimiento para la misma persona.",
        "Reserva dos citas dentro de los 90 días siguientes a la primera visita. La limpieza convencional y el control están incluidos. Las sesiones especializadas se presupuestan aparte."),
}


def _completar_tarifa(item, precio):
    if item.price is None and not item.publish_price:
        item.price = precio
        item.publish_price = True


def _completar_informacion(ajustes):
    if ajustes.address in ("Pereira, Risaralda", "Sede de demostración · Pereira"):
        ajustes.address = SEDE
    if ajustes.contact in ("", "recepcion@example.invalid"):
        ajustes.contact = CONTACTO
    if ajustes.opening_text == "Lunes a viernes de 8:00 a 17:00; sábados de 8:00 a 12:00.":
        ajustes.opening_text = HORARIO

    for servicio in clinic.Service.query.filter(clinic.Service.name.in_(DESCRIPCIONES_BASE), clinic.Service.active.is_(True)):
        nombre = servicio.name
        if nombre not in DESCRIPCIONES_BASE:
            continue
        if servicio.description == DESCRIPCIONES_BASE[nombre]:
            servicio.description = DESCRIPCIONES_V4[nombre]
        if nombre in TARIFAS_NUEVAS_SERVICIO:
            _completar_tarifa(servicio, TARIFAS_NUEVAS_SERVICIO[nombre])

    for plan in clinic.Plan.query.filter(clinic.Plan.name.in_(PLANES_BASE), clinic.Plan.active.is_(True)):
        nombre = plan.name
        if nombre not in PLANES_BASE:
            continue
        beneficios, condiciones = PLANES_BASE[nombre]
        if plan.benefits == beneficios:
            plan.benefits = PLANES_V4[nombre][0]
        if plan.conditions == condiciones:
            plan.conditions = PLANES_V4[nombre][1]
        if nombre in TARIFAS_NUEVAS_PLAN:
            _completar_tarifa(plan, TARIFAS_NUEVAS_PLAN[nombre])

    anteriores = dict(PREGUNTAS)
    anteriores.update({"¿Cuáles son los medios de pago?": RESPUESTA_PAGO, "¿Qué debo llevar a mi cita?": RESPUESTA_LLEVAR})
    for titulo, respuesta in GUIA.values():
        pregunta = clinic.FAQ.query.filter_by(question=titulo).first()
        if pregunta is None:
            if titulo not in anteriores:  # No volver a crear títulos antiguos que el equipo pudo renombrar.
                db.session.add(clinic.FAQ(question=titulo, answer=respuesta))
        elif pregunta.active and pregunta.question == titulo and pregunta.answer == anteriores.get(titulo):
            pregunta.answer = respuesta


def aplicar_contenido():
    """Aplica las ampliaciones pendientes del catálogo inicial en una sola transacción."""
    if not db.session.get(clinic.DemoSeed, 1) or db.session.get(clinic.DemoSeed, 5):
        return False
    ajustes = clinic.lock_rules()
    if db.session.get(clinic.DemoSeed, 5):
        return False
    if not db.session.get(clinic.DemoSeed, 2):
        _actualizar_textos(ajustes)
        _ampliar_catalogo()
        _ampliar_equipo(EQUIPO)
        db.session.add(clinic.DemoSeed(id=2))
        clinic.audit("setup.catalogo", "system", "catalogo:2")
    if not db.session.get(clinic.DemoSeed, 3):
        _ampliar_equipo(ESPECIALISTAS_ADICIONALES)
        db.session.add(clinic.DemoSeed(id=3))
        clinic.audit("setup.catalogo", "system", "catalogo:3")
    if not db.session.get(clinic.DemoSeed, 4):
        _completar_informacion(ajustes)
        db.session.add(clinic.DemoSeed(id=4))
        clinic.audit("setup.catalogo", "system", "catalogo:4")
    registrar_principal(clinic.Service.query.filter_by(name=REHABILITACION, active=True).first())
    db.session.add(clinic.DemoSeed(id=5))
    clinic.audit("setup.catalogo", "system", "catalogo:5")
    db.session.flush()
    return True
