# `main.py` — lanzador de THANIA

El archivo raíz solo delega en `application.bootstrap.main`. El paquete
`application/` separa la creación de la interfaz, el enrutamiento del chat y
las fábricas diferidas de módulos.

## Secuencia de inicio

1. Crea `Core(idle_timeout=120)` y registra fábricas para `memoria`, `ia`,
   `musica` y `voz`; registrar las fábricas no importa ni construye los adaptadores
   funcionales.
2. Llama a `core.start()` y crea la ventana Tk con una bienvenida fija.
3. En segundo plano, `application.bootstrap` inicia el servidor Ollama y lo
   mantiene durante la sesión. El adaptador IA sigue siendo diferido y reutiliza
   ese servidor en su primer despacho. Si el arranque falla, el error se
   muestra en el chat y la interfaz no habilita la entrada.
4. Memoria y música se crean al primer despacho y se detienen tras dos minutos
   sin solicitudes; música informa si mantiene reproducción o cola activa.
5. Ollama recibe `keep_alive=-1` para mantener los modelos cargados durante toda
   la sesión. Descargar IA por inactividad no detiene el servidor ni vacía su
   modelo; conserva el contexto conversacional para reutilizarlo.
6. Al cerrar, `core.stop()` rechaza nuevas solicitudes, espera a que terminen
   los despachos síncronos activos, cancela temporizadores y detiene los módulos;
   el lanzador también detiene el servidor Ollama si lo inició él.
   Un servidor que ya estaba ejecutándose antes de abrir THANIA no se detiene.

## Envío de mensajes y eventos

`application.chat_router.ChatRouter` resuelve los comandos musicales
explícitos y envía los demás mensajes con
`ModuleRequest("chat", {"text": texto})` a `ia`. Valida los eventos y admite:

- `source == "ia"` y `name == "chat.chunk"`: exige un `text` de tipo `str` y
  lo muestra en la interfaz.
- El evento `music.enqueue` envía la consulta a `musica` para agregarla a la
  cola.
- Los eventos `music.pause`, `music.resume`, `music.stop` y `music.volume`
  despachan controles de reproducción al módulo `musica`; `music.volume`
  requiere un nivel entero entre 0 y 100.

Un origen inesperado, un payload mal formado o un evento no soportado produce
`ValueError` o `TypeError`, según el caso. Como los callbacks se ejecutan
síncronamente dentro del despacho, esos errores se propagan a la llamada que
está en curso.

El callback de nueva conversación despacha `ModuleRequest("new_chat")` a
`ia`, valida el texto devuelto y lo retorna a la interfaz.

El botón `■ Stop` despacha `ModuleRequest("stop")` a IA.

Los comandos `/memoria recordar`, `/memoria buscar`, `/memoria listar`,
`/memoria borrar` y `/memoria reindexar` se procesan con `MemoryModule`. El
módulo persiste recuerdos y embeddings en
`%USERPROFILE%\.thania\memory.sqlite3`; Ollama genera los embeddings con el
modelo seleccionado en **Modelos de IA**. IAModule envía las búsquedas
contextuales y los comandos de memoria a `core.dispatch("memoria", ...)`.
Cada recuerdo conserva embeddings por modelo; los faltantes se generan en
lotes al buscar, y `/memoria reindexar` los regenera explícitamente para el
modelo seleccionado. El contexto del chat busca hasta tres recuerdos
relevantes por turno. El historial de la conversación se conserva en memoria
mientras dure la sesión, pero no se guarda entre ejecuciones.

Como alternativa, el usuario puede escribir “silencio”, “detente”, “cállate”
o “stop”. `IAModule` reconoce el comando antes de llamar al modelo, marca la
cancelación y emite un único fragmento informativo.

## Identificadores y dependencias

Los identificadores de módulo y evento son cadenas sensibles a mayúsculas:
`memoria`, `ia`, `musica`, `chat.chunk`, `music.enqueue`, `music.pause`,
`music.resume`, `music.stop` y `music.volume`.
Los nombres y payloads deben coincidir con los emitidos por los módulos.

El módulo `voz` se activa bajo demanda, carga su reconocedor local cuando se
habilita la escucha y entrega las frases aceptadas a la interfaz. Las órdenes
claras pueden ejecutarse por el parser local; las frases conversacionales se
envían al flujo de chat. No se procesa ninguna transcripción que no pase la
activación por nombre/apodos.

El lanzador importa `ChatUI`, pero esta documentación no describe la
implementación de `interface`. Tkinter, Ollama y el servidor local de Ollama
son dependencias o recursos del flujo.
Los errores musicales se informan en la interfaz sin cerrar la aplicación.

## Concurrencia

El bucle de Tkinter controla la interfaz y `ChatUI` despacha los mensajes desde
un hilo de trabajo. Core protege el inicio, el conteo de solicitudes y los
temporizadores, pero no serializa los métodos `handle` de un módulo. El módulo
de música delega la búsqueda y reproducción a hilos de trabajo y mantiene
sus recursos mientras haya reproducción o canciones en cola.

## Salida de procesos

Los mensajes de proceso usan el formato común de
[`core/process_log.py`](core/process_log.md): hora con milisegundos,
componente, nivel e indicadores `[RUN]`, `[OK]`, `[WARN]` o `[ERROR]`.
El arranque se presenta en tres etapas; cada solicitud conversacional muestra
análisis, generación con Ollama y finalización. Los mensajes de proceso no
imprimen automáticamente el texto completo del usuario.
