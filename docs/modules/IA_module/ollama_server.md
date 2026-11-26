# `modules/IA_module/ollama_server.py` — servidor local de Ollama

Gestiona la comprobación, el inicio y la detención del proceso local de Ollama
en `http://localhost:11434`.

## Funciones

### `servidor_activo()`

Hace un `GET` con timeout de un segundo. Devuelve `True` si la petición obtiene
cualquier respuesta HTTP; no inspecciona el código de estado. Devuelve `False`
si `requests` lanza `RequestException`.

### `iniciar_ollama()`

Si el servidor ya responde, devuelve `None`: no es dueño de ese proceso y no
debe detenerlo. Si no responde, lanza `ollama serve` y espera hasta 60 segundos,
comprobando cada medio segundo.

- Si `Popen` falla, propaga `OSError`.
- Si el proceso termina durante el arranque, lanza `RuntimeError` con el
  código de salida.
- Si vence el tiempo límite, intenta terminar el proceso; si no responde en
  cinco segundos lo fuerza a cerrar, y luego lanza `RuntimeError`.
- Si el servidor responde, devuelve el objeto `Popen` iniciado por esta
  función.

En Windows utiliza `CREATE_NO_WINDOW` para el subproceso.

### `detener_ollama(proceso)`

Envía `terminate()`, espera hasta cinco segundos y, si el proceso no termina,
usa `kill()` y espera. No comprueba si el proceso ya había sido detenido ni
oculta errores del subproceso.

La función no mantiene un registro global de propiedad; el llamador debe
conservar el objeto devuelto por `iniciar_ollama()` y detener solo ese proceso.
Las operaciones son síncronas.
