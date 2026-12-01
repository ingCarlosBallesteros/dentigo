# Requisitos del backlog y alcance de la evidencia
La especificación original de 12 HU, 12 RF y 12 RNF está en PLAN-ORIGINAL.md. La entrega corresponde a un consultorio con agenda propia y datos iniciales ficticios.

| HU / RF | Funcionalidad | Dónde se verifica |
|---|---|---|
| 01 | Servicios activos y visibilidad de precios | Catálogo, Simulador, test_bot |
| 02 | Planes vigentes, condiciones y derivación | Catálogo, Simulador, test_bot/test_clinic |
| 03 | Información administrativa y FAQ | Configuración, catálogo FAQ, test_bot |
| 04 | Disponibilidad por servicio y profesional | Agendar, horarios y bloqueos; test_clinic |
| 05 | Reserva con reconfirmación y comprobante | Simulador y Agenda; test_bot y verify_integrity |
| 06 | Citas del número validado | Mis citas y aislamiento; test_bot/test_clinic |
| 07 | Cancelación confirmada y políticas | Cancelar y Agenda; test_bot/test_clinic |
| 08 | Reprogramación atómica | Reprogramar y Agenda; test_bot y verify_integrity |
| 09 | Consentimiento, agenda de avisos y estado | Recordatorios, worker y test_bot |
| 10 | Solicitar atención, atender y reanudar | Atención humana, simulador y test_panel/test_bot |
| 11 | Catálogo y configuración administrativa | Panel, usuarios por rol, test_clinic/test_panel |
| 12 | Agenda filtrada con datos vigentes | Agenda, comprobación de navegador y test_panel |

| RNF | Evidencia disponible / qué falta |
|---|---|
| 01 Rendimiento | Prueba con 50 identidades concurrentes, MySQL y Flask. Consultar docs/evidencia/rnf-01.json para duración, solicitudes, p95 y ambiente. No mide los tiempos de Meta. |
| 02 Disponibilidad | Sonda con lectura SQL real y monitor por minuto. La meta mensual de 99 % requiere 30 días de observación; pendiente. |
| 03 Autorización | Sesión firmada, verificación por rol, CSRF, revocación por cambio de contraseña. Pruebas de usuario sin sesión, roles y acceso entre dos pacientes. |
| 04 Cifrado | Contactos, borradores, respuestas y respaldos cifrados; HMAC para búsqueda, contraseñas con hash. Demostración HTTP/loopback y MySQL por socket privado: no certifica TLS integral. En producción se requiere HTTPS, almacenamiento cifrado y TLS verificado hacia cualquier MySQL remoto. |
| 05 Minimización | Inventario DATOS.md y test_privacy_audit: 100 eventos sintéticos con revisión de logging y campos protegidos. |
| 06 Consistencia | En MySQL 8.4.11, 100 solicitudes por la misma franja: una reserva y 99 rechazos. Veinte fallos inducidos durante cambios: 20 reversiones íntegras. |
| 07 Idempotencia | Prueba de 30 confirmaciones diferentes repetidas 10 veces cada una. Registro del evento, cambio y respuesta en una misma transacción. Un recibo ambiguo del proveedor se marca para revisión. |
| 08 Recuperación | Respaldo cifrado y restauración aislada con verificación de panel en MySQL real. Evidencia: docs/evidencia/recuperacion.json. No certifica continuidad cuando el Mac está apagado ni recuperación tras pérdida del equipo. |
| 09 Usabilidad | Pruebas automatizadas de flujos y revisión de escritorio/móvil. Pendiente prueba moderada con cinco participantes y tiempos por tarea. |
| 10 Compatibilidad | Navegador local y payloads firmados simulados. Pendiente WhatsApp real Android, iOS y Web con una cuenta del consultorio, dispositivos y plantilla aprobada. |
| 11 Auditoría | Fechas UTC, actor HMAC, recurso y resultado; 10 operaciones de cada categoría conciliadas contra los registros. |
| 12 Regresión | Suite reproducible y workflow con servicio MySQL. La protección de la rama se configura en el repositorio donde el equipo decida publicarlo. |

Las pruebas locales no habilitan WhatsApp, no se conectan a Jira y no cierran historias. Los indicadores de producción requieren evidencia en el entorno en el que vaya a operar el consultorio.

## Versión 2
[Validaciones del portal, la agenda de recepción y los informes](evidencia/version-2.md). Los JSON de carga y recuperación anteriores documentan las mediciones en la primera versión y no representan mediciones nuevas de esta edición.
