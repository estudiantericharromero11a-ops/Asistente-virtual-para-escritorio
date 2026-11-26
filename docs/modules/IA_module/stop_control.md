# `modules/IA_module/stop_control.py` — cancelación de respuestas

Este archivo mantiene el control independiente de la generación conversacional.

## `ControlGeneracion`

- `reiniciar()` limpia una cancelación anterior antes de comenzar un turno.
- `solicitar_detencion()` marca la respuesta activa como detenida.
- `esta_detenida()` permite a `ContextoChat` comprobar si debe terminar.

El control usa `threading.Event`, por lo que puede compartirse entre el hilo
de Tkinter, el hilo de trabajo de la interfaz y el adaptador de IA.

## `es_comando_silencio`

Normaliza mayúsculas y diacríticos y reconoce expresiones como `silencio`,
`silenciar`, `callate`, `cállate`, `detente`, `detener`, `stop`, `alto` y
`para ya`. También reconoce estas expresiones al inicio de una frase.

La detección ocurre antes de clasificar música o llamar a Ollama. El adaptador
envía `Conversación detenida.` y activa la cancelación para que la respuesta
del modelo no continúe.
