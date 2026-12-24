# `modules/IA_module`

El paquete ofrece capacidades conversacionales a través del contrato del Core.
`IAModule` mantiene un `ContextoChat`, inicia Ollama cuando hace falta y
expone acciones de bienvenida, conversación y nueva conversación. Puede
recibir una instancia de `MemoryModule` y un despachador para enrutar comandos
y búsquedas de contexto por el Core. Los módulos de apoyo seleccionan
personalidad y longitud de respuesta, y detectan controles explícitos de
reproducción musical.

El enrutador de aplicaciones conserva la separación entre conversación,
intenciones multimedia y controles de voz. Las órdenes musicales locales se
resuelven antes de enviar texto al chat general; las paráfrasis se traducen
mediante el clasificador local de Ollama cuando hace falta.

Al responder preguntas informativas, el contexto del chat describe los comandos
disponibles para música, memoria y personalidad. Las preguntas sobre cómo
encolar canciones se mantienen en el flujo conversacional en lugar de tratarse
como órdenes de reproducción.

Los modelos se configuran por función desde **Modelos de IA** en la interfaz:
conversación, clasificación de intenciones/ofertas y embeddings. El panel
permite instalar modelos con Ollama y ajustar temperatura, contexto y longitud
de respuestas; los cambios aplican sin reiniciar. El selector muestra los
modelos locales que Ollama anuncia como compatibles. Si el modelo
de conversación configurado ya no está instalado, el inicio usa uno compatible
disponible durante esa sesión y lo registra en el log; el usuario puede guardar
la selección desde la interfaz.

## Inicio y ciclo de vida

El Core debe llamar `start()` antes de `handle()`. El adaptador intenta
conectarse con el servidor local de Ollama o iniciarlo, y luego crea el
contexto. Si falla la creación del contexto, intenta detener el proceso de
Ollama que inició antes de propagar el error. `stop()` cierra el proceso
iniciado por THANIA, si lo hay, y conserva el contexto en memoria para una
reactivación durante la misma sesión. Las conversaciones completas se
persisten por separado en SQLite y pueden restaurarse al iniciar o abrirse
desde la lista lateral. Un servidor de Ollama que ya estuviera activo externamente no se
detiene al descargar el módulo.

Las conversaciones se persisten en SQLite y pueden abrirse, restaurarse y
eliminarse desde la interfaz. Las operaciones son síncronas y no hay protección de concurrencia en el
contexto. No se garantiza seguridad entre hilos ni serialización de llamadas
simultáneas.

## Acciones del adaptador

| Acción | Entrada | Resultado |
| --- | --- | --- |
| `welcome` | Sin campos requeridos | `{"text": str}` con el mensaje inicial |
| `new_chat` | Sin campos requeridos | `{"text": str}`; sustituye el contexto al generar correctamente el saludo |
| `chat` | `payload["text"]` debe ser `str` | Respuesta conversacional como `{"text": str}`, intención externa como `{"intent": str, "query": str}`, o resultado de un comando `/memoria` |
| `stop` | Sin campos requeridos | `{"text": "Conversación detenida"}` y activa la cancelación |

Durante una respuesta conversacional, el adaptador emite eventos `chat.chunk`
con `{"text": fragmento}` y luego devuelve el texto acumulado. Si detecta un control de reproducción musical, emite `music.pause`,
`music.resume` o `music.stop` sin payload. `music.volume` incluye el nivel
solicitado en `{"level": int}`. En estos casos no emite fragmentos de chat. Si
no se entrega callback de eventos, el procesamiento continúa y los eventos no
se consumen.
La ruta de voz entrega texto ya filtrado al callback de la aplicación; el
módulo de voz aplica VAD, rechazo de loopback y anti-eco antes de enrutarlo.
El proceso también informa las etapas de análisis, generación y finalización
en la consola mediante el [formato común de procesos](../../core/process_log.md).

Los identificadores actuales son `module_id = "ia"` y los nombres de evento
`chat.chunk`, `music.pause`, `music.resume`, `music.stop` y `music.volume`. Son
cadenas sensibles a mayúsculas. El lanzador espera exactamente estos nombres
y payloads.

## Errores

- `RuntimeError` si se llama a `handle` antes de iniciar el contexto.
- `ValueError` si `chat` no recibe texto de tipo `str` o si la acción no está
  soportada.
- Errores de Ollama, del callback o del proceso externo se propagan; el
  adaptador no los transforma en una respuesta exitosa.
- Un fallo al preparar el contexto propaga el error original; si también falla
  el cierre de Ollama, propaga un `ExceptionGroup`.

## Archivos

- [Adaptador `IAModule`](adapter.md)
- [Contexto conversacional](chat_context.md)
- [Memoria persistente](../memory_module/README.md)
- [Clasificador de intención multimedia](intent_classifier.md)
- [Puente de compatibilidad](main.md)
- [Gestión del servidor Ollama](ollama_server.md)
- [Perfiles de personalidad](personality.md)
- [Política de extensión de respuesta](response_policy.md)
- [Control de cancelación](stop_control.md)

## Ejemplo mínimo

```python
from core.contracts import ModuleRequest
from modules.IA_module.adapter import IAModule

module = IAModule()
module.start()
try:
    response = module.handle(ModuleRequest("welcome"), emit=None)
    print(response.payload["text"])
finally:
    module.stop()
```

En la aplicación, se recomienda que el Core gestione el ciclo de vida y el
despacho; la llamada directa se muestra para ilustrar el contrato.
