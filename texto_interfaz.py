"""Avisos del chat y presentación de los mensajes automáticos de versiones anteriores."""
import re

AVISO_PRIVACIDAD = "Usamos tus datos de contacto para gestionar tus citas. Evita compartir información clínica en el chat."
AVISO_ANTERIOR = ("Demostración académica: utiliza datos ficticios. Usamos nombre y número solo "
                  "para administrar tus citas. No compartas datos clínicos.")
_AVISO_BASE_ANTERIOR = "Usamos tu nombre y número para gestionar la cita. No envíes información clínica."
_AVISOS_INICIALES = {"", AVISO_PRIVACIDAD, AVISO_ANTERIOR, _AVISO_BASE_ANTERIOR}


def aviso_reserva(aviso, canal):
    """Conserva íntegramente los avisos personalizados por el consultorio."""
    if (aviso or "").strip() not in _AVISOS_INICIALES:
        return aviso
    if canal == "whatsapp":
        return "Usamos tu nombre, correo y celular para gestionar la cita. Recibirás un código por correo para confirmar la reserva. El celular se guarda como dato de contacto. Evita enviar información clínica."
    return "Usamos tu nombre, correo electrónico y celular para gestionar la cita. Recibirás un código por correo para confirmar la reserva. El celular se guarda como dato de contacto. Evita enviar información clínica por el chat."


_NOMBRE_ANTERIOR = "Consultorio DentiGO · Demostración"
_UBICACION_ANTERIOR = "Sede de demostración · Pereira"
_CONTACTO_ANTERIOR = "recepcion@example.invalid"
_CONDICIONES_ANTERIORES = "Plan ficticio de muestra. Solicita los detalles a recepción."
_PAGO_ANTERIOR = "En este consultorio de demostración puedes pagar en recepción. DentiGO no recibe pagos."
_DOCUMENTOS_ANTERIORES = ("Para la agenda de demostración basta con el código de confirmación; "
                         "no envíes documentos por el chat.")

# Estas son líneas completas que producían las plantillas antiguas. Una coincidencia
# parcial podría formar parte de un aviso personalizado y debe conservar su redacción.
_LINEAS_ANTERIORES = {
    "¿Cuál es tu número de celular con WhatsApp? Enviaremos otro código a ese número. Si es de otro país, incluye el indicativo.":
        "¿Cuál es tu número de celular de contacto? Si es de otro país, incluye el indicativo. Solo enviaremos el código a tu correo electrónico.",
    "Escribe únicamente los 6 dígitos del código de WhatsApp. La cita requiere validar ambos medios.":
        "Escribe únicamente los 6 dígitos del código recibido por correo electrónico para confirmar tu cita.",
    "Escribe 0000 para confirmar tu cita. Es un código de simulación y no se envía por correo ni por SMS.":
        "Para agendar debes verificar el código recibido por correo electrónico. Sigue los pasos actuales del asistente.",
    "El envío de códigos por WhatsApp y correo aún no está disponible. La cita no se ha reservado. Inténtalo más tarde o contacta al consultorio.":
        "La reserva ahora se confirma únicamente por correo electrónico. Pulsa «Enviar código» para continuar.",
    "Tu cita todavía no está agendada. Escribe ENVIAR CÓDIGOS para volver a intentarlo o CAMBIAR CORREO / CAMBIAR CELULAR para corregir tus datos.":
        "Tu cita todavía no está agendada. Escribe ENVIAR CÓDIGO para continuar o CAMBIAR CORREO / CAMBIAR CELULAR para corregir tus datos.",
    "El horario se confirma cuando termines ambas verificaciones, si sigue disponible.":
        "El horario se confirma al validar tu correo, si sigue disponible.",
    "Los códigos vencieron. Pulsa «Reenviar código» para solicitar nuevos códigos y validar ambos medios. Tu cita todavía no está agendada.":
        "El código venció. Pulsa «Reenviar código» para recibir uno nuevo por correo. Tu cita todavía no está agendada.",
    _NOMBRE_ANTERIOR: "DentiGO",
    f"Hola. Soy el asistente de {_NOMBRE_ANTERIOR}.": "Hola. Soy el asistente de DentiGO.",
    f"¡Hola! Te atiende el asistente de {_NOMBRE_ANTERIOR}. ¿En qué te puedo ayudar hoy?":
        "¡Hola! Te atiende el asistente de DentiGO. ¿En qué te puedo ayudar hoy?",
    f"Ubicación: {_UBICACION_ANTERIOR}": "Ubicación: Pereira",
    f"Nos encuentras en {_UBICACION_ANTERIOR}.": "Nos encuentras en Pereira.",
    f"Contacto: {_CONTACTO_ANTERIOR}": "Contacto: recepción por este chat",
    f"El contacto publicado del consultorio es {_CONTACTO_ANTERIOR}.":
        "Puedes escribir a recepción desde este chat.",
    f"Puedes contactar al consultorio por este medio: {_CONTACTO_ANTERIOR}.":
        "Puedes escribir a recepción desde este chat.",
    _CONDICIONES_ANTERIORES: "Solicita los detalles a recepción.",
    f"Condiciones: {_CONDICIONES_ANTERIORES}": "Condiciones: solicita los detalles a recepción.",
    _PAGO_ANTERIOR: "Puedes pagar en recepción. DentiGO no recibe pagos.",
    _DOCUMENTOS_ANTERIORES: "Ten a mano el código de confirmación de la cita. Evita enviar documentos por el chat.",
}


def presentar_mensaje(rol, texto, canal):
    """Devuelve una vista del mensaje. El registro original permanece en su conversación."""
    if rol != "assistant" or not texto:
        return texto
    lineas = []
    for linea in texto.split("\n"):
        # Normaliza únicamente frases completas emitidas por el antiguo flujo.
        # El historial cifrado y los mensajes del paciente/equipo se conservan.
        linea = re.sub(r"^WhatsApp validado\. ", "", linea)
        if re.fullmatch(r"Escribe el código de 6 dígitos de (?:WhatsApp|correo electrónico)\. Validaremos WhatsApp y correo antes de agendar\. Los códigos vencen en (?:1 minuto|[0-9]+ minutos)\.", linea):
            linea = "Escribe el código de 6 dígitos recibido por correo electrónico para confirmar tu cita."
        elif re.fullmatch(r"(?:Estamos preparando el envío del código a .+ por WhatsApp\.|El proveedor aceptó el envío del código a .+ por WhatsApp\.|No se pudo enviar el código a .+ por WhatsApp\. Revisa tus datos y solicita un reenvío\.)", linea):
            linea = "La reserva ahora se confirma únicamente por correo electrónico. Revisa tu correo o pulsa «Reenviar código»."
        elif linea in {
            "Usamos tu nombre, correo y celular para gestionar la cita. Recibirás un código por WhatsApp y otro por correo para verificar ambos medios antes de agendar. Evita enviar información clínica.",
            "Usamos tu nombre, correo electrónico y celular para gestionar la cita. Recibirás un código por WhatsApp y otro por correo para verificar ambos medios antes de agendar. Evita enviar información clínica por el chat.",
        }:
            linea = aviso_reserva(AVISO_PRIVACIDAD, canal)
        if linea == AVISO_ANTERIOR or linea == "Privacidad: " + AVISO_ANTERIOR:
            lineas.append(aviso_reserva(AVISO_ANTERIOR, canal))
        elif linea.startswith("¡Hola! ") and linea[7:] in _LINEAS_ANTERIORES:
            lineas.append("¡Hola! " + _LINEAS_ANTERIORES[linea[7:]])
        else:
            lineas.append(_LINEAS_ANTERIORES.get(linea, linea))
    return "\n".join(lineas)
