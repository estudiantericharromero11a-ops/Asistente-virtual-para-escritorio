# `modules/IA_module/adapter.py` — adaptador `IAModule`

`IAModule` conecta las operaciones específicas de conversación con el
protocolo común de `Module` del Core. Su identificador estable es `ia`.

## Construcción e inicio

`IAModule()` inicializa referencias internas vacías; no inicia procesos ni
crea una conversación. `start()` llama a `iniciar_ollama()` y crea un
`ContextoChat`. Si Ollama ya está activo, el proceso asociado queda como
`None` y este adaptador no intentará detener ese servidor al cerrar.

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
  Si se detecta una intención multimedia, registra la acción en el historial,
  emite `music.play` para `play_music` o `youtube.search` para
  `youtube_search`, y devuelve `intent` y `query`. Si no, transmite cada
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
