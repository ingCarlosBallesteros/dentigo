# DentiGO 2.0 · Verificación local

- **54 pruebas automatizadas** del dominio, permisos, privacidad, auditoría, chatbot, portal, calendarios, agenda de recepción e informes. Ejecutables desde la carpeta de la aplicación con `.venv/bin/python -m unittest discover -s tests`.
- **24 pruebas de canal con MySQL 8.4**, incluidas en los 54 escenarios anteriores, repetidas en un esquema temporal. Con el servidor privado abierto: `.venv/bin/python scripts/validar_canal_mysql.py`. Este guion crea y elimina únicamente su esquema de pruebas.
- **Navegador y MySQL.** Se completó una reserva en el portal desde una ventana móvil de 390 px, se reprogramó a otro día y se canceló. Se comprobó que otro navegador no podía ver ni modificar la cita sin recuperar el espacio privado. Recepción registró y movió una cita, la encontró en el calendario semanal y la canceló. Se probó la respuesta del personal en el chat del paciente. La búsqueda de secciones abrió el informe con teclado.
- **Operaciones simultáneas en MySQL.** Dos confirmaciones del mismo borrador devolvieron la misma cita; dos borradores diferentes para una sola franja produjeron una reserva y un aviso de conflicto.
- **Diseño.** Se revisaron el portal y las páginas de gestión en Chrome. Se comprobó que no hubiese desplazamiento horizontal de página en anchos móviles de 320 y 390 px; además se revisó el portal en 768 y 1440 px.
- Las verificaciones usaron datos ficticios y una instalación de desarrollo. No se enviaron mensajes a números reales de WhatsApp.

**Instalación en el Escritorio.** Antes de actualizar se hizo un respaldo SQL cifrado. Al arrancar la nueva versión se compararon los conteos de cuentas, pacientes, citas, profesionales, servicios, planes y FAQ con los de la instalación previa. Se verificó el acceso al portal y al panel, sin crear citas en esa instalación.
