# DentiGO · Consultorio digital
Aplicación web Python para un consultorio odontológico, con portal para pacientes y panel para el equipo. El chat está integrado en la portada, consulta el catálogo del consultorio y utiliza la misma agenda MySQL que recepción y WhatsApp. Interfaz en español y zona inicial America/Bogota.

## Ejecutar la copia de GitHub
Esta versión contiene el código fuente, las pruebas y los recursos de la web. No incluye datos de pacientes, credenciales ni el motor MySQL empaquetado de la instalación del Escritorio.

Requisitos: Python 3.11 o superior en macOS/Linux y un servidor MySQL compatible disponible.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Crea una base de datos vacía y un usuario con permisos sobre esa base. En el archivo privado `.env`, configura `DATABASE_URL` con el formato `mysql+pymysql://USUARIO:CLAVE@HOST:3306/dentigo?charset=utf8mb4` y define `DEMO_SEED=0` antes del primer inicio si no deseas cargar el catálogo académico. Las credenciales con caracteres especiales deben codificarse para una URL.

```sh
python serve.py
```

Abre http://127.0.0.1:8765/pacientes. El primer acceso del administrador se genera en `.local/primer-acceso.txt`; nunca se debe publicar. Configura el correo y autoriza Google Calendar desde el panel para activar esas integraciones.

Las instrucciones siguientes que mencionan dependencias sin conexión o MySQL incluido corresponden al paquete original del Escritorio. En una clonación de GitHub usa la configuración de MySQL externo descrita arriba.

## Abrir en este Mac
1. Abre **dentigo** en el Escritorio y haz doble clic en **Iniciar DentiGO.command**. Deja abierta la ventana de Terminal. El primer inicio prepara el entorno privado con los paquetes incluidos; no necesita Docker ni internet para la demostración local.
2. Entra en **http://127.0.0.1:8765/pacientes**. Usa **Agendar una cita**, o **Ver horarios** en un servicio. Pulsa **Crear cuenta de paciente** o **Ingresar** para abrir tu panel con citas, pagos, perfil y ubicación. También puedes reservar como invitado y conservar la clave privada de **Mi acceso**.
3. Para gestionar el consultorio abre **Acceso del equipo**, o **http://127.0.0.1:8765/login**. Si es tu primer ingreso, consulta **Ver acceso inicial.command**. Si actualizaste la aplicación, usa tu cuenta existente. No existe una contraseña universal.
4. Para cerrar, vuelve a la ventana de Terminal del lanzador y presiona **Control+C**. Las citas se conservan al volver a abrir. Cerrar solo el navegador no detiene el servicio.

En el panel del equipo, abre **Mi cuenta** para definir tu propia contraseña. En **Equipo** puedes crear las cuentas de recepción y administración.

También se puede iniciar desde Terminal:
```sh
cd ~/Desktop/dentigo
python3 iniciar.py
```
Si el puerto está ocupado usa `python3 iniciar.py --port 8766`. Con `--no-browser` el servidor no abre una pestaña. La versión incluida de MySQL es para macOS Apple Silicon; un servidor externo puede configurarse en otro equipo con Python 3.11+ y las dependencias de requirements.txt. No copies un entorno virtual entre equipos.

## Cuenta del paciente
- Regístrate con nombre, correo, celular y contraseña. Si ya tenías citas en este navegador como invitado, el registro conserva ese espacio. Para recuperar un espacio de invitado en otro navegador, usa su clave antes de crear la cuenta.
- En **Mi perfil** puedes modificar tus datos y generar tu clave privada de recuperación de contraseña. En **Mis citas** puedes vincular una reserva de recepción o WhatsApp con la clave individual que te entregue el equipo.
- En **Mis pagos** aparecen los cargos que recepción registró expresamente. Puedes reportar un pago ya realizado y obtener su recibo cuando el equipo lo confirme. Los movimientos se expresan en pesos colombianos. El portal no procesa transferencias ni tarjetas.
- **Ubicación** muestra la dirección y el horario publicados por el consultorio. El administrador puede actualizarlos en **Configuración → Consultorio**.

## Demostración en cinco minutos
- En el **Portal de pacientes**, elige **Agendar una cita**. Selecciona servicio, profesional, fecha y hora. Indica tu nombre, correo electrónico y celular, revisa el resumen y solicita el código de seis dígitos enviado a tu **correo electrónico**. Escríbelo en el chat para confirmar la cita. El celular se conserva como dato de contacto; no necesitas validar WhatsApp. Configura el correo desde **Configuración → Verificación de citas**. En **Mis citas** puedes descargar una copia para tu calendario, reprogramar o cancelar.
- En otra pestaña, abre **Acceso del equipo**. Consulta **Agenda semanal** y selecciona la cita por su código. También puedes crear una cita directamente desde **Nueva cita**, revisar su comprobante o cambiar el horario con confirmación.
- Desde el chat del paciente solicita **Hablar con recepción**. Atiende la solicitud desde **Atención humana** y responde: el paciente recibe el mensaje en su conversación del portal. Si activa **Recordatorios**, los avisos web se leen en esa conversación.
- En el panel, **Informes** resume las citas de los últimos 7, 30 o 90 días y exporta totales diarios en CSV, sin nombres ni teléfonos. Usa la búsqueda de secciones de la barra superior para navegar con teclado.
- En **Catálogo** y **Configuración**, el administrador puede gestionar servicios, planes y FAQ, profesionales, horarios, bloqueos, zona horaria y reglas del consultorio. Los precios solo se publican si se autoriza; las citas existentes no cambian silenciosamente al editar un horario. **Auditoría** permite revisar el cambio.
- Las citas ficticias ocupan horarios en esta instalación. El simulador nunca permite introducir un número real para leer citas ajenas. Usa datos de ejemplo y cancela las citas que utilices para demostrar el flujo.

[Guía del portal](docs/Portal.md) · [Cambios de esta versión](docs/NOVEDADES-2.md)

## Qué incluye
| Operación | Comportamiento |
|---|---|
| Catálogo y preguntas | Servicios activos, tarifas autorizadas, planes vigentes, condiciones y FAQ publicadas. El chatbot es administrativo: no diagnostica, prescribe ni vende planes. |
| Agenda | Disponibilidad calculada con duración, profesional, horarios, bloqueos y ocupación. Confirmaciones explícitas, comprobantes únicos, control de pertenencia y reprogramación atómica. |
| Comunicación | Recordatorios con consentimiento, estados del proveedor, solicitudes humanas y simulación local. Los mensajes ambiguos no se reenvían automáticamente. |
| Personal | Autenticación, perfiles de administración y recepción, filtros de agenda, contactos administrativos, bitácora y acceso por rol. |
| Persistencia | MySQL Community Server 8.4.11/InnoDB. La instancia incluida usa socket Unix privado y no abre un puerto TCP. DentiGO no toca otras instalaciones de MySQL/MariaDB. |
| Respaldo | Copia SQL consistente y cifrada al iniciar y luego aproximadamente cada 24 horas mientras el servicio permanece en ejecución. La recuperación crea un esquema nuevo, sin sobrescribir el original. |

## WhatsApp del consultorio
El modo inicial es local. Para recibir y enviar mensajes reales hacen falta la cuenta de negocio del consultorio, un número registrado, las credenciales de Meta, una plantilla aprobada para recordatorios y una URL HTTPS pública para `/webhooks/whatsapp`. Sigue [la guía del canal](docs/WhatsApp.md). No pegues las claves en el chat ni en archivos versionados. Iniciar el programa no registra automáticamente un número ni publica el servidor.

Antes de trabajar con pacientes reales usa una instalación limpia, completa `.env` a partir de `.env.example` con `DEMO_SEED=0` **antes del primer inicio**, configura el contenido real y valida las políticas con el consultorio. Si ya instalaste el catálogo de demostración, cambiar la variable no lo elimina. El panel web está limitado a la interfaz local; para uso remoto restringe el acceso del personal y termina HTTPS en un proxy. El [ejemplo para WhatsApp](docs/Caddyfile.ejemplo) expone solo el webhook. El [ejemplo opcional para pacientes](docs/Caddyfile.portal.ejemplo) limita el acceso a las rutas públicas del portal. Ninguno se activa al iniciar DentiGO. No se incluyen pagos, historia clínica, diagnóstico, integración con aseguradoras ni administración de varias sedes.

## Datos y operación
Los datos de trabajo están en `.local/`: motor extraído, directorio MySQL, claves, archivo de acceso y copias cifradas. No borres esa carpeta para actualizar el código. No compartas el directorio completo de tu instalación con pacientes. Para compartir el proyecto académico excluye `.local`, `.venv` y `.env`. Las copias solo son recuperables con las claves correspondientes. Mantén copias de las claves por separado y protegidas. Las copias locales no cubren la pérdida física del Mac; conserva una copia fuera del equipo. No se ha establecido una política automática de borrado de respaldos.

En otra terminal, con DentiGO abierto:
```sh
cd ~/Desktop/dentigo
.venv/bin/python manage.py usuario recepcion --rol recepcion
.venv/bin/python manage.py respaldo
.venv/bin/python manage.py restaurar-copia /ruta/al/respaldo.sql.enc
```
El primer comando pide una contraseña sin mostrarla y también permite recuperar una cuenta. El tercero restaura una copia privada en **un nuevo esquema**, sin sustituir el activo. Para ensayar y medir la recuperación: `.venv/bin/python scripts/verificar_respaldo.py`. Con un MySQL externo, configura respaldos, cifrado y recuperación en ese servidor.

## Verificación
[Requisitos y evidencia](docs/VERIFICACION.md) · [Inventario y protección de datos](docs/DATOS.md) · [Contrato del dominio](CLINIC_API.md). Los reportes medidos están en `docs/evidencia/`.
- Pruebas locales: `.venv/bin/python -m unittest discover -s tests -v` desde la carpeta de la aplicación.
- Integridad: `scripts/verify_integrity.py` requiere un esquema MySQL de pruebas **vacío** distinto de la base activa; nunca se debe ejecutar contra datos del consultorio.
- Monitor independiente: `python3 scripts/monitor.py`. Registra una comprobación por minuto de HTTP y MySQL. Con `--informe` calcula cobertura y disponibilidad mínima de los últimos 30 días. La base local del monitor almacena únicamente minuto y resultado; la aplicación del consultorio guarda todos sus registros operativos en MySQL. Para medir disponibilidad real mantén el monitor activo fuera del equipo observado y usa `--url`.
- `.github/workflows/verificar.yml` define las pruebas y la verificación con MySQL para un repositorio en GitHub. Para impedir fusiones fallidas, el responsable del repositorio debe requerir el chequeo en la protección de su rama.

## Estructura
`iniciar.py` y `serve.py`: arranque y tareas periódicas. `clinic.py`: modelos y reglas de agenda. `conversation.py`: flujo de chat. `whatsapp.py`: webhook, deduplicación y entregas. `panel.py`, `portal.py`, `operations.py`, `insights.py`, `templates/`, `static/`: interfaz del equipo. `auth.py` y `privacy.py`: sesiones, permisos y protección de datos. `runtime.py` y `backups.py`: instancia privada y recuperación. `vendor/`: paquetes para preparación local; las licencias del motor están incluidas en el archivo oficial.

Si el navegador se cerró, vuelve a http://127.0.0.1:8765. Si ves “DentiGO ya se está ejecutando”, usa la ventana existente. Si pierdes la contraseña, el comando `manage.py usuario admin --rol admin` permite definir otra. Si falla MySQL, conserva los datos y consulta `.local/mysql.log`.
