"""Reconocimiento local de preguntas administrativas en español.

Las etiquetas describen lo que se pregunta. Ninguna, por sí sola, autoriza
reservas, cambios de citas, pagos ni consentimiento para mensajes.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Protocol, TypeVar


# Variantes frecuentes en un chat. Se corrigen palabras enteras para conservar
# nombres y distinguir preguntas cercanas como «cuánto dura» y «cuánto cuesta».
_CORRECCIONES = {
    "q": "que", "k": "que", "xq": "por que", "xfa": "por favor",
    "xfis": "por favor", "xfi": "por favor", "porfa": "por favor",
    "ola": "hola", "holi": "hola", "holis": "hola", "holisimas": "hola",
    "bnos": "buenos", "bnas": "buenas",
    "nd": "nada", "grcs": "gracias", "grax": "gracias",
    "dnd": "donde", "dnde": "donde", "dond": "donde", "dndr": "donde",
    "cuatno": "cuanto", "cuatnoo": "cuanto", "kuanto": "cuanto", "kunto": "cuanto",
    "kuesta": "cuesta", "cueta": "cuesta", "kosto": "costo", "presio": "precio",
    "horaro": "horario", "orario": "horario", "orarios": "horarios",
    "horraio": "horario", "horraios": "horarios", "qdan": "quedan",
    "dirrecion": "direccion", "direcion": "direccion", "direcsion": "direccion",
    "ubicasion": "ubicacion", "uvicacion": "ubicacion", "ubikacion": "ubicacion",
    "whasap": "whatsapp", "wasap": "whatsapp", "wpp": "whatsapp",
    "agendarme": "agendar", "ajendar": "agendar", "ajendarme": "agendar",
    "rejendar": "reagendar", "reajendar": "reagendar", "reporgramar": "reprogramar",
    "canselar": "cancelar", "canselacion": "cancelacion", "kisiera": "quisiera",
    "kiero": "quiero", "sita": "cita", "sitas": "citas", "serbicios": "servicios",
    "serbisios": "servicios", "servisios": "servicios", "kuales": "cuales",
    "reserbar": "reservar", "disponivle": "disponible", "recepsion": "recepcion",
    "tlf": "telefono", "tel": "telefono", "pls": "por favor",
    "plis": "por favor", "qria": "queria", "xfaavor": "por favor",
}


def _sin_acentos(texto: str) -> str:
    return "".join(car for car in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(car))


def normalizar(texto: str) -> str:
    """Normaliza acentos, puntuación y abreviaturas sin requerir conexión."""
    palabras = re.findall(r"[a-z0-9]+", _sin_acentos(str(texto)))
    resultado = []
    for palabra in palabras:
        # En español las letras triples se usan informalmente para dar énfasis.
        palabra = re.sub(r"([a-z])\1{2,}", r"\1", palabra)
        resultado.append(_CORRECCIONES.get(palabra, palabra))
    return " ".join(resultado)


def _regla(expresion: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + expresion + r")\b")


# Una etiqueta puede abarcar varias expresiones distintas, pero los calificadores
# (por ejemplo «mi cita» o «medios de pago») conservan el sentido de la frase.
_REGLAS = {
    "greeting": (
        r"hola+|buen(?:os dias|as(?: tardes| noches)?)|muy buen dia|buen dia|que mas|que tal",
        r"buenas buenas",
    ),
    "thanks": (
        r"gracia+s|muchisimas gracias|te agradezco|mil gracias",
    ),
    "bye": (
        r"adios|hasta (?:pronto|luego|otra|manana)|chao|chau|nos vemos|feliz (?:dia|tarde|noche)",
    ),
    "location": (
        r"direcci(?:on|ones)|ubicaci(?:on|ones)",
        r"(?:donde|en que (?:parte|barrio|ciudad|sector|sede)) (?:estan|esta|quedan?|queda|se (?:ubica|encuentra)n?|se localiza|atienden|es|los encuentro|puedo (?:encontrar|ubicar)los)",
        r"como (?:puedo )?(?:llego|llegar)|(?:estan|esta|quedan?|se encuentran) ubicad[oa]s?",
        r"en que direccion|cual es (?:la |su )?sede|ubicad[oa]s?|como llegar",
    ),
    "hours": (
        r"horarios?(?: de atencion)?",
        r"(?:a que horas?|desde que horas?|hasta que horas?|que dias|cuales dias|cuando) (?:abren|cierran|atienden|abre|cierra|trabajan|empiezan)",
        r"(?:abren|abre|atienden|trabajan|cierran|cierra|abierto[s]?|cerrado[s]?) (?:(?:el|en|los|por la|este) )?(?:sabados?|domingos?|lunes|martes|miercoles|jueves|viernes|festivos?|feriados?|fin(?:es)? de semana|hoy|manana|ahora|la noche)",
        r"(?:estan|esta|estaran|siguen) (?:abiert[oa]s?|cerrad[oa]s?)|hora de (?:apertura|cierre)",
        r"a que horas? (?:los|les) (?:puedo )?(?:visitar|encontrar)|(?:atienden|abren) entre semana",
    ),
    "contact": (
        r"telefonos?|celular",
        r"numero (?:de |del )?(?:telefono|contacto|consultorio|clinica|whatsapp|recepcion)",
        r"(?:que|cual|a que|a cual) numero|correos?(?: electronicos?)?|e ?mail|whatsapp",
        r"(?:por donde|como) (?:los |les |me )?(?:contacto|contactar|comunico|comunicar|escribo|llamo)",
        r"(?:numero|canales?|datos?) de contacto|contacto|a donde (?:puedo )?(?:llamar|escribir)",
    ),
    "mine": (
        r"mis (?:proximas? )?(?:citas|reservas|turnos)",
        r"(?:cuando|donde|a que hora|con quien|para cuando|que dia) (?:es|esta|quedo|tengo|reserve|me (?:quedo|agendaron)) (?:programad[oa] |confirmad[oa] )?(?:la |mi |una )?(?:proxima )?(?:cita|turno|reserva)",
        r"(?:tengo|hay) (?:alguna |una )?(?:citas?|reservas?) (?:pendientes?|confirmadas?|agendadas?|programadas?)",
        r"(?:mi|la) (?:proxima cita|cita pendiente)",
        r"(?:consultar|consulto|revisar|reviso|ver|recuerdas?|recordarme|recordar|muest(?:ra|re)me) (?:cuando (?:es|tengo) )?(?:mi|mis|la) (?:proxima )?(?:citas?|turnos?|reservas?)",
        r"tengo alguna cita",
        r"(?:mi cita|mi reserva) (?:esta|quedo|sigue) (?:confirmada|agendada|vigente)",
        r"cuando me toca(?: la cita)?",
    ),
    "book": (
        r"(?:sacame|saqueme|agendeme|reserveme|regalame|apartame|separame) (?:un|una) (?:cita|turno|espacio)",
        r"(?:pedir|reservar|sacar) (?:una |un )?(?:limpieza|higiene|valoracion|control)",
        r"agend(?:ar(?:la|lo)?|ame|eme|enme|arla|arlo|arles|emos|as)",
        r"reserv(?:ar(?:la|lo)?|ame|eme|enme|emos|as una cita)",
        r"(?:sacar|pedir|solicitar|programar|tomar|apartar|separar|conseguir|coordinar|hacer|concertar|solicito|quisiera|quiero|necesito|busco|hay forma de tener) (?:(?:me|otra|nueva|mi|primera|un|una|la|el) ){0,4}(?:cita|turno|reserva|espacio|consulta)",
        r"(?:me|nos) (?:das?|dan|darias|regalas?|regalan|consigues?|consiguen|asignas?|asignan|separas?) (?:una? )?(?:cita|turno|espacio|cupo)",
        r"(?:me|nos) (?:puedes?|podrias?|podrian|pueden) (?:agendar|reservar|dar (?:un turno|una cita))",
        r"(?:me )?(?:quiero|necesito) (?:hacer(?:me)?|sacar(?:me)?|programar(?:me)?) una (?:limpieza|valoracion|consulta)",
        r"(?:sacarme|separarme|apartarme|pedirme) (?:un|una) (?:cita|turno|espacio)",
    ),
    "availability": (
        r"disponibilidad|disponibles?|cupos?|huecos?|turnos? (?:libres?|hay|quedan)",
        r"(?:horarios?|espacios?|citas?|franjas?|turnos?|hora) (?:tienen|hay|libres?|disponibles?)",
        r"(?:hay|tienen|quedan?|consigo) (?:alguna? |una? )?(?:citas?|turnos?|espacios?|horas?) (?:para|el|hoy|manana|libres?|en)",
        r"(?:cuando|que dia|a que hora) (?:me |nos )?(?:pueden atender|puedes atender|puedo ir|tienen espacio)",
        r"(?:primer|proximo) (?:espacio|cupo|turno) libre",
        r"(?:me|nos) (?:atienden|reciben) (?:manana|hoy|esta semana|el (?:lunes|martes|miercoles|jueves|viernes))",
    ),
    "move": (
        r"(?:moverla|cambiarla|reprogramarla|pasarla)(?: (?:al?|de|para|por))?|cambiemosla",
        r"cambiemoslo|reprogramemosla|movamosla|pasemosla|corramosla",
        r"reprogram(?:ar(?:la|lo)?|ame|eme|o|emos|as|acion)",
        r"reagend(?:ar(?:la|lo)?|ame|eme|o|emos|as)|aplaz(?:ar(?:la|lo)?|ame|o)",
        r"adelant(?:ar|ame|o) (?:mi |la )?(?:cita|reserva)",
        r"(?:mover|pasar|posponer|cambiar|modificar|correr|trasladar) (?:mi |la |esa |el |de |una )?(?:cita|turno|reserva|fecha|hora|horario|visita)",
        r"(?:cambiarla|moverla|pasarla) (?:al?|de|para|por)",
        r"cambio (?:de |una |mi |la |esa )(?:fecha|hora|cita)",
        r"(?:poner|dejar) (?:mi |la )?cita para otro",
        r"(?:cita|reserva) (?:para|a) (?:otro dia|otra hora)",
        r"no (?:puedo|podre|voy a) (?:asistir|ir|llegar) .*?(?:otro dia|otra fecha|mover|cambiar)",
    ),
    "cancel": (
        r"cancel(?:ar(?:la|lo|me)?|ame|eme|enme|o|emos|as|acion)",
        r"anul(?:ar(?:la|lo)?|ame|eme|o|emos|acion)",
        r"(?:quitar|eliminar|borrar|dar de baja|deshacer) (?:mi |la |esa )?(?:cita|reserva|turno)",
        r"(?:ya )?no (?:quiero|necesito) (?:la|mi|esa) (?:cita|reserva)|cancela (?:mi|la|esa) cita",
    ),
    "preference": (
        r"recordatorios?|avisos?|notificaciones?|recuerdam(?:e|ela)|recordarme (?:de|antes)",
        r"avis(?:ame|enme|arme)|(?:quiero|necesito) que me (?:avisen|recuerden)",
        r"(?:desactivar|activar) (?:los )?mensajes",
    ),
    "reminders_info": (
        r"(?:cuando|como|con cuanta anticipacion|cuanto (?:tiempo )?antes|a que hora|por donde) (?:[a-z]+ ){0,5}(?:avisan|recuerdan|recordatorios?|avisos?|notificaciones?)",
        r"(?:recordatorios?|avisos?) (?:cuando|como|me llegan|con cuanta anticipacion)",
        r"(?:mandan|envian|recibo) (?:algun |un )?recordatorio",
    ),
    "human": (
        r"asesor(?:a|es)?|recepcionista",
        r"(?:necesito|podria|quiero) (?:atencion|ayuda) (?:del equipo|humana|personalizada)",
        r"(?:hablar|conversar|comunicarme|contactar|pasar|pasame|pasarme|comunicame|comunicar|atienda|atienda un|atienda una) (?:(?:con|a|el|la|al|un|una|alguien|de|del) ){0,5}(?:recepcion|equipo|persona|humano|alguien|personal|administracion)",
        r"(?:atencion|asistencia) humana|que (?:una persona|alguien) me atienda",
        r"(?:quiero|necesito) (?:recepcion|una persona)",
    ),
    "booking_fee": (
        r"(?:si|cuando|al|para) (?:confirm(?:o|ar)|reserv(?:o|ar)|agend(?:o|ar)) (?:[a-z]+ ){0,5}(?:cobran|pagar|cobro|costo|pago|deposito)",
        r"(?:cobran|pagar|cobro|costo|pago|deposito) (?:[a-z]+ ){0,5}(?:por|al|para) (?:reservar|confirmar|agendar)",
        r"(?:debo|hay que|toca) (?:hacer|dar|dejar|pagar) (?:un )?(?:anticipo|deposito|abono)",
    ),
    "price": (
        r"que (?:cuesta|vale|cobran)|mensualidad|precios?|tarifas?|costos?|costes?|cotizacion",
        r"cotizar|presupuesto|valor (?:de|del|tiene|tendria)",
        r"(?:en |a |por )?cuant[oa]s? (?:me |les |nos |se |lo |la |te )*(?:vale[n]?|cuesta[n]?|costaria[n]?|cobran|cobrarian|cobras|sale[n]?|saldri[an]+|pago|pagaria[n]?|seria[n]?|es|son)",
        r"(?:en cuanto|a como) (?:esta|queda|sale|me sale)|que (?:valor|precio|costo)",
        r"que tan car[oa]|cuanto (?:dinero|debo pagar)",
    ),
    "duration": (
        r"duraci(?:on|ones)|dur(?:a[n]?|aria[n]?)",
        r"(?:cuanto(?: tiempo)?|que tanto|cuantos minutos|cuantas horas) (?:se |me |nos |suele )*(?:demor[aon]+|tard[aon]+|toma[n]?|lleva[n]?|necesito|necesita[n]?)",
        r"(?:toma|lleva|dura) (?:mucho tiempo|cuanto)",
        r"tiempo (?:de|que dura) (?:la |el )?(?:atencion|limpieza|sesion|consulta|servicio)",
    ),
    "professionals": (
        r"quien(?:es)? (?:me |nos )?(?:la |lo )?(?:puede[n]?|podria[n]?) (?:hacer|realizar|atender|tratar)",
        r"profesionales?|especialistas?|especialidades|odontolog[oa]s?|dentistas?|doctores",
        r"quien(?:es)? (?:me |nos |la |lo )?(?:atiende[n]?|atender[a-z]*|realiza[n]?|hace[n]?|trabaja[n]?|presta[n]?)",
        r"con que (?:doctor|doctora|persona)|equipo (?:del|de) (?:consultorio|odontologia)",
        r"(?:doctor|doctora) disponible",
    ),
    "payments": (
        r"pagos?|pagar|pagarse|pague|pagan|pagando|tarjetas?|efectivo|transferencias?|nequi",
        r"daviplata|pse|datafono|bonos? de pago",
    ),
    "financing": (
        r"financia(?:cion|miento|n|do)|financiar|a (?:plazos|cuotas|credito)",
        r"pago (?:por|en|a) cuotas|cuotas",
    ),
    "coverage": (
        r"eps|polizas?|(?:aceptan|reciben|manejan|atienden con|cubre mi) (?:mi |el |un )?seguros?",
        r"seguros? (?:odontologicos?|medicos?|dentales?|de salud)|aseguradoras?|prepagadas?",
        r"convenios?|cobertura|sura|sanitas|salud total|suramericana|compensar",
    ),
    "preparation": (
        r"que (?:llevo|traigo|presento|necesito llevar)\b",
        r"que (?:debo |tengo que |necesito |hay que )?(?:llevar|traer|presentar)",
        r"que (?:documentos?|papeles|requisitos)|documento(?:s)? de identidad",
        r"(?:llevar|traer|presentar) (?:algo|(?:mis |la |mi |un |el )?(?:cedula|documentos?|confirmacion|comprobante))",
        r"cedula|(?:como|debo) (?:me )?prepar(?:o|ar|arme)|preparacion",
        r"(?:antes de|para) (?:asistir|ir) a (?:mi |la )?cita que necesito",
    ),
    "privacy": (
        r"privacidad|datos (?:personales|privados)",
        r"(?:que|como) (?:hacen|protegen|guardan|usan|utilizan|manejan) (?:con )?(?:la |mi |mis )?(?:informacion|datos)",
        r"(?:eliminar|borrar|tratamiento de) (?:mis )?datos|confidencialidad",
    ),
    "services": (
        r"servicios?|catalogo|tratamientos?|procedimientos?",
        r"(?:que|cuales) (?:otras? )?(?:opciones|consultas|atenciones) (?:ofrecen|tienen|manejan)",
        r"que (?:ofrecen|servicios hacen)|en que me pueden (?:atender|ayudar)",
    ),
    "plans": (
        r"planes|plan(?:es)? (?:familiar|esencial|dental|odontologico)",
        r"(?:que|cual|un|el|este|ese|otro) plan|paquetes?|membresias?",
    ),
    "benefits": (
        r"beneficios?|prestaciones|incluy(?:e|en)|incluid[oa]s?|incluye[n]?",
        r"que (?:trae|traen|cubre|cubren|ofrece) (?:el |un |la |una |ese |este )?(?:plan|paquete|servicio|membresia)",
        r"que trae",
    ),
    "conditions": (
        r"condiciones|restricciones|requisitos (?:para|del) (?:el )?plan|letra pequena",
        r"terminos (?:y condiciones|del plan)",
    ),
    "validity": (
        r"vigencia|caduca[n]?|vence[n]?|vencimiento|hasta cuando|valido hasta|desde cuando",
        r"cuando empieza (?:el |este )?plan",
    ),
    "detail": (
        r"en que (?:consiste|se diferencia)|de que (?:se )?trata",
        r"explicame (?:la |el |ese |esa |sobre )|que es (?:la |el |una? |eso)",
        r"cuentame (?:mas )?(?:de|sobre)|mas (?:informacion|detalles) (?:sobre|acerca|de|del)",
        r"como (?:es|funciona) (?:la |el |un |una |ese |esa )?(?:limpieza|higiene|valoracion|control|tratamiento|servicio|plan)",
    ),
    "compare": (
        r"diferencias?|compar(?:ar|a|acion|ame)|en que se diferencia[n]?|versus|vs",
        r"cual es (?:mejor|mas economico|mas barato) (?:entre|de los)",
    ),
    "help": (
        r"que (?:puedes?|sabes?) hacer",
        r"como (?:me )?(?:puedes ayudar|funciona el (?:chat|bot|asistente))|necesito ayuda|menu",
        r"ayuda",
    ),
    "faq": (
        r"(?:atienden|reciben|trabajan con) (?:ninos|ninas|menores)|parqueaderos?|estacionamientos?",
        r"parquear|aparcar|accesibilidad|silla de ruedas|ascensor|rampa|factura(?:cion|s)?",
        r"certificados?|acompanantes?|menores de edad|preguntas frecuentes",
    ),
}

_PATRONES = {intencion: _regla("|".join(expresiones))
             for intencion, expresiones in _REGLAS.items()}

_CLINICO = _regla(
    r"(?:me|le) (?:duele|sangra|late|molesta)|(?:tengo|siento) (?:much[oa] |un[a]? )?(?:dolor|inflamacion|hinchazon|sangrado|infeccion|fiebre|absceso)"
    r"|(?:dolor|sangrado) (?:de |en |del |dental|fuerte|intenso)|(?:se me|me he) (?:rompio|cayo|partio|roto|quebro)"
    r"|(?:que|cual|cuanto) (?:me )?(?:medicamento|antibiotico|pastilla|dosis|tratamiento (?:necesito|me conviene))"
    r"|(?:que (?:me )?(?:puedo|debo) tomar|que me (?:tomo|recetas|recomiendas para)|(?:puedo|debo) (?:tomar|suspender)|recetame|automedicarme)"
    r"|diagnosti(?:co|car|came)|curar(?:me)?|como (?:me )?(?:quito|quitar|alivio|aliviar|trato|tratar) (?:el |la |un |una )?(?:dolor|sangrado|infeccion)"
    r"|(?:para|por) (?:el |la |un |una )?(?:dolor|infeccion|sangrado|inflamacion)|sintomas?|ibuprofeno|paracetamol|amoxicilina|acetaminofen|(?:es (?:normal|grave) que)|tengo caries|urgencia (?:dental|odontologica)|emergencia medica"
)
_POLITICA = _regla(r"que (?:hago|debo hacer|necesito hacer|pasos (?:sigo|hay)) para (?:cancel\w*|reprogram\w*|cambi\w*)|politicas?|plazos?|cuando (?:debo|tengo que) (?:cancelar|reprogramar|cambiar)|anticipacion|antelacion|hasta (?:cuando|cuanto)|cuanto (?:antes|tiempo antes)|(?:hay|tiene|cobran) (?:multa|penalidad|recargo)|multa|penaliza(?:cion|n)|si (?:cancelo|reprogramo|aplazo|cambio)|cuantas horas antes|con cuanto tiempo|con cuantas horas|como (?:se |puedo |hago para |podria |tengo que )?(?:cancela[r]?(?:la|lo)?|reprograma[r]?(?:la|lo)?|cambio|cambiar(?:la|lo)?|muevo|mover(?:la|lo)?)")
_NEGACION = re.compile(r"\b(?:no|ni|nunca|sin)(?: [a-z]+){0,5}$")
_ACCIONES = {"book", "cancel", "move", "human"}
_SOCIALES = {"greeting","thanks","bye"}
_CATALOGO = {"services","plans"}
# Realizar un cambio y preguntar sus condiciones requieren respuestas distintas.
_TRAMITAR = _regla(r"(?:quiero|voy a|necesito|me gustaria|quisiera) (?:cancelar|reprogramar|cambiar|mover|anular)")
_SOLO_SALUDO = _regla(r"^(?:hola )?(?:como (?:estas|estan|vas|te va)|que mas|que tal)(?: (?:amigo|chaty|dentigo|bot))?$")


def _clausulas(texto: str) -> list[str]:
    # «No quiero cancelar, quiero cambiarla» debe conservar la negación solamente
    # en la primera cláusula. «Precio y duración» funciona sin separador especial.
    original = _sin_acentos(str(texto)[:4096])
    partes = re.split(r"[¿?¡!.,;:\n]+|\b(?:pero|sino que|sino|en cambio)\b", original)
    return [limpia for parte in partes if (limpia := normalizar(parte))]


def _negado(frase: str, coincidencia: re.Match[str]) -> bool:
    prefijo = frase[:coincidencia.start()]
    prefijo = re.split(r"\b(?:y|o|prefiero|mejor|solo)\b", prefijo)[-1].strip()
    # «No sé cómo reservar» y «no tengo cita y quiero reservar» solicitan ayuda.
    if re.search(r"\bno (?:se|encuentro|recuerdo|entiendo|puedo)\b",prefijo):
        return False
    return bool(_NEGACION.search(prefijo))


def _etiquetas(frase: str) -> list[str]:
    encontrados = []
    hubo_negacion = False
    clinica = _CLINICO.search(frase)
    if clinica:
        encontrados.append((clinica.start(),"clinical"))
    if _SOLO_SALUDO.fullmatch(frase):
        encontrados.append((0,"greeting"))
    for etiqueta, patron in _PATRONES.items():
        for coincidencia in patron.finditer(frase):
            if etiqueta in _ACCIONES and _negado(frase, coincidencia):
                hubo_negacion = True
                continue
            encontrados.append((coincidencia.start(), etiqueta))
            break
    etiquetas = [x for _,x in sorted(encontrados, key=lambda item:item[0])]
    etiquetas = list(dict.fromkeys(etiquetas))
    if not etiquetas and hubo_negacion:
        return ["negated"]

    if _POLITICA.search(frase) and not _TRAMITAR.search(frase):
        etiquetas = [{"cancel":"cancel_policy","move":"move_policy"}.get(tag,tag) for tag in etiquetas]
        if "hasta cuando" in frase and set(etiquetas) & {"cancel_policy","move_policy"}:
            etiquetas = [e for e in etiquetas if e != "validity"]
    detectados = set(etiquetas)
    omitir = set()
    if "mine" in detectados and not detectados & {"book","availability"}:
        if re.search(r"\ba que hora\b",frase):omitir.add("hours")
    if "availability" in detectados and re.search(r"\b(?:que|cuales?|cual es su|cuales son sus) horarios? (?:tienen|manejan)\b", frase):
        if not re.search(r"\b(?:disponibles?|para|hoy|manana|proximos?|libres?|cupos?)\b", frase):
            omitir.add("availability")
    if "availability" in detectados and "availability" not in omitir and not re.search(r"horarios? de atencion|\babren\b|\bcierran\b",frase):
        omitir.add("hours")
    if "book" in detectados and "agendar" in frase:
        # Una pregunta sobre «horarios disponibles para agendar» consulta franjas.
        if re.search(r"(?:disponibilidad|disponibles?|cupos?) .*\bpara agendar\b",frase):
            omitir.add("book")
    if "reminders_info" in detectados:
        omitir.add("preference")
    if "booking_fee" in detectados:
        omitir.update({"price","payments","book"})
    if "financing" in detectados:
        omitir.add("payments")
    if "price" in detectados and not re.search(r"medio|metodo|forma de pago|tarjeta|efectivo|nequi|transferencia",frase):
        omitir.add("payments")
    if "compare" in detectados:
        omitir.add("detail")
    if "coverage" in detectados and "plan" not in frase:
        omitir.add("benefits")
    # Referencias nominales «duración del servicio», «precio del plan familiar»,
    # «que me atienda un odontólogo» no piden además las listas completas.
    if detectados - _CATALOGO - _SOCIALES - {"clinical"}:
        if not re.search(r"(?:que|cuales) (?:otros |otras )?(?:servicios|tratamientos|procedimientos)|(?:lista|catalogo) de", frase):
            omitir.add("services")
        if not re.search(r"(?:que|cuales) (?:otros )?planes|lista de planes|que planes",frase):
            omitir.add("plans")
    if "human" in detectados and not re.search(r"(?:cuales|quienes) .*profesionales",frase):
        omitir.add("professionals")
    if "clinical" in detectados and not re.search(r"(?:pagar|precio|tarifa|cuesta|incluye|tienen|ofrecen)",frase):
        omitir.update({"detail","services","professionals","faq"})
    if "mine" in detectados and detectados & {"move","cancel"}:
        if not re.search(r"(?:ver|revisar|consultar) mis citas",frase):
            omitir.add("mine")
    if "preference" in detectados and "cancel" in detectados and not re.search(r"cancelar .*(?:cita|turno|reserva)",frase):
        omitir.add("cancel")
    return [e for e in etiquetas if e not in omitir]


def interpretar(texto: str) -> tuple[str,...]:
    """Devuelve las intenciones identificadas en el orden de la consulta."""
    etiquetas = list(dict.fromkeys(tag for parte in _clausulas(texto) for tag in _etiquetas(parte)))
    # Las preguntas de plazo a menudo se separan por una coma del verbo.
    frase_completa = normalizar(texto)
    if set(etiquetas) & {"cancel", "move"} and _POLITICA.search(frase_completa) and not _TRAMITAR.search(frase_completa):
        etiquetas = [{"cancel":"cancel_policy", "move":"move_policy"}.get(etiqueta, etiqueta)
                     for etiqueta in etiquetas]
        etiquetas = list(dict.fromkeys(etiquetas))
    if set(etiquetas) & {"cancel_policy", "move_policy"} and "validity" in etiquetas and not re.search(r"\b(?:planes?|paquete|vence|vigencia)\b", frase_completa):
        etiquetas.remove("validity")
    if len(etiquetas)>1 and "negated" in etiquetas:
        etiquetas.remove("negated")
    return tuple(etiquetas or ["unknown"])

class PreguntaPublicada(Protocol):
    question: str
    answer: str
    active: bool


Pregunta = TypeVar("Pregunta", bound=PreguntaPublicada)

# Reducir flexiones y paráfrasis conocidas. El texto que devuelva el bot seguirá
# siendo literalmente la respuesta aprobada para la pregunta seleccionada.
_GRUPOS = {
    "pagos": "pago pagos pagar pagarlo medios metodos modalidades",
    "documentos": "llevar llevarme traer presentar documentos documento documentacion papeles identificacion cedula",
    "seguro": "eps seguro seguros aseguradora aseguradoras convenio convenios poliza polizas cobertura",
    "parqueadero": "parqueadero parqueaderos estacionamiento estacionamientos parking aparcar aparcamiento parquear estacionar",
    "accesibilidad": "accesibilidad accesible accesibles",
    "rampa": "rampa rampas",
    "factura": "factura facturas facturacion facturan",
    "certificado": "certificado certificados constancia constancias expedicion",
    "acompanante": "acompanante acompanantes acompanada acompanado acompanarme acompanamiento",
    "menor": "menor menores nino ninos nina ninas infantil infantiles",
    "ubicacion": "ubican ubicado ubicados direccion ubicacion queda quedan",
    "cita": "cita citas turno turnos visita visitas reserva reservas",
    "pago_tarjeta": "tarjeta tarjetas",
    "pago_efectivo": "efectivo billetes",
    "correo": "correo email mail",
    "financiacion": "financiacion financiamiento financian financiar financiado cuotas",
    "horario": "abren abrir cierran cerrar horarios horario atienden",
    "carro": "carro carros coche coches auto autos vehiculo vehiculos",
    "moto": "moto motos motocicleta motocicletas",
    "previo": "antes previo previa",
}
_VOCAB = {variante: base for base, variantes in _GRUPOS.items() for variante in variantes.split()}
_COMUNES = frozenset("""
    a al algo alli aqui antes alguna algun algunos algunos algun alguna algunas si no ni aun en y o u e i
    por para de del un una unos unas el la lo las le les los se me te tengo tener tienen tiene hay es
    son soy su sus mi mis con sin como cuanto cuantos cuales cual que quien donde cuando puedo podrian
    pueden podria quisiera queria quiero saber por favor si saber sabes necesito necesitan necesitamos
    debo debe deberia toca debemos requiere requieren me podria puedes podria hacen hace hacen hacen
    manejan manejais aceptan aceptais reciben ofrece ofrecen disponible disponibles cuenta cuentan cual
    clinica consultorio dentigo servicio servicios atencion cita consulta consultas favor hola buen buenas buenos dias tardes noches
    permiten puede podre permite permitido permiten preguntarte ustedes usted tambien aqui ahi ustedes acerca
    ir cita visita estar esta estan seria ser sea da dan regalan verdad informacion informas comparten
    gracias forma formas tipos tipo usual generalmente normalmente general pero dime dicen indicar indicarles
    confirmarme confirmas confirmar me regalas posible existen existe nosotros nosotros nuestra oficina
""".split())
# Calificadores que cambian el contenido de una respuesta. Una FAQ que solo
# avale «tarjeta» no prueba que se acepte Nequi. El calificador debe aparecer
# bien en la pregunta publicada, bien en el texto que efectivamente recibirá.
_ESPECIFICOS = frozenset("""
    nequi daviplata pse pago_tarjeta pago_efectivo credito debito transferencia transferencias
    sura suramericana sanitas coomeva compensar famisanar nueva moto carro bicicleta bicicletas
    domingo domingos sabado sabados festivos acompanante menor ayunas sedacion
""".split())
_TEMAS_FAQ = frozenset({"payments","preparation","coverage","financing","privacy","faq","hours","location","contact"})


def _terminos(texto: str) -> set[str]:
    return {_VOCAB.get(palabra,palabra) for palabra in normalizar(texto).split()
            if palabra not in _COMUNES}


def _afinidad(texto: str, faq: PreguntaPublicada, terminos: set[str], temas: set[str]) -> float:
    pregunta = normalizar(faq.question)
    if texto == pregunta:
        return 1.0
    propios = _terminos(pregunta)
    if not propios or not terminos:
        return 0.0
    temas_faq = set(interpretar(pregunta)) & _TEMAS_FAQ
    if temas and temas_faq and not temas_faq.intersection(temas):
        return 0.0
    faltantes = terminos - propios
    if (faltantes & _ESPECIFICOS) - _terminos(faq.answer):
        return 0.0
    comunes = propios & terminos
    if not comunes:
        # Una pregunta sobre un medio concreto puede coincidir con «medios de
        # pago» solo cuando el medio solicitado figura en su respuesta.
        if (temas == temas_faq == {"payments"} and propios == {"pagos"}
                and terminos <= _terminos(faq.answer) and terminos & _ESPECIFICOS):
            return .80
        return 0.0
    precision = len(comunes) / len(terminos)
    cobertura = len(comunes) / len(propios)
    if len(comunes) == 1 and (precision < .5 or cobertura < .65):
        return 0.0
    if faltantes - _terminos(faq.answer):
        return 0.0
    if precision >= .5 and cobertura == 1 and len(comunes)>1:
        return .87
    if precision >= .5 and cobertura == 1 and temas == temas_faq and temas:
        return .81
    return .56 * precision + .44 * cobertura


def buscar_faq(texto: str, faqs_activas: Iterable[Pregunta]) -> Pregunta | None:
    """Elige una FAQ publicada solo cuando hay coincidencia suficiente y única."""
    pregunta = normalizar(texto)
    if not pregunta:
        return None
    etiquetas = set(interpretar(texto))
    if "clinical" in etiquetas:
        return None
    temas = etiquetas & _TEMAS_FAQ
    terminos = _terminos(pregunta)
    mejores = []
    for faq in faqs_activas:
        if not getattr(faq, "active", True) or not faq.answer.strip():
            continue
        valor = _afinidad(pregunta,faq,terminos,temas)
        if valor >= .76:
            mejores.append((valor,faq))
    mejores.sort(key=lambda par:par[0],reverse=True)
    if not mejores:
        return None
    if len(mejores)>1 and mejores[0][0]-mejores[1][0]<.08:
        return None
    return mejores[0][1]
