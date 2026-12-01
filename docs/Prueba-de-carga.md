# Repetir la prueba de carga RNF-01

La métrica cubre el tiempo desde que el backend local recibe el mensaje hasta que genera la respuesta, incluidas las lecturas, el estado de diálogo y la confirmación de la transacción en MySQL. Se invoca el endpoint Flask de simulación con su cliente de pruebas; no mide DNS, TLS, Waitress, proxy, señal móvil o la red de Meta.

1. Prepara un esquema MySQL vacío y **exclusivo de pruebas** llamado `dentigo_load`. Usa un usuario con permisos solo sobre ese esquema y las mismas opciones de aislamiento que el backend (READ COMMITTED). No uses la base del consultorio. La herramienta deja los datos sintéticos para que el responsable pueda revisarlos y decidir cuándo eliminar el entorno de prueba.
2. En una terminal configura `LOAD_DATABASE_URL` con la URL de ese esquema, usando el driver `mysql+pymysql` y los secretos según tu entorno. No pegues claves en un archivo compartido ni en los resultados.
3. Desde la carpeta del proyecto, con el entorno virtual listo, ejecuta:

   ```sh
   .venv/bin/python scripts/carga.py --seconds 900 --users 50 --output docs/evidencia/rnf-01-local.json
   ```

El script comprueba el nombre y el motor. Genera 50 identidades de simulador distintas, toca el endpoint con 50 clientes en paralelo y mantiene esa población durante 15 minutos. Cada identidad alterna servicios, preguntas frecuentes, sus propias citas y planes; hay una pausa de hasta 10 segundos entre mensajes de la misma identidad. No se crean citas reales ni se envían mensajes. La verificación de firma de Meta y el comportamiento de escritura y concurrencia se prueban por separado.

El archivo JSON se actualiza aproximadamente cada 10 segundos. Con `completa: false` es una **medición parcial**. Un resultado final solo cumple el umbral si hubo al menos 50 usuarios, 900 segundos, 500 solicitudes, cero errores y un p95 no mayor a 3.000 ms. El percentil p95 es el valor en la posición de rango más cercano por exceso de las latencias ordenadas. La prueba informa hardware lógico, sistema operativo y versiones de Python y MySQL.

Para una verificación rápida del montaje se puede usar una duración y población menores, pero ese resultado nunca acredita el criterio completo.
