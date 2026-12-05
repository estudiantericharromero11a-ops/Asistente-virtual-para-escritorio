# `modules/IA_module/intent_classifier.py` — intención musical y controles

Este archivo define el tipo `MediaIntent`, el alias `MediaAction` y las
funciones `detectar_intencion_media(texto, model=None)` y
`detectar_intenciones_media(texto, model=None)`.

## Tipos y nombres de acción

`MediaAction` limita las acciones a `play_music`, `pause_music`,
`resume_music`, `stop_music` y `set_volume`. `MediaIntent` es un dataclass
inmutable con `action`, `query`, `track`, `artist` y, para el volumen, `level`.

## Flujo de clasificación

La función normaliza el texto para identificar candidatos de búsqueda,
reproducción o control. Si no encuentra señales, devuelve `None` sin invocar
Ollama. Los enlaces de YouTube reconocidos se convierten directamente en una
intención de reproducción y conservan la URL; otras candidatas se envían al
modelo de clasificación seleccionado en **Modelos de IA**:

- `intent`: `chat`, `play_music`, `pause_music`, `resume_music`, `stop_music` o
  `set_volume`.
- `track` y `artist`: título y artista detectados por separado.
- `query`: consulta completa para buscar música; vacía para controles.
- `level`: entero entre 0 y 100 para `set_volume`.
- No se permiten propiedades adicionales en el esquema solicitado.

La acción `chat` se convierte en `None`. Las solicitudes de reproducción
producen `play_music`; los controles producen su acción específica. Las
frases de letras y pedidos por referencia, género o estado de ánimo se usan
como texto de búsqueda en YouTube, sin inventar una canción. Las consultas y
valores se validan antes de devolver `MediaIntent`.

Las preguntas que empiezan por «cómo», «qué» o «cuáles» siguen al chat para
que THANIA explique sus funciones sin ejecutar una acción. La función plural
separa órdenes explícitas unidas por «y» y produce una intención por canción;
así una petición de reproducir una canción y encolar otra no se convierte en
una única búsqueda. En órdenes «... a la cola», el clasificador recibe solo el
contenido posterior a esa orden.

## Errores y límites

- `ValueError` si el JSON no se puede analizar, no es un objeto, contiene una
  acción desconocida, una consulta vacía para reproducir, datos de control
  inesperados o un nivel de volumen inválido.
- Los errores de Ollama se propagan sin traducir.
- El clasificador no inicia la reproducción; envía la intención al adaptador
  de IA, que solicita añadirla a la cola del módulo de música.

La llamada al modelo es síncrona. La función no conserva estado ni garantiza
seguridad adicional para llamadas concurrentes.
