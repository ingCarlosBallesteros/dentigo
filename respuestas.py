"""Respuestas administrativas basadas en los datos publicados del consultorio."""
import re
from difflib import SequenceMatcher

import clinic
from lenguaje import buscar_faq, normalizar
from perfil_principal import principal_actual


# Los alias solo se aplican cuando existe una entrada con ese nombre.
_ALIAS = {
    "higiene oral": ("limpieza", "limpieza dental", "limpieza de dientes", "profilaxis", "higiene bucal"),
    "valoracion odontologica": ("valoracion", "consulta inicial", "primera consulta", "primera visita", "primera vez"),
    "control de seguimiento": ("control", "revision de seguimiento", "cita de seguimiento"),
}
_NAME_FILLERS = set("de del las los el la en para plan servicio consulta tratamiento dental oral odontologico odontologica".split())
_ASPECTS = {"detail", "price", "duration", "benefits", "conditions", "validity", "professionals", "price_duration"}
_POLICY = {"cancel_policy": ("cancelar", "cancel_hours"), "move_policy": ("reprogramar", "reschedule_hours")}
_TOPIC = {"payments": "las formas de pago", "preparation": "qué debes llevar a la cita",
          "coverage": "los convenios y las coberturas", "financing": "las opciones de financiación"}
_FOLLOWUP = re.compile(
    r"\b(?:cu[aá]nto|cuesta|sale|vale|cobra[n]?|precio|dura|tiempo|tarda|"
    r"incluye|cubre|contiene|beneficios|condiciones|vigencia|vigente|"
    r"profesional|quien|quienes|atiende|duracion|tarifa|costo|valor|cu[aá]l|es[ea]|est[ea]|ambos|dos|cu[aá]les|"
    r"el otro|la otra|primero|segundo|primera|segunda|vigencia|sirve|vence|hasta|cuando)\b"
)
_FOLLOWUP_WORDS = set("""
y e o si ah bueno listo por favor me te tu usted los las el la del de en un una a
ese esa eso este esta esto su sus es son seria ser para que cuanto cuantos cuantas cuesta
cuestan costaria precio precios pago pagar pagaria costo costos tiene tienen sale salen vale valen valor valores
tarifa tarifas cobran cobras cobranme puedes podria podrias decir decirme saber quiero quisiera
sabes el aproximado aproximada aproximadamente promedio cuanto dura duran tarda tardan minutos tiempo
demora demoran duracion llevaria cita citas servicio servicios plan planes
incluye incluyen cubre cubren contiene contienen beneficios condiciones vigencia vigente vigentes aplica
profesional profesionales doctor doctora odontologo quien quienes atiende atienden realiza realizan da puede pueden hacer hacerla hacerlo conmigo
cuenta cuentame mas acerca sobre detalle detalles funciona validez tambien entonces gracias
serian otra otro ambos dos primero segundo primera segunda estos esas estas de entre cual cuales
esos economico economica barato barata menos mas corto corta largo larga conveniente tendria porfa
hasta cuando sirve vence caduca cobran antes termina empieza periodo este esa sirven estas todavia porfis pesos cop dure hacen hace mismo misma ellas ellos diferencia
""".split())
# Un nombre desconocido nunca se resuelve silenciosamente con la referencia anterior.
_PROCEDURE = re.compile(r"\b(?:implantes?|ortodoncia|brackets|endodoncia|blanqueamiento|coronas?|protesis|extraccion(?:es)?|carillas?|resinas?|calzas?|periodoncia|radiografias?|incrustaciones?|retenedores?|alineadores?|diseno de sonrisa)\b")
_CATALOG_QUESTION = re.compile(r"\b(?:hacen|realizan|ofrecen|manejan|prestan|tienen) (?:el servicio de |el tratamiento de |servicios de )?[a-z]{3,}")
_RELATIVE_PRICE = re.compile(r"\bmas (?:barat[oa]s?|economic[oa]s?)\b|\b(?:cuesta|vale) menos\b|\bmenor (?:tarifa|precio|costo)\b")


def _is_elliptic(text):
    return bool(_FOLLOWUP.search(text)) and set(text.split()) <= _FOLLOWUP_WORDS


def _catalog():
    return [("service", item) for item in clinic.active_services()] + [("plan", item) for item in clinic.active_plans()]


def _mentions(text, catalog):
    """Devuelve coincidencias en orden de aparición y mantiene los nombres ambiguos."""
    normalized = normalizar(text)
    tokens = set(normalized.split())
    hits = []
    for kind, item in catalog:
        name = normalizar(item.name)
        aliases = {name, *_ALIAS.get(name, ())}
        if kind == "plan" and name.startswith("plan "):
            aliases.add(name[5:])
        distinct = set(name.split()) - _NAME_FILLERS
        # Una raíz distintiva permite decir «esencial», «blanqueamiento» o «seguimiento».
        matches = []
        for alias in aliases | (tokens & distinct):
            if not alias:
                continue
            match = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", normalized)
            if match is not None:
                matches.append((match.start(), len(alias)))
        # Un desliz de una letra en una palabra distintiva de cinco o más caracteres.
        # Requiere proximidad ortográfica fuerte y conserva empates entre opciones.
        if not matches:
            words = {w for alias in aliases for w in alias.split()} - _NAME_FILLERS
            for token in tokens:
                if len(token) < 5 or token in _FOLLOWUP_WORDS:
                    continue
                for word in words:
                    if len(word) >= 5 and abs(len(token) - len(word)) <= 1 and token[:1] == word[:1]:
                        ratio = SequenceMatcher(None, token, word, autojunk=False).ratio()
                        if ratio >= max(.83, 1 - 1 / max(len(token), len(word))):
                            match = re.search(r"\b" + re.escape(token) + r"\b", normalized)
                            matches.append((match.start(), len(token)))
        if matches:
            position, length = max(matches, key=lambda pair: pair[1])
            hits.append((position, length, kind, item))
    # Si «Plan Familiar Plus» coincide exactamente, no sumar «Plan Familiar» por el mismo tramo.
    return [(kind, item) for pos, length, kind, item in sorted(hits, key=lambda hit: (hit[0], -hit[1]))
            if not any(other <= pos and pos + length <= other + size and size > length
                       for other, size, _, _ in hits)]


def entidades(texto):
    return [(kind, item.id) for kind, item in _mentions(texto, _catalog())]


def _money(item):
    if not item.publish_price or item.price is None:
        return None
    whole, cents = format(item.price, ",.2f").split(".")
    return "$" + whole.replace(",", ".") + ("," + cents if cents != "00" else "") + " COP"


def _price(item):
    price = _money(item)
    if price is None:
        return f"Recepción puede cotizarte {item.name}. El consultorio no ha publicado su tarifa."
    return f"{item.name} cuesta {price}."


def _list_names(items):
    names = [item.name for _, item in items]
    if len(names) > 8:
        return ", ".join(names[:8]) + " y otras opciones del catálogo"
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " y " + names[-1]


def vigencia_plan(item):
    if item.valid_from and item.valid_to:
        return f"Su vigencia va del {item.valid_from:%d/%m/%Y} al {item.valid_to:%d/%m/%Y}."
    if item.valid_to:
        return f"Está vigente hasta el {item.valid_to:%d/%m/%Y}."
    if item.valid_from:
        return f"La oferta está vigente desde el {item.valid_from:%d/%m/%Y} y sigue disponible mientras aparezca en el catálogo."
    return "La oferta está en vigencia mientras aparezca en el catálogo."


def _price_and_duration(kind, item):
    parts = [f"{item.duration} minutos"] if kind == "service" else []
    parts.append(_money(item) or "tarifa por consultar con recepción")
    return " · ".join(parts)


def _named_staff(text):
    found = []
    words = set(text.split())
    for person in clinic.professionals():
        names = set(normalizar(person.name).split()) - {"dra", "dr", "doctor", "doctora", "de", "la", "del", "los"}
        if names & words:
            found.append(person)
    return found


def respuesta_principal(perfil, texto=""):
    doctora = perfil.profesional
    datos = [f"{doctora.name} es la doctora principal en el directorio de DentiGO. Su especialidad es {doctora.specialty.lower()}.",
             f"Su consultorio está en {perfil.direccion}."]
    if re.search(r"\b(?:cuesta|vale|cobra\w*|precio\w*|tarifa\w*|costo\w*|valor|pago\w*|cuanto)\b", texto):
        datos.append("Para conocer el valor de la consulta, solicita la tarifa directamente a su consultorio.")
    datos.append(f"Para consultar su agenda o solicitar una cita, llama al {perfil.telefono} o escribe a {perfil.correo}.")
    return "\n".join(datos)


def _staff_answer(people, services_requested):
    lines = []
    principal = principal_actual()
    for person in people[:6]:
        if principal and person.id == principal.profesional_id:
            lines.append(respuesta_principal(principal))
            continue
        services = [item.name for item in person.services if item.active]
        if services_requested:
            if services:
                lines.append(f"Con {person.name} puedes reservar " + ", ".join(services) + ".")
            else:
                lines.append(f"Recepción puede confirmar los servicios que atiende {person.name}.")
        elif person.specialty:
            lines.append(f"{person.name} atiende en {person.specialty}.")
        else:
            lines.append(f"{person.name} figura en la agenda del consultorio.")
    return "\n".join(lines)


def _professionals(item=None):
    staff = clinic.professionals(item.id if item is not None else None)
    if not staff:
        return "Recepción puede confirmar quién atiende este servicio." if item else "Recepción puede confirmarte quién atiende en el consultorio."
    principal = principal_actual()
    if principal and any(p.id == principal.profesional_id for p in staff):
        staff = sorted(staff, key=lambda p: p.id != principal.profesional_id)
        values = [f"{staff[0].name} (doctora principal, {staff[0].specialty}, agenda directa al {principal.telefono})"]
        values.extend(f"{p.name} ({p.specialty})" if p.specialty else p.name for p in staff[1:12])
        inicio = f"Profesionales de {item.name}" if item else "Directorio de profesionales"
        return inicio + "\n" + "\n".join(values)
    values = [f"{p.name} ({p.specialty})" if p.specialty else p.name for p in staff[:12]]
    prefix = f"Para {item.name} puedes pedir cita con " if item else "El equipo que aparece en la agenda es "
    return prefix + ", ".join(values) + "."


def _item_answer(aspect, kind, item):
    if aspect == "price_duration" and kind == "service":
        price = _money(item)
        if price:
            return f"La cita de {item.name} dura {item.duration} minutos y cuesta {price}."
        return f"La cita de {item.name} dura {item.duration} minutos. Recepción puede confirmarte la tarifa."
    if aspect in {"price", "price_duration"}:
        answer = _price(item)
        if kind == "service" and item.publish_price and item.price is not None and item.description:
            answer += " " + item.description
        return answer
    if aspect == "duration":
        if kind == "service":
            return f"Para {item.name} se reservan {item.duration} minutos en la agenda."
        return f"{item.name} es un plan. " + vigencia_plan(item) + " Si te interesa cuánto dura una cita, dime qué servicio quieres consultar."
    if aspect == "professionals":
        if kind == "service":
            return _professionals(item)
        return f"Dime qué servicio de {item.name} te interesa y reviso los profesionales que lo atienden."
    if kind == "service":
        if aspect in {"conditions", "validity"}:
            return f"Recepción puede aclararte las condiciones de {item.name}."
        if aspect == "benefits":
            return f"{item.name}. {item.description}" if item.description else f"Recepción puede explicarte qué incluye {item.name}."
        return f"{item.name}. {item.description}\n{_price_and_duration(kind, item)}.".replace(". \n", ".\n")
    if aspect == "benefits":
        return f"{item.name}\n{item.benefits}" if item.benefits else f"Recepción puede confirmarte qué incluye {item.name}."
    if aspect == "conditions":
        return f"Condiciones de {item.name}\n{item.conditions}" if item.conditions else f"Recepción puede confirmarte las condiciones de {item.name}."
    if aspect == "validity":
        return " ".join(filter(None, (f"{item.name}.", vigencia_plan(item), item.conditions)))
    return "\n".join(part for part in (item.name, item.benefits, item.conditions, _money(item) or "Solicita la tarifa a recepción.") if part)


def _context_items(context, catalog):
    refs = [(context.get("tipo"), context.get("id"))]
    refs += [tuple(pair) for pair in context.get("opciones", []) if isinstance(pair, (list, tuple)) and len(pair) == 2]
    by_key = {(kind, item.id): (kind, item) for kind, item in catalog}
    return [by_key[key] for key in dict.fromkeys(refs) if key in by_key]


def _context(items, aspect):
    if len(items) == 1:
        kind, item = items[0]
        return {"tipo": kind, "id": item.id, "aspecto": aspect}
    return {"opciones": [[kind, item.id] for kind, item in items[:12]], "aspecto": aspect}


def _compare(items, text):
    lines = []
    for kind, item in items[:5]:
        detail = _price_and_duration(kind, item)
        if kind == "plan" and item.benefits:
            detail += ". " + item.benefits
        lines.append(f"• {item.name} → {detail}")
    if re.search(r"\b(barat\w*|econom\w*|men[oa]s|menor)\b", text):
        priced = [item for _, item in items if _money(item) is not None]
        if priced:
            best = min(item.price for item in priced)
            leaders = [item.name for item in priced if item.price == best]
            if len(priced) != len(items):
                lines.append("Para comparar el precio de todas las opciones, recepción debe confirmar las tarifas pendientes.")
            elif len(leaders) == 1:
                lines.append(f"La tarifa más baja entre estas opciones es la de {leaders[0]}.")
            elif len(leaders) == len(items):
                lines.append("Estas opciones tienen la misma tarifa publicada.")
    return "\n".join(lines)


def _policy(intent, cfg):
    verb, field = _POLICY[intent]
    hours = getattr(cfg, field)
    if hours is None:
        return f"Para {verb} una cita necesitas comunicarte con recepción. Puedo ponerte en contacto con el equipo."
    if hours == 0:
        return f"Puedes {verb} tu cita antes de que empiece."
    unit = "hora" if hours == 1 else "horas"
    return f"Puedes {verb} tu cita con al menos {hours} {unit} de anticipación. Si ya estás dentro de ese plazo, recepción puede revisar tu caso."


_LOGISTICS = (
    (r"parqueadero|estacionamiento|parquear|aparcar|parqueo", "si hay parqueadero para la visita"),
    (r"silla de ruedas|rampa|ascensor|accesibilidad|movilidad reducida", "las condiciones de acceso al consultorio"),
    (r"mascota|perro|gato|animal de compania|perrito|gatico", "si puedes llevar a tu mascota"),
    (r"ninos?|ninas?|menores|pediatr|bebe|hijo|hija", "las condiciones de atención para menores"),
    (r"acompanante|acompanar|acompanad[oa]", "si puedes venir con acompañante"),
    (r"factur|recibo de pago", "cómo solicitar la factura de tu atención"),
    (r"certificado|constancia|incapacidad", "qué constancias puede entregar el consultorio"),
    (r"wifi|internet inalambrico", "si hay wifi disponible durante tu visita"),
    (r"llego tarde|retraso|tolerancia", "qué hacer si llegas tarde"),
    (r"lista de espera", "si el consultorio maneja una lista de espera"),
)

def _logistics(text):
    for pattern, subject in _LOGISTICS:
        if re.search(r"\b(?:" + pattern + ")", text):
            return f"Recepción puede confirmarte {subject}. Escribe «hablar con recepción» y te ayudo a contactarla."
    return None


# Las variantes solo identifican una pregunta. Los importes, condiciones y
# respuestas se leen de las FAQ vigentes, incluidas las editadas por el equipo.
_GUIAS = (
    ("receipt", r"\b(?:recibo(?:s)? de pago|(?:imprimir|imprimo|descargar|descargo|ver|donde (?:esta|veo)) (?:mi |el |un )?(?:recibo|comprobante de pago))\b"),
    ("invoice", r"\bfactur(?:a|as|acion|an|ar)\b"),
    ("reported_payment", r"\b(?:report\w*|registr\w*|avis\w*|sub\w*) (?:un |una |mi |el |la )?(?:pago|abono|comprobante|transferencia)|\b(?:ya pague|ya (?:hice|realice) (?:la |una )?transferencia|pago (?:en revision|pendiente de verificacion))\b"),
    ("financing", r"\b(?:cuotas?|plazos|financ\w+|pago parcial|pagar por partes|hacer (?:un )?abono)\b"),
    ("coverage", r"\b(?:eps|poliza|prepagada|seguro (?:dental|odontologico)|convenios?)\b"),
    ("plans", r"\b(?:contrat\w*|adqui\w*|compr\w*|usar|uso|utiliz\w*|activ\w*|redim\w*|canje\w*) (?:uno de |los |las |mi |el |este |un |ese )*(?:plan(?:es)?|paquetes?)\b"),
    ("price_scope", r"\b(?:tarifa por (?:consultar|cotizar)|precio por (?:consultar|cotizar))\b"),
    ("confirmation", r"\b(?:como (?:se|saber|verifico|compruebo) si|como (?:queda|se confirma)) .*\b(?:confirmad[ao]|reserva|cita)\b"),
    ("minors", r"\b(?:menor(?:es)?(?: de edad)?|mi (?:nino|nina|bebe|hijo|hija)|mi (?:sobrino|sobrina)|acudiente)\b"),
    ("access_building", r"\b(?:silla de ruedas|ascensor|rampa|accesibilidad|movilidad reducida|coche de bebe)\b"),
    ("parking", r"\b(?:parqueaderos?|parqueo|parquear|parquean|aparcar|estacionamiento|estacionar|parking|(?:ir|llegar|voy) en (?:carro|moto))\b"),
    ("pets", r"\b(?:mascotas?|perr(?:o|ito)|gat(?:o|ico)|animal de compania)\b"),
    ("companion", r"\b(?:acompanantes?|ir acompanad[oa]|alguien (?:puede |podria )?acompanarme)\b"),
    ("arrival", r"\b(?:anticipacion .*llegar|llegar .*antes|antes (?:debo|puedo|tengo que) (?:estar|llegar)|a que hora .*llegar|minutos antes|llego tarde)\b"),
    ("first_visit", r"\b(?:es mi primera (?:vez|visita)|(?:que (?:pasa|hacen)|como (?:es|funciona)) (?:en )?(?:la |mi )?primera (?:visita|cita|consulta))\b"),
    ("linking", r"\bvincul\w* (?:una |mi |la |las |mis )?citas?\b"),
)


def guia_publicada(texto, etiquetas):
    """Elige una guía administrativa concreta sin ejecutar acciones del paciente."""
    from datos_consultorio import PREGUNTAS_POR_TEMA

    text = normalizar(texto)
    tags = set(etiquetas)
    if "clinical" in tags or "human" in tags:
        return None
    # La primera cita también puede ser una valoración con precio y duración.
    # En una pregunta de catálogo manda el servicio, incluso si es para un menor.
    catalogo = tags & {"book", "price", "duration", "professionals", "benefits", "compare"}
    tema = None
    if tags & {"cancel_policy", "move_policy", "cancel", "move"} and re.search(r"\b(?:multas?|cobran|recargo|penalidad|devolucion|devuelven|reembolso|abono)\b", text):
        tema = "cancel_fee"
    elif "booking_fee" in tags:
        tema = "booking_cost"
    else:
        for clave, patron in _GUIAS:
            if clave in {"minors", "first_visit"} and catalogo:
                continue
            if re.search(patron, text):
                tema = clave
                break
    if not tema and tags & {"preparation", "payments", "coverage", "financing"}:
        if re.search(r"\b(?:mis pagos|mi saldo|cuanto debo)\b", text):
            return None
        if tags & {"cancel_policy","move_policy","price","conditions","benefits"}:
            return None
        tema = next(t for t in ("financing","coverage","preparation","payments") if t in tags)
    if not tema:
        return None

    faqs = clinic.active_faqs()
    # Dar prioridad a una pregunta exactamente igual publicada por el administrador.
    for faq in faqs:
        if normalizar(faq.question) == text:
            return faq.answer
    publicada = next((f for f in faqs if f.question == PREGUNTAS_POR_TEMA.get(tema)), None)
    if publicada:
        return publicada.answer
    alternativa = buscar_faq(texto, faqs)
    return alternativa.answer if alternativa else None


def _resolve_info(intent, texto):
    if intent in _POLICY:
        cfg = clinic.settings()
        policy = _policy(intent, cfg)
        if re.search(r"\b(?:como|que hago|que debo hacer|que pasos)\b", normalizar(texto)) and getattr(cfg, _POLICY[intent][1]) is not None:
            if intent == "cancel_policy":
                policy += " Escribe «cancelar», elige tu cita y revisa el comprobante antes de confirmar."
            else:
                policy += " Escribe «reprogramar», elige tu cita y el nuevo horario. El cambio se guarda cuando lo confirmas."
        if re.search(r"\b(?:multas?|cobran|cargo|costo|precio|penalidad|recargo|penalizacion)\b", normalizar(texto)):
            from lenguaje import buscar_faq
            policy_faq = buscar_faq(texto, clinic.active_faqs())
            if policy_faq:
                return policy_faq.answer + " " + policy
            return policy + " Recepción debe confirmarte si aplica algún cargo."
        return policy
    if intent in {"location", "contact", "hours", "privacy", "reminders_info"}:
        cfg = clinic.settings()
        if intent == "location":
            return f"Nos encuentras en {cfg.address}." if cfg.address else "Recepción puede indicarte la dirección del consultorio."
        if intent == "contact":
            return f"El contacto publicado del consultorio es {cfg.contact}." if cfg.contact else "Puedes escribir a recepción desde este chat. Dime «hablar con recepción»."
        if intent == "hours":
            return cfg.opening_text if cfg.opening_text else "Recepción puede confirmarte el horario de atención."
        if intent == "privacy":
            return cfg.privacy_notice or "Recepción puede compartir contigo el aviso de privacidad del consultorio."
        return f"Si activas los recordatorios, el aviso se programa {cfg.reminder_hours} horas antes de tu cita. Si reservas más tarde, se programa desde el momento de la reserva."
    if intent in _TOPIC or intent in {"faq", "unknown"}:
        from lenguaje import buscar_faq
        faq = buscar_faq(texto, clinic.active_faqs())
        if faq:
            return faq.answer
        if intent in {"unknown", "faq"}:
            text = normalizar(texto)
            if "preguntas frecuentes" in text:
                faqs = clinic.active_faqs()
                if faqs:
                    return "Puedes preguntarme, por ejemplo, lo siguiente.\n" + "\n".join("• " + f.question for f in faqs[:6])
            logistics = _logistics(text)
            if logistics:
                return logistics
        if intent in _TOPIC:
            return f"Recepción puede confirmarte {_TOPIC[intent]}. Para consultarlo, escribe «hablar con recepción»."
    return None


def responder(intent, texto, contexto=None):
    """Devuelve texto o None y un contexto sin datos personales, apto para el borrador cifrado."""
    context = dict(contexto or {})
    text = normalizar(texto)
    if intent == "unknown" and context.get("consulta") == "hours" and re.fullmatch(
            r"(?:y |tambien |los |el |este |por la |en la |por las )*"
            r"(?:sabados?|domingos?|lunes|martes|miercoles|jueves|viernes|tarde[s]?|manana[s]?|noche[s]?|festivos?|fines de semana|hoy|manana)\s*", text):
        intent = "hours"
    if intent in {"price", "plans", "services", "unknown"} and _RELATIVE_PRICE.search(text):
        intent = "compare"
    info = _resolve_info(intent, texto)
    if info:
        return info, {**context, "consulta": intent}
    if intent not in _ASPECTS | {"services", "plans", "unknown", "compare", "faq"}:
        return None, context

    catalog = _catalog()
    mentioned = _mentions(text, catalog)
    # Un servicio general no acredita una variante especializada ni un segundo tratamiento.
    procedures = _PROCEDURE.findall(text)
    matched_names = [normalizar(item.name) for _, item in mentioned]
    if any(not any(word in name for name in matched_names) for word in procedures):
        return "No encuentro ese tratamiento con ese nombre entre los servicios publicados. Recepción puede confirmar si lo ofrecen y su tarifa.", {}
    remembered = _context_items(context, catalog)
    aspect = intent
    if intent in {"services", "professionals", "unknown"} and not mentioned:
        people = _named_staff(text)
        if people:
            return _staff_answer(people, intent == "services"), context
    if intent in {"unknown", "faq"}:
        selecting = re.search(r"\b(?:primer[oa]|segund[oa])\b", text) and len(remembered) >= 2
        if not mentioned and not selecting:
            if _CATALOG_QUESTION.search(text):
                return "No encuentro una opción con ese nombre en el catálogo. Si buscas un servicio específico, recepción puede confirmarte si lo ofrecen.", {}
            return None, context
        follow = bool(re.match(r"^(y\b|tambien\b|el otro\b|la otra\b)", text))
        aspect = context.get("pendiente") or (context.get("aspecto") if follow else None) or "detail"
        if aspect not in _ASPECTS:
            aspect = "detail"
    if aspect in {"services", "plans"}:
        if mentioned:
            aspect = "detail"
        else:
            kind = "service" if aspect == "services" else "plan"
            items = [(kind_, item) for kind_, item in catalog if kind_ == kind]
            noun = "servicios" if kind == "service" else "planes"
            if not items:
                return f"El consultorio aún no tiene {noun} publicados. ¿Quieres que te comunique con recepción?", {}
            return f"Estos son los {noun} disponibles. {_list_names(items)}. ¿De cuál te gustaría saber más?", {**_context(items, "detail"), "tipo": kind, "coleccion": kind}

    if aspect == "professionals" and not mentioned and not remembered:
        return _professionals(), context
    items = mentioned
    if not items and _is_elliptic(text):
        items = remembered
    if aspect == "compare" and not mentioned and context.get("coleccion"):
        items = [(kind, item) for kind, item in catalog if kind == context["coleccion"]]
    if aspect == "compare" and not items:
        items = remembered
        if not items and re.search(r"\b(planes|servicios)\b", text):
            kind = "plan" if "planes" in text.split() else "service"
            items = [(k, item) for k, item in catalog if k == kind]
    if re.search(r"\b(?:primer[oa]|segund[oa])\b", text) and not mentioned and len(remembered) >= 2:
        items = [remembered[1 if re.search(r"\bsegund[oa]\b", text) else 0]]

    if len(items) > 1:
        plural = bool(re.search(r"\b(?:y|versus|vs|amb[oa]s|dos|compar\w*|diferenc\w*|cual|entre)\b", text))
        if not plural and aspect != "compare":
            return f"¿Te refieres a {_list_names(items)}?", {**_context(items, aspect), "pendiente": aspect}
        if aspect == "compare":
            return _compare(items, text), _context(items, aspect)
        return "\n".join(_item_answer(aspect, kind, item) for kind, item in items[:5]), _context(items, aspect)

    if aspect == "compare":
        answer = f"¿Con qué otra opción quieres comparar {items[0][1].name}?" if items else "¿Qué dos servicios o planes quieres comparar?"
        return answer, {**_context(items, aspect), "pendiente": "compare"}
    if items:
        kind, item = items[0]
        if context.get("pendiente") == "compare" and remembered and remembered[0] != items[0]:
            pair = [remembered[0], items[0]]
            return _compare(pair, text), _context(pair, "compare")
        return _item_answer(aspect, kind, item), _context(items, aspect)

    if aspect == "professionals":
        return "¿Para qué servicio quieres consultar el profesional? Puedes decirme su nombre.", {"pendiente": aspect}
    kind = context.get("tipo")
    if re.search(r"\bplan(?:es)?\b", text):
        kind = "plan"
    elif re.search(r"\b(?:servicio|cita|tratamiento)\b", text):
        kind = "service"
    available = [(k, item) for k, item in catalog if kind not in {"service", "plan"} or k == kind]
    if not available:
        return "No encuentro opciones publicadas para esa consulta. Recepción puede ayudarte.", {}
    example = available[0][1].name
    return f"¿Qué servicio o plan te interesa? Dime su nombre, por ejemplo «{example}».", {"pendiente": aspect, "tipo": kind}
