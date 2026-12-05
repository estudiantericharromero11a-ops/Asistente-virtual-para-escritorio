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

1. Si `texto` es un comando de personalidad reconocido o inválido, devuelve
   la confirmación o ayuda por `mostrar`, registra ambos mensajes y no llama
   al modelo.
2. Si hay recuerdos guardados, solicita al Core una búsqueda semántica de hasta
   tres recuerdos relevantes. Los vectores faltantes del modelo seleccionado
   se generan antes de buscar. Si falla la búsqueda, registra una advertencia
   y continúa sin recuerdos.
3. Selecciona el tono, gradúa la extensión y transmite cada fragmento no vacío
   de Ollama a `mostrar`.
4. Al concluir correctamente, une los fragmentos y añade la solicitud y la
   respuesta completa al historial.

Si la llamada al modelo o `mostrar` falla antes de concluir, la excepción se
propaga y el par de mensajes de ese turno no se agrega al historial. Los
fragmentos que ya se entregaron no se revierten.

El streaming consulta `ControlGeneracion` antes de publicar cada fragmento.
Cuando el control está marcado desde el botón Stop o por un comando de
silencio, termina el bucle y intenta cerrar el iterador de Ollama.

`registrar_accion_externa(texto, accion, consulta)` añade la solicitud del
usuario y un resumen de la acción al historial; no ejecuta la acción externa.
El resumen distingue entre búsquedas laborales, controles de reproducción musical y
otras acciones externas.

## Preparación del prompt y personalidad

`_preparar_mensajes` crea una lista nueva para la llamada actual: combina el
mensaje de sistema base con las instrucciones de personalidad y extensión,
añade los recuerdos relevantes como datos de contexto delimitados, el
historial previo y el mensaje actual. No reemplaza el mensaje de sistema
guardado en `historial`.

`_cambiar_personalidad` procesa un modo ya interpretado: `None` devuelve
instrucciones de uso; `auto` elimina la preferencia fija y vuelve al modo
automático; un modo concreto queda fijado para turnos posteriores.

El historial y la configuración son estado mutable por instancia. La clase no
usa bloqueos ni promete seguridad entre hilos. Las llamadas a Ollama y el
callback son síncronos.
