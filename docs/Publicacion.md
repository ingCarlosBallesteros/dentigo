# DentiGO en dentigo.online

El portal está publicado en https://dentigo.online. El acceso del equipo está en https://dentigo.online/login y utiliza las cuentas migradas desde la aplicación del escritorio.

La publicación incluye el catálogo, los profesionales, las cuentas y las citas existentes. Las nuevas operaciones realizadas desde el dominio se guardan en la base del VPS.

## Servidor

El VPS de Hostinger usa Nginx con HTTPS. La aplicación está en `/opt/dentigo/app`, su entorno Python en `/opt/dentigo/venv` y la configuración privada en `/etc/dentigo/dentigo.env`.

El servicio `dentigo` ejecuta la aplicación y sus trabajos de recordatorios. `dentigo-db` ejecuta una instancia privada de MariaDB 10.11, compatible con el controlador MySQL de DentiGO. La base se guarda en `/var/lib/dentigo-db` y recibe conexiones por el socket `/run/dentigo-db/mysql.sock`.

Ambos servicios arrancan automáticamente. Para consultar su estado desde el VPS se utiliza `systemctl status dentigo dentigo-db`. Para cargar una actualización de código se utiliza `systemctl restart dentigo`.

## Copias y certificado

`dentigo-backup.timer` genera una copia cifrada diaria entre las 03:15 y las 03:35 de Bogotá, en `/var/backups/dentigo`. Se puede generar una copia adicional con `systemctl start dentigo-backup.service`. Las claves necesarias para recuperar los datos están en `/var/lib/dentigo/claves.json` y deben guardarse de forma privada junto con los respaldos.

Certbot renueva el certificado de dentigo.online y www.dentigo.online automáticamente y recarga Nginx.

## Funciones actuales

El chat web está activo. La confirmación de citas utiliza un código real de seis dígitos enviado únicamente al correo electrónico. El celular queda como dato de contacto; WhatsApp no es necesario para reservar.

El servidor confía en las cabeceras de Nginx mediante `DENTIGO_TRUSTED_PROXY=127.0.0.1`. Las sesiones usan cookies seguras con `HTTPS_ONLY=1`.
