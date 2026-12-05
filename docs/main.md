# `main.py` — lanzador de THANIA

El archivo raíz compone la aplicación: registra los módulos, inicia el Core,
obtiene el saludo de IA, crea la interfaz y adapta los eventos de los módulos
a las acciones de la aplicación.

## Secuencia de inicio

1. Crea `Core` y registra `MemoryModule` (`memoria`), `IAModule` (`ia`),
   `MusicModule` (`musica`) y `JobModule` (`empleos`). La memoria se registra
   primero para que su base local esté abierta cuando inicie el módulo de IA.
2. Llama a `core.start()`.
3. Envía `ModuleRequest("welcome")` a `ia` y exige que
   `response.payload["text"]` sea `str`; si no, lanza `TypeError`.
4. Crea la ventana Tk y configura los callbacks que usa `ChatUI`.
5. Entra en `root.mainloop()` hasta que se cierre la interfaz.
6. En un bloque `finally`, llama a `core.stop()`.

Si ocurre un error después de entrar al bloque `try`, el cierre del Core se
intenta igualmente. Una excepción durante `core.stop()` se propaga y puede
reemplazar la excepción que estuviera en curso.

## Envío de mensajes y eventos

El callback de envío crea `ModuleRequest("chat", {"text": texto})` y lo
despacha a `ia`. El callback de eventos valida el origen y admite:

- `source == "ia"` y `name == "chat.chunk"`: exige un `text` de tipo `str` y
  lo muestra en la interfaz.
- `source == "ia"` y `name` igual a `music.play` o `youtube.search`: exige
  `query` de tipo `str`, despacha `ModuleRequest("play", {"query": query})`
  a `musica` y exige que la respuesta tenga `text` de tipo `str` para
  mostrarlo.
- `source == "ia"` y `name == "jobs.search"`: despacha la búsqueda al módulo
  `empleos` y muestra su respuesta en el chat.
- Los eventos `jobs.profile.get`, `jobs.profile.update` y `jobs.red_flags`
  permiten consultar/editar el perfil laboral y listar ofertas con alertas.

Un origen inesperado, un payload mal formado o un evento no soportado produce
`ValueError` o `TypeError`, según el caso. Como los callbacks se ejecutan
síncronamente dentro del despacho, esos errores se propagan a la llamada que
está en curso.

El callback de nueva conversación despacha `ModuleRequest("new_chat")` a
`ia`, valida el texto devuelto y lo retorna a la interfaz.

La interfaz prepara y cancela las búsquedas de empleo mediante las acciones
`search.begin` y `stop` de `empleos`, despachadas por el Core. El botón `■ Stop`
también despacha `ModuleRequest("stop")` a `ia`, marca el control compartido y
bloquea inmediatamente la incorporación visual de fragmentos posteriores.

Las consultas laborales reconocidas por el módulo de IA se procesan por
`JobModule`; sus scrapers y clasificación corren dentro del hilo de trabajo
que crea la interfaz. El módulo guarda datos en SQLite local y usa el mismo
servidor Ollama iniciado por `IAModule`.

Los comandos `/memoria recordar`, `/memoria buscar`, `/memoria listar`,
`/memoria borrar` y `/memoria reindexar` se procesan con `MemoryModule`. El
módulo persiste recuerdos y embeddings en
`%USERPROFILE%\.thania\memory.sqlite3`; Ollama genera los embeddings con el
modelo seleccionado en **Modelos de IA**. IAModule envía las búsquedas
contextuales y los comandos de memoria a `core.dispatch("memoria", ...)`.
Cada recuerdo conserva embeddings por modelo; los faltantes se generan en
lotes al buscar, y `/memoria reindexar` los regenera explícitamente para el
modelo seleccionado. El contexto del chat busca hasta tres recuerdos relevantes
por turno, pero no conserva conversaciones completas.

Como alternativa, el usuario puede escribir “silencio”, “detente”, “cállate”
o “stop”. `IAModule` reconoce el comando antes de llamar al modelo, marca la
cancelación y emite un único fragmento informativo.

## Identificadores y dependencias

Los identificadores de módulo y evento son cadenas sensibles a mayúsculas:
`memoria`, `ia`, `musica`, `empleos`, `chat.chunk`, `music.play` y
`youtube.search`. Los nombres y payloads deben coincidir con los emitidos por
los módulos.

El lanzador importa `ChatUI`, pero esta documentación no describe la
implementación de `interface`. Tkinter, Ollama, `yt-dlp`, el servidor local
de Ollama y el navegador son dependencias o recursos del flujo. Sus errores
no se convierten en respuestas de éxito; se propagan según el módulo o
biblioteca que los produce.

## Concurrencia

La función `main`, los despachos y callbacks son síncronos. El bucle de eventos
de Tkinter controla la interfaz; este lanzador no crea hilos ni asegura que
los módulos soporten llamadas simultáneas desde otros hilos.

## Salida de procesos

Los mensajes de proceso usan el formato común de
[`core/process_log.py`](core/process_log.md): hora con milisegundos,
componente, nivel e indicadores `[RUN]`, `[OK]`, `[WARN]` o `[ERROR]`.
El arranque se presenta en tres etapas; cada solicitud conversacional muestra
análisis, generación con Ollama y finalización. Los mensajes de proceso no
imprimen automáticamente el texto completo del usuario.
