# Google Calendar por odontólogo

En **Configuración → Profesionales**, crea al odontólogo con su nombre, especialidad, correo de Google y servicios. Abre **Horarios** para configurar los días y las franjas en que atenderá.

Pulsa **Conectar Google** e inicia sesión con la cuenta indicada para ese odontólogo. La cuenta debe autorizar la creación del calendario **DentiGO · Nombre del profesional**. Aparecerá en sus calendarios de Google.

Las nuevas citas y las citas futuras existentes se envían automáticamente. Al cambiar el horario se actualiza el evento y al cancelar se retira. Si cambias de odontólogo, la cita pasa al calendario de quien atenderá. La sincronización va de DentiGO al calendario creado para cada odontólogo. Las ediciones hechas directamente en Google permanecen únicamente en Google.

El panel muestra la conexión y las últimas citas sincronizadas. Si Google tarda en responder, DentiGO vuelve a intentarlo. **Necesita reconectar** indica que el odontólogo debe renovar su autorización. **Sincronizar citas** solicita un nuevo intento.

Al eliminar un odontólogo se retira del directorio y de los horarios disponibles. Las citas anteriores siguen accesibles desde la agenda. El administrador recibe un aviso si hay citas futuras que debe reasignar.

## Configuración del servidor

Google Cloud requiere un proyecto con Google Calendar API habilitada y un cliente OAuth de tipo aplicación web. Su dirección de retorno es `https://dentigo.online/google-calendar/callback`.

En el entorno del servicio se configuran `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` y `GOOGLE_REDIRECT_URI`. El secreto se guarda en el archivo privado del servidor. Tras cambiar la configuración se reinicia el servicio DentiGO.

El cliente solicita `openid`, `email` y `https://www.googleapis.com/auth/calendar.app.created`. Este último permite gestionar los calendarios creados por DentiGO. La autorización corresponde a cada cuenta Google.

El worker de DentiGO revisa cada dos segundos la cola de sincronización. Las peticiones fallidas se reintentan y las credenciales se guardan cifradas. Los eventos contienen el servicio, código de cita, horario y ubicación.
