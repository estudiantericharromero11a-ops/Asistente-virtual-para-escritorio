# `modules/IA_module/chat_context.py` — `ContextoChat`

`ContextoChat` conserva el historial de una conversación, prepara los mensajes
para Ollama y transmite respuestas generadas por fragmentos. Usa el modelo de
conversación seleccionado en **Modelos de IA** y puede recibir el
`MemoryModule` junto con un despachador del Core para recuperar recuerdos
persistentes relevantes.

## Estado conversacional

Al construirse, crea un mensaje de sistema en español con instrucciones sobre
la identidad transparente del asistente, establece la personalidad preferida
como automática (`None`) y selecciona un tono inicial.

`mensaje_inicial()` gradúa la respuesta para un saludo, solicita una respuesta
no transmitida por streaming, añade la solicitud y el texto obtenido al
historial, y devuelve el contenido. El método presupone la forma de respuesta
de Ollama `response["message"]["content"]`; errores de conexión, modelo o
formato se propagan.

`responder(texto, mostrar)` procesa un turno:

1. Las preguntas sobre quién creó o desarrolló THANIA y las correcciones de
   autoría reciben una respuesta basada en el contexto de la conversación, sin
   delegar la autoría al modelo. Si el usuario dice que programa THANIA, se
   reconoce como información compartida por el usuario, no como identidad
   verificada.
2. Si `texto` es un comando de personalidad reconocido o inválido, devuelve
   la confirmación o ayuda por `mostrar`, registra ambos mensajes y no llama
   al modelo.
3. Si hay recuerdos guardados, solicita al Core una búsqueda semántica de hasta
   tres recuerdos relevantes. Los vectores faltantes del modelo seleccionado
   se generan antes de buscar. Si falla la búsqueda, registra una advertencia
   y continúa sin recuerdos.
4. Selecciona el tono, gradúa la extensión y transmite cada fragmento no vacío
   de Ollama a `mostrar`.
5. Al concluir correctamente, une los fragmentos y añade la solicitud y la
   respuesta completa al historial.

Si la llamada al modelo o `mostrar` falla antes de concluir, la excepción se
propaga y el par de mensajes de ese turno no se agrega al historial. Los
fragmentos que ya se entregaron no se revierten.

El streaming consulta `ControlGeneracion` antes de publicar cada fragmento.
Cuando el control está marcado desde el botón Stop o por un comando de
silencio, termina el bucle y intenta cerrar el iterador de Ollama.

`registrar_accion_externa(texto, accion, consulta)` añade la solicitud del
usuario y un resumen de la acción al historial; no ejecuta la acción externa.
El resumen distingue entre controles de reproducción musical y otras acciones
externas.

## Preparación del prompt y personalidad

`_preparar_mensajes` crea una lista nueva para la llamada actual: combina el
mensaje de sistema base con las instrucciones de personalidad y extensión,
añade recuerdos que caben en el presupuesto de contexto, un tramo reciente del
historial y el mensaje actual. El mensaje de sistema guardado en `historial` no
se vuelve a incluir como mensaje de conversación.

Si el mensaje trata de música, añade solo las secciones pertinentes del
catálogo `modules/music_module/music_commands/catalog.py`. Es conocimiento
integrado de la aplicación, no un recuerdo del usuario: no se guarda ni se
elimina con los comandos `/memoria`. La explicación general está basada en
hechos verificados sobre búsqueda con yt-dlp, reproducción de streams con VLC,
recomendaciones locales y playlists. La pregunta general «cómo funciona la
música» y las preguntas explicativas sobre secciones conocidas reciben una
respuesta directamente del catálogo para evitar afirmaciones inventadas o
respuestas truncadas por el modelo. Otras consultas específicas siguen usando
contexto pertinente para Ollama. Los mensajes previos se limitan según el
contexto configurado y el espacio reservado para la respuesta; las secciones
opcionales se omiten y se registran en el log si no caben. Los ajustes de
estrategia musical se describen como editables desde «Ajustes de música», no
como cambios ejecutables por chat.

`_cambiar_personalidad` procesa un modo ya interpretado: `None` devuelve
instrucciones de uso; `auto` elimina la preferencia fija y vuelve al modo
automático; un modo concreto queda fijado para turnos posteriores.

El historial y la configuración son estado mutable por instancia. La clase no
usa bloqueos ni promete seguridad entre hilos. Las llamadas a Ollama y el
callback son síncronos.

## Conversaciones guardadas

La aplicación guarda cada turno completo en
`~/.thania/conversations.sqlite3`, en una base SQLite local independiente de la
memoria semántica. Al iniciar, THANIA restaura la conversación más reciente; la
lista lateral permite abrir otra conversación guardada o eliminarla tras pedir
confirmación. El borrado se valida desde la interfaz y se ejecuta por el
adaptador/ruta correspondiente. El título evita saludos genéricos y se actualiza al aparecer el
primer tema reconocible; las conversaciones antiguas con títulos de saludo se
ajustan al mostrar el historial. «Nuevo chat» crea un contexto separado. Las
conversaciones no se mezclan entre sí y `/memoria` sigue guardando datos
explícitos del usuario como recuerdos persistentes, no transcripciones.

El historial se conserva localmente y no se envía a un servicio remoto; el
archivo SQLite no está cifrado. Para responder, se incluyen mensajes recientes
de la conversación activa hasta un máximo de 6.000 caracteres y siempre se
respeta el presupuesto de contexto del modelo y el espacio reservado para la
respuesta. El historial activo tiene prioridad sobre los bloques opcionales de
catálogo y recuerdos si no caben juntos. El modelo recibe instrucciones para
mantener el hilo, resolver referencias y preguntar brevemente cuando falte un
dato esencial.
