"""Interpretación local de fechas y respuestas en los pasos de una cita."""
import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher


class AmbiguousOption(ValueError):
    """Hay más de una respuesta posible y el trámite debe conservar su estado."""


def _plain(value):
    text = unicodedata.normalize("NFD", str(value).lower())
    return "".join(char for char in text if not unicodedata.combining(char))


def _words(value):
    return " ".join(re.findall(r"[a-z0-9]+", _plain(value)))


_WEEKDAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
_MONTHS = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre",
)
_NUMBERS = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
}
_ORDINALS = {
    "primer": 1, "primero": 1, "primera": 1, "segundo": 2, "segunda": 2,
    "tercero": 3, "tercera": 3, "cuarto": 4, "cuarta": 4, "quinto": 5,
    "quinta": 5, "sexto": 6, "sexta": 6, "septimo": 7, "septima": 7,
    "octavo": 8, "octava": 8,
}
_DAY_PART = r"(?:por|en|de) la (?:manana|tarde|noche)"
_WEEKDAY = "|".join(_WEEKDAYS)
_MONTH = "|".join((*_MONTHS, "setiembre"))
_NUMBER = r"\d{1,3}|" + "|".join(_NUMBERS)
_HOUR_NUMBER = r"\d{1,2}|" + "|".join(_NUMBERS)
_UNKNOWN_DATE = "¿Qué día te sirve? Puedes decir «el próximo martes», «en tres días» o escribir una fecha como 20/11/2026."


def _number(value):
    return int(value) if value.isdigit() else _NUMBERS[value]


def _valid_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        raise ValueError("Esa fecha no existe. ¿Me indicas el día, el mes y el año?") from None


def parse_date(raw, today):
    """Recibe la fecha local del consultorio. Nunca usa el reloj del servidor."""
    text = " ".join(_plain(raw).split()).strip(" .!¡¿?")
    if re.search(r"\b(?:no|excepto|menos|entre|hasta|desde)\b", text):
        raise ValueError("¿Cuál es el día que prefieres para consultar la agenda?")
    # En «mañana por la mañana», solo la primera palabra expresa el día.
    text = re.sub(rf"\b{_DAY_PART}\b", " ", text)
    days = []
    weekdays = re.findall(rf"\b({_WEEKDAY})\b", text)
    if re.search(r"\b(?:o|y)\b", text) and (
        len(weekdays) > 1 or re.search(r"\b(?:hoy|manana|lunes|martes|miercoles|jueves|viernes|sabado|domingo)\s+(?:o|y)\b", text)
    ):
        raise ValueError("Vamos a revisar un día a la vez. ¿Cuál de esas fechas prefieres?")

    date_parts = re.findall(r"(?<![\d/-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d/-])", text)
    days.extend(_valid_date(int(y), int(m), int(d)) for y, m, d in date_parts)
    for day, month, year in re.findall(r"(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?(?![\d/-])", text):
        days.append(_calendar_day(int(day), int(month), year, today))
    for day, month, year in re.findall(rf"\b(\d{{1,2}}|primero)\s+(?:de\s+)?({_MONTH})\b(?:\s+(?:del?\s+)?(\d{{4}})\b)?", text):
        m = _MONTHS.index("septiembre" if month == "setiembre" else month) + 1
        days.append(_calendar_day(1 if day == "primero" else int(day), m, year, today))

    # «De hoy en ocho» es el mismo día de la semana siguiente en Colombia.
    if re.search(r"\bde hoy en (?:ocho|8)\b", text):
        days.append(today + timedelta(days=7))
        text = re.sub(r"\bde hoy en (?:ocho|8)(?: dias)?\b", "", text)
    for qty, unit in re.findall(rf"\b(?:en|dentro de|de aqui a)\s+({_NUMBER})\s+(dias?|semanas?)\b", text):
        days.append(today + timedelta(days=_number(qty) * (7 if unit.startswith("semana") else 1)))
    for match in re.finditer(r"\b(pasado manana|manana|hoy)\b", text):
        days.append(today + timedelta(days={"hoy": 0, "manana": 1, "pasado manana": 2}[match[1]]))
    if weekdays and days:
        if any(day.weekday() != _WEEKDAYS.index(wd) for day in days for wd in weekdays):
            raise ValueError("El día de la semana y la fecha que indicaste no coinciden. ¿Cuál quieres consultar?")
    elif weekdays:
        for weekday in weekdays:
            target = _WEEKDAYS.index(weekday)
            if re.search(r"\b(?:la (?:otra|proxima|siguiente) semana|la semana (?:que viene|entrante|siguiente|proxima))\b", text):
                when = today + timedelta(days=7 - today.weekday() + target)
            else:
                gap = (target - today.weekday()) % 7
                advance = bool(re.search(r"\b(?:proximo|siguiente|que viene)\b", text))
                when = today + timedelta(days=7 if advance and gap == 0 else gap)
            days.append(when)
    if len(set(days)) > 1:
        raise ValueError("Veo más de una fecha. ¿Cuál de ellas prefieres?")
    if not days:
        if re.search(_DAY_PART, _plain(raw)):
            raise ValueError("¿Para qué día quieres ese horario? Puedes decir, por ejemplo, «el martes por la mañana».")
        raise ValueError(_UNKNOWN_DATE)
    return days[0]


def mentioned_date(raw, today):
    """Extrae una fecha de una petición libre únicamente cuando es inequívoca."""
    try:
        return parse_date(raw, today)
    except ValueError:
        return None


def _calendar_day(day, month, year, today):
    if year:
        return _valid_date(int(year), month, day)
    # Sin año elegimos la siguiente ocurrencia. El dominio de agenda comprueba su horizonte.
    target_year = today.year + int((month, day) < (today.month, today.day))
    return _valid_date(target_year, month, day)


def confirmation(raw, stage):
    """True/False solo para decisiones inequívocas; None mantiene la confirmación pendiente."""
    if any(mark in raw for mark in "?¿") or stage not in {
        "book_confirm", "move_confirm", "cancel_confirm", "human_confirm", "preference"
    }:
        return None
    text = _words(raw)
    text = re.sub(r"(?:\s+(?:por favor|porfa|gracias|muchas gracias))+$", "", text)
    if text in {"no", "no gracias", "mejor no", "ahora no", "todavia no", "aun no",
                "no confirmo", "no acepto", "no lo hagas", "prefiero que no",
                "prefiero no hacerlo", "dejalo asi", "salir", "abandonar", "rechazar"}:
        return False
    if text in {"si", "si claro", "claro que si", "si confirmo", "si lo confirmo", "confirmo",
                "lo confirmo", "si de acuerdo", "de acuerdo confirmo", "acepto", "si acepto",
                "si adelante", "si hagamoslo", "si hazlo", "si por supuesto", "si esta bien",
                "dale confirmo", "dale si", "si dale", "de acuerdo si", "claro confirmo", "si esta correcto"}:
        return True
    return _action_confirmation(text, stage)


def _action_confirmation(text, stage):
    actions = {
        "book_confirm": {"agendala", "reservala", "confirmar", "confirmo la cita", "confirmo la reserva",
                         "quiero confirmar la reserva", "confirmo ese horario", "registrala"},
        "move_confirm": {"reprogramala", "cambiala", "confirmar", "confirmo el cambio",
                         "confirmo el nuevo horario", "confirmo la reprogramacion"},
        "cancel_confirm": {"cancelala", "confirmar", "confirmo la cancelacion", "quiero cancelar esa cita",
                          "confirmo que quiero cancelar", "confirmo que quiero cancelarla"},
        "human_confirm": {"confirmar", "confirmo la solicitud", "autorizo la solicitud",
                         "contactame con recepcion", "quiero que me contacte recepcion"},
        "preference": {"activar", "activalos", "quiero recibirlos", "quiero recibir recordatorios", "quiero que me recuerden"},
    }
    negatives = {
        "book_confirm": {"no la reserves", "no la agendes", "no quiero reservarla"},
        "move_confirm": {"no la cambies", "no la reprogrames", "dejemos la cita como esta"},
        "cancel_confirm": {"no la canceles", "no quiero cancelarla", "prefiero conservarla"},
        "human_confirm": {"no abras la solicitud", "no quiero que me contacten"},
    }
    if text.removeprefix("mejor ") in negatives.get(stage, ()):
        return False
    if text.removeprefix("si ") in actions[stage]:
        return True
    if stage == "preference" and text in {"desactivar", "desactivalos", "no quiero avisos",
                                          "no quiero recibirlos", "no quiero recordatorios",
                                          "no quiero recibir recordatorios"}:
        return False
    return None


def contact_name(raw):
    """Admite presentaciones normales, preservando las tildes y escritura del nombre."""
    if "?" in raw or "¿" in raw:
        return None
    text = re.sub(r"^(?:(?:hola[, ]+)?(?:mi nombre es|me llamo|soy|a nombre de|la cita es para)\s+)",
                  "", raw.strip(), count=1, flags=re.IGNORECASE)
    text = re.sub(r"[,;]\s*(?:muchas gracias|gracias|por favor|porfa)[.!]?$", "", text, flags=re.I)
    text = " ".join(text.split()).strip(" .,")
    words = _words(text).split()
    if (not 2 <= len(text) <= 80 or not words
        or re.match(r"^(?:mi nombre es|me puedes|me podr[ií]as|me ayudan|me gustar[ií]a|muchas gracias|buenos d[ií]as|buenas tardes|buenas noches)(?:\b|$)", text, re.I)
        or any(not (ch.isalpha() or ch in " .’'-") for ch in text)
        or words[0] in {"si", "no", "cuando", "cuanto", "donde", "que", "como", "puedo", "pueden",
                         "quisiera", "quiero", "necesito", "tengo", "prefiero", "hola", "gracias",
                         "ayuda", "espera", "manana", "cancelar", "agendar", "reservar", "reprogramar"}
        or not any(len(word) >= 2 for word in words)):
        return None
    return text


def select_option(draft, raw):
    """Resuelve solo opciones ofrecidas, incluidos los botones y números publicados."""
    rows = draft.get("rows") or []
    stage = draft.get("stage")
    text = _words(raw)
    if not rows or not text:
        return None
    if text in {"la ultima", "la ultima de la lista", "el ultimo de la lista"}:
        end = min(len(rows), (int(draft.get("page", 0)) + 1) * 8)
        return rows[end-1][0] if end > 0 else None
    if len(text) <= 5 and text.isdecimal():
        index = int(text)
        return rows[index-1][0] if 1 <= index <= len(rows) else None
    for key, label in rows:
        if _words(label) == text or (isinstance(key, str) and _words(key) == text):
            return key
    if stage == "professional" and text in {
        "cualquiera", "cualquier profesional", "con cualquiera", "con quien sea", "me da igual",
        "sin preferencia", "no tengo preferencia", "quien este disponible", "el que este disponible",
        "con el que este disponible", "cualquiera de los dos",
    }:
        return next((key for key, _ in rows if key == 0), None)
    if re.search(r"\b(?:no|excepto|menos|pero|quizas|tal vez)\b", text):
        return None
    ordinal = re.fullmatch(r"(?:me (?:sirve|gusta|quedo con) |prefiero |quiero |elijo )?(?:(?:la|el) )?(?:opcion (?:numero )?)?(\w+)(?: (?:opcion|de la lista|por favor|porfa))?", text)
    if ordinal:
        label = ordinal[1]
        if label in _ORDINALS:
            # Ordinales sin número son relativos a la página en pantalla (8 opciones).
            index = int(draft.get("page", 0)) * 8 + _ORDINALS[label] - 1
            return rows[index][0] if 0 <= index < len(rows) else None
        if label.isdecimal() and len(label) < 6:
            index = int(label) - 1
            return rows[index][0] if 0 <= index < len(rows) else None
    if stage == "slot":
        return _choose_slot(draft, raw)
    if stage in {"service_info", "service_booking", "plan_info", "professional", "doctor_directory"}:
        tokens = _option_tokens(text)
        return _unique(rows, [i for i, (_, label) in enumerate(rows)
                              if _tokens_match(tokens, _option_tokens(label))])
    if stage in {"mine_detail", "pick_cancel", "pick_move"}:
        match = re.search(r"(?<!\w)dg-[0-9a-f]{12}(?!\w)", _plain(raw))
        if match:
            return next((key for key, _ in rows if key.lower() == match[0]), None)
    return None


_FILLER = set("""el la los las de del en al elijo elegir es esa ese una un quiero quisiera
                 prefiero con por favor porfa gracias dame me gustaria quedo gusta sirve necesito
                 doctor doctora dra dr profesional servicio plan para cita opcion odontologo
                 odontologa hacerme agendar reservar tomar interesaria interesa""".split())
_ALIASES = {
    "limpieza": "higiene", "dental": "oral", "odontologico": "odontologica",
    "evaluacion": "valoracion", "revision": "control",
}


def _option_tokens(text):
    return {_ALIASES.get(token, token) for token in _words(text).split() if token not in _FILLER}


def _tokens_match(query, target):
    if not query:
        return False
    def same(word, label):
        return word == label or (len(word) >= 5 and len(label) >= 5
                                 and abs(len(word)-len(label)) <= 1
                                 and SequenceMatcher(None, word, label).ratio() >= 0.87)
    return all(any(same(word, label) for label in target) for word in query)


def _unique(rows, indexes, draft=None):
    if len(indexes) == 1:
        return rows[indexes[0]][0]
    if len(indexes) > 1:
        if draft is not None:
            draft["slot_clarification"] = [rows[index][0] for index in indexes[:12]]
        hints = "\n".join(f"{i+1}. {rows[i][1]}" for i in indexes[:6])
        raise AmbiguousOption("Me aparecen varias opciones. ¿Cuál prefieres? Puedes responder con el número.\n" + hints)
    return None


_TIME = re.compile(
    rf"(?:(?:me (?:sirve|queda bien)|prefiero|quiero|elijo|quisiera)\s+)?"
    rf"(?:(?:la\s+)?(?:de\s+)?)?(?:(?:a\s+)?(?:las?|el)\s+)?"
    rf"(?P<hour>{_HOUR_NUMBER})(?::(?P<minutes>\d{{2}})|\s+y\s+(?P<fraction>media|cuarto|{_NUMBER}))?"
    rf"\s*(?P<half>am|pm|de la manana|de la tarde|de la noche|del mediodia)?"
    rf"(?:\s+con\s+(?P<pro>.+))?"
)


def _clock_text(raw):
    text = _plain(raw).strip(" ¡!¿?.,")
    text = re.sub(r"\b([ap])\.?\s*m\.?(?!\w)", r"\1m", text)
    text = re.sub(r"(?:[, ]+(?:por favor|porfa|gracias))+$", "", text)
    return " ".join(text.split())


def _choose_slot(draft, raw):
    rows = draft["rows"]
    text = _clock_text(raw)
    part = re.fullmatch(r"(?:(?:preferiria|prefiero|me sirve|quiero) )?(?:un horario )?(?:por|en|de) la (manana|tarde|noche)", text)
    times = [(int(key[1][11:13]), int(key[1][14:16])) for key, _ in rows]
    recent = draft.get("slot_clarification") or []
    shortlist = [i for i, (key, _) in enumerate(rows) if key in recent]
    if part:
        low, high = {"manana": (0, 12), "tarde": (12, 18), "noche": (18, 24)}[part[1]]
        return _unique(rows, [i for i in (shortlist or range(len(rows))) if low <= times[i][0] < high], draft)
    if text in {"al mediodia", "a mediodia", "el mediodia", "mediodia"}:
        return _unique(rows, [i for i, clock in enumerate(times) if clock == (12, 0)], draft)
    if text in {"la mas temprana", "el mas temprano", "lo mas temprano", "la primera disponible",
                "el primer horario", "a primera hora", "la mas tarde", "el ultimo horario", "la ultima disponible"}:
        chosen = (max if text in {"la mas tarde", "el ultimo horario", "la ultima disponible"} else min)(times)
        return _unique(rows, [i for i, clock in enumerate(times) if clock == chosen], draft)
    match = _TIME.fullmatch(text)
    if not match:
        # «A las ocho» puede abrir dos cupos. La respuesta «con Sofía» los distingue.
        if shortlist:
            name = _option_tokens(text)
            matches = [i for i in shortlist if _tokens_match(name, _option_tokens(rows[i][0][2]))]
            if matches:
                return _unique(rows, matches, draft)
        return None
    hour = _number(match["hour"])
    minute = int(match["minutes"] or 0)
    if match["fraction"]:
        fraction = match["fraction"]
        if fraction in {"media", "cuarto"}:
            minute = 30 if fraction == "media" else 15
        else:
            minute = _number(fraction)
    half = match["half"]
    if hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
        return None
    if half:
        hours = {hour % 12 + (12 if half in {"pm", "de la tarde", "de la noche", "del mediodia"} else 0)}
    elif 1 <= hour <= 12 and not match["hour"].startswith("0"):
        hours = {hour % 12, hour % 12 + 12}
    else:
        hours = {hour}
    name = _option_tokens(match["pro"]) if match["pro"] else None
    return _unique(rows, [i for i, (h, m) in enumerate(times)
                          if h in hours and m == minute
                          and (name is None or _tokens_match(name, _option_tokens(rows[i][0][2])))], draft)
