# Pruebas de conversación · 9 de noviembre de 2026

**20 pruebas aprobadas en MySQL 8.4.11 privado; ejecución de la suite: 10,358 s.** Los envíos HTTP a Meta se sustituyeron por respuestas controladas. Se ejecutó la suite en un esquema nuevo y después se retiró; ninguna prueba usó la base operativa, credenciales reales de WhatsApp ni números de pacientes. El mismo conjunto admite SQLite en memoria para regresión rápida.

Comando: `.venv/bin/python scripts/validar_canal_mysql.py` con el MySQL privado de DentiGO iniciado (ajusta la ruta del intérprete según tu instalación). La prueba abre un esquema temporal, registra las entidades, prueba y elimina exclusivamente ese esquema. Para el modo en memoria: `python -m unittest discover -s tests -p test_bot.py -v`.

| Alcance | Evidencia |
|---|---|
| HU01–03 · Información | Servicios activos y precio autorizado, planes vigentes, FAQ configurada y derivación ante consulta sin respuesta. |
| HU04–06 · Agenda | Consulta sin reservar, abandono, confirmación e identificación de las citas propias, aislamiento entre identidades/WhatsApp/simulador. |
| HU07–08 · Cambios | Cancelar requiere confirmación; reprogramación exitosa y preservación de la franja anterior ante conflicto. Al pasar de REPROGRAMAR a AGENDAR no se reutilizan el nombre, el código ni el horario anterior. |
| HU09 · Recordatorios | Consentimiento, programación y retiro, simulación, plantilla con parámetro correcto, respuesta 429, supresión después de retirar el consentimiento. |
| HU10 · Atención humana | Solicitud, motivo, confirmación, toma, pausa, respuesta de recepción y retorno al bot; cifrado de mensajes, caducidad de 24 h y purga del hilo administrativo. |
| RNF05 · Datos y registros | 100 consultas sintéticas con marcadores identificables, sin número ni texto entrante en el registro capturado; sin borradores persistidos para preguntas desconocidas. |
| RNF07 · Duplicación | 30 confirmaciones distintas (10 reservas, 10 reprogramaciones, 10 cancelaciones), 10 recepciones de cada evento: un solo efecto y un único elemento de salida por identificador. |
| Transporte | Firma inválida rechazada, desafío GET, número de destino incorrecto ignorado, eventos legítimos repetidos; 2xx no se comunica como entregado, callback de lectura sin regresión, orden por contacto preservado con HTTP 429, timeout ambiguo no se reenvía y HTTP 400 se registra fallido. |

El ensayo inicial en MySQL encontró una diferencia de precisión temporal respecto a SQLite. La fecha inicial de disponibilidad de la cola de salida se fija ahora al segundo actual para que el primer ciclo del worker pueda reclamarla. El resultado anterior corresponde al ensayo posterior a esa corrección.

No se midió aquí disponibilidad mensual, ni experiencia de usuarios reales en iOS/Android/WhatsApp Web. La validación de firma y contratos HTTP no sustituye la prueba con una cuenta de WhatsApp Business y una plantilla aprobada.
