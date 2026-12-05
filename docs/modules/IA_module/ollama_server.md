# `modules/IA_module/ollama_server.py` — servidor local de Ollama

Gestiona la comprobación, el inicio y la detención del proceso local de Ollama
en `http://localhost:11434`.

## Funciones

### `servidor_activo()`

Hace un `GET` con timeout de dos segundos y verifica que la respuesta sea
`200` con el texto `Ollama is running`. Evita considerar activo otro servicio
que responda por error en el mismo puerto.

### `iniciar_ollama()`

Si el servidor ya responde, devuelve `None`: no es dueño de ese proceso y no
lo reemplaza. Si no responde, lanza `ollama serve` y espera hasta 60 segundos,
comprobando cada medio segundo.

- Si `Popen` falla, propaga `OSError`.
- Si el proceso termina durante el arranque, lanza `RuntimeError` con el
  código de salida.
- Si vence el tiempo límite, intenta terminar el proceso; si no responde en
  cinco segundos lo fuerza a cerrar, y luego lanza `RuntimeError`.
- Si el servidor responde, devuelve el objeto `Popen` iniciado por esta
  función.

En Windows utiliza `CREATE_NO_WINDOW` para el subproceso.

### `asegurar_ollama()` y `chat_ollama(...)`

Antes de cada solicitud al modelo comprueban que el servidor siga activo.
Si se cerró durante la sesión, intentan iniciarlo de nuevo. `chat_ollama`
reintenta una vez solo cuando detecta una caída de conexión; si no logra
recuperar el servidor, eleva un error explícito para que la interfaz lo muestre.

### `detener_ollama(proceso=None)`

Detiene primero el proceso iniciado por THANIA, si existe. En Windows también
cierra por PID los procesos ejecutables de Ollama (incluidos el servidor, la
aplicación y los procesos de ejecución del modelo) y sus procesos hijos,
incluso si estaban activos antes de abrir la aplicación. Esto también detiene
Ollama que pudieran estar usando otras aplicaciones. Al final comprueba que el
endpoint ya no responda; si no logra cerrarlo, lanza `RuntimeError` en vez de
ocultar el fallo.

Al cerrar la ventana, la interfaz cancela y espera a que termine el hilo activo
antes de salir del `mainloop`; entonces `Core.stop()` detiene los módulos y el
servidor local. Una petición HTTP en curso se completa o alcanza su timeout
antes de que empiece el cierre de Ollama.
