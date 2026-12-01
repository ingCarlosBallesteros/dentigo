"""Diálogo administrativo compartido entre WhatsApp, el portal y el simulador."""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dialogo import CONFIRMACIONES, OPERACIONES, RESERVA, SOCIALES, contestar_consultas, contexto_actual, siguiente_paso, social
from flujo_natural import AmbiguousOption, confirmation, contact_name, mentioned_date, parse_date, select_option
from lenguaje import interpretar
from respuestas import entidades, guia_publicada, respuesta_principal, vigencia_plan
from datos_consultorio import faqs_por_tema
from perfil_principal import principal_actual

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert, MEDIUMTEXT
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

import clinic as c
from extensions import db
from datos_cita import guardar_contacto, valida_celular, valida_correo
import booking_verification as verification
from privacy import fingerprint, open_text, seal
from texto_interfaz import aviso_reserva, presentar_mensaje


def utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize(value):
    return ' '.join(''.join(ch for ch in unicodedata.normalize('NFKD', str(value).lower())
                      if not unicodedata.combining(ch)).strip(' ¿?¡!.').split())


def identity(phone, channel):
    if channel=='web' and re.fullmatch(r'web:[0-9a-f]{32}',str(phone)):return phone
    if channel not in ('demo', 'whatsapp'):
        raise ValueError('Canal no disponible.')
    number = str(phone).strip().removeprefix('+')
    if not re.fullmatch(r'[0-9]{8,15}', number):
        raise ValueError('Número de contacto inválido.')
    return 'sim:' + number if channel == 'demo' else number


class ChatState(db.Model):
    __tablename__ = 'chat_state'
    key = db.Column(db.String(64), primary_key=True)
    draft = db.Column(db.Text().with_variant(MEDIUMTEXT(), 'mysql'))
    last_seen = db.Column(db.DateTime, nullable=False)


class InboundEvent(db.Model):
    __tablename__ = 'chat_event'
    key = db.Column(db.String(64), primary_key=True)
    owner = db.Column(db.String(64), nullable=False, index=True)
    reply = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utc, index=True)


class Outbox(db.Model):
    __tablename__ = 'chat_outbox'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), nullable=False, unique=True)
    owner = db.Column(db.String(64), nullable=False, index=True)
    phone_cipher = db.Column(db.Text, nullable=False)
    content_cipher = db.Column(db.Text, nullable=False)
    kind = db.Column(db.String(20), nullable=False, default='reply')
    status = db.Column(db.String(20), nullable=False, default='queued', index=True)
    reminder_id = db.Column(db.Integer, db.ForeignKey('reminder.id'), unique=True)
    provider_id = db.Column(db.String(255), unique=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utc)
    expires_at = db.Column(db.DateTime, nullable=False)
    retry_at = db.Column(db.DateTime, nullable=False, default=lambda: utc().replace(microsecond=0), index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc, onupdate=utc)
    last_error = db.Column(db.String(48))


class HandoffConsent(db.Model):
    """Aviso aceptado al abrir una conversación administrativa temporal."""
    __tablename__='handoff_consent'
    ticket_id=db.Column(db.Integer,db.ForeignKey('ticket.id'),primary_key=True)
    accepted_at=db.Column(db.DateTime,nullable=False,default=utc)


class HandoffMessage(db.Model):
    __tablename__='handoff_message'
    id=db.Column(db.Integer,primary_key=True)
    ticket_id=db.Column(db.Integer,db.ForeignKey('ticket.id'),nullable=False,index=True)
    sender=db.Column(db.String(12),nullable=False)
    cipher=db.Column(db.Text,nullable=False)
    at=db.Column(db.DateTime,nullable=False,default=utc,index=True)


def record_handoff(ticket_id,sender,text):
    if text.strip() and db.session.get(HandoffConsent,ticket_id):
        db.session.add(HandoffMessage(ticket_id=ticket_id,sender=sender,cipher=seal(text.strip()[:4096])))


def state_for(owner):
    table = ChatState.__table__
    dialect = db.session.get_bind().dialect.name
    values = dict(key=owner, last_seen=utc())
    if dialect == 'mysql':
        stmt = mysql_insert(table).values(**values)
        db.session.execute(stmt.on_duplicate_key_update(key=stmt.inserted.key))
    elif dialect == 'sqlite':
        db.session.execute(sqlite_insert(table).values(**values).on_conflict_do_nothing())
    else:
        raise RuntimeError('Base de datos no soportada.')
    return db.session.execute(select(ChatState).where(ChatState.key == owner)
                              .with_for_update().execution_options(populate_existing=True)).scalar_one()


MENU = ('¿En qué podemos ayudarte? Responde con un número o el nombre de la opción.\n\n'
        '1 · Servicios\n2 · Planes\n3 · Información y preguntas\n4 · Agendar\n'
        '5 · Mis citas\n6 · Cancelar una cita\n7 · Reprogramar\n8 · Recordatorios\n'
        '9 · Atención humana\n10 · Ver todos los doctores\n\nEscribe MENÚ en cualquier momento para abandonar un trámite.')
LABELS = {'1':'services','servicios':'services','catalogo':'services',
          '2':'plans','planes':'plans','3':'info','informacion':'info','preguntas':'info','faq':'info',
          '4':'book','agendar':'book','agendar cita':'book','agendar una cita':'book','disponibilidad':'book',
          '5':'mine','mis citas':'mine','consultar citas':'mine','6':'cancel','cancelar':'cancel',
          'cancelar cita':'cancel','cancelar una cita':'cancel','7':'move','reprogramar':'move',
          'cambiar cita':'move','reprogramar cita':'move','8':'preference','recordatorios':'preference',
          '9':'human','asesor':'human','humano':'human','persona':'human','atencion humana':'human',
          'contratar':'plans','contratar un plan':'plans'}
PAGE = 8


def choose(d, stage, rows, prompt):
    d.pop('slot_clarification', None)
    d.update(stage=stage, rows=rows, page=0, prompt=prompt)
    return choices(d)


def choices(d):
    start = d['page']*PAGE
    lines = [f"{i+1}. {v[1]}" for i,v in enumerate(d['rows'][start:start+PAGE],start)]
    if start+PAGE < len(d['rows']):
        lines.append('Escribe MÁS para la página siguiente.')
    if start: lines.append('Escribe ATRÁS para la página anterior.')
    if d['stage'] == 'professional':
        lines.append('Escribe VER TODOS LOS DOCTORES para consultar el equipo completo.')
    elif d['stage'] == 'doctor_directory' and d.get('service'):
        lines.append('Escribe VOLVER A MI SERVICIO para regresar a tu selección.')
    return d['prompt']+'\n\n'+'\n'.join(lines)+'\n\nMENÚ para salir.'


def appt_info(a):
    return f'{a.code} · {a.local_start:%d/%m/%Y %H:%M} · {a.service.name} · {a.professional.name} · confirmada'


def today():
    return datetime.now(ZoneInfo(c.settings().timezone)).date()


def money(item):
    if item.publish_price and item.price is not None:
        return '$' + format(item.price,',.0f').replace(',','.') + ' COP'
    return 'No publicado; consulta con el equipo.'


def refrescar_doctores(d):
    """Actualiza la lista vigente, manteniendo el orden de los nombres que el paciente ya vio."""
    etapa = d.get("stage")
    if etapa not in {"professional", "doctor_directory"}:
        return
    principal = principal_actual()
    if etapa == "professional":
        servicio = db.session.get(c.Service, d.get("service"))
        doctores = c.professionals(servicio.id) if servicio and servicio.active else []
        filas = [[0, "Cualquier profesional"]] if any(
            not principal or p.id != principal.profesional_id for p in doctores) else []
        titulo = (f"{servicio.name} · Elige tu profesional." if doctores else
                  "Este servicio no tiene profesionales disponibles. Puedes consultar el directorio o escribir HUMANO.")
    else:
        doctores = (c.Professional.query.filter(c.Professional.active.is_(True),
                    c.Professional.services.any(c.Service.active.is_(True)))
                    .order_by(c.Professional.name, c.Professional.id).all())
        if principal and all(p.id != principal.profesional_id for p in doctores):
            doctores.append(principal.profesional)
        filas = []
        titulo = f"Directorio del consultorio · {len(doctores)} profesionales. Elige un nombre o un número."
        if not doctores:
            titulo = "El consultorio aún no tiene profesionales con servicios publicados. Puedes escribir HUMANO."
    if principal:
        doctores = sorted(doctores, key=lambda doctor: doctor.id != principal.profesional_id)
    for doctor in doctores:
        etiqueta = doctor.name
        if etapa == "doctor_directory" and doctor.specialty:
            etiqueta += " · " + doctor.specialty
        if principal and doctor.id == principal.profesional_id:
            etiqueta += " · Doctora principal · Agenda directa"
        filas.append([doctor.id, etiqueta])
    actuales = dict(filas)
    anteriores = [key for key, _ in d.get("rows", ()) if key in actuales]
    orden = dict.fromkeys([*anteriores, *actuales])
    d["rows"] = [[key, actuales[key]] for key in orden]
    d["page"] = min(d.get("page", 0), max(0, (len(filas) - 1) // PAGE))
    d["prompt"] = titulo


def professional(d):
    d.update(stage="professional", rows=[], page=0)
    refrescar_doctores(d)
    return choices(d)


def abrir_directorio(d):
    # Una consulta del equipo durante una reserva conserva servicio, código y fecha sugerida.
    if d.get("stage") not in {"professional", "doctor_directory"} and not d.get("code"):
        d.clear()
    d.update(stage="doctor_directory", rows=[], page=0)
    refrescar_doctores(d)
    return choices(d)


def pide_directorio(texto):
    return bool(re.fullmatch(
        r"(?:(?:quiero |quisiera |puedo )?(?:ver|conocer|consultar)|muestrame|verme|mostrar|listame|"
        r"dime|no (?:salen|aparecen)|(?:cuales|quienes|que)(?: son)?)?\s*"
        r"(?:(?:a |todos |todas |los |las |sus |el |la |listado de |lista de |directorio de )+)?"
        r"(?:doctores|doctoras|drs|dras|medicos|odontologos|odontologas|dentistas|profesionales|especialistas|equipo)"
        r"(?: (?:tienen|hay|atienden|disponibles|del consultorio|de la clinica|por favor))*", texto))


_DOCTORA_PRINCIPAL = re.compile(
    r"\bkaren(?: virginia)? porras\b|(?:^|\b(?:dra\.?|doctora|con|de|a) )porras\b|"
    r"\bkaren\b(?=\s*(?:$|[.,¿?!])| (?:por|para|en|el|la|es|tiene|atiende|cobra|hoy|manana|y)\b)|"
    r"\b(?:doctor[ae]?|odontolog[oa]|especialista|profesional|rehabilitadora) (?:principal|a cargo|encargada)\b")
_SEGUIMIENTO_PRINCIPAL = re.compile(
    r"^(?:y |entonces |tambien |por favor )*(?:(?:cual es |dame |me das |me dices )?"
    r"(?:(?:el|su|la) )?(?:contacto|correo(?: electronico)?|numero|telefono|celular|direccion|ubicacion|especialidad|horario|tarifa|precio)"
    r"|(?:cuanto (?:cobra|cuesta|vale)|donde (?:queda|atiende|esta)|que horarios? tiene)"
    r"(?: (?:su consultorio|la consulta|la cita|ella))?"
    r"|(?:quiero |quisiera |puedo |como (?:puedo )?)?(?:agendar|reservar|pedir|sacar)(?: (?:una |la )?cita)?"
    r"|(?:(?:quiero|quisiera) (?:una )?cita|(?:quiero |quisiera |prefiero )?con ella))"
    r"(?: con ella)?(?: por favor)?$")


def mostrar_principal(d, perfil, texto=""):
    d["perfil_consultado"] = perfil.profesional_id
    return "\n\n".join(filter(None, (respuesta_principal(perfil, texto), siguiente_paso(d))))


def consulta_principal(d, texto, raw):
    # En el paso de identificación, un paciente puede llamarse igual que la doctora.
    if "@" in raw or (d.get("stage") == "name" and not re.search(r"[?¿]", raw) and
                       (re.match(r"^(?:me llamo |soy |mi nombre es |a nombre de )", texto) or
                        re.fullmatch(r"(?:karen|virginia|porras|amaya)(?: (?:karen|virginia|porras|amaya))*", texto))):
        return None
    mencion = _DOCTORA_PRINCIPAL.search(texto)
    anterior = d.get("perfil_consultado")
    if mencion or anterior:
        perfil = principal_actual()
        mismo_tema = bool(_SEGUIMIENTO_PRINCIPAL.fullmatch(texto) or re.search(r"\bcon ella\b", texto))
        if perfil and anterior == perfil.profesional_id and re.search(r"\b(?:cuesta|cobra|precio|tarifa|valor|vale)\b", texto):
            mismo_tema = mismo_tema or normalize(perfil.profesional.specialty) in texto
        if perfil and (mencion or (perfil.profesional_id == anterior and mismo_tema)):
            return mostrar_principal(d, perfil, texto)
    d.pop("perfil_consultado", None)
    return None


def actions(d,which,phone):
    d.clear()
    if which in ('services','book'):
        rows=[[s.id,s.name] for s in c.active_services()]
        if not rows:return 'Aún no hay servicios publicados. Escribe HUMANO para consultar al equipo.'
        return choose(d, 'service_info' if which == 'services' else 'service_booking', rows,
                      '¿Sobre qué servicio te gustaría saber más?' if which == 'services' else '¿Para qué servicio buscamos la cita?')
    if which=='plans':
        rows=[[p.id,p.name] for p in c.active_plans()]
        return choose(d,'plan_info',rows,'Planes vigentes. Elige uno para ver sus condiciones:') if rows else 'No hay planes vigentes publicados. Escribe HUMANO.'
    if which=='info':
        cfg=c.settings()
        text=f'{cfg.clinic_name}\nHorario: {cfg.opening_text or "No publicado"}\nUbicación: {cfg.address or "No publicada"}\nContacto: {cfg.contact or "No publicado"}'
        rows=[[f.id,f.question] for f in c.active_faqs()]
        return choose(d,'faq',rows,text+'\n\nPreguntas frecuentes:') if rows else text+'\n\nEscribe HUMANO o MENÚ.'
    if which in ('mine','cancel','move'):
        rows=[[a.code,appt_info(a)] for a in c.own_appointments(phone)]
        if not rows:return 'No tienes citas futuras confirmadas en este chat. Si quieres, puedo buscarte un horario.'
        if which=='mine':
            return choose(d,'mine_detail',rows,'Tus citas confirmadas ('+c.settings().timezone+'). Elige una para ver opciones:')
        return choose(d,'pick_'+which,rows,'Selecciona tu cita ('+c.settings().timezone+'):')
    if which=='preference':
        d['stage']='preference'
        return ('¿Deseas recibir avisos dentro del portal? Verás los recordatorios cuando abras este chat.' if phone.startswith('web:') else '¿Deseas recibir recordatorios de tus citas por WhatsApp?')+' Escribe ACTIVAR o DESACTIVAR. Puedes cambiar tu elección en cualquier momento.'
    if which=='human':
        ticket=c.current_ticket(phone)
        if ticket:return f'Tu solicitud {ticket.code} ya está registrada. Horario: {c.settings().opening_text or "consulta con el consultorio"}.'
        d['stage']='human_confirm'
        dest='este chat web' if phone.startswith('web:') else 'este número'
        return (f'¿Abrimos una solicitud de atención administrativa para que recepción te contacte en {dest}? '
                'Escribe SÍ para una consulta general, NO para salir o elige un motivo antes de confirmar:\n'
                '1. Citas y horarios\n2. Planes y tarifas\n3. Información del consultorio\n\nAl confirmar, autorizas compartir tus mensajes de este caso con recepción. El hilo se muestra durante 24 h. Solo envía información administrativa; no envíes datos clínicos.')


def franja_preferida(texto):
    t = normalize(texto)
    match = re.search(r"\b(?:por|en|de) la (manana|tarde|noche)\b", t)
    return match[1] if match else None


def hora_mencionada(raw):
    texto = normalize(raw)
    hora = r"(?:[01]?\d|2[0-3]|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)"
    minutos = r"(?::[0-5]\d| y (?:media|cuarto))?"
    meridiano = r"(?:a\.?\s*m\.?|p\.?\s*m\.?|de la (?:tarde|manana|noche))"
    patron = rf"\ba las? ({hora}{minutos}(?:\s*{meridiano})?)(?![\w:\d])|\b({hora}{minutos}\s*{meridiano})(?!\w)"
    horarios = [a or b for a, b in re.findall(patron, texto)]
    if len(horarios) == 1 and not re.search(r"\b(?:no|excepto|antes de|despues de|entre|hasta|desde)\b|\bo (?:a )?las?\b", texto):
        return "a las " + horarios[0]
    return None


def primera_fecha(d):
    dia = today()
    for offset in range(15):
        candidato = dia + timedelta(days=offset)
        if c.availability(d["service"], candidato, d.get("professional") or None, exclude_code=d.get("code")):
            return candidato
    return None


def pronto(raw):
    return bool(re.search(r"\b(?:lo (?:mas (?:pronto|cerca)|antes) posible|cuanto antes|primer(?:a)? (?:cita|hora|turno|espacio|cupo) (?:libre|disponible)|(?:primer|proximo) (?:cupo|turno)\b)", normalize(raw)))


def ofrecer_horarios(d, phone, day, periodo=None, hora=None):
    d.update(stage="date")
    for field in ("rows", "page", "prompt", "start", "summary", "name", "correo", "celular"):
        d.pop(field, None)
    if day < today() or day > today() + timedelta(days=366):
        return "Puedo buscar desde hoy hasta un año adelante. ¿Qué otra fecha te sirve?"
    opciones = c.availability(d["service"], day, d.get("professional") or None, exclude_code=d.get("code"))
    if d.get("code"):
        original = c.owned(phone, d["code"])
        opciones = [r for r in opciones if not (
            r["professional_id"] == original.professional_id and r["start"] == original.local_start.isoformat(timespec="minutes"))]
    sugerido = d.pop("periodo_sugerido", None)
    reloj = d.pop("hora_sugerida", None)
    if not opciones:
        return f"No encontré horarios libres para {d['service_name']} el {day:%d/%m}. ¿Buscamos otro día?"
    periodo = periodo or sugerido
    texto = f"Estos son los horarios libres para {d['service_name']} el {day:%d/%m/%Y} ({c.settings().timezone}). ¿Cuál te sirve?"
    if periodo:
        inicio, fin = {"manana": (0, 12), "tarde": (12, 18), "noche": (18, 24)}[periodo]
        franja = [r for r in opciones if inicio <= int(r["start"][11:13]) < fin]
        if franja:
            opciones = franja
        else:
            texto = "No encontré cupos en esa franja. " + texto
    rows = [[[r["professional_id"], r["start"], r["professional_name"]],
             r["start"].replace("T", " ") + " · " + r["professional_name"]] for r in opciones]
    hora = hora or reloj
    if hora:
        elegibles = [row for row in rows if select_option({"stage":"slot","rows":[row]}, hora) is not None]
        if elegibles:
            rows = elegibles
        else:
            texto = f"No encontré un cupo {hora} para esa fecha. " + texto
    d["dia_consultado"] = day.isoformat()
    return choose(d, "slot", rows, texto)


def iniciar_profesional(d):
    pregunta = professional(d)
    if d.get("stage") != "professional":
        return pregunta
    if d.pop("buscar_primera", False):
        fecha = primera_fecha(d)
        if fecha:
            d["fecha_sugerida"] = fecha.isoformat()
        else:
            pregunta = "No vi cupos en los próximos 15 días. Podemos buscar otra fecha. " + pregunta
    if d.get("fecha_sugerida"):
        fecha = datetime.fromisoformat(d["fecha_sugerida"])
        return f"Voy a buscar para el {fecha:%d/%m}. " + pregunta
    return pregunta


def buscar_cita(phone, raw, d):
    contexto = contexto_actual(d)
    refs = entidades(raw)
    servicios = [key for tipo, key in refs if tipo == "service"]
    if not refs and contexto.get("tipo") == "service" and contexto.get("id"):
        # Solo aplicar la referencia anterior cuando la petición se refiere a ella.
        if re.search(r"\b(reservarl[ao]|agendarl[ao]|me l[ao] (?:puedes? |podrias? )?(?:agendar|reservar)|ese servicio|esa cita|esa limpieza|el mismo|la misma)\b", normalize(raw)) or re.fullmatch(r"(?:si |quiero |quisiera |me gustaria )?(?:reservar|agendar)(?: por favor)?", normalize(raw)):
            servicios = [contexto["id"]]
    pregunta = actions(d, "book", phone)
    if d.get("stage") != "service_booking":
        return pregunta
    fecha = mentioned_date(raw, today())
    if fecha:
        d["fecha_sugerida"] = fecha.isoformat()
    if not fecha and pronto(raw):
        d["buscar_primera"] = True
    hora = hora_mencionada(raw)
    if hora:
        d["hora_sugerida"] = hora
    periodo = franja_preferida(raw)
    if periodo:
        d["periodo_sugerido"] = periodo
    if len(servicios) != 1:
        return pregunta
    ref = next((row for row in d["rows"] if row[0] == servicios[0]), None)
    if not ref:
        return pregunta
    d.update(service=ref[0], service_name=ref[1], tema={"tipo":"service", "id":ref[0]})
    pregunta = iniciar_profesional(d)
    if d.get("stage") != "professional":
        return pregunta
    if d.get("fecha_sugerida"):
        fecha = datetime.fromisoformat(d["fecha_sugerida"]).date()
    doctor = re.search(r"\bcon (?:el |la )?(?:(?:doctor[a]?|dr[a]?)[. ]+)?(.+?)(?=\s+(?:el |para |este |esta |por |a las |mañana|hoy)|[?.,!]|$)", raw, re.I)
    key = None
    if doctor:
        try:
            key = select_option(d, doctor[1])
        except AmbiguousOption:
            pass
    elif fecha:
        # En una búsqueda de disponibilidad se pueden ofrecer todas las opciones
        # del día. Cada horario identifica al profesional antes de confirmar.
        key = 0
    if key is None:
        return pregunta
    if key:
        perfil = principal_actual()
        if perfil and perfil.profesional_id == key:
            return mostrar_principal(d, perfil)
    d.update(professional=key, stage="date")
    for field in ("rows", "page", "prompt"):
        d.pop(field, None)
    if fecha:
        d.pop("fecha_sugerida", None)
        return ofrecer_horarios(d, phone, fecha)
    return "¿Qué día te gustaría venir?"


def conversar(phone, raw, d):
    stage = d.get("stage", "menu")
    intents = interpretar(raw)
    t = normalize(raw)
    if "clinical" not in intents and ("?" in raw or "¿" in raw or re.match(r"^(?:que|como|donde|cuando|puedo|cual|cuales)\b", t)):
        publicada = next((f for f in c.active_faqs() if normalize(f.question) == t), None)
        if publicada:
            return "\n\n".join(filter(None, (publicada.answer, siguiente_paso(d))))
    # Los botones y la elección verbal de una opción conducen al mismo paso.
    otras = set(intents) - SOCIALES - {"unknown"}
    if d.get("rows") and not (otras - {"detail","services","plans","professionals"}):
        try:
            if select_option(d, raw) is not None:
                return None
        except AmbiguousOption as exc:
            return str(exc)
    if stage in {"date", "slot", "name", "book_confirm", "move_confirm"} and d.get("service"):
        fecha = mentioned_date(raw, today())
        es_correccion = re.match(r"(?:mejor|prefiero|cambiemos|podria ser|que sea|para)\b", t)
        if fecha and ((stage in {"date","slot"} and not otras) or
                      (es_correccion and otras <= {"move","book","availability"})):
            return ofrecer_horarios(d, phone, fecha, franja_preferida(raw), hora_mencionada(raw))
        if stage == "slot" and d.get("dia_consultado") and re.fullmatch(
            r"(?:mejor |prefiero |solo )?(?:(?:por|en) la (?:manana|tarde|noche)|(?:ver |mostrar )?todos los horarios)", t):
            return ofrecer_horarios(d, phone, datetime.fromisoformat(d["dia_consultado"]).date(), franja_preferida(raw))
    if stage == "date" and pronto(raw):
        fecha = primera_fecha(d)
        if fecha:
            return ofrecer_horarios(d, phone, fecha)
        return "No encontré un horario en los próximos 15 días. ¿Te sirve una fecha posterior?"
    if stage == "date" and not otras and not ("?" in raw or "¿" in raw):
        return None
    if stage == "menu" and d.get("propuesta") == "human":
        decision = confirmation(raw, "human_confirm")
        if decision is True:
            return actions(d, "human", phone)
        if decision is False:
            d.pop("propuesta", None)
            return "De acuerdo. ¿Te ayudo con algo más?"
    d.pop("propuesta", None)
    operativas = list(dict.fromkeys("book" if i == "availability" else i for i in intents if i in OPERACIONES))
    if operativas and re.match(r"^(?:como|cuanto|que pasa|me cobran|me devuelven)\b", t):
        publicada = guia_publicada(raw, intents)
        if publicada and raw.count("?") <= 1:
            return "\n\n".join(filter(None, (publicada, siguiente_paso(d))))
    if stage in CONFIRMACIONES and re.search(r"\b(?:si|cuando|antes de|despues de) (?:la |lo |me )?(?:confirm\w*|acept\w*)\b", t):
        operativas = []
    if (stage in RESERVA or stage == "cancel_confirm") and any(i in intents for i in ("price","duration","cancel_policy","move_policy","reminders_info")) and not re.search(r"\b(?:quiero|necesito|voy a|quisiera)\b", t):
        operativas = []
    if "clinical" in intents:
        # Mantener el paso pendiente. Una mención clínica por sí sola nunca confirma una cita.
        operativas = [op for op in operativas if op in {"human","book"}]
    if len(operativas) > 1:
        return "Puedo ayudarte con ambas cosas. ¿Por cuál empezamos: consultar tus citas, reservar, cambiar una cita, cancelarla o hablar con recepción?"
    if operativas and operativas[0] == "book" and stage == "offer" and not entidades(raw):
        d["tema"] = {"tipo":"service","id":d["service"]}
    # Palabras como «la primera», «con Sofía» o un nombre propio se consumen
    # por el paso actual. Las preguntas sobre otros temas sí se atienden aquí.
    if stage == "name" and contact_name(raw) and ("?" not in raw and "¿" not in raw):
        presentado = re.match(r"^(?:mi nombre es |me llamo |soy |a nombre de )", t)
        nombre_compuesto = len(raw.split()) >= 2 and all(w[:1].isupper() for w in raw.strip().split())
        if (presentado or nombre_compuesto) and otras <= {"contact"}:
            return None
    if stage in RESERVA and not otras and not set(intents) & SOCIALES and not re.search(r"[¿?]|^(?:que|como|donde|cuando|cuanto|aceptan|hay|puedo)\b", t) and "?" not in raw and "¿" not in raw:
        if stage == "service_booking":
            refs = entidades(raw)
            if len(refs) == 1 and refs[0][0] == "service":
                return buscar_cita(phone, raw, d)
        return None
    if stage in {"plan_info","service_info","faq"} and t.startswith(("la primera","el primero","el segundo","la segunda")) and not otras:
        return None
    consulta = contestar_consultas(raw, intents, d, phone.startswith("web:"))
    if consulta and "greeting" in intents:
        consulta = "¡Hola! " + consulta
    if operativas:
        op = operativas[0]
        accion = buscar_cita(phone, raw, d) if op == "book" else actions(d, op, phone)
        return "\n\n".join(filter(None, (consulta, accion)))
    if consulta:
        if stage == "menu" and re.search(r"hablar con (?:el equipo|recepción)|ponerte en contacto con el equipo", consulta, re.I):
            d["propuesta"] = "human"
        return "\n\n".join(filter(None, (consulta, siguiente_paso(d))))
    if "negated" in intents:
        return "Entendido. " + (siguiente_paso(d) or "¿Qué te gustaría consultar?")
    amabilidad = social(intents, c.settings().clinic_name) if set(intents) & SOCIALES else ""
    if amabilidad:
        return "\n\n".join(filter(None, (amabilidad, siguiente_paso(d))))
    return None


def elegir_servicio_del_profesional(draft, phone, profesional, servicio, inicio=None):
    if not profesional.active or not servicio.active or servicio not in profesional.services:
        raise ValueError("Este profesional ya no ofrece ese servicio en la agenda.")
    draft.clear()
    draft.update(stage="date", service=servicio.id, service_name=servicio.name,
                 professional=profesional.id, tema={"tipo":"service", "id":servicio.id})
    if inicio is None:
        return f"Busquemos un horario para {servicio.name} con {profesional.name}. ¿Qué día te sirve?"
    target = c.local_value(inicio)
    resumen = ofrecer_horarios(draft, phone, target.date())
    fila = next((row for row in draft.get("rows", ()) if row[0][1] == inicio), None)
    if fila is None:
        return "Ese horario ya no está disponible. " + resumen
    # Usa el flujo normal de nombre y confirmación. El horario sigue libre hasta confirmar.
    choose(draft, "slot", [fila], "Horario seleccionado")
    return respond(phone, "1", draft)


def desde_directorio(draft, phone, profesional_id, servicio_id, inicio):
    profesional = db.session.get(c.Professional, int(profesional_id))
    if not profesional or not profesional.active:
        raise ValueError("El profesional seleccionado ya no está disponible.")
    perfil = principal_actual()
    if perfil and perfil.profesional_id == profesional.id:
        return mostrar_principal(draft, perfil)
    servicios = [s for s in profesional.services if s.active]
    if servicio_id:
        item = next((s for s in servicios if s.id == int(servicio_id)), None)
        if item is None:
            raise ValueError("El servicio seleccionado ya no está disponible con este profesional.")
        return elegir_servicio_del_profesional(draft, phone, profesional, item, inicio)
    if not servicios:
        raise ValueError("Este profesional aún no tiene servicios disponibles para reservar.")
    if len(servicios) == 1:
        return elegir_servicio_del_profesional(draft, phone, profesional, servicios[0])
    draft.clear()
    draft["desde_directorio"] = profesional.id
    return choose(draft, "service_booking", [[s.id, s.name] for s in servicios],
                  f"¿Qué servicio quieres agendar con {profesional.name}?")


def elegir_doctor(d, phone, key):
    perfil = principal_actual()
    if perfil and perfil.profesional_id == key:
        return mostrar_principal(d, perfil)
    if d["stage"] == "doctor_directory":
        if not d.get("service"):
            return desde_directorio(d, phone, key, None, None)
        doctor = db.session.get(c.Professional, key)
        servicios = [s for s in doctor.services if s.active]
        if not any(s.id == d["service"] for s in servicios):
            nota = f"{doctor.name} no atiende {d['service_name']}."
            if d.get("code"):
                return nota + "\nPara reprogramar tu cita, elige a alguien que atienda ese servicio.\n\n" + professional(d)
            d.clear()
            d["desde_directorio"] = key
            return choose(d, "service_booking", [[s.id, s.name] for s in servicios],
                          nota + " ¿Quieres elegir uno de los servicios que ofrece?")
    d.update(stage="date", professional=key)
    for field in ("rows", "page", "prompt"):
        d.pop(field, None)
    fecha = d.pop("fecha_sugerida", None)
    if fecha:
        return ofrecer_horarios(d, phone, datetime.fromisoformat(fecha).date())
    return "¿Qué día te queda bien? Puedes decirme «el viernes», «mañana» o una fecha."


VERIFICATION_STAGES = {"verify_whatsapp", "verify_email"}


def reserva_binding(d):
    """La autorización sólo sirve para estos contactos y esta reserva exacta."""
    return {key: d.get(key) for key in ("service", "professional", "start", "name", "correo", "celular")}


def verificacion_mensaje(d, status):
    d["stage"] = "verify_email"
    actual = status["email"]
    destino = actual["destination"]
    medio = "correo electrónico"
    if status["status"] == "expired":
        return "El código venció. Pulsa «Reenviar código» para recibir uno nuevo por correo. Tu cita todavía no está agendada."
    if status["status"] == "locked":
        return "Se agotaron los intentos de verificación. Solicita un nuevo código cuando esté disponible. Tu cita todavía no está agendada."
    entrega = actual["status"]
    if entrega == "simulated":
        aviso = f"Modo de prueba: no se envían mensajes. Código de {medio}: {actual['simulation_code']}."
    elif entrega == "accepted":
        aviso = f"El proveedor aceptó el envío del código a {destino} por {medio}."
    elif entrega in {"queued", "sending"}:
        aviso = f"Estamos preparando el envío del código a {destino} por {medio}."
    elif entrega == "uncertain":
        aviso = f"No pudimos confirmar la entrega a {destino}. Si recibiste el código por {medio}, puedes ingresarlo; de lo contrario, solicita un reenvío."
    else:
        aviso = f"No se pudo enviar el código a {destino} por {medio}. Revisa tus datos y solicita un reenvío."
    minutos = max(1, (status["expires_in"] + 59) // 60)
    tiempo = "1 minuto" if minutos == 1 else f"{minutos} minutos"
    return (aviso + f"\n\nEscribe el código de 6 dígitos de {medio}. "
            f"El código vence en {tiempo}. Al validarlo confirmaremos tu cita, si el horario sigue disponible.\n"
            "Puedes escribir REENVIAR CÓDIGO, VERIFICAR ENVÍO, CAMBIAR CORREO o CAMBIAR CELULAR.")


def siguiente_dato(d, phone):
    for campo, etapa in (("name", "name"), ("correo", "email"), ("celular", "mobile")):
        if not d.get(campo):
            d["stage"] = etapa
            return siguiente_paso(d)
    d["stage"] = "book_confirm"
    try:
        status = verification.start_challenge(fingerprint(phone), reserva_binding(d), d["correo"], d["celular"])
    except verification.VerificationError as exc:
        return str(exc) + "\nTu cita todavía no está agendada. Escribe ENVIAR CÓDIGO para volver a intentarlo o CAMBIAR CORREO / CAMBIAR CELULAR para corregir tus datos."
    d["verification_id"] = status["id"]
    return (f"Revisa tu cita, {d['name']}.\n{d['summary']}\n\n" + verificacion_mensaje(d, status)
            + "\nEl celular se guarda únicamente como dato de contacto.")


def verificar_reserva(phone, raw, d):
    """Los errores de OTP se capturan aquí para conservar intentos y enfriamiento."""
    if not all(d.get(k) for k in ("name", "correo", "celular", "verification_id")):
        d.pop("verification_id", None)
        return siguiente_dato(d, phone)
    owner = fingerprint(phone)
    # Los borradores de la versión anterior continúan con el correo pendiente.
    d["stage"] = "verify_email"
    channel = "email"
    t = normalize(raw)
    reenvio = t in {"reenviar", "reenviar codigo", "reenvia el codigo", "no me llego el codigo", "no me llega el codigo"}
    try:
        if reenvio:
            status = verification.resend_channel(owner, d["verification_id"], channel)
        elif t in {"verificar envio", "estado del envio", "ya llego", "codigo", "como va el envio"}:
            status = verification.challenge_status(owner, d["verification_id"])
        elif re.fullmatch(r"[0-9]{6}", raw.strip()):
            c.lock_rules()
            status = verification.verify_channel(owner, d["verification_id"], channel, raw.strip())
            if status.get("error"):
                return status["message"] + "\n" + siguiente_paso(d)
            if status["email"]["verified"]:
                verification.consume_verified(owner, d["verification_id"], reserva_binding(d))
                a = c.book(phone, d["name"], d["service"], d["professional"], d["start"])
                guardar_contacto(a, d["correo"], d["celular"])
                d.clear()
                aviso_correo = ("\n\nTe enviaremos los datos de tu cita al correo, con un archivo para añadirla a tu calendario."
                                if a.patient.channel != "sim" else "")
                return "Correo verificado. Cita registrada. Comprobante:\n" + appt_info(a) + aviso_correo + "\nEscribe RECORDATORIOS para elegir si deseas avisos en el chat."
        else:
            if "?" in raw or "¿" in raw:
                respuesta = conversar(phone, raw, d)
                if respuesta:
                    return respuesta
            return "Escribe únicamente los 6 dígitos del código recibido por correo electrónico para confirmar tu cita."
        return verificacion_mensaje(d, status)
    except verification.VerificationError as exc:
        if exc.code == "expired" and reenvio:
            d.pop("verification_id", None)
            return siguiente_dato(d, phone)
        return str(exc) + "\n" + siguiente_paso(d)


def respond(phone,raw,d):
    if d.get("stage") == "verify_whatsapp":
        d["stage"] = "verify_email"
    t=normalize(raw); stage=d.get('stage','menu')
    ticket=c.current_ticket(phone)
    if ticket and ticket.status=='pending' and t in ('retomar','retomar bot'):
        c.change_ticket(ticket.id,'resolved',phone)
        d.clear()
        return 'Has retomado el asistente y cerrado tu solicitud de atención.\n\n'+MENU
    if ticket and ticket.status=='active':
        if t not in ('retomar','retomar bot'):
            record_handoff(ticket.id,'patient',raw)
            return ''
        c.change_ticket(ticket.id,'resolved',phone);d.clear();return 'Has retomado el asistente.\n\n'+MENU
    if phone.startswith('web:'):
        seleccionado = re.fullmatch(
            r"agendar profesional ([1-9][0-9]{0,8})(?: servicio ([1-9][0-9]{0,8})(?: hora (\d{4}-\d{2}-\d{2}t\d{2}:\d{2}))?)?", t
        )
        if seleccionado:
            profesional_id, servicio_id, inicio = seleccionado.groups()
            return desde_directorio(d, phone, profesional_id, servicio_id, inicio.upper() if inicio else None)
        direct=re.fullmatch(r'(agendar servicio|ver plan) ([0-9]{1,10})',t)
        if direct:
            cmd,key=direct.groups()
            rows=c.active_services() if cmd=='agendar servicio' else c.active_plans()
            item=next((v for v in rows if v.id==int(key)),None)
            if not item:raise ValueError('La opción seleccionada ya no está disponible.')
            d.clear()
            if cmd=='agendar servicio':
                d.update(service=item.id,service_name=item.name)
                return professional(d)
            choose(d,'plan_info',[[item.id,item.name]],'Plan solicitado')
            return respond(phone,'1',d)
        direct=re.fullmatch(r'(cancelar|reprogramar) cita (dg-[0-9a-f]{12})',t)
        if direct:
            cmd,key=direct.groups()
            a=c.owned(phone,key)
            d.clear();choose(d,'pick_cancel' if cmd=='cancelar' else 'pick_move',[[a.code,appt_info(a)]],'Cita seleccionada')
            return respond(phone,'1',d)
    # El texto literal distingue «confirmo» de «¿confirmo?». Las decisiones se
    # revisan antes de interpretar preguntas o cambiar el trámite.
    if t in ("inicio", "menu", "volver", "reiniciar", "retomar"):
        d.clear()
        return MENU
    principal = consulta_principal(d, t, raw)
    if principal:
        return principal
    if pide_directorio(t) or (stage == "menu" and t == "10"):
        return abrir_directorio(d)
    if stage == "doctor_directory" and d.get("service") and t == "volver a mi servicio":
        return professional(d)
    estable = re.fullmatch(r"(elegir profesional|ver doctor) ([0-9]{1,10})", t)
    if estable and stage != {"elegir profesional": "professional", "ver doctor": "doctor_directory"}[estable[1]]:
        return "Esa selección pertenece a una lista anterior. Escribe DOCTORES para abrir el directorio."
    if stage in {"professional", "doctor_directory"}:
        try:
            # Un número escrito en WhatsApp o un botón anterior a esta versión se
            # interpreta respecto de la lista enviada, antes de actualizar el catálogo.
            key = int(estable[2]) if estable else select_option(d, raw)
        except AmbiguousOption as exc:
            return str(exc)
        refrescar_doctores(d)
        if key is not None and key not in {k for k, _ in d["rows"]}:
            return "Esa opción ya no está disponible. Elige de la lista actualizada.\n\n" + choices(d)
        if key is None:
            try:
                key = select_option(d, raw)
            except AmbiguousOption as exc:
                return str(exc)
        if key is not None:
            return elegir_doctor(d, phone, key)
    if stage in CONFIRMACIONES or stage == "preference":
        decision = confirmation(raw, stage)
        if decision is not None:
            t = "si" if decision else "no"
    else:
        decision = None
    if ((decision is False and stage != "preference") or
            (stage != "preference" and t in {"no", "rechazar", "salir", "abandonar"} and "?" not in raw and "¿" not in raw)):
        d.clear()
        return "De acuerdo. Si quieres revisar otra opción, aquí estoy."

    es_comando = t in LABELS and (not t.isdigit() or stage == "menu")
    if es_comando and (decision is None or stage not in CONFIRMACIONES):
        # Un atajo de la interfaz inicia un trámite nuevo.
        return actions(d, LABELS[t], phone)
    if stage == "menu" and t in {"direccion", "ubicacion", "horario", "horarios", "contacto", "telefono"}:
        return actions(d, "info", phone)
    if stage == "offer" and t in {"reservar", "si", "si por favor"} and "?" not in raw and "¿" not in raw:
        return professional(d)

    if stage in {"name", "email", "mobile", "book_confirm"} | VERIFICATION_STAGES:
        if t == "usar mis datos" and stage == "name" and phone.startswith("web:"):
            from cuenta_paciente import PatientAccount
            cuenta = db.session.get(PatientAccount, phone[4:])
            if cuenta is None:
                return "Para continuar, escribe el nombre que debe aparecer en tu reserva."
            d.update(name=cuenta.nombre, correo=cuenta.correo, celular=cuenta.celular)
            return siguiente_dato(d, phone)
        cambiar = {"cambiar nombre": "name", "cambiar correo": "correo", "cambiar celular": "celular"}
        if t in cambiar:
            d.pop(cambiar[t], None)
            d.pop("verification_id", None)
            return siguiente_dato(d, phone)
        if stage in VERIFICATION_STAGES:
            return verificar_reserva(phone, raw, d)
        if stage == "book_confirm":
            # Un borrador antiguo nunca conserva la confirmación fija 0000.
            return siguiente_dato(d, phone)
        if stage in {"email", "mobile"}:
            # Los datos se interpretan literalmente, incluso si el correo contiene
            # palabras que el asistente reconoce como servicios o comandos.
            if stage == "email":
                try:
                    d["correo"] = valida_correo(raw)
                except ValueError as exc:
                    error = str(exc)
                else:
                    return siguiente_dato(d, phone)
            elif stage == "mobile":
                try:
                    d["celular"] = valida_celular(raw)
                except ValueError as exc:
                    error = str(exc)
                else:
                    return siguiente_dato(d, phone)
            else:
                error = "Ese código no es válido. " + siguiente_paso(d)
            if ("?" in raw or "¿" in raw) and "@" not in raw:
                respuesta = conversar(phone, raw, d)
                if respuesta:
                    return respuesta
            return error

    tiene_filas = bool(d.get("rows"))
    es_opcion = t.isascii() and t.isdigit()
    if tiene_filas and not es_opcion:
        es_opcion = any(normalize(label) == t or isinstance(key, str) and normalize(key) == t for key, label in d["rows"])
    paso_directo = (decision is not None or es_opcion or t in {"mas", "atras"} or
                    (stage == "preference" and t in {"activar", "desactivar"}))
    if not paso_directo:
        reply = conversar(phone, raw, d)
        if reply is not None:
            return reply
    if stage == "menu":
        return ("¿Me das un poco más de detalle? Puedo consultar una tarifa, buscarte un horario "
                "o revisar tus citas. Si prefieres hablar con recepción, escribe HUMANO.")
    if stage in ('service_info','service_booking','plan_info','faq','mine_detail','pick_cancel','pick_move','professional','doctor_directory','slot'):
        if t in ('mas','atras'):
            d['page']=max(0,min((len(d['rows'])-1)//PAGE,d['page']+(1 if t=='mas' else -1)))
            return choices(d)
        try:
            key = select_option(d, raw)
        except AmbiguousOption as exc:
            return str(exc)
        if key is None:
            return "¿Cuál de estas opciones te sirve? Puedes escribir el nombre o el número.\n\n" + choices(d)
        d.pop('rows',None);d.pop('page',None);d.pop('prompt',None)
        if stage.startswith('service_'):
            s=next((s for s in c.active_services() if s.id==key),None)
            if not s:raise ValueError('Ese servicio ya no se encuentra activo.')
            if professional_id := d.pop("desde_directorio", None):
                return desde_directorio(d, phone, professional_id, s.id, None)
            d.update(service=s.id, service_name=s.name, tema={'tipo':'service','id':s.id})
            if stage=='service_info':
                d['stage']='offer'
                return f'{s.name}\n{s.description or "Descripción no disponible."}\nDuración: {s.duration} min\nTarifa: {money(s)}\n\nEscribe RESERVAR para elegir una cita de este servicio o MENÚ para volver.'
            return iniciar_profesional(d)
        if stage=='plan_info':
            p=next((p for p in c.active_plans() if p.id==key),None);d.clear()
            if not p:raise ValueError('El plan ya no está disponible.')
            d['tema']={'tipo':'plan','id':p.id}
            guia = faqs_por_tema("plans").get("plans")
            pasos = guia.answer if guia else "Puedes reservar una cita de un servicio incluido desde el chat."
            return (f'{p.name}\nIncluye: {p.benefits or "No publicado"}\nCondiciones: {p.conditions or "No publicadas"}'
                    f'\n{vigencia_plan(p)}\nPrecio: {money(p)}\n\n{pasos}\n\nEscribe AGENDAR para elegir servicio y horario.')
        if stage=='faq':
            f=next((f for f in c.active_faqs() if f.id==key),None);d.clear()
            return (f.answer if f else 'Respuesta ya no publicada.')+'\n\nPuedes hacer otra pregunta o escribir MENÚ.'
        if stage in ('mine_detail','pick_cancel','pick_move'):
            a=c.owned(phone,key)
            if a.status!='confirmed':raise ValueError('La cita ya no está confirmada.')
            if stage=='mine_detail':
                d.clear();return appt_info(a)+'\n\nEscribe CANCELAR o REPROGRAMAR para modificar una cita.'
            d.update(code=a.code,old=appt_info(a),service=a.service_id,service_name=a.service.name)
            if stage=='pick_cancel':
                c.policy_check(a,'cancel');d['stage']='cancel_confirm'
                return f'{appt_info(a)}\nSe permiten cancelaciones con {c.settings().cancel_hours} h de anticipación. ¿Cancelar esta cita? Escribe SÍ o NO.'
            c.policy_check(a,'reschedule')
            return f'Se permiten cambios con {c.settings().reschedule_hours} h de anticipación.\n'+professional(d)
        if stage=='slot':
            prof,start,pro_name=key
            d.update(professional=prof,start=start,professional_name=pro_name)
            d['summary']=f"{d['service_name']} · {pro_name} · {start.replace('T',' ')} ({c.settings().timezone})"
            if d.get('code'):
                d['stage']='move_confirm'
                return f"Actual: {d['old']}\nNuevo horario: {d['summary']}\n¿Reprogramar esta cita? Escribe SÍ o NO."
            d['stage'] = 'name'
            canal = 'web' if phone.startswith('web:') else 'demo' if phone.startswith('sim:') else 'whatsapp'
            aviso = aviso_reserva(c.settings().privacy_notice, canal)
            return f"{d['summary']}\n\n¿Qué nombre de contacto anotamos en la reserva?\n\n{aviso}"
    if stage == "date":
        try:
            day = parse_date(raw, today())
        except ValueError as exc:
            return str(exc)
        return ofrecer_horarios(d, phone, day, franja_preferida(raw), hora_mencionada(raw))
    if stage == "name":
        name = contact_name(raw)
        if not name:
            return "¿Qué nombre anotamos para la reserva? Puedes escribir, por ejemplo, «Me llamo Ana Ruiz»."
        d["name"] = name
        return siguiente_dato(d, phone)
    if stage=='preference':
        if decision is None:
            return "¿Quieres recibir avisos de tus citas? Puedes responder «activar» o «desactivar»."
        yes = decision
        c.set_preference(phone, yes)
        d.clear()
        return 'Preferencia guardada: recordatorios '+('activados.' if yes else 'desactivados.')+' Escribe MENÚ para continuar.'
    if stage=='human_confirm' and t in ('1','2','3'):
        reason={'1':'Citas y horarios','2':'Planes y tarifas','3':'Información del consultorio'}[t]
        d['reason']=reason
        return f'¿Confirmas la solicitud sobre «{reason}»? Escribe SÍ o NO.'
    if stage in ('cancel_confirm','move_confirm','human_confirm'):
        if decision is not True:
            return "Cuando estés seguro, responde «sí, confirmo» o «no». " + siguiente_paso(d)
        if stage=='human_confirm':
            case=c.open_ticket(phone,d.get('reason','Atención administrativa'))
            if not db.session.get(HandoffConsent,case.id):db.session.add(HandoffConsent(ticket_id=case.id))
            reply=f'Solicitud {case.code} registrada. Horario de atención: {c.settings().opening_text or "No publicado"}. Cuando el equipo tome el caso, el asistente quedará en pausa. Escribe RETOMAR para volver.'
        elif stage=='cancel_confirm':
            a=c.cancel(phone,d['code']);reply=f'Cita {a.code} cancelada. El horario quedó libre.'
        else:
            a=c.reschedule(phone,d['code'],d['professional'],d['start']);reply='Cita reprogramada. Nuevo comprobante:\n'+appt_info(a)
        d.clear();return reply
    return siguiente_paso(d) or "¿Quieres consultar otra cosa, buscar un horario o hablar con recepción?"


def process_message(phone, text, event_id, channel='demo', *, received_at=None):
    """Una única transacción incluye efecto, borrador, deduplicación y respuesta pendiente."""
    who=identity(phone,channel);owner=fingerprint(who)
    if not isinstance(event_id,str) or not (1<=len(event_id)<=512):raise ValueError('Identificador de evento inválido.')
    if not isinstance(text,str) or len(text)>4096:raise ValueError('Mensaje inválido.')
    event_key=fingerprint(channel+':'+event_id)
    try:
        state=state_for(owner)
        prev=db.session.get(InboundEvent,event_key)
        if prev:
            reply=open_text(prev.reply) if prev.owner==owner and prev.reply else ''
            db.session.commit()
            return presentar_mensaje('assistant', reply, 'demo') if channel == 'demo' else reply
        now=utc()
        origin=min(received_at,now) if received_at is not None else now
        draft=json.loads(open_text(state.draft)) if state.draft and state.last_seen>now-timedelta(minutes=30) else {}
        try:
            with db.session.begin_nested():
                reply=respond(who,text,draft)
        except ValueError as e:
            draft={};reply=str(e)+'\nEscribe AGENDAR para consultar disponibilidad, MENÚ o HUMANO.'
        reply=reply[:4050]
        state.draft=seal(json.dumps(draft,ensure_ascii=False)) if draft else None
        state.last_seen=origin
        # El portal devuelve la bandeja actual al reintentar. Su contenido tiene una sola copia temporal.
        enc=seal(reply) if reply and channel!='web' else None
        db.session.add(InboundEvent(key=event_key,owner=owner,reply=enc))
        if channel=='web':
            from portal import append_message
            append_message(who,'patient',text)
            if reply:append_message(who,'assistant',reply)
        if channel=='whatsapp' and reply:
            db.session.add(Outbox(key=event_key,owner=owner,phone_cipher=seal(who),content_cipher=enc,
                                  kind='reply',expires_at=origin+timedelta(hours=23,minutes=55)))
        db.session.commit()
        return reply
    except Exception:
        db.session.rollback();raise
