# `main.py` — lanzador de THANIA

El archivo raíz compone la aplicación: registra los módulos, muestra la
interfaz y prepara el Core y el saludo de IA en segundo plano. También adapta
los eventos de los módulos a las acciones de la aplicación.

## Secuencia de inicio

1. Crea `Core` y registra `MemoryModule` (`memoria`), `IAModule` (`ia`),
   `MusicModule` (`musica`) y `JobModule` (`empleos`). La memoria se registra
   primero para que su base local esté abierta cuando inicie el módulo de IA.
2. Crea la ventana Tk y configura `ChatUI` con un mensaje de progreso.
   Mientras se inicia, el compositor permanece deshabilitado.
3. En un hilo de trabajo, llama a `core.start()` y envía
   `ModuleRequest("welcome")` a `ia`. Exige que `response.payload["text"]` sea
   `str`; si no, informa el error en la ventana.
4. Cuando el inicio termina, publica la bienvenida en la cola de la interfaz
   y habilita el chat. La ventana entra en `root.mainloop()` mientras el hilo
   prepara los servicios.
5. Al cerrar, espera a que termine el hilo de inicio y, en un bloque `finally`,
   llama a `core.stop()`.

Si ocurre un error después de entrar al bloque `try`, el cierre del Core se
intenta igualmente. Una excepción durante `core.stop()` se propaga y puede
reemplazar la excepción que estuviera en curso.

## Envío de mensajes y eventos

El callback de envío crea `ModuleRequest("chat", {"text": texto})` y lo
despacha a `ia`. El callback de eventos valida el origen y admite:

- `source == "ia"` y `name == "chat.chunk"`: exige un `text` de tipo `str` y
  lo muestra en la interfaz.
- El evento `music.play_youtube` guarda la consulta más reciente y la envía
  como `ModuleRequest("play_youtube", {"query": consulta})` a `musica`.
- Los eventos `music.pause`, `music.resume`, `music.stop` y `music.volume`
  despachan controles de reproducción al módulo `musica`; `music.volume`
  requiere un nivel entero entre 0 y 100.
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
`memoria`, `ia`, `musica`, `empleos`, `chat.chunk`, `music.pause`,
`music.play_youtube`, `music.resume`, `music.stop` y `music.volume`.
Los nombres y payloads deben coincidir con los emitidos por los módulos.

El lanzador importa `ChatUI`, pero esta documentación no describe la
implementación de `interface`. Tkinter, Ollama y el servidor local de Ollama
son dependencias o recursos del flujo.
Los errores musicales se informan en la interfaz sin cerrar la aplicación.

## Concurrencia

La función `main`, los despachos y callbacks son síncronos. El bucle de eventos
de Tkinter controla la interfaz; el módulo de música delega la búsqueda y
apertura de resultados a hilos de trabajo. Reutiliza los resultados de la
misma consulta cuando se abre la vista de búsqueda después de iniciar la
reproducción.

## Salida de procesos

Los mensajes de proceso usan el formato común de
[`core/process_log.py`](core/process_log.md): hora con milisegundos,
componente, nivel e indicadores `[RUN]`, `[OK]`, `[WARN]` o `[ERROR]`.
El arranque se presenta en tres etapas; cada solicitud conversacional muestra
análisis, generación con Ollama y finalización. Los mensajes de proceso no
imprimen automáticamente el texto completo del usuario.
