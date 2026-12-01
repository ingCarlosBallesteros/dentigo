# Verificación de reservas por correo

El paciente indica nombre, correo y celular tras elegir servicio, profesional y horario. DentiGO envía un código de seis dígitos únicamente al correo. Cuando el paciente lo valida, se crea la cita si el horario sigue libre. El celular se conserva como dato de contacto: no se verifica por WhatsApp. La cuenta del paciente puede prellenar sus datos, pero no evita verificar el correo. Recepción aplica el mismo requisito al crear una cita.

El código dura diez minutos; se permiten cinco intentos y un minuto entre reenvíos. Reenviar invalida el código anterior. Cambiar los datos de contacto o de la reserva exige verificar de nuevo el correo. Hay límites persistentes por correo y solicitante. La verificación se consume junto con la creación de la cita, en una sola transacción.

## Conectar el correo

Como administrador abre **Configuración → Verificación de citas**, `/configuracion/verificacion`. Configura Gmail y una contraseña de aplicación. El panel utiliza `smtp.gmail.com:465` con TLS y autenticación. La contraseña se guarda cifrada y no se muestra al volver a abrir el formulario. Dejarla vacía al guardar conserva la conexión existente.

El remitente configurado en esta instalación es `carlos980316@gmail.com`. El estado de configuración no acredita por sí solo la entrega: se comprueba al enviar y recibir un código. Se puede utilizar otro SMTP mediante las variables `BOOKING_SMTP_*` de `.env.example` si no hay valores del panel que las sustituyan. Solo se admite SSL o STARTTLS con verificación del certificado.

## Entrega y estados

El worker de correo tiene su propio hilo y cola duradera, independiente de Google Calendar. La aceptación del proveedor no acredita que el paciente haya recibido el mensaje; el código correcto valida su acceso al correo. Un envío ambiguo no se repite automáticamente: se puede solicitar otro después del periodo de espera. Si el correo no está disponible, la reserva queda sin confirmar.

No hay código fijo `0000` en producción. La simulación solo funciona en pruebas automatizadas con `TESTING=True` y `BOOKING_VERIFICATION_MODE=simulation`.

## Correo después de agendar

Cuando la reserva se confirma, se guarda también un único envío de confirmación para esa cita. Un worker independiente lo envía al correo verificado con la fecha, hora local del consultorio, servicio, profesional, dirección y un archivo `.ics` para añadir la cita al calendario. Utiliza la misma conexión de Gmail que los códigos. Funciona tanto desde el chat como desde recepción, aunque el paciente no haya activado los avisos del chat.

El envío se guarda en la misma transacción que la cita: una reserva fallida o revertida no genera correo. Si se cancela antes del envío, se descarta; si cambia de horario antes del envío, el mensaje usa el horario actualizado. Una operación repetida no crea un segundo envío. Los fallos temporales anteriores a la entrega se reintentan; un resultado ambiguo se conserva como `uncertain` para no duplicar el mensaje. El estado `accepted` indica aceptación por SMTP, no lectura del paciente. No se envían retrospectivamente confirmaciones de citas antiguas.

Este correo inmediato es independiente del aviso opcional previo a la cita dentro del chat. La dirección `/configuracion/verificacion` administra la conexión utilizada por ambos correos: código y confirmación.

## Compatibilidad con solicitudes anteriores

Una solicitud antigua que esperaba WhatsApp continúa con la verificación del correo. Los códigos antiguos de WhatsApp no se aceptan ni bloquean la reserva; los envíos pendientes de ese canal se cancelan. Se conservan las citas, los contactos, las conexiones de Calendar y las credenciales almacenadas. La interfaz ya no ofrece configurar ni activar códigos por WhatsApp.

## Comprobación

Inicia una reserva, indica un correo propio, solicita el código y comprueba que todavía no existe una cita. Un código incorrecto debe mantener la reserva pendiente. El código correcto debe producir un único comprobante DG; reenviarlo no debe crear otra cita. Comprueba que el celular figure como contacto y que no se solicite ninguna confirmación por WhatsApp. Las pruebas automatizadas bloquean o simulan los proveedores externos.
