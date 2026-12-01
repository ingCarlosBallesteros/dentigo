"""Preguntas de seguimiento e información que puede consultarse durante un trámite."""
import re

from lenguaje import buscar_faq, interpretar, normalizar
from respuestas import entidades, guia_publicada, responder
from texto_interfaz import aviso_reserva
import clinic

OPERACIONES = {"book", "availability", "mine", "move", "cancel", "preference", "human"}
SOCIALES = {"greeting", "thanks", "bye", "help", "negated"}
CONFIRMACIONES = {"book_confirm", "verify_whatsapp", "verify_email", "move_confirm", "cancel_confirm", "human_confirm"}
RESERVA = {"service_booking", "professional", "date", "slot", "name", "email", "mobile", "book_confirm", "verify_whatsapp", "verify_email", "move_confirm"}

def siguiente_paso(draft):
    return {
        "service_booking": "¿Qué servicio te gustaría agendar?",
        "professional": "Para seguir, dime qué profesional prefieres o escribe «cualquiera».",
        "date": "¿Qué día te conviene para la cita?",
        "slot": "Cuando quieras seguir, dime cuál de los horarios prefieres.",
        "name": "¿A nombre de quién dejamos la reserva?",
        "email": "¿Cuál es tu correo electrónico? Te enviaremos un código para verificarlo antes de agendar.",
        "mobile": "¿Cuál es tu número de celular de contacto? Si es de otro país, incluye el indicativo. Solo enviaremos el código a tu correo electrónico.",
        "book_confirm": "Escribe ENVIAR CÓDIGO para verificar tu correo antes de agendar la cita.",
        "verify_whatsapp": "Escribe los 6 dígitos del código de correo electrónico. Puedes escribir REENVIAR CÓDIGO o VERIFICAR ENVÍO. La cita todavía no está agendada.",
        "verify_email": "Escribe los 6 dígitos del código de correo electrónico. Revisa también la carpeta de correo no deseado. Puedes escribir REENVIAR CÓDIGO o VERIFICAR ENVÍO. La cita todavía no está agendada.",
        "cancel_confirm": "La cita sigue en tu agenda. ¿Confirmas que quieres cancelarla?",
        "move_confirm": "La cita conserva su horario original. ¿Confirmas el cambio?",
        "human_confirm": "¿Quieres que le envíe la solicitud a recepción?",
        "preference": "¿Quieres activar o desactivar los recordatorios?",
        "pick_cancel": "¿Cuál de tus citas quieres cancelar?",
        "pick_move": "¿Cuál de tus citas quieres cambiar?",
    }.get(draft.get("stage"), "")

def ayuda_del_canal(texto, web):
    """Instrucciones sobre acciones reales de la interfaz, sin consultar identidades ajenas."""
    t = normalizar(texto)
    if re.search(r"\b(mis pagos|mi saldo|cuanto debo|reportar (?:un |mi )?(?:pago|abono)|recibo de (?:mi )?pago|comprobante de pago)\b", t):
        return ("Entra a tu cuenta de paciente y abre «Mis pagos». Allí puedes ver tus saldos, "
                "reportar un abono que ya realizaste y abrir el recibo cuando recepción lo confirme.")
    if re.search(r"\b(crear (?:una |mi )?(?:cuenta|usuario)|registrarme|registro de pacientes|iniciar sesion|mi contrasena)\b", t):
        return ("Desde el portal, elige «Crear cuenta de paciente» para registrarte o «Ingresar» si ya tienes cuenta. "
                "Si olvidaste tu contraseña, usa «Olvidé mi contraseña» con la clave de recuperación de tu perfil.")
    if re.search(r"\b(clave|recuperar (?:el |mi )?acceso|otro (?:celular|navegador|dispositivo)|cambiar de celular|recuper(?:o|ar) mis citas del portal)\b", t):
        if web:
            return ("Si tienes cuenta, pulsa «Ingresar» y usa tu correo y contraseña. Si reservaste como invitado, abre «Mi acceso» para ver tu clave privada. En otro navegador, "
                    "entra en «Mi acceso», elige recuperar tu espacio y pega la clave allí. "
                    "Guárdala fuera de la conversación.")
        return "En WhatsApp puedes consultar las citas hechas desde este número escribiendo «mis citas». Las reservas del portal se recuperan allí desde «Mi acceso» con su clave privada."
    if re.search(r"\b(calendario|icalendar|outlook|google calendar|archivo ics)\b", t) and re.search(r"\b(anadir|agregar|guardar|descarg\w*|pasar|sincron\w*|export\w*|import\w*|llevar|sumar)\b",t):
        if web:
            return "En «Mis citas», abre la tarjeta de tu reserva y pulsa «Añadir al calendario». Abre el archivo en tu calendario favorito. Si reprogramas la cita, descarga la copia con el nuevo horario."
        return "En el portal, las reservas hechas por ese canal tienen «Añadir al calendario» dentro de «Mis citas». Para una reserva por WhatsApp, escribe «mis citas» y te muestro la fecha y la hora."
    if re.search(r"\b(comprobante|codigo de (?:mi (?:cita|reserva)|confirmacion|reserva))\b",t) and re.search(r"\b(perdi|encuentro|ver|encontrar|consultar|donde|cual|olvid\w*|recuper\w*)\b",t):
        return "Al escribir «mis citas» verás tus próximas reservas de este canal. El código que empieza por DG aparece junto a la fecha, el servicio y el profesional."
    return None

def contexto_actual(draft):
    if draft.get("tema"):
        return draft["tema"]
    if draft.get("service"):
        return {"tipo": "service", "id": draft["service"]}
    return {}

def contestar_consultas(texto, intents, draft, web):
    """Resuelve consultas acotadas y conserva únicamente las referencias del catálogo."""
    if "clinical" in intents:
        return ("Un odontólogo puede orientarte sobre síntomas, tratamientos y medicamentos. "
                "Puedo ayudarte a buscar una valoración o a hablar con recepción. Para esto último, escribe HUMANO.")
    tema = contexto_actual(draft)
    mensajes = []
    # Mantener el sujeto compartido («precio y duración de una limpieza»). Separar las
    # preguntas con sujetos distintos («precio de X y cuánto dura Y»).
    partes = [p.strip(" ¿?") for p in re.split(r"[?¿]+|\s+y\s+(?=(?:cu[aá]nt[oa]|d[oó]nde|qu[eé]|cu[aá]l|a qu[eé]|c[oó]mo|puedo|tienen|aceptan|reciben|pueden|hay|necesito|quisiera)\b)", texto, flags=re.I) if p.strip(" ¿?")]
    unidades = [(texto, intents)]
    if 1 < len(partes) <= 6:
        consultas = [(parte, interpretar(parte)) for parte in partes]
        sujetos = [entidades(p) for p in partes]
        distintos = {tuple(ref) for grupo in sujetos for ref in grupo}
        sin_tema = any(tags == ("unknown",) and not refs for (_, tags), refs in zip(consultas, sujetos))
        if len(distintos) != 1 or sin_tema:
            unidades = consultas
    for frase, etiquetas in unidades:
        publicada = guia_publicada(frase, etiquetas)
        if publicada:
            if publicada not in mensajes:
                mensajes.append(publicada)
            continue
        guia = ayuda_del_canal(frase, web)
        if guia:
            mensajes.append(guia)
            if len(unidades) > 1 or set(etiquetas) <= {"payments", "contact", "unknown", "faq", "privacy", "price"}:
                continue
        if {"price", "duration"}.issubset(etiquetas) and len(entidades(frase)) <= 1:
            etiquetas = tuple("price_duration" if tag == "price" else tag for tag in etiquetas if tag != "duration")
        for etiqueta in dict.fromkeys(etiquetas):
            if etiqueta in OPERACIONES | SOCIALES or etiqueta == "clinical":
                continue
            if guia and etiqueta in {"unknown", "faq", "privacy"}:
                continue
            if etiqueta == "unknown" and (len(etiquetas) > 1 or draft.get("stage") in RESERVA and not re.search(r"[?¿]", texto)):
                continue
            if etiqueta == "privacy":
                respuesta = aviso_reserva(clinic.settings().privacy_notice, "web" if web else "whatsapp")
                nuevo_tema = tema
            elif etiqueta == "booking_fee":
                faq = buscar_faq(frase, clinic.active_faqs())
                respuesta = faq.answer if faq else "Al confirmar se registra la cita. El chat no procesa cobros. Recepción puede confirmarte si el consultorio solicita un anticipo."
                nuevo_tema = tema
            else:
                respuesta, nuevo_tema = responder(etiqueta, frase, tema)
            if respuesta:
                tema = nuevo_tema
                if respuesta not in mensajes:
                    mensajes.append(respuesta)
    if not mensajes and ("faq" in intents or "unknown" in intents):
        faq = buscar_faq(texto, clinic.active_faqs())
        if faq:
            mensajes.append(faq.answer)
    if mensajes and tema:
        draft["tema"] = tema
    return "\n\n".join(mensajes)

def social(intents, presentacion):
    if "bye" in intents:
        return "¡Hasta luego! Cuando necesites consultar tu cita, puedes volver a este chat."
    if "thanks" in intents:
        return "¡Con mucho gusto!"
    if "greeting" in intents:
        return f"¡Hola! Te atiende el asistente de {presentacion}. ¿En qué te puedo ayudar hoy?"
    if "help" in intents:
        return "Puedes preguntarme por servicios, precios, planes y horarios. También puedo buscarte una cita o ayudarte con una que ya tengas. ¿Qué necesitas?"
    return ""
