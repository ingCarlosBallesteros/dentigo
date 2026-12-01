# DentiGO · Operación del canal WhatsApp

El simulador funciona desde el panel con datos ficticios y WhatsApp desactivado. Un chat de simulación nunca envía mensajes de red ni puede acceder a las citas reales de una persona que use el mismo número. El número en WhatsApp se toma del webhook firmado por Meta, nunca de un texto que teclea el paciente.

## Antes de conectar un número real

1. Usa una base independiente de la demostración. Configura el consultorio, el catálogo autorizado, los horarios, el aviso de privacidad y las políticas. Define permisos y conservación con el responsable.
2. En una aplicación de Meta con el producto WhatsApp, habilita el número de WhatsApp Business, la suscripción a eventos `messages` de la cuenta y un token con permiso de mensajería para ese número. Empieza con un número de prueba y destinatarios autorizados en Meta.
3. Publica **solo el endpoint de integración** a través de un proxy HTTPS: `GET/POST /webhooks/whatsapp`. Mantén el panel del personal restringido. El servidor local escucha en loopback; la aplicación no aprovisiona un dominio, certificado ni cuenta de Meta.
4. Registra una plantilla de utilidad para recordatorios en el idioma configurado. Este adaptador espera **un parámetro posicional en el cuerpo, sin encabezado ni botones parametrizados**. Ejemplo de texto propuesto: «Te recordamos tu cita el {{1}}. Para gestionar tu reserva responde MENÚ». El consultorio tramita su aprobación; el primer parámetro recibe la fecha y hora en la zona horaria configurada.
5. En un archivo local `.env` con permiso 600 (o en el gestor de secretos del entorno) configura estas variables y reinicia. No publiques el archivo ni pongas el token en una URL:

| Variable | Valor que debes aportar |
|---|---|
| DEMO_SEED | 0 para un consultorio real |
| WA_ENABLED | 1 para habilitar el webhook y el transporte real |
| WA_PHONE_NUMBER_ID | Identificador de número de Meta; no es el teléfono visible |
| WA_VERIFY_TOKEN | Valor aleatorio compartido para verificar la suscripción |
| WA_APP_SECRET | Secreto de la aplicación (firma de los eventos POST) |
| WA_ACCESS_TOKEN | Token del sistema con acceso al número |
| WA_GRAPH_VERSION | Versión habilitada en tu aplicación Meta, en formato vNN.N |
| WA_REMINDER_TEMPLATE | Nombre exacto de la plantilla aprobada |
| WA_TEMPLATE_LANG | Idioma exacto de la plantilla (por defecto es_CO) |

6. Configura la URL HTTPS y el mismo token de verificación en Meta. El GET responde al desafío; el POST valida X-Hub-Signature-256 sobre los bytes originales, el tipo de evento y el identificador del número. Un proxy no debe transformar el cuerpo del mensaje. Si al verificar hay error 403, revisa el token; un 403 en POST señala un problema de firma. Con WA_ENABLED apagado, responde 404.
7. Desde un número autorizado prueba primero MENÚ, SERVICIOS y MIS CITAS. Abre una solicitud HUMANO, tómala desde Atención, contesta y prueba RETOMAR. Haz una reserva, reprogramación y cancelación con permisos para realizar esas pruebas. Para validar recordatorios espera su vencimiento, concede el consentimiento correspondiente y comprueba el estado devuelto por el proveedor. Los costos, las políticas y las aprobaciones vigentes corresponden a la cuenta de Meta.

## Ciclo de atención

**Paciente:** escribe MENÚ. Puede consultar servicios, planes, ubicación y preguntas; consultar horarios por fecha (incluido MAÑANA); reservar después de indicar nombre, correo y celular, revisar el horario y validar un código de seis dígitos recibido por correo electrónico. El celular se guarda como dato de contacto; no se envían códigos por WhatsApp. También puede gestionar sus citas y cambiar sus preferencias. MENÚ o NO permiten abandonar sin guardar una cita. El borrador expira tras 30 minutos sin actividad y el worker elimina su contenido. El simulador no contiene datos reales. El asistente responde mediante reglas y contenido aprobado, sin emitir diagnóstico.

**Recepción:** la solicitud nace pendiente y pasa a «En atención» al tomar el caso. Mientras está activa, el bot deja de responder. Al confirmar, el paciente autoriza compartir con recepción sus mensajes administrativos durante la atención. El personal autorizado puede leer y contestar desde la solicitud; el hilo muestra hasta 50 intervenciones de las últimas 24 horas. El worker purga el contenido vencido al ejecutarse. La solicitud también incluye el contacto para continuar la atención humana. Si el paciente escribe RETOMAR o recepción resuelve el caso, el bot vuelve a atender. En demostración, las respuestas de recepción se consultan desde el simulador.

**Preferencias:** el paciente escribe RECORDATORIOS y ACTIVAR o DESACTIVAR. Un aviso pendiente se invalida al cancelar, cambiar la franja o retirar el consentimiento. Un aviso que ya entregó el proveedor no se puede retirar. En modo simulado, el worker lo marca «Simulado» y no contacta a Meta.

## Persistencia y entrega

La acción del paciente, su borrador cifrado, la deduplicación del evento y la respuesta saliente se confirman en una transacción. El emisor trabaja sobre una tabla de salida; un duplicado de la notificación no crea otra reserva ni otro elemento de salida. Si falta conectividad, una respuesta puede quedar pendiente aunque la reserva ya esté registrada. MIS CITAS es la consulta al estado de la agenda.

Un 2xx con identificador de Meta significa **aceptado**, no entregado. Posteriormente el webhook aplica los estados enviado, entregado, leído o fallido. Para errores explícitos de limitación de tasa y fallos de conexión antes de enviar hay hasta cinco intentos con espera creciente. Los errores ambiguos (como un timeout de lectura o una caída del proceso tras iniciar el envío) quedan «Por verificar»: no se repiten automáticamente porque el proveedor pudo haber recibido el mensaje. Contrasta el identificador con el proveedor antes de decidir un contacto manual.

No se registra el texto entrante en logs ni se archivan las conversaciones con el bot. La única excepción de almacenamiento es el hilo humano temporal, cifrado y visible solo a personal autorizado. El borrador guarda cifrados únicamente las opciones y el nombre necesarios para completar la reserva. El contenido de respuestas, números y datos de pacientes se cifra en almacenamiento; las búsquedas y referencias de eventos emplean índices HMAC. El administrador debe proteger las claves y definir la conservación de filas y copias de seguridad.

Referencia de integración: [ejemplos oficiales de Meta para Cloud API, plantillas y verificación de firma](https://github.com/fbsamples/whatsapp-api-examples); [colección de Meta en Postman](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api).
