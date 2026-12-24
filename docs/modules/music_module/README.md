# `modules/music_module`

El módulo integra en THANIA el reproductor de escritorio implementado en
`modules/music_module/desktop_player.py`: yt-dlp busca canciones o resuelve
playlists y VLC reproduce sus streams directamente, sin guardar archivos de
audio. El chat, la cola y los ajustes usan la interfaz Tkinter de THANIA; el
reproductor visual es una ventana compacta flotante opcional, implementada en
el módulo de interfaz.

## Estructura del código

- `storage/`: biblioteca local por perfil y validación de preferencias.
- `music_commands/`: modelos, parser de comandos y reconocimiento de lenguaje
  natural.
- `analysis/`: extracción de características de audio, métricas y
  recomendaciones.
- `sessions/`: ciclo de vida de sesiones musicales.
- `controller_support/`: helpers internos de coordinación del controlador.
- La raíz conserva `adapter.py`, `music_controller.py`, `desktop_player.py` y
  `genre_metadata.py`, que son puntos de integración usados por la aplicación
  y las pruebas.
- Las rutas históricas `library.py`, `music_settings.py`, `audio_features.py`,
  `music_metrics.py`, `recommendations.py`, `session_manager.py` y
  `music_helpers.py` son fachadas de compatibilidad. Sus implementaciones están
  en los subpaquetes organizados; se mantienen en la raíz para no romper imports
  existentes.

No se requiere clave de API, perfil de Chrome ni parámetros adicionales. El
sistema de búsqueda por yt-dlp requiere conexión a Internet, `yt-dlp`,
`python-vlc` y VLC Media Player de escritorio instalado en el equipo.
`python-vlc` no incluye `libvlc.dll`; en Windows, instala VLC con la misma
arquitectura que Python (normalmente 64 bits). Si aparece un error al cargar
`libvlc.dll`, comprueba que VLC esté instalado y que su carpeta de instalación
esté disponible en `PATH` antes de iniciar THANIA.

Las funciones musicales pueden pedirse en lenguaje natural. Si una frase con
intención musical no coincide con las formas conocidas, el modelo local puede
interpretar paráfrasis y errores de escritura y convertirlos a comandos
admitidos. Se conservan los nombres de canciones, artistas, perfiles y
playlists salvo que el modelo detecte un error ortográfico claro en una
canción o artista; las preguntas informativas no se ejecutan como órdenes.
El catálogo compartido en `music_commands/catalog.py` documenta los comandos
que acepta ese intérprete y aporta contexto a la IA cuando se pregunta por
funciones musicales. Este catálogo es conocimiento fijo de la aplicación,
separado de la memoria personal y de los valores configurables del panel.

## Uso desde el chat

Las órdenes musicales reconocidas se interpretan antes de enviarse al chat
general y las búsquedas se resuelven en segundo plano. También están
disponibles:

Las órdenes reconocidas del módulo se pueden combinar en una secuencia de hasta
12 acciones, en el orden dicho; si una orden falla, no se ejecutan las
siguientes. Puedes mezclar reproducción, cola, controles, perfiles,
preferencias, playlists y visibilidad del reproductor. Por ejemplo:
«reproduce música, baja el volumen y abre el reproductor», «pausa la música y
muestra la cola» o `/play pop; /volume down; /player hide`. Al pedir una sola
canción, THANIA reemplaza inmediatamente la canción actual y conserva todas las
pendientes en su orden. Al terminar la solicitada, continúa la cola y no añade
recomendaciones por esa petición. Para eliminar canciones de la cola, usa
`/queue remove` o `/queue clear`; vaciarla solicita confirmación si esa regla
está activa.

La implementación usa `replace_current_track()` para una pista individual:
no limpia `pending`, conserva la playlist activa y elimina solo una entrada
preexistente de la misma canción para evitar duplicados. Una playlist completa,
una mezcla nueva o `queue clear` siguen siendo acciones explícitas separadas.

- `/play <canción, enlace o playlist>`: una canción individual reemplaza la
  actual sin borrar las pendientes; las playlists se añaden con sus canciones.
- `/artist <artista>`: busca hasta 4 canciones del artista de forma
  predeterminada; el máximo se configura en Ajustes de música.
- `/queue <canción, enlace o playlist>`: añade el resultado a la cola;
  también entiende «colócame en cola <canción>».
- `/queue`: abre la vista de canción actual, cola e historial.
- `/queue move <origen> <destino>` y `/queue remove <posición>`: reordenan o
  quitan canciones pendientes. `/queue next <búsqueda>` reproduce una canción
  después de la actual.
- `/queue clear`: solicita confirmación antes de vaciar la cola (configurable).
- `/pause`, `/resume`, `/previous`, `/skip` y `/stop`: controlan el reproductor;
  detener pausa y conserva la canción, su posición y la cola.
- En el panel de música, F6 reproduce la anterior, F7 pausa o reanuda y F8
  avanza a la siguiente; los controles también están disponibles como botones.
- `/player show` y `/player hide`: muestran u ocultan el reproductor gráfico.
- `/repeat off`, `/repeat track` y `/repeat playlist`: eligen el modo de
  repetición. `/repeat on` equivale a repetir la pista actual.
- `/shuffle on` y `/shuffle off`: activan o desactivan el orden aleatorio de las
  canciones pendientes; al apagarlo se conserva el orden actual.
- `/replay`: vuelve a reproducir la última canción terminada.
- `/playlist create <nombre>` y `/playlist list`: administran playlists
  locales.
- `/playlist show [nombre]`: muestra las canciones guardadas. Si solo existe
  una playlist, se puede omitir el nombre; también se entiende «muestra la
  lista de canciones en la playlist».
- `/playlist add <nombre> -- <búsqueda>` y
  `/playlist remove <nombre> -- <canción>`: agregan o quitan entradas de una
  playlist local.
- `/playlist rename <nombre actual> -- <nombre nuevo>`: cambia el nombre de
  una playlist local sin perder sus canciones.
- `/playlist delete <nombre>`: elimina la playlist local indicada y sus
  canciones guardadas del perfil activo; no modifica la cola ni listas externas.
- `/playlist import <URL de YouTube>`: importa las canciones a una playlist
  local con el título de la playlist remota y la guarda en el perfil activo.
  También puedes decir «coloca las canciones de esta playlist en la base de
  datos de música para mi perfil <URL>». La importación se ejecuta en segundo
  plano y no reproduce ni encola las canciones. Para añadirlas a los gustos,
  di «coloca las canciones de esta playlist en los gustos del perfil de
  <nombre> <URL>» o «agrega estas canciones a los gustos del perfil de
  <nombre> <URL>»; también puedes poner la URL antes del perfil: «agrega las
  canciones de esta playlist <URL> en el perfil de <nombre>». Se guardan como
  favoritas de ese perfil, aunque no sea el perfil activo; la importación no
  reproduce ni encola nada. Si YouTube no encuentra la playlist o no es
  accesible, THANIA informa el error y no guarda canciones. Luego puedes pedir
  música personalizada o reproducir las canciones por separado.
- `/playlist play <nombre>`: reproduce una playlist local; también puedes
  decir «reproduce mi playlist <nombre> en aleatorio».
- `/music profile create <nombre>`, `/music profile list` y
  `/music profile use <nombre>`: crean y seleccionan perfiles musicales
  locales. `/music profile current` muestra el perfil activo; el cambio se
  permite cuando no hay reproducción, cola, búsqueda, importación o sesión
  activa o esperando confirmación. También puedes cambiar con «activa el perfil
  de <nombre>», «selecciona el perfil de <nombre>» o «cambia al perfil de
  <nombre>». Para listarlos, puedes decir «muéstrame los perfiles existentes».
  `/music profile list <nombre>` muestra las canciones guardadas en ese perfil
  sin cambiar el perfil activo; también puedes preguntar «¿cuáles son las
  canciones guardadas en el perfil de <nombre>?». `/music profile list` sin
  nombre sigue mostrando los perfiles disponibles.
- `/music profile delete <nombre>` elimina el perfil y todos sus datos
  asociados (playlists y canciones, favoritos, gustos, bloqueos, historial,
  feedback y sesión guardada). Si era el perfil activo, selecciona otro
  automáticamente; no permite eliminar el último perfil.
- `/music prefer artista <nombre>`, `/music prefer género <nombre>` y
  `/music prefer estilo <preferencia>`: guardan preferencias para el perfil
  activo. `/music forget <artista|género|estilo> <valor>` las elimina.
- `/music preferences`: muestra las preferencias musicales.
  También puedes preguntar «háblame un poco de mis gustos musicales» para
  recibir un resumen conversacional de las preferencias del perfil activo.
- `/music history [cantidad]`: muestra hasta 100 reproducciones recientes;
  también puedes pedir «muéstrame el historial de canciones».
- `/music history clear`: explica qué datos se borrarán. Confirma con
  `/music history clear confirm`; solo elimina reproducciones, eventos de seek y
  análisis de audio del perfil activo, y conserva favoritos y feedback.
- `/music metrics`: compara las escuchas completas, saltos, favoritos nuevos y
  diversidad de artistas de los últimos 30 días con los 30 anteriores; incluye
  el resultado local por origen de reproducción.
- `/favorite`: marca o desmarca la canción actual; `/favorites` lista las
  favoritas y `/favorite remove <canción>` quita una.
- `/recommend` o `/music recommend`: presenta sugerencias para el perfil activo
  con el motivo y el comando para reproducir cada una; no inicia canciones
  automáticamente.
- `/music recommendations off|on`: desactiva o reactiva las recomendaciones
  para el perfil activo. También puedes decir «no me recomiendes música» o
  «vuelve a recomendar música». Al pedir que no se recomiende un artista,
  género o canción concretos, THANIA lo bloquea permanentemente en el perfil
  activo y lo quita de la cola si está pendiente.
- `/music session start [búsqueda]`: inicia una sesión con la duración
  predeterminada (30 minutos al inicio, configurable). Sin búsqueda, usa
  sugerencias del perfil activo; con búsqueda, usa ese tema como semilla.
- `/music session status`, `/music session continue` y `/music session stop`:
  consultan, continúan tras confirmar o detienen la sesión. Al alcanzar el límite
  predeterminado, la reproducción se pausa y THANIA pide confirmación antes de
  seguir. Cada continuación conserva las pistas ya consultadas para no repetirlas;
  iniciar otra orden de reproducción cancela la sesión actual.

También se reconocen instrucciones naturales como «pon música de Coldplay»,
«coloca en cola la canción Too Sweet», «canción anterior», «repite la playlist»,
«busca canción Too Sweet», «mezcla la cola» y «baja el volumen». Las órdenes
«me gusta la canción que está sonando» guarda o quita la canción actual de
favoritos. Para agregar una canción a una playlist, indica ambos nombres; si
falta la canción o la playlist, THANIA pedirá el dato antes de continuar.
Las órdenes generales como «Thania, pon», «Thania, reproduce», «Thania, pon
música», «pon algo que me guste» o «pon música para estudiar» se resuelven
directamente en este módulo. THANIA
prepara una mezcla basada en el perfil, el historial y señales de descubrimiento;
su longitud se configura entre 1 y 30 búsquedas (10 al inicio). Los resultados
se contrastan con los bloqueos, reproducciones recientes y límites de diversidad
de artistas configurados. Las búsquedas se resuelven contra el catálogo
disponible en línea; si no hay suficientes señales o resultados, la mezcla
puede ser más corta. Una misma cola no añade dos veces la misma canción, aunque
el proveedor devuelva otra URL o etiquetas de versión como «Official Video» o
«Tocata». La opción de evitar reproducciones recientes (activa por defecto)
también evita canciones que ya aparecen en el historial. La mezcla automática
limita por defecto cada artista a una aparición por ventana de diversidad; los
ajustes personalizados se respetan. Una playlist pedida explícitamente conserva
el orden de sus entradas, pero no encola dos veces la misma canción. Las
preferencias, favoritos, bloqueos, ajustes de gusto, feedback,
historial, playlists y sesión guardada se conservan por perfil en la biblioteca
local, separados de la memoria conversacional. Se conservan hasta 5.000
reproducciones por perfil; la vista interactiva del historial muestra hasta 100.
Las búsquedas de géneros y recomendaciones revisan varios resultados y prefieren
canciones individuales. Se descartan mixes, medleys, playlists, álbumes completos
y títulos con señales de recopilación (por ejemplo, «Vol. 1» o varias etiquetas),
aunque sean videos cortos. También se filtran títulos como «Canciones más
escuchadas» y «Las más románticas». «Mi mix» se interpreta como una cola personalizada,
no como un video largo de YouTube. Las pistas de más de diez minutos se
descartan automáticamente. Se permiten si el usuario pide una canción concreta,
un mix, medley, playlist, recopilación, álbum completo o video, o proporciona el
enlace directo; una clasificación de la IA no concede ese permiso por sí sola.
Las búsquedas no expanden playlists encontradas incidentalmente; reproduce una
playlist local con `/playlist play <nombre>` o proporciona el enlace de una
playlist explícita. Los bloqueos se aplican tanto a las consultas automáticas
como a las canciones resueltas; una preferencia de artista bloqueada tampoco se
vuelve a añadir a una búsqueda personalizada.
La validación también se aplica a la canción activa y a la cola al restaurar una
sesión: las pistas largas antiguas sin permiso guardado se omiten, mientras que
las excepciones explícitas se conservan por pista.
Una petición de canción concreta compara hasta cinco resultados con el título
y artista solicitados y penaliza versiones no pedidas como directos o covers;
si la coincidencia es débil, no reproduce una alternativa silenciosamente.
Los enlaces directos evitan esta comparación. Los streams siguen siendo URLs
temporales del proveedor: si vencen o dejan de estar disponibles, THANIA lo
indica y pide volver a buscar, pero no puede garantizar su vigencia ni reintentar
automáticamente.
Al pedir una canción nueva mientras otra suena, THANIA pausa temporalmente la
actual, reproduce la solicitada y luego la retoma en la misma posición; la cola
permanece intacta. «Cállate», «silencio» y órdenes similares pausan el audio solo
si está reproduciéndose, sin vaciar la cola.
El reproductor es local a este equipo y requiere Internet para buscar y
reproducir streams. Se aceptan temporizadores con duración explícita, como
«pon música por 30 minutos» o «pon música y apágala en una hora»: al vencer,
se pausa la reproducción y se conserva la cola. Las alarmas,
los horarios recurrentes, «hasta que me duerma» sin duración y la selección de
otros dispositivos no están implementados; esas peticiones se informan desde el
módulo de música en vez de enviarse al chat.
También puedes pedir «recomiéndame música» o buscar directamente con
«reproduce <título>» y «play <título>». Las recomendaciones locales combinan
preferencias, favoritos, feedback, bloqueos e historial; las reproducciones
completadas y los saltos influyen en las sugerencias. No consultan datos de otros
perfiles ni servicios externos, y se muestran antes de reproducir. Las búsquedas
de canciones sí requieren Internet y consultan los proveedores configurados.
En el reordenamiento de canciones concretas, las señales del historial tienen
distintos pesos según el origen: una elección manual aporta más que una
reproducción automática, y una pista de playlist queda en un punto intermedio.
Cuando yt-dlp entrega el recuento de visualizaciones, se usa como estimación de
popularidad. Después de una reproducción completa o un salto, un trabajador en
segundo plano puede analizar hasta cuatro minutos de audio para obtener tempo y
energía; procesa el archivo en una carpeta temporal, no lo conserva y elimina sus
características al borrar el historial. Solo analiza pistas de duración conocida
entre diez segundos y diez minutos; del audio elegible procesa como máximo los
primeros cuatro minutos. Las candidatas sin datos de audio o
popularidad usan señales neutrales. Las recomendaciones de artista o género
aprovechan el perfil de tempo y energía de pistas analizadas de ese artista o
género en el historial; si no hay muestras analizables, la señal de audio queda
neutral. Al guardar un análisis nuevo, la cola automática vuelve a puntuarse.
Las métricas de 30 días son descriptivas y locales, no una prueba causal de que
las recomendaciones hayan mejorado; hay que interpretarlas junto con el tamaño
de muestra y la diversidad.
El historial mide segundos realmente reproducidos, sin sumar el tiempo saltado,
y registra cada adelanto y el origen de la reproducción: solicitud manual,
playlist, mezcla automática o desconocido. Las reproducciones antiguas sin esa
información se conservan como origen desconocido. Las canciones terminadas tras
escuchar menos del 90 % no se cuentan como escuchas completas; los saltos
tempranos, medios y tardíos tienen distinto peso. Si se vuelve a la canción
saltada en menos de cinco segundos tras un salto de menos de tres segundos, se
marca como accidental y no la penaliza. Los adelantos repetidos antes de saltar
pesan más negativamente; retroceder suma una señal positiva y terminar tras
adelantar no se considera una escucha completa. Las sugerencias muestran una
puntuación de 0 a 100 y sus señales principales. La cola puede reordenarse tras
una escucha o feedback explícito, pero conserva la canción actual y la
siguiente. El reordenamiento automático solo ordena segmentos generados por
autoplay; las canciones añadidas manualmente o desde una playlist conservan su
posición y orden. La vida media de afinidad, el tamaño del contexto de sesión y
su peso se guardan en los ajustes musicales.
Las órdenes reconocidas se envían directamente al módulo de música; las frases
ambiguas continúan por el flujo de conversación habitual.
También se pueden combinar hasta doce órdenes musicales claras en un mensaje,
separadas por «y», «luego», «después», «también», comas o punto y coma. THANIA
valida la secuencia completa antes de ejecutarla y conserva el orden indicado;
si una orden falla durante su ejecución, detiene las siguientes. Las búsquedas
y reproducciones se procesan en segundo plano: si el proveedor informa un error
después de aceptar la orden, las acciones ya enviadas no se pueden deshacer.

Las órdenes musicales también permiten quitar una canción de la cola, excluir
canciones, artistas o géneros durante la lista o por un periodo, bloquearlos
permanentemente, quitar favoritos y deshacer el último ajuste. Los bloqueos y
su registro se guardan por perfil en la biblioteca local y se aplican a futuras
mezclas; una petición directa de algo bloqueado requiere confirmación para
reactivarlo. «Quita la música» pausa el reproductor y no borra la cola. Las
órdenes ambiguas de quitar una canción actual solicitan confirmar si la
exclusión debe durar solo esta lista o ser permanente.
Frases como «no me recomiendes música de Carlos Vives», «no me recomiendes
reguetón» o «no recomiendes la canción Yellow» registran bloqueos permanentes
en el perfil activo; no se convierten en recomendaciones ni inician una
reproducción nueva. También entiende variantes como «tampoco me recomiendes
reguetón», «no me sugieras reguetón», «bloquea canciones de Maluma» y «no pongas
más a Maluma». Si ya había música sonando, solo se retiran las coincidencias
bloqueadas.
También reconoce «no me gustan los corridos de México» y «los corridos de
México tampoco me gustan» como bloqueos permanentes de género.
También se pueden consultar en lenguaje natural («¿qué artistas tengo
bloqueados?») o con `/music blocks artists`; `/music blocks` muestra todas las
categorías.

Las sesiones automáticas usan las sugerencias locales del perfil activo o una
búsqueda indicada por la persona. No eligen canciones de otros perfiles ni
requieren reproducción automática al mostrar recomendaciones. Pausa, volumen y
otros controles no relacionados con una nueva búsqueda no cancelan la sesión.
Cuando termina una canción, la cola se completa con recomendaciones del perfil
activo si quedan menos de cinco canciones pendientes. Si se pide continuar
cuando no hay una canción activa ni búsquedas en curso, THANIA inicia una mezcla
personalizada en vez de intentar reanudar una pista terminada.
Al reanudar una pista guardada con la cola vacía o corta, también busca música
variada según el tamaño de mezcla configurado.

El panel independiente **Ajustes de música** incluye controles para pausar,
reanudar, volver a la canción anterior, saltar y detener. El botón de repetición
alterna entre apagado, pista y playlist; el botón aleatorio cambia el orden de
la cola pendiente. El botón de corazón guarda la canción actual en los favoritos
del perfil. Al terminar la última canción, el botón central permite reproducirla
de nuevo. La pestaña **Cola e historial** permite reordenar o quitar canciones
y muestra las reproducciones recientes. El botón **Ajustes de música** en la
barra lateral abre el panel; `/queue` selecciona directamente esta vista. La
pestaña **Reproducción** incluye un botón para abrir o cerrar el reproductor
compacto, que muestra la canción actual, progreso, controles, favoritos,
perfil activo y volumen. Las
búsquedas se envían desde el chat, y los avisos de búsqueda, reproducción y
error aparecen en **Actividad de reproducción y cola** dentro de Configuración
de música. El chat conserva la respuesta inicial de la orden. Las consultas
de perfiles, gustos, favoritos, historial, recomendaciones y playlists también
abren una ventana desplazable para mostrar la respuesta completa. En **Perfil
y gustos** se pueden seleccionar los bloqueos para desbloquearlos; en
**Biblioteca** se seleccionan canciones favoritas o playlists para quitarlas o
administrarlas. Para cambiar el nombre, selecciona una playlist, edita el campo
de nombre y pulsa **Cambiar nombre**. **Eliminar playlist seleccionada** pide
confirmación antes de borrar la playlist local y sus canciones guardadas.

Las opciones de comportamiento están en las pestañas **Mezcla**, **Feedback**
y **Sesión y cola** de **Ajustes de música**. Incluyen el tamaño y composición
de las mezclas, diversidad de artistas, exclusión de canciones recientes o no
gustadas, preguntas de feedback, contexto de historial, afinidad de sesión,
duración y reanudación. Los comandos del chat como `/repeat` y `/shuffle`
controlan la reproducción; no cambian estas opciones. Si pides cambiar la mezcla
o la duración desde el chat, THANIA te indica que lo hagas en **Ajustes de
música** y no modifica ningún valor.

Las preferencias del perfil se usan como contexto para consultas generales,
como «música para estudiar», y no alteran búsquedas de títulos o artistas
concretos. Si la IA detecta una petición genérica sin título ni artista,
como «reproduce música», se inicia una mezcla personalizada en lugar de buscar
literalmente la palabra «música». «Pon música que me guste» y «pon música
según mis gustos» también inician esa mezcla. Si el perfil no tiene gustos
guardados y está habilitada la pregunta inicial, THANIA pregunta qué canción,
género o artista prefiere antes de reproducir. La primera vez que se inicia el
módulo de música, las preferencias musicales antiguas se copian una sola vez al
perfil predeterminado; los recuerdos originales se conservan. Playlists,
preferencias, favoritos, bloqueos, ajustes de gusto, feedback, historial y
sesiones de reproducción se almacenan por perfil en
`~/.thania/music_library.sqlite3`. Las
playlists locales pueden guardar búsquedas o enlaces de YouTube; la importación
normal de una playlist remota crea una copia local y nunca modifica la fuente.
La importación a gustos guarda sus canciones como favoritas del perfil activo.
La migración asigna las playlists existentes al perfil predeterminado. La canción
actual, posición, cola y modo de reproducción se guardan al cerrar y se reanudan
cuando la persona vuelve a pedir música; no se inicia audio automáticamente al abrir la aplicación.
Al restaurar, el reproductor vuelve a validar la pista actual y la cola; sesiones
anteriores sin el permiso explícito guardado no reanudan contenido largo.
La sesión expira según el plazo configurable. Los perfiles se
separan dentro de la app, pero no tienen PIN ni cifran los datos frente a otras
personas con acceso a la misma cuenta de Windows.

## URLs de YouTube y Spotify

El módulo acepta URLs públicas de YouTube y Spotify con estos límites:

- Las URLs de canciones y playlists de YouTube las resuelve `yt-dlp`.
- Las URLs de pista, álbum o playlist de Spotify leen los metadatos públicos
  disponibles mediante oEmbed o el reproductor embebido. No se inicia sesión
  en Spotify ni se usa su catálogo para reproducir audio.
- Cada título obtenido de Spotify se convierte en una búsqueda independiente de
  YouTube y se añade el primer resultado reproducible. No se garantiza que sea
  la misma grabación, versión o edición del enlace original. Las listas remotas
  son de solo lectura; la importación de playlists implementada es para YouTube.
- Si yt-dlp omite el género, THANIA consulta los géneros del artista en
  MusicBrainz y guarda el resultado localmente hasta 180 días. Usa hasta tres
  géneros del artista, que pueden no describir cada canción; si no hay
  coincidencia, el género queda no disponible. Para esta consulta se envía el
  nombre del artista a MusicBrainz.

THANIA no ofrece un catálogo musical con licencia, Spotify Connect ni
reproducción sin conexión. No sincroniza cuentas, biblioteca o cola entre
dispositivos. Las playlists locales permiten crear, listar, renombrar y
eliminar playlists, además de añadir, quitar y reproducir sus canciones. No se
puede reordenar el contenido de una playlist; sí se puede reordenar la cola de
reproducción.

Como referencia de alcance, Spotify ofrece [control entre dispositivos con
Connect](https://support.spotify.com/us/article/spotify-connect/),
[reproducción sin conexión](https://support.spotify.com/us/article/listen-offline/)
y [edición y recomendaciones en playlists](https://support.spotify.com/us/article/create-playlists/).
THANIA mantiene esos datos localmente y sus perfiles separan preferencias, no
son cuentas ni mecanismos de autenticación. Si se distribuye el programa, hay
que revisar las condiciones de uso y los derechos de cada fuente de audio.

## Componentes y ciclo de vida

`adapter.py` implementa el contrato del Core y delega en
`music_controller.py`, que administra los trabajadores de búsqueda,
reproducción y análisis acústico. `desktop_player.py` contiene el tipo `Track`,
la búsqueda con yt-dlp y el trabajador que controla VLC. `audio_features.py`
descarga audio de forma temporal para estimar tempo y energía; el análisis corre
fuera del hilo de VLC y los archivos temporales se eliminan al terminar.
`music_commands/` separa los comandos slash y el intérprete determinista de
lenguaje natural; `library.py` conserva perfiles, playlists, historial y
características de audio en `~/.thania/music_library.sqlite3`.
`music_metrics.py` resume escuchas, saltos, favoritos y diversidad en ventanas
consecutivas de 30 días. yt-dlp y VLC se importan o inicializan únicamente al
solicitar música, y la base de datos se abre al usar esas operaciones.
`recommendations.py` genera sugerencias locales a partir del perfil activo, sin
llamadas de red ni reproducción automática. La búsqueda y los eventos de
reproducción ocurren fuera del hilo de Tkinter. El trabajador de VLC espera
comandos sin sondeo periódico; los eventos de fin y error se encolan para
continuar la cola sin esperar al siguiente ciclo de consulta. Core mantiene el
módulo cargado mientras haya reproducción, canciones en cola, búsquedas
pendientes o una sesión activa que espera confirmación.

## Reproductor compacto vigente

El reproductor flotante conserva posición y opciones visuales y puede fijarse
para impedir el arrastre. Banear artista, repetir/bucle y no recomendar son
acciones independientes y no deben alterar el área de tiempo, volumen ni la
geometría de la ventana principal.

Si VLC no está instalado o el stream falla, THANIA informa el error en el chat
y mantiene abierta la aplicación. Para errores de stream, intenta renovar una
sola vez el enlace exacto de la pista y lo pone delante de las canciones
pendientes; si no puede, conserva el resto de la cola y reporta que hace falta
volver a buscarla. yt-dlp reintenta una vez los fallos transitorios de red.
La reproducción no elude restricciones del proveedor del contenido.

La prueba unitaria usa VLC y yt-dlp simulados. Para comprobar un proveedor real
de forma explícita, se puede ejecutar una prueba de humo opcional con una URL
pública de una pista (no una playlist) de más de diez segundos:

```powershell
$env:THANIA_LIVE_MUSIC_URL = "https://www.youtube.com/watch?v=..."
.\.venv\Scripts\python.exe -m pytest tests\test_live_music_playback.py -q
Remove-Item Env:THANIA_LIVE_MUSIC_URL
```

La prueba resuelve la URL y comprueba que VLC inicie y mantenga el stream
durante tres segundos. No se ejecuta en la suite normal ni confirma que el
audio sea audible en cada dispositivo.

Consulta [el contrato del controlador](adapter.md) y
[la estructura del paquete](package.md).
