# `modules/IA_module/intent_classifier.py` — intención multimedia

Este archivo define el tipo `MediaIntent`, el alias `MediaAction` y la función
`detectar_intencion_media(texto, model=None)`.

## Tipos y nombres de acción

`MediaAction` limita las acciones a `play_music` y `youtube_search`.
`MediaIntent` es un dataclass inmutable con `action` y `query`. La consulta se
devuelve recortada con `strip()`.

## Flujo de clasificación

La función normaliza el texto solo para buscar palabras candidatas relacionadas
con música, reproducción o YouTube. Si no encuentra ninguna, devuelve `None`
sin invocar Ollama. Si hay candidata, solicita al modelo de clasificación
seleccionado en **Modelos de IA** que
devuelva un objeto JSON según el esquema:

- `intent`: `chat`, `play_music` o `youtube_search`.
- `query`: cadena.
- No se permiten propiedades adicionales en el esquema solicitado.

La acción `chat` se convierte en `None`. Las otras dos acciones producen un
`MediaIntent` si la consulta es una cadena no vacía.

## Errores y límites

- `ValueError` si el JSON no se puede analizar, no es un objeto, contiene una
  acción desconocida o no trae una consulta no vacía para una acción
  multimedia.
- Los errores de Ollama se propagan sin traducir.
- La salida se valida de forma explícita, pero no se verifica semánticamente
  que la consulta corresponda a una canción real o a un tema de búsqueda.

La llamada al modelo es síncrona. La función no conserva estado ni garantiza
seguridad adicional para llamadas concurrentes.
