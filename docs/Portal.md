# Portal de pacientes

Abre **Portal de pacientes** en la pantalla de acceso, o visita `/pacientes`. El catálogo muestra los servicios activos, los planes vigentes y las preguntas publicadas por el consultorio. Para reservar, elige un servicio o abre el asistente, selecciona profesional, fecha y hora, indica nombre, correo y celular y solicita el código de seis dígitos enviado a tu correo. Escríbelo en el chat para confirmar; el celular solo se usa como dato de contacto. Con sesión iniciada puedes elegir los datos de tu perfil y revisarlos antes de confirmar. La cita aparece en la agenda de recepción. Desde **Mis citas** puedes cambiarla o cancelarla dentro del plazo configurado.

En el chat puedes escribir **doctores** o **drs** para abrir el directorio. Al elegir un servicio, los botones muestran los profesionales que lo atienden. Desde **Ver todos los doctores** también puedes explorar otras especialidades y elegir un profesional por su nombre.

El administrador crea a los odontólogos desde **Operación → Profesionales**, indica el correo de su cuenta de Google y configura sus servicios y horarios. Desde **Conectar Google**, el odontólogo autoriza la creación de su calendario DentiGO. Las citas reservadas, reprogramadas y canceladas desde DentiGO se actualizan automáticamente en ese calendario.

## Acceso desde otro navegador

Con una cuenta, elige **Ingresar** e introduce tu correo y contraseña. Desde **Mi perfil** puedes generar una clave privada de un solo uso para restablecer la contraseña.

Si usas el chat como invitado se crea un espacio privado. Guarda su clave **DGW** para recuperar tus citas desde otro dispositivo. Quien tenga esa clave puede acceder a tu espacio. Cierra la sesión en equipos compartidos. Una sesión dura hasta ocho horas. La clave de recuperación sigue disponible para volver a consultar las citas. La identidad del portal es independiente del número de WhatsApp y de los contactos de recepción.

## Citas anteriores, pagos y ubicación

En **Mis citas** puedes consultar próximas citas, anteriores y canceladas. Si reservaste por WhatsApp o recepción, pide a recepción una clave para esa cita e introdúcela en **Vincular una cita a mi cuenta** antes de que pasen 24 horas. Esa visita quedará visible en el panel. El personal genera la clave desde la ficha de la cita.

En la ficha de la cita, recepción puede registrar un cargo acordado. El paciente puede consultar el saldo en **Mis pagos** y reportar un abono ya realizado. El equipo confirma o rechaza el reporte en **Pagos por revisar**. Un abono confirmado genera un recibo imprimible. La aplicación registra movimientos en COP y no realiza cobros en línea.

**Ubicación** muestra los datos configurados para la sede y permite abrir la ubicación publicada en el mapa. Si solo aparece la ciudad, consulta la dirección exacta con recepción.

## Guía de la visita

La sección **Preguntas frecuentes** permite buscar por palabras como «tarjeta», «parqueadero» o «documento». Las tarjetas de cada plan muestran el precio y permiten abrir las condiciones en la misma página. En **Ubicación** aparecen las indicaciones de llegada y en **Mis pagos** se explican los abonos y los recibos. El chat y estas guías consultan la información publicada por el consultorio.

El administrador puede editar los textos, beneficios y tarifas en **Catálogo**. Los precios de los servicios y planes son informativos. Los cobros de cada paciente se registran por separado desde su cita.

## Recepción y recordatorios

Elige **Recepción**, indica el motivo si lo deseas y confirma la solicitud. Cuando un integrante del consultorio la toma, puede conversar contigo en el mismo chat. **Retomar asistente** cierra la solicitud. Si activas los recordatorios, los avisos llegan a la conversación del portal. Puedes leerlos al abrirla o mantener la página abierta para recibir las actualizaciones. El proceso de recordatorios debe estar en ejecución.

## Privacidad y operación

La bandeja muestra hasta 60 mensajes de las últimas 24 horas. Los mensajes y los datos de contacto se guardan cifrados. La contraseña y las claves de vinculación y recuperación de la cuenta se validan mediante huellas. La limpieza periódica se ejecuta con el proceso de recordatorios. Las reservas permanecen en la agenda del consultorio aplicando sus políticas de conservación. Los borradores de reserva caducan tras 30 minutos sin actividad.

Los formularios y el chat usan protección CSRF. El servidor identifica las sesiones mediante credenciales aleatorias y revoca la credencial de ese navegador al salir. La recuperación exige una clave aleatoria de 160 bits. Las solicitudes públicas tienen límites por dirección IP y proceso. En una instalación con proxy, el límite toma la dirección de la conexión que Flask reconoce de manera confiable. Configura HTTPS y cookies seguras antes de abrir el servicio fuera de la red local.

## Preguntar con palabras propias

Puedes escribir «¿cuánto cuesta una limpieza y cuánto dura?» y seguir con «¿y quién me la puede hacer?». Para buscar en la agenda, prueba «quisiera una limpieza el viernes por la tarde» o pide el primer cupo disponible. Puedes preguntar qué debes llevar durante la reserva y luego continuar con el horario que elegiste.

El asistente consulta los servicios, planes y preguntas frecuentes publicados por el consultorio. Para ampliar sus respuestas, una persona con acceso de administración puede añadir una pregunta y su respuesta en **Catálogo → Preguntas frecuentes**. La búsqueda de información funciona en este equipo sin claves de servicios de inteligencia artificial.
