# DentiGO — Planeación Scrum y requisitos

**Curso:** Administración de Proyectos de Software, Ingeniería de Sistemas, décimo semestre.
**Cuenta del proyecto:** c.ballesteros@utp.edu.co.
**Versión:** propuesta inicial para refinamiento con el equipo y el consultorio.

## Objetivo y alcance

Permitir consultar servicios y planes publicados por el consultorio, gestionar citas, recibir recordatorios y solicitar atención humana desde WhatsApp, con administración básica del consultorio.

**Incluye:** Un consultorio odontológico; Canal WhatsApp; Catálogo de servicios y planes; Preguntas administrativas frecuentes; Consulta de disponibilidad; Creación, consulta, cancelación y reprogramación de citas; Recordatorios; Derivación humana; Configuración y consulta de agenda por personal autorizado.

**Fuera del MVP:** Diagnóstico odontológico; Recomendaciones de tratamientos; Historia clínica; Pagos en línea; Integración con aseguradoras; Operación de varias sedes o consultorios.

## Supuestos y decisiones pendientes

- El consultorio suministrará y validará los servicios, planes, tarifas si decide publicarlas, horarios, duración de citas y políticas de cancelación; el sistema no inventará esta información.
- Se utilizará una integración oficial con WhatsApp; la cuenta, el número, los permisos y las plantillas necesarias deben ser gestionados por sus responsables antes de las pruebas integrales.
- El MVP gestionará una agenda propia por odontólogo; una sincronización con un sistema externo requerirá una ampliación del alcance.
- Se verificará el control del número de WhatsApp para consultar o modificar citas; no se presupone que ello acredite la identidad civil de una persona.
- La consulta de planes no representa afiliación, contratación ni garantía de cobertura.
- La configuración inicial de conservación y acceso a datos debe ser definida con el responsable del consultorio antes de usar datos reales; en desarrollo se utilizarán datos ficticios.
- El tamaño del equipo, las fechas, los responsables individuales y la capacidad de cada sprint están pendientes.
- Las prioridades, puntos de historia y asignaciones a sprints son estimaciones iniciales para discusión académica; no constituyen un compromiso de entrega.
- Los objetivos numéricos de los RNF son metas propuestas para el MVP y deben validarse con el equipo y el consultorio.

## Organización en Jira

- Proyecto creado: **DentiGO**, clave **SCRUM**, con la cuenta **c.ballesteros@utp.edu.co**.
- Sitio: [DentiGO en Jira](https://dentigo-utp.atlassian.net).
- Tablero: [Backlog Scrum de DentiGO](https://dentigo-utp.atlassian.net/jira/software/projects/SCRUM/boards/1/backlog).
- Plantilla: desarrollo de software con Scrum, backlog y sprints.
- Se crearon individualmente 36 elementos: 12 historias de usuario, 12 requisitos funcionales y 12 requisitos no funcionales; además, se crearon 4 épicas.
- Los cuatro sprints están creados con los nombres **SCRUM Sprint 1**, **SCRUM Sprint 2**, **SCRUM Sprint 3** y **SCRUM Sprint 4**, sin fechas de inicio o cierre. Se propone una duración de dos semanas para cada uno.
- Las 12 HU ya están asignadas a los campos Sprint reales y tienen sus puntos de historia registrados en Jira: 16, 16, 11 y 5 puntos respectivamente; total, 48 puntos.
- Los enfoques descriptivos, objetivos y acuerdos completos se guardaron en [Planeación Scrum — Sprints, acuerdos y criterios de calidad](https://dentigo-utp.atlassian.net/browse/SCRUM-3). La interfaz devolvió un error al guardar los nombres y objetivos nativos de sprint; se conservaron los nombres predeterminados y el detalle de planeación quedó en SCRUM-3.
- Las 12 HU, 12 RF y 12 RNF permanecen **Por hacer**; su creación especifica el trabajo pendiente y no implica que el chatbot esté implementado.
- Flujo: Por hacer → En curso → En revisión → Terminado.
- HU: tipo Historia/Story. RF y RNF: tareas de especificación verificable, identificadas por los prefijos RF y RNF en sus títulos.
- Mantener los identificadores HU-01, RF-01 y RNF-01 en los títulos aunque Jira asigne sus propias claves.
- Estimar la implementación una sola vez en las HU. Las tareas RF describen la misma capacidad y no añaden esfuerzo duplicado.
- Los RNF se incorporan desde el sprint indicado y se verifican en los incrementos a los que aplican.
- Las fechas, integrantes y responsables de las tareas se asignarán cuando el equipo los defina.

**El archivo CSV es únicamente un respaldo. No volver a importarlo en este proyecto: los 36 elementos ya existen y una nueva carga puede duplicarlos.**

### Preparación del proyecto

Se reutilizaron tres tareas de ejemplo para documentar la preparación. Las tres están en **Terminado** y se completó el **SCRUM Sprint 0** de preparación; este cierre se refiere exclusivamente a la configuración y definición iniciales, no a la implementación del producto.

- [SCRUM-1 — Configurar Jira](https://dentigo-utp.atlassian.net/browse/SCRUM-1).
- [SCRUM-2 — Definir requisitos](https://dentigo-utp.atlassian.net/browse/SCRUM-2).
- [SCRUM-3 — Planeación Scrum — Sprints, acuerdos y criterios de calidad](https://dentigo-utp.atlassian.net/browse/SCRUM-3).

### Índice de elementos creados

| Identificador | Clave y enlace en Jira |
|---|---|
| EP-01 | [SCRUM-5](https://dentigo-utp.atlassian.net/browse/SCRUM-5) |
| EP-02 | [SCRUM-6](https://dentigo-utp.atlassian.net/browse/SCRUM-6) |
| EP-03 | [SCRUM-7](https://dentigo-utp.atlassian.net/browse/SCRUM-7) |
| EP-04 | [SCRUM-8](https://dentigo-utp.atlassian.net/browse/SCRUM-8) |
| HU-01 | [SCRUM-9](https://dentigo-utp.atlassian.net/browse/SCRUM-9) |
| HU-02 | [SCRUM-10](https://dentigo-utp.atlassian.net/browse/SCRUM-10) |
| HU-03 | [SCRUM-11](https://dentigo-utp.atlassian.net/browse/SCRUM-11) |
| HU-04 | [SCRUM-12](https://dentigo-utp.atlassian.net/browse/SCRUM-12) |
| HU-05 | [SCRUM-13](https://dentigo-utp.atlassian.net/browse/SCRUM-13) |
| HU-06 | [SCRUM-14](https://dentigo-utp.atlassian.net/browse/SCRUM-14) |
| HU-07 | [SCRUM-15](https://dentigo-utp.atlassian.net/browse/SCRUM-15) |
| HU-08 | [SCRUM-16](https://dentigo-utp.atlassian.net/browse/SCRUM-16) |
| HU-09 | [SCRUM-17](https://dentigo-utp.atlassian.net/browse/SCRUM-17) |
| HU-10 | [SCRUM-18](https://dentigo-utp.atlassian.net/browse/SCRUM-18) |
| HU-11 | [SCRUM-19](https://dentigo-utp.atlassian.net/browse/SCRUM-19) |
| HU-12 | [SCRUM-20](https://dentigo-utp.atlassian.net/browse/SCRUM-20) |
| RF-01 | [SCRUM-23](https://dentigo-utp.atlassian.net/browse/SCRUM-23) |
| RF-02 | [SCRUM-24](https://dentigo-utp.atlassian.net/browse/SCRUM-24) |
| RF-03 | [SCRUM-25](https://dentigo-utp.atlassian.net/browse/SCRUM-25) |
| RF-04 | [SCRUM-26](https://dentigo-utp.atlassian.net/browse/SCRUM-26) |
| RF-05 | [SCRUM-27](https://dentigo-utp.atlassian.net/browse/SCRUM-27) |
| RF-06 | [SCRUM-28](https://dentigo-utp.atlassian.net/browse/SCRUM-28) |
| RF-07 | [SCRUM-29](https://dentigo-utp.atlassian.net/browse/SCRUM-29) |
| RF-08 | [SCRUM-30](https://dentigo-utp.atlassian.net/browse/SCRUM-30) |
| RF-09 | [SCRUM-31](https://dentigo-utp.atlassian.net/browse/SCRUM-31) |
| RF-10 | [SCRUM-32](https://dentigo-utp.atlassian.net/browse/SCRUM-32) |
| RF-11 | [SCRUM-21](https://dentigo-utp.atlassian.net/browse/SCRUM-21) |
| RF-12 | [SCRUM-22](https://dentigo-utp.atlassian.net/browse/SCRUM-22) |
| RNF-01 | [SCRUM-33](https://dentigo-utp.atlassian.net/browse/SCRUM-33) |
| RNF-02 | [SCRUM-34](https://dentigo-utp.atlassian.net/browse/SCRUM-34) |
| RNF-03 | [SCRUM-35](https://dentigo-utp.atlassian.net/browse/SCRUM-35) |
| RNF-04 | [SCRUM-36](https://dentigo-utp.atlassian.net/browse/SCRUM-36) |
| RNF-05 | [SCRUM-37](https://dentigo-utp.atlassian.net/browse/SCRUM-37) |
| RNF-06 | [SCRUM-38](https://dentigo-utp.atlassian.net/browse/SCRUM-38) |
| RNF-07 | [SCRUM-39](https://dentigo-utp.atlassian.net/browse/SCRUM-39) |
| RNF-08 | [SCRUM-40](https://dentigo-utp.atlassian.net/browse/SCRUM-40) |
| RNF-09 | [SCRUM-41](https://dentigo-utp.atlassian.net/browse/SCRUM-41) |
| RNF-10 | [SCRUM-42](https://dentigo-utp.atlassian.net/browse/SCRUM-42) |
| RNF-11 | [SCRUM-43](https://dentigo-utp.atlassian.net/browse/SCRUM-43) |
| RNF-12 | [SCRUM-44](https://dentigo-utp.atlassian.net/browse/SCRUM-44) |

## Épicas

| ID | Épica | Objetivo | Historias |
|---|---|---|---|
| EP-01 | Información del consultorio | Proporcionar información administrativa validada sobre servicios, planes y atención. | HU-01, HU-02, HU-03 |
| EP-02 | Gestión de citas | Permitir que el paciente consulte y gestione sus citas sin generar reservas incompatibles. | HU-04, HU-05, HU-06, HU-07, HU-08 |
| EP-03 | Comunicación y asistencia humana | Facilitar el seguimiento de citas y la continuidad de atención por personal del consultorio. | HU-09, HU-10 |
| EP-04 | Administración del consultorio | Permitir configurar la información y revisar la agenda mediante acceso autorizado. | HU-11, HU-12 |

## Planeación de sprints

Cuatro sprints con duración propuesta de dos semanas: horizonte de ocho semanas, sin fechas comprometidas. La asignación de las 12 HU y los 48 puntos está registrada en los campos nativos de Jira. Los puntos son una estimación relativa inicial que debe revisar el equipo; no equivalen automáticamente a horas.

Los enfoques descriptivos y objetivos siguientes constituyen la planeación guardada en [SCRUM-3](https://dentigo-utp.atlassian.net/browse/SCRUM-3), no nombres u objetivos aplicados a los campos nativos de los sprints.

| Sprint en Jira | Enfoque propuesto | Objetivo propuesto | Historias asignadas | Puntos registrados |
|---|---|---|---|---:|
| SCRUM Sprint 1 | Sprint 1 — Configuración, información y atención humana | Disponer de configuración administrativa, consultas de servicios, planes y preguntas frecuentes, y una solicitud básica de atención humana en un entorno de prueba de WhatsApp. | HU-11, HU-10, HU-01, HU-02, HU-03 | 16 |
| SCRUM Sprint 2 | Sprint 2 — Reserva y consulta de citas | Permitir consultar disponibilidad, confirmar una reserva y recuperar citas propias con aislamiento de datos. | HU-04, HU-05, HU-06 | 16 |
| SCRUM Sprint 3 | Sprint 3 — Cambios de citas y agenda | Permitir cancelar o reprogramar citas y revisar una agenda administrativa consistente. | HU-07, HU-08, HU-12 | 11 |
| SCRUM Sprint 4 | Sprint 4 — Recordatorios y validación del MVP | Completar recordatorios y demostrar el MVP integrado con evidencia de pruebas. | HU-09 | 5 |

Distribución provisional: requiere refinamiento, validación de dependencias y ajuste a la capacidad del equipo; los RNF forman parte de la calidad del incremento y no se suman otra vez como historias independientes.

### Sprint 1 — Configuración, información y atención humana: trabajo transversal

- Preparar repositorio, integración continua y entorno de pruebas con datos ficticios
- Configurar autenticación, permisos, cifrado, auditoría e inventario de datos
- Habilitar integración oficial de WhatsApp o simulador mientras se completa el alta

### Sprint 2 — Reserva y consulta de citas: trabajo transversal

- Verificar concurrencia, autorización e idempotencia de reservas
- Configurar respaldos y manejo de fallas del proveedor
- Probar la integración real cuando el alta esté disponible

### Sprint 3 — Cambios de citas y agenda: trabajo transversal

- Verificar recuperación frente a fallas durante cambios de cita
- Revisar auditoría, permisos y liberación de franjas
- Validar políticas configuradas con el consultorio

### Sprint 4 — Recordatorios y validación del MVP: trabajo transversal

- Validar los flujos completos y corregir incidencias de integración
- Ejecutar pruebas de carga, usabilidad, compatibilidad y restauración
- Documentar RNF cumplidos, pendientes y limitaciones observadas
- Preparar demostración académica y guía breve de administración

### Roles

- **Product Owner:** Por asignar; prioriza el backlog y valida las necesidades con el consultorio.
- **Scrum Master:** Por asignar; facilita eventos y ayuda a resolver impedimentos.
- **Desarrolladores:** Por definir según los integrantes del equipo; implementan y verifican el incremento.

### Eventos y acuerdos

- Planificación al inicio de cada sprint: acordar objetivo y alcance según capacidad real.
- Daily de 15 minutos durante los días de trabajo: revisar avance hacia el objetivo y adaptar el trabajo.
- Refinamiento del backlog durante cada sprint: aclarar criterios, dependencias y estimaciones.
- Revisión al cierre: demostrar el incremento y recoger observaciones del representante del consultorio o docente.
- Retrospectiva al cierre: seleccionar mejoras concretas para el siguiente sprint.

### Criterios para incorporar una historia al sprint

- La HU tiene actor, necesidad y propósito claros
- Los criterios de aceptación son verificables
- Las dependencias e información del consultorio están identificadas
- El equipo entiende y estima el trabajo

### Definición de Terminado

- Los criterios de aceptación de la HU pasan
- El código fue revisado y las pruebas relevantes pasan
- Los controles de seguridad, privacidad e integridad aplicables pasan en cada incremento. Los demás RNF tienen la evidencia prevista para ese sprint; las mediciones acumuladas, como disponibilidad mensual, permanecen pendientes hasta completar su ventana, sin impedir por sí solas demostrar la funcionalidad ni declararse cumplidas anticipadamente.
- La funcionalidad está integrada en el entorno acordado
- No quedan defectos críticos abiertos en el flujo entregado
- La documentación necesaria está actualizada y el incremento puede demostrarse

sprint_inicio indica cuándo se incorpora el control; sprint_verificacion indica la validación integral prevista, sin aplazar las comprobaciones por incremento. RNF-02 se evalúa al completar 30 días de observación. El cumplimiento del MVP se informa por requisito y no se deduce solo de cerrar sus HU.

## Historias de usuario (12)

### HU-01 — Consultar servicios odontológicos

Como paciente, quiero consultar los servicios del consultorio por WhatsApp para conocer las opciones disponibles antes de solicitar una cita.

**Épica:** EP-01 · **Prioridad:** Alta · **Estimación registrada:** 3 puntos · **Sprint asignado en Jira:** SCRUM Sprint 1.
**RF relacionado:** RF-01. **Dependencias:** HU-11, HU-10.

**Criterios de aceptación:**

1. Dado un catálogo con servicios activos e inactivos, cuando solicito los servicios, el bot muestra únicamente los activos y permite seleccionar uno.
2. Al seleccionar un servicio, el bot presenta su nombre y descripción aprobados, y su precio únicamente si el consultorio autorizó publicarlo.
3. Si el catálogo está vacío o el servicio solicitado no existe, el bot informa que no tiene esa información y ofrece solicitar atención humana, sin inventar datos.

### HU-02 — Consultar planes del consultorio

Como paciente, quiero conocer los planes publicados por el consultorio para comparar sus condiciones y solicitar información sobre el que me interese.

**Épica:** EP-01 · **Prioridad:** Alta · **Estimación registrada:** 3 puntos · **Sprint asignado en Jira:** SCRUM Sprint 1.
**RF relacionado:** RF-02. **Dependencias:** HU-11, HU-10.

**Criterios de aceptación:**

1. Al solicitar los planes, el bot lista únicamente los activos y vigentes según la configuración del consultorio.
2. Al elegir un plan, el bot muestra las prestaciones, condiciones, vigencia y precio que hayan sido registrados y autorizados para publicación; identifica expresamente cualquier dato no disponible.
3. Cuando solicito contratar un plan, el bot ofrece derivación al personal y no registra una contratación ni promete cobertura automática.

### HU-03 — Resolver preguntas administrativas frecuentes

Como paciente, quiero consultar horarios, ubicación y preguntas frecuentes para organizar mi visita al consultorio.

**Épica:** EP-01 · **Prioridad:** Alta · **Estimación registrada:** 2 puntos · **Sprint asignado en Jira:** SCRUM Sprint 1.
**RF relacionado:** RF-03. **Dependencias:** HU-11, HU-10.

**Criterios de aceptación:**

1. Cuando consulto horarios, ubicación o medios de contacto, el bot responde con los datos vigentes guardados por el consultorio.
2. Cuando la pregunta corresponde a una pregunta frecuente configurada, el bot entrega su respuesta aprobada.
3. Cuando no hay una respuesta aprobada o se solicita diagnóstico o tratamiento, el bot explica que no puede resolver esa consulta y ofrece atención humana sin emitir consejo clínico.

### HU-04 — Consultar disponibilidad de citas

Como paciente, quiero consultar los horarios disponibles para un servicio para elegir una cita compatible con mi disponibilidad.

**Épica:** EP-02 · **Prioridad:** Alta · **Estimación registrada:** 5 puntos · **Sprint asignado en Jira:** SCRUM Sprint 2.
**RF relacionado:** RF-04. **Dependencias:** HU-11.

**Criterios de aceptación:**

1. Al indicar un servicio y una fecha, el bot muestra franjas futuras que respetan el horario del profesional, la duración configurada, los bloqueos y las citas existentes.
2. Si no hay disponibilidad para la fecha consultada, el bot lo informa y permite seleccionar otra fecha.
3. Cada opción muestra fecha, hora, zona horaria del consultorio y profesional; consultar una opción no crea una reserva.

### HU-05 — Agendar una cita

Como paciente, quiero reservar una cita desde WhatsApp para asegurar mi atención sin llamar al consultorio.

**Épica:** EP-02 · **Prioridad:** Alta · **Estimación registrada:** 8 puntos · **Sprint asignado en Jira:** SCRUM Sprint 2.
**RF relacionado:** RF-05. **Dependencias:** HU-04.

**Criterios de aceptación:**

1. Antes de guardar la cita, el bot solicita únicamente los datos administrativos requeridos, presenta el aviso de privacidad configurado y pide confirmación del resumen con servicio, profesional, fecha y hora.
2. Al confirmar una franja disponible, se crea una única cita y se envía un comprobante con código de cita y los datos acordados.
3. Si la franja fue ocupada antes de la confirmación, no se registra una cita duplicada y el bot ofrece consultar otra disponibilidad.
4. Si el usuario abandona el flujo antes de confirmar, no se crea una cita.

### HU-06 — Consultar mis citas

Como paciente, quiero consultar mis citas desde el número con el que fueron registradas para recordar sus fechas y verificar su estado.

**Épica:** EP-02 · **Prioridad:** Alta · **Estimación registrada:** 3 puntos · **Sprint asignado en Jira:** SCRUM Sprint 2.
**RF relacionado:** RF-06. **Dependencias:** HU-05.

**Criterios de aceptación:**

1. Al solicitar mis citas desde una conversación validada por la integración de WhatsApp, el bot lista únicamente las citas futuras asociadas a ese número.
2. Cada resultado muestra código, fecha, hora, servicio, profesional y estado de la cita.
3. Si no existen citas asociadas, el bot lo informa y ofrece iniciar el agendamiento; introducir un código ajeno no revela sus datos.

### HU-07 — Cancelar una cita

Como paciente, quiero cancelar una cita que ya no puedo atender para liberar el horario y evitar una reserva innecesaria.

**Épica:** EP-02 · **Prioridad:** Alta · **Estimación registrada:** 3 puntos · **Sprint asignado en Jira:** SCRUM Sprint 3.
**RF relacionado:** RF-07. **Dependencias:** HU-06, HU-11, HU-10.

**Criterios de aceptación:**

1. Al seleccionar una cita propia vigente, el bot presenta su resumen y las condiciones de cancelación configuradas, y solicita confirmación explícita.
2. Si confirmo y la cancelación está permitida, la cita cambia a cancelada, la franja vuelve a estar disponible y recibo la confirmación.
3. Si la política impide cancelar automáticamente o aún no se ha configurado, el bot no modifica la cita y ofrece atención humana.
4. Si la misma solicitud se recibe de nuevo, el bot informa el estado cancelado sin duplicar la operación.

### HU-08 — Reprogramar una cita

Como paciente, quiero cambiar la fecha u hora de una cita para ajustar mi atención a un nuevo horario disponible.

**Épica:** EP-02 · **Prioridad:** Alta · **Estimación registrada:** 5 puntos · **Sprint asignado en Jira:** SCRUM Sprint 3.
**RF relacionado:** RF-08. **Dependencias:** HU-04, HU-06, HU-11.

**Criterios de aceptación:**

1. Al solicitar reprogramar una cita propia vigente, el bot valida las condiciones configuradas y ofrece nuevas franjas disponibles.
2. Antes de aplicar el cambio, el bot muestra la cita actual y la propuesta, y solicita confirmación explícita.
3. Si la nueva franja sigue disponible al confirmar, la operación actualiza la cita, libera la franja anterior y envía el nuevo comprobante.
4. Si falla la reserva de la nueva franja o el usuario abandona el flujo, la cita original permanece intacta.

### HU-09 — Recibir y controlar recordatorios

Como paciente, quiero aceptar o rechazar recordatorios de mis citas por WhatsApp para recibir avisos según mi preferencia.

**Épica:** EP-03 · **Prioridad:** Media · **Estimación registrada:** 5 puntos · **Sprint asignado en Jira:** SCRUM Sprint 4.
**RF relacionado:** RF-09. **Dependencias:** HU-05, HU-07, HU-08, HU-11.

**Criterios de aceptación:**

1. El sistema registra mi elección explícita de recibir recordatorios y permite desactivarlos desde la conversación.
2. Para una cita vigente y una preferencia activa, el sistema programa un aviso según la anticipación configurada y utiliza la plantilla disponible para la integración.
3. Si la cita se cancela, se suprime el recordatorio pendiente; si se reprograma, se sustituye por uno asociado al nuevo horario.
4. Un rechazo del proveedor se registra como fallo de envío; el sistema no presenta el aviso como entregado sin una confirmación del proveedor.

### HU-10 — Solicitar atención humana

Como paciente, quiero solicitar atención de una persona para resolver dudas que el chatbot no pueda atender.

**Épica:** EP-03 · **Prioridad:** Alta · **Estimación registrada:** 3 puntos · **Sprint asignado en Jira:** SCRUM Sprint 1.
**RF relacionado:** RF-10. **Dependencias:** HU-11.

**Criterios de aceptación:**

1. La opción de atención humana está disponible desde el menú y cuando el bot no puede resolver una consulta.
2. Al confirmarla, se registra una solicitud con número de contacto, motivo administrativo y estado pendiente; el bot entrega un identificador y el horario de atención configurado.
3. El personal autorizado puede consultar la solicitud y marcarla en atención o resuelta.
4. Mientras la solicitud está en atención, el bot pausa las respuestas automáticas de ese caso hasta que el personal o el paciente soliciten retomarlas.

### HU-11 — Configurar la operación del consultorio

Como administrador del consultorio, quiero configurar servicios, planes, información, profesionales, horarios y políticas para que el chatbot responda y gestione citas con datos autorizados.

**Épica:** EP-04 · **Prioridad:** Alta · **Estimación registrada:** 5 puntos · **Sprint asignado en Jira:** SCRUM Sprint 1.
**RF relacionado:** RF-11. **Dependencias:** Ninguna HU previa.

**Criterios de aceptación:**

1. Un administrador autenticado puede crear, editar, activar e inactivar servicios y planes, y actualizar datos de contacto y preguntas frecuentes.
2. Puede configurar profesionales, servicios que atienden, duración de citas, zona horaria, horarios, bloqueos, políticas de cambios y anticipación de recordatorios.
3. Se rechazan datos inválidos, como duraciones no positivas, intervalos invertidos o planes con fin de vigencia anterior al inicio, y se indica qué debe corregirse.
4. Una modificación de configuración no cambia silenciosamente citas ya confirmadas; los conflictos se muestran al administrador para su gestión.

### HU-12 — Consultar agenda administrativa

Como recepcionista autorizado, quiero revisar la agenda por fecha y profesional para organizar la atención diaria del consultorio.

**Épica:** EP-04 · **Prioridad:** Alta · **Estimación registrada:** 3 puntos · **Sprint asignado en Jira:** SCRUM Sprint 3.
**RF relacionado:** RF-12. **Dependencias:** HU-05, HU-11.

**Criterios de aceptación:**

1. Tras autenticarse, el recepcionista puede consultar la agenda y filtrar por fecha, profesional y estado.
2. Cada cita muestra únicamente la información administrativa necesaria: código, nombre de contacto, teléfono, servicio, hora, profesional y estado.
3. Una cita creada, cancelada o reprogramada aparece con su estado actualizado al recargar la agenda.
4. Si no hay resultados para el filtro, la vista muestra un estado vacío claro sin conservar datos de la consulta anterior.

## Requisitos funcionales (12)

Los RF definen lo que el sistema debe hacer. Cada uno detalla la capacidad expresada por su HU relacionada.

### RF-01 — Consulta de servicios

El sistema deberá listar los servicios activos y mostrar su información aprobada y los precios autorizados para publicación, indicando cuando no exista información disponible.

**Trazabilidad:** HU-01 · EP-01.
**Verificación:** Ejecutar HU-01 con un catálogo de prueba que incluya servicios activos, inactivos y campos sin información.

### RF-02 — Consulta de planes

El sistema deberá mostrar los planes activos y vigentes con sus condiciones publicadas y permitir solicitar atención humana sobre ellos sin formalizar una contratación.

**Trazabilidad:** HU-02 · EP-01.
**Verificación:** Ejecutar HU-02 con planes vigentes, vencidos, inactivos y con información parcial.

### RF-03 — Respuestas administrativas aprobadas

El sistema deberá responder consultas de información del consultorio y preguntas frecuentes a partir de contenido aprobado, y ofrecer derivación humana cuando no disponga de respuesta o reciba consultas clínicas.

**Trazabilidad:** HU-03 · EP-01.
**Verificación:** Ejecutar HU-03 con consultas administrativas conocidas, una desconocida y una solicitud de diagnóstico.

### RF-04 — Cálculo de disponibilidad

El sistema deberá calcular y presentar franjas disponibles por servicio, fecha y profesional considerando duración, horarios, bloqueos y reservas existentes, sin reservar al consultar.

**Trazabilidad:** HU-04 · EP-02.
**Verificación:** Comparar las franjas ofrecidas con una agenda de prueba que contenga horarios, bloqueos y citas de distintas duraciones.

### RF-05 — Registro confirmado de citas

El sistema deberá registrar una cita únicamente después de la confirmación explícita del paciente y de volver a comprobar disponibilidad, y devolver un comprobante con identificador único.

**Trazabilidad:** HU-05 · EP-02.
**Verificación:** Probar creación confirmada, abandono y confirmación concurrente de la misma franja; comprobar que solo se reserva una vez.

### RF-06 — Consulta de citas propias

El sistema deberá recuperar y mostrar las citas futuras asociadas al número validado de la conversación, incluyendo identificador, fecha, hora, servicio, profesional y estado.

**Trazabilidad:** HU-06 · EP-02.
**Verificación:** Consultar con dos números de prueba diferentes y comprobar el aislamiento de sus citas y el caso sin citas.

### RF-07 — Cancelación de citas

El sistema deberá cancelar una cita propia vigente tras validar la política configurada y recibir confirmación, liberar la franja y emitir un comprobante, evitando duplicar la operación.

**Trazabilidad:** HU-07 · EP-02.
**Verificación:** Probar cancelación permitida, restringida, repetida y con política sin configurar.

### RF-08 — Reprogramación de citas

El sistema deberá reprogramar una cita propia en una única operación confirmada que asegure la nueva franja y libere la anterior; ante un fallo deberá conservar la cita original.

**Trazabilidad:** HU-08 · EP-02.
**Verificación:** Probar cambio exitoso, franja ocupada al confirmar, abandono e interrupción antes de completar la actualización.

### RF-09 — Gestión de recordatorios

El sistema deberá registrar las preferencias de recordatorios, programar avisos para citas vigentes, actualizar o retirar avisos pendientes al cambiar la cita y registrar el estado de envío informado por el proveedor.

**Trazabilidad:** HU-09 · EP-03.
**Verificación:** Probar aceptación y retiro de preferencia, citas canceladas y reprogramadas, y respuestas de éxito y rechazo del proveedor simulado.

### RF-10 — Derivación al personal

El sistema deberá registrar solicitudes de atención humana, permitir al personal autorizado gestionar sus estados y pausar las respuestas automáticas del caso mientras esté en atención.

**Trazabilidad:** HU-10 · EP-03.
**Verificación:** Recorrer los estados pendiente, en atención y resuelta; comprobar pausa y reanudación de respuestas.

### RF-11 — Configuración administrativa

El sistema deberá permitir a administradores autorizados gestionar el catálogo y las reglas de operación, validar su consistencia y advertir conflictos con citas existentes sin alterarlas automáticamente.

**Trazabilidad:** HU-11 · EP-04.
**Verificación:** Probar alta y edición de configuración válida, rechazo de valores inválidos y un cambio de horario incompatible con una cita confirmada.

### RF-12 — Consulta de agenda

El sistema deberá ofrecer al personal autorizado una agenda filtrable por fecha, profesional y estado con la información administrativa y el estado vigente de cada cita.

**Trazabilidad:** HU-12 · EP-04.
**Verificación:** Comparar la vista filtrada con las citas de prueba antes y después de crear, cancelar y reprogramar una cita.

## Requisitos no funcionales (12)

Los RNF definen condiciones medibles de calidad. Sus umbrales son metas propuestas, no resultados ya obtenidos.

### RNF-01 — Rendimiento de respuestas

En una prueba de 15 minutos con 50 conversaciones concurrentes y al menos 500 solicitudes, el percentil 95 del tiempo desde la recepción del mensaje en el backend hasta la generación de la respuesta será menor o igual a 3 segundos para catálogo, FAQ y consulta de citas; no se incluye el tiempo de entrega de WhatsApp.

**Categoría:** Rendimiento. **Prioridad:** Alta.
**Verificación:** Prueba de carga con datos ficticios, registro de latencias del backend y reporte de percentiles; declarar recursos del entorno.
**Aplica a:** RF-01, RF-02, RF-03, RF-06.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 4.

### RNF-02 — Disponibilidad del servicio propio

El backend y la base de datos propios tendrán un objetivo mensual de disponibilidad de al menos 99 %, medido cada minuto por una comprobación que ejecute una lectura de base de datos; las caídas del proveedor se medirán aparte. El mantenimiento del servicio propio cuenta como indisponibilidad.

**Categoría:** Disponibilidad. **Prioridad:** Media.
**Verificación:** Reporte del monitor durante 30 días consecutivos. Si la entrega académica precede ese plazo, marcar la métrica como pendiente y presentar solo la evidencia observada, sin afirmar que el objetivo mensual se cumplió.
**Aplica a:** RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-08, RF-09, RF-10, RF-11, RF-12.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 4.

### RNF-03 — Acceso autorizado y aislamiento

El 100 % de los endpoints administrativos exigirá autenticación y el rol correspondiente; el 100 % de las operaciones de consulta o modificación de citas por WhatsApp verificará su pertenencia al número de la conversación validada. Ninguna de las pruebas de acceso cruzado podrá leer o modificar datos ajenos.

**Categoría:** Seguridad. **Prioridad:** Alta.
**Verificación:** Matriz de pruebas con administrador, recepcionista, usuario sin sesión y dos pacientes de prueba; incluir intentos de usar identificadores de citas ajenas.
**Aplica a:** RF-05, RF-06, RF-07, RF-08, RF-10, RF-11, RF-12.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 3.

### RNF-04 — Cifrado y protección de secretos

El 100 % de las conexiones entre clientes, backend, proveedor y base de datos utilizará cifrado en tránsito mediante TLS 1.2 o superior; los respaldos y el almacenamiento de datos personales estarán cifrados. El repositorio y los registros de aplicación contendrán cero contraseñas, tokens o claves en texto plano.

**Categoría:** Seguridad. **Prioridad:** Alta.
**Verificación:** Inspección de conexiones y configuración del proveedor de almacenamiento, prueba de rechazo de conexión sin cifrado y revisión automatizada de secretos en repositorio y registros de prueba.
**Aplica a:** RF-05, RF-06, RF-07, RF-08, RF-09, RF-10, RF-11, RF-12.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 4.

### RNF-05 — Minimización de datos y registros

El 100 % de los flujos administrativos usará únicamente los campos aprobados en el inventario de datos del MVP; no existirán campos de historia clínica ni almacenamiento del cuerpo completo de mensajes en los logs. En 100 casos de prueba, ningún log mostrará nombres, números completos de teléfono, mensajes clínicos ni credenciales; el teléfono se omitirá o enmascarará.

**Categoría:** Privacidad. **Prioridad:** Alta.
**Verificación:** Revisar esquema y formularios frente al inventario aprobado; ejecutar casos con datos ficticios reconocibles y buscar esos valores en logs y trazas de error.
**Aplica a:** RF-03, RF-05, RF-06, RF-09, RF-10, RF-12.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 4.

### RNF-06 — Consistencia de reservas

En 100 intentos simultáneos de reservar una misma franja de un profesional, se registrará exactamente una cita confirmada. En 20 fallos inducidos durante reprogramación, cada cita conservará íntegramente el horario original o el nuevo, sin estados parciales ni solapamientos.

**Categoría:** Integridad. **Prioridad:** Alta.
**Verificación:** Pruebas de concurrencia e inyección de fallos con inspección de base de datos y disponibilidad final.
**Aplica a:** RF-04, RF-05, RF-07, RF-08.
**Incorporación:** sprint 2. **Verificación integral propuesta:** sprint 3.

### RNF-07 — Tolerancia a eventos repetidos

Al reenviar 10 veces cada uno de 30 eventos válidos de WhatsApp con el mismo identificador, el sistema aplicará como máximo una vez cada creación, cancelación, reprogramación o programación de recordatorio, y no generará confirmaciones duplicadas por ese evento.

**Categoría:** Fiabilidad. **Prioridad:** Alta.
**Verificación:** Reproducción controlada de eventos duplicados, comprobación de registros y conteo de mensajes salientes por identificador de evento.
**Aplica a:** RF-05, RF-07, RF-08, RF-09.
**Incorporación:** sprint 2. **Verificación integral propuesta:** sprint 4.

### RNF-08 — Recuperación mediante respaldos

Se generará al menos un respaldo cifrado cada 24 horas; en una prueba de recuperación, la pérdida máxima de datos será de 24 horas (RPO) y la restauración del servicio se completará en un máximo de 4 horas (RTO).

**Categoría:** Recuperabilidad. **Prioridad:** Alta.
**Verificación:** Restaurar un respaldo en un entorno aislado, medir el tiempo y comparar la última operación recuperada con la hora del incidente simulado.
**Aplica a:** RF-05, RF-06, RF-07, RF-08, RF-09, RF-10, RF-11, RF-12.
**Incorporación:** sprint 2. **Verificación integral propuesta:** sprint 4.

### RNF-09 — Usabilidad conversacional

Al menos 4 de 5 participantes de prueba sin capacitación completarán individualmente consultar un servicio, agendar, cancelar y reprogramar una cita, sin ayuda del evaluador y en un máximo de 3 minutos por tarea; se medirán las cuatro tareas por separado.

**Categoría:** Usabilidad. **Prioridad:** Alta.
**Verificación:** Prueba moderada con datos ficticios, cronómetro y lista de resultados por participante y tarea; registrar las fallas para corregir el flujo.
**Aplica a:** RF-01, RF-05, RF-07, RF-08.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 4.

### RNF-10 — Compatibilidad de la experiencia

Los flujos de información, agendamiento, consulta, cancelación y reprogramación pasarán el 100 % de los casos críticos en WhatsApp para Android, iOS y Web con versiones vigentes al comenzar la validación; la versión y el dispositivo de cada prueba quedarán registrados.

**Categoría:** Compatibilidad. **Prioridad:** Media.
**Verificación:** Matriz de pruebas de extremo a extremo en las tres plataformas; comprobar legibilidad, selección de opciones y recepción de comprobantes.
**Aplica a:** RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-08.
**Incorporación:** sprint 2. **Verificación integral propuesta:** sprint 4.

### RNF-11 — Trazabilidad de operaciones

El 100 % de las creaciones, cancelaciones, reprogramaciones y cambios de configuración dejará un evento con fecha y hora UTC, tipo de acción, identificador pseudonimizado del actor, identificador del recurso y resultado; el evento no contendrá el cuerpo del mensaje ni datos clínicos.

**Categoría:** Auditabilidad. **Prioridad:** Alta.
**Verificación:** Ejecutar al menos 10 operaciones de cada tipo y conciliar cada operación con su evento de auditoría, verificando campos y ausencia de datos personales innecesarios.
**Aplica a:** RF-05, RF-07, RF-08, RF-11.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 3.

### RNF-12 — Mantenibilidad y regresión

Cada una de las 12 HU dispondrá de al menos una prueba automatizada de su comportamiento principal; la integración continua ejecutará dichas pruebas y las pruebas de autorización y consistencia de reservas, y bloqueará la integración si alguna falla. El conjunto deberá terminar en 10 minutos o menos en el entorno de CI documentado.

**Categoría:** Mantenibilidad. **Prioridad:** Media.
**Verificación:** Revisar la matriz HU-prueba y ejecutar la canalización, incluyendo una falla deliberada para comprobar el bloqueo de integración; registrar duración y resultado.
**Aplica a:** RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-08, RF-09, RF-10, RF-11, RF-12.
**Incorporación:** sprint 1. **Verificación integral propuesta:** sprint 4.

## Riesgos iniciales del proyecto

| Riesgo | Efecto | Respuesta inicial |
|---|---|---|
| Alta o plantillas de WhatsApp pendientes | Retraso de pruebas integrales | Tramitar desde el primer sprint y usar un simulador identificado como tal mientras se obtiene acceso. |
| Catálogo o políticas incompletas | Respuestas incorrectas o flujo bloqueado | Validar la configuración con el consultorio; mostrar información faltante y derivar al personal. |
| Reservas simultáneas o eventos repetidos | Citas duplicadas | Controles de concurrencia, transacciones e idempotencia, con pruebas específicas. |
| Acceso a citas ajenas | Exposición de datos personales | Verificar número de conversación, permisos administrativos y pruebas de acceso cruzado. |
| Alcance mayor a la capacidad del equipo | Entrega tardía | Refinar estimaciones, priorizar el flujo de citas y acordar cambios con el Product Owner. |

## Archivo CSV de respaldo

**No importar de nuevo el CSV en DentiGO.** Sus 36 elementos —12 Story y 24 Task— ya fueron creados individualmente en Jira; el archivo se conserva como respaldo de la especificación, y una nueva importación puede generar duplicados. Las 4 épicas también están creadas y sus enlaces figuran en el índice.

Columnas del respaldo: Summary → Resumen; Issue Type → Tipo de trabajo; Description → Descripción; Priority → Prioridad; Labels → Etiquetas. Las etiquetas ep-01 a ep-04 documentan la correspondencia con las épicas.

La inclusión de un sprint en la descripción del CSV expresa la propuesta de planeación; no asigna automáticamente el elemento al campo Sprint de Jira. Las relaciones mencionadas en texto tampoco crean enlaces nativos automáticamente.

## Referencias de configuración

- [Crear un espacio en Jira](https://support.atlassian.com/jira-cloud-administration/docs/create-and-edit-a-project/).
- [Tableros Scrum](https://support.atlassian.com/jira-software-cloud/docs/create-a-board/).
- [Preparar un CSV para importar](https://support.atlassian.com/jira-software-cloud/docs/prepare-a-csv-file-for-import/).
- Contenido funcional: propuesta elaborada a partir de la descripción de DentiGO dada por el equipo; pendiente de validación con el consultorio.
