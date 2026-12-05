# `modules/IA_module/adapter.py` — adaptador `IAModule`

`IAModule` conecta las operaciones específicas de conversación con el
protocolo común de `Module` del Core. Su identificador estable es `ia`.

## Construcción e inicio

`IAModule(memoria=None, model_preferences=None, memory_dispatcher=None)`
inicializa referencias internas; no inicia procesos ni crea una conversación.
La aplicación registra `MemoryModule` antes de IA e inyecta un despachador que
envía las operaciones a `core.dispatch("memoria", request)`. `start()` llama
a `iniciar_ollama()` y crea un `ContextoChat` con esa configuración. Si Ollama
ya está activo, el proceso asociado queda como `None` y este adaptador no
intentará detener ese servidor al cerrar.

Si la creación del contexto falla, `start()` intenta detener solo el proceso
que recibió de `iniciar_ollama()`. Propaga el error original si la limpieza
funciona, o un `ExceptionGroup` si también falla la limpieza. El método no
convierte fallos de Ollama en una respuesta de chat.

## `handle(request, emit)`

Todas las acciones requieren contexto iniciado. Si no existe, se lanza
`RuntimeError`.

- `welcome`: genera el mensaje inicial y devuelve
  `ModuleResponse({"text": texto})`.
- `new_chat`: crea un contexto nuevo y su mensaje inicial; solo después de que
  ambos pasos funcionan reemplaza el contexto actual. Devuelve el saludo como
  `text`.
- `chat`: exige `request.payload["text"]` de tipo `str`, o lanza `ValueError`.
  Si el texto empieza con `/memoria`, lo delega por el despachador de Core al
  módulo de memoria y emite el resultado como `chat.chunk`. En ausencia de un
  despachador, conserva compatibilidad con el acceso directo configurado.
  Si se detectan peticiones de música, registra la acción en el historial y
  emite un `music.enqueue_youtube` con `query`, `track` y `artist` por cada
  orden explícita para conservar su secuencia en la cola. Los controles
  emiten `music.pause`, `music.resume`, `music.stop` o `music.volume`; el
  evento de volumen lleva `level`. Si no se detecta una acción, transmite cada
  fragmento como `chat.chunk` con un campo `text`, acumula los fragmentos y
  devuelve la respuesta completa como `text`.
- `stop`: activa el control de cancelación compartido y devuelve
  `{"text": "Conversación detenida"}`. La generación deja de publicar
  fragmentos adicionales y intenta cerrar su iterador de streaming.
- Cualquier otra acción lanza `ValueError`.

Cuando `emit` es `None`, no se envían eventos al consumidor. La respuesta
conversacional no depende de que haya consumidor y sigue acumulándose.
Excepciones de generación o de `emit` se propagan al Core.

## Detención

`stop()` detiene el proceso solo si este adaptador lo inició, limpia las
referencias al proceso y al contexto, y registra el cierre. No debe usarse
`handle` después de la detención. La implementación no ofrece sincronización
para llamadas simultáneas; el Core tampoco las serializa.

Consulta los [contratos del Core](../../core/contracts.md) para el significado
genérico de `ModuleRequest`, `ModuleResponse` y `EventHandler`.
