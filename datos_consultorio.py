"""Guía administrativa del catálogo inicial de DentiGO, editable desde el panel."""
from sqlalchemy import select

import clinic
from extensions import db


SEDE = "Carrera 8 # 20-46, consultorio 302, Centro, Pereira, Risaralda"
CONTACTO = "Chat del portal de pacientes · opción «Hablar con recepción»"
HORARIO = "Lunes a viernes, 8:00 a. m. a 12:00 m. y 1:00 p. m. a 5:00 p. m. Sábados, 8:00 a. m. a 12:00 m."
PAGO = ("En la sede aceptamos efectivo en pesos colombianos, tarjeta débito o crédito y transferencia "
        "bancaria mediante el QR que te mostramos en caja. En «Mis pagos» puedes consultar tu saldo, "
        "reportar un abono ya realizado y ver el recibo cuando se confirme el pago.")
PREPARACION = ("Lleva tu documento de identidad y el comprobante de la cita que aparece en «Mis citas» "
               "(código DG). Si ya tienes radiografías o estudios relacionados con esa visita, puedes llevarlos "
               "en papel o en tu dispositivo. Para la primera visita, llega 10 minutos antes.")


# Los temas conservan la asociación con la pregunta publicada, nunca con un nombre o número de paciente.
GUIA = {
    "payments": ("¿Cuáles son los medios de pago?", PAGO),
    "preparation": ("¿Qué debo llevar a mi cita?", PREPARACION),
    "confirmation": ("¿Cómo sé si mi cita quedó confirmada?",
                     "Revisa el resumen e indica tu celular y correo electrónico. Recibirás un código de seis dígitos "
                     "en tu correo; escríbelo en el chat antes de que venza a los 10 minutos. El celular se usa como dato de contacto. "
                     "La reserva queda hecha cuando recibes «Cita registrada» y un comprobante que empieza por DG. "
                     "En «Mis citas» verás el día, la hora y el profesional. Si no has validado el correo o el envío no está disponible, la reserva aún no está confirmada."),
    "professionals": ("¿Puedo elegir al odontólogo que me atiende?",
                      "Sí. Selecciona tu servicio y pulsa el nombre del profesional. También puedes escribir «doctores» para "
                      "explorar el equipo por especialidad, o elegir «Cualquier profesional» para buscar entre más horarios."),
    "saturday": ("¿Cómo busco un cupo los sábados?",
                 "En «Profesionales», abre «Ver horarios», selecciona el servicio y elige un sábado en el calendario. "
                 "También puedes decirle al chat «Quiero una cita el sábado». Verás los cupos libres que correspondan al servicio."),
    "calendar": ("¿Cómo añado la cita a mi calendario?",
                 "En «Mis citas», abre tu próxima visita y pulsa «Calendario (.ics)». Importa el archivo en tu calendario. "
                 "Si reprogramas la cita, descarga el nuevo archivo y reemplaza el evento anterior."),
    "access": ("¿Cómo recupero mis citas desde otro navegador?",
               "Si tienes cuenta, pulsa «Ingresar» y usa tu correo y contraseña. Si reservaste como invitado, abre "
               "«Mi acceso» y recupera tu espacio con la clave privada DGW que guardaste. Escribe esa clave solo en el formulario de acceso."),
    "reminders": ("¿Cómo funcionan los avisos de mis citas?",
                  "En tu panel de paciente, activa «Recordatorios». Los avisos de las citas del portal llegan a la conversación "
                  "del asistente, que puedes consultar desde el mismo navegador o iniciando sesión en tu cuenta."),
    "handoff": ("¿Cómo hablo con recepción?",
                "En el portal, pulsa «Hablar con recepción». Puedes elegir citas, planes o información del consultorio. "
                "Confirma la solicitud y guarda su número. Las respuestas del equipo aparecen en ese mismo chat."),
    "price_scope": ("¿Qué significa una tarifa por consultar?",
                    "El catálogo muestra el valor de cada cita en pesos colombianos. En las consultas de especialidad, "
                    "ese valor cubre la evaluación. Si se propone un tratamiento adicional, recibirás su presupuesto "
                    "para revisarlo antes de decidir. Una tarifa marcada «por consultar» aún no tiene un precio publicado."),
    "reported_payment": ("¿Cómo reporto un pago desde mi cuenta?",
                         "En «Mis pagos», busca el cobro de la cita y abre «Reportar un pago». Escribe el valor que abonaste, "
                         "elige el medio e ingresa la referencia si pagaste con tarjeta o transferencia. El reporte queda en revisión "
                         "hasta que el equipo coteje el comprobante. Al confirmarlo, se descuenta el abono de tu saldo."),
    "receipt": ("¿Dónde puedo ver e imprimir mi recibo?",
                "Ingresa en «Mis pagos», abre los movimientos de la cita y pulsa «Ver recibo» en un pago confirmado. "
                "Desde esa vista puedes imprimirlo o elegir «Guardar como PDF» en el diálogo de impresión de tu dispositivo."),
    "invoice": ("¿Cómo solicito la factura de mi atención?",
                "Al pagar en la sede, indica en caja que necesitas factura, presenta el documento del titular y verifica "
                "los datos de facturación. Si ya pagaste, ten a mano el número de tu recibo. En el portal se descarga el recibo del abono."),
    "minors": ("¿Qué necesita un menor de edad para su cita?",
               "Trae el documento del menor y el documento de la persona adulta responsable que lo acompaña. "
               "En «Servicios» elige «Consulta de odontopediatría» y registra la cita a nombre del menor. "
               "Puedes usar el correo y celular del adulto para el contacto."),
    "first_visit": ("¿Qué servicio elijo para mi primera visita?",
                    "Elige «Valoración odontológica» si deseas una primera consulta general. Verás la duración, "
                    "la tarifa y los horarios antes de reservar. Para una consulta específica puedes elegir directamente "
                    "una de las especialidades del catálogo."),
    "coverage": ("¿Atienden por EPS o póliza dental?",
                 "La atención del consultorio es particular. Los precios del catálogo corresponden al pago directo en la sede. "
                 "Si tienes una póliza, verifica con tu aseguradora si reconoce reembolsos y qué soportes te exige antes de reservar."),
    "financing": ("¿Puedo pagar a cuotas o hacer abonos?",
                  "Puedes hacer abonos parciales a un cobro ya registrado y revisar el saldo en «Mis pagos». Si pagas con tarjeta "
                  "de crédito, las cuotas e intereses dependen de tu banco. El consultorio trabaja con pago directo y abonos, sin crédito propio."),
    "changes": ("¿Cómo cancelo o reprogramo una cita?",
                "Abre «Mis citas», elige la visita y pulsa «Cancelar cita» o «Reprogramar». El asistente indica el plazo "
                "aplicable antes de pedir confirmación. Para cambiar la fecha, selecciona un nuevo horario y confirma el cambio. "
                "Tu reserva original se conserva hasta ese momento."),
    "cancel_fee": ("¿Me cobran una multa si cancelo o reprogramo? ¿Qué pasa con un abono previo?",
                   "El portal no genera una multa automática por cancelar o cambiar una cita. Si ya pagaste, "
                   "el movimiento sigue en «Mis pagos». Cancelar la reserva no ordena una devolución bancaria. "
                   "Para revisar un abono anterior, utiliza «Hablar con recepción» e indica el número de tu recibo."),
    "plans": ("¿Cómo utilizo un plan del consultorio?",
              "En «Planes» revisa el precio total, las visitas incluidas y el plazo de uso. La activación se realiza en la sede "
              "al registrar tu primera visita del plan. Reserva por separado cada servicio incluido y presenta tu documento para aplicarlo. "
              "Consultar o reservar en el portal no compra el plan."),
    "linking": ("¿Cómo agrego a mi cuenta una cita que reservé en la sede o por WhatsApp?",
                "Solicita la clave privada de esa visita al equipo del consultorio. En tu cuenta, entra a «Mis citas», "
                "pulsa «Vincular una cita a mi cuenta» e introduce la clave DGV. La clave sirve para una sola cita y vence a las 24 horas."),
    "arrival": ("¿Con cuánto tiempo de anticipación debo llegar?",
                "Para tu primera visita, llega 10 minutos antes para registrar tus datos. En las citas siguientes, "
                "preséntate 5 minutos antes con tu comprobante DG. Si necesitas otro horario, entra a «Mis citas» para reprogramar."),
    "booking_cost": ("¿Debo pagar un anticipo para reservar?",
                     "Puedes reservar y confirmar tu cita en el chat sin pagar un anticipo. La reserva guarda el horario. "
                     "El valor acordado por tu atención se registra por separado y aparece en «Mis pagos» cuando se emite el cobro."),
    "access_building": ("¿Cómo ingreso al edificio con silla de ruedas o coche de bebé?",
                        "Entra por el acceso principal a nivel de la calle. El ascensor llega al tercer piso. "
                        "Al salir, sigue la señal del consultorio 302. Puedes venir con una persona de apoyo."),
    "parking": ("¿La sede tiene parqueadero?",
                "La sede no dispone de parqueadero propio. Si vienes en carro o moto, prevé tiempo para estacionar en un parqueadero "
                "público del centro. En «Ubicación» puedes abrir el mapa antes de salir."),
    "companion": ("¿Puedo ir con un acompañante?",
                  "Puedes venir con una persona de apoyo. Hay sala de espera en el tercer piso, junto al consultorio 302. "
                  "Para la atención de menores, debe acompañarlos la persona adulta responsable."),
    "pets": ("¿Puedo llevar una mascota?",
             "Los animales de asistencia pueden acompañar a la persona que los necesita. Para visitas con otras mascotas, "
             "organiza su cuidado antes de venir, porque la sala de espera se comparte con otros pacientes."),
}
PREGUNTAS_POR_TEMA = {tema: pregunta for tema, (pregunta, _) in GUIA.items()}


def actualizar_confirmacion_correo():
    """Actualiza únicamente la FAQ cuyo flujo anterior ya dejó de existir."""
    titulo, respuesta = GUIA["confirmation"]
    changed = 0
    for pregunta in clinic.FAQ.query.filter_by(question=titulo):
        if any(texto in pregunta.answer for texto in (
                "Valida el código recibido por WhatsApp", "0000", "código de prueba")):
            pregunta.answer = respuesta
            changed += 1
    if changed:
        clinic.audit("setup.email_verification", "system", "confirmation-faq")
    return changed


def faqs_por_tema(*temas):
    """Devuelve solo preguntas vigentes del catálogo, con la redacción guardada por el consultorio."""
    titulos = {PREGUNTAS_POR_TEMA[t]: t for t in temas if t in PREGUNTAS_POR_TEMA}
    if not titulos:
        return {}
    consulta = select(clinic.FAQ).where(clinic.FAQ.active.is_(True), clinic.FAQ.question.in_(titulos))
    return {titulos[f.question]: f for f in db.session.scalars(consulta) if f.question in titulos}
