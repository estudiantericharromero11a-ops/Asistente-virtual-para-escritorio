# `modules/music_module`

El módulo integra en THANIA el reproductor de escritorio implementado en
`modules/music_module/desktop_player.py`: yt-dlp busca canciones o resuelve
playlists y VLC reproduce sus streams directamente, sin guardar archivos de
audio. El chat, la cola y los ajustes usan la interfaz Tkinter de THANIA; el
reproductor visual es una ventana compacta flotante opcional, implementada en
el módulo de interfaz.

No se requiere clave de API, perfil de Chrome ni parámetros adicionales. El
sistema de búsqueda por yt-dlp requiere conexión a Internet, `yt-dlp`,
`python-vlc` y VLC Media Player instalado en el equipo.

## Uso desde el chat

Las órdenes musicales reconocidas se interpretan antes de enviarse al chat
general y las búsquedas se resuelven en segundo plano. También están
disponibles:

- `/play <canción, enlace o playlist>`: busca y añade el resultado a la cola.
- `/artist <artista>`: busca hasta 4 canciones del artista de forma
  predeterminada; el máximo se configura en Ajustes de música.
- `/queue <canción, enlace o playlist>`: añade el resultado a la cola.
- `/queue`: abre la vista de canción actual, cola e historial.
- `/queue move <origen> <destino>` y `/queue remove <posición>`: reordenan o
  quitan canciones pendientes. `/queue next <búsqueda>` reproduce una canción
  después de la actual.
- `/queue clear`: solicita confirmación antes de vaciar la cola (configurable).
- `/pause`, `/resume`, `/previous`, `/skip` y `/stop`: controlan el reproductor;
  detener pausa y conserva la canción, su posición y la cola.
- `/repeat off`, `/repeat track` y `/repeat playlist`: eligen el modo de
  repetición. `/repeat on` equivale a repetir la pista actual.
- `/shuffle on` y `/shuffle off`: activan o desactivan el orden aleatorio de las
  canciones pendientes; al apagarlo se conserva el orden actual.
- `/replay`: vuelve a reproducir la última canción terminada.
- `/playlist create <nombre>` y `/playlist list`: administran playlists
  locales.
- `/playlist add <nombre> -- <búsqueda>` y
  `/playlist remove <nombre> -- <canción>`: agregan o quitan entradas de una
  playlist local.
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
- `/favorite`: marca o desmarca la canción actual; `/favorites` lista las
  favoritas y `/favorite remove <canción>` quita una.
- `/recommend` o `/music recommend`: presenta sugerencias para el perfil activo
  con el motivo y el comando para reproducir cada una; no inicia canciones
  automáticamente.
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
generales como «Thania, pon», «Thania, reproduce», «Thania, pon música»,
«pon algo que me guste» o «pon música para estudiar» se resuelven
directamente en este módulo. THANIA
prepara una mezcla basada en el perfil, el historial y señales de descubrimiento;
su longitud se configura entre 1 y 30 búsquedas (10 al inicio). Los resultados
se contrastan con los bloqueos, reproducciones recientes y límites de diversidad
de artistas configurados. Las búsquedas se resuelven contra el catálogo
disponible en línea; si no hay suficientes señales o resultados, la mezcla
puede ser más corta. Las preferencias, favoritos, bloqueos, ajustes de gusto, feedback,
historial, playlists y sesión guardada se conservan por perfil en la biblioteca
local, separados de la memoria conversacional. El historial conserva hasta 100
canciones por perfil.
Las búsquedas de géneros y recomendaciones revisan varios resultados y prefieren
canciones individuales. Se descartan mixes, medleys, playlists, álbumes completos
y títulos con señales de recopilación (por ejemplo, «Vol. 1» o varias etiquetas),
aunque sean videos cortos. También se filtran títulos como «Canciones más
escuchadas» y «Las más románticas». «Mi mix» se interpreta como una cola personalizada,
no como un video largo de YouTube. Las pistas de más de diez minutos se
descartan automáticamente. Se permiten si el usuario pide una canción concreta,
un mix, medley, playlist, recopilación, álbum completo o video, o proporciona el
enlace directo; una clasificación de la IA no concede ese permiso por sí sola.
La validación también se aplica a la canción activa y a la cola al restaurar una
sesión: las pistas largas antiguas sin permiso guardado se omiten, mientras que
las excepciones explícitas se conservan por pista.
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
Las órdenes reconocidas se envían directamente al módulo de música; las frases
ambiguas continúan por el flujo de conversación habitual.

Las órdenes musicales también permiten quitar una canción de la cola, excluir
canciones, artistas o géneros durante la lista o por un periodo, bloquearlos
permanentemente, quitar favoritos y deshacer el último ajuste. Los bloqueos y
su registro se guardan por perfil en la biblioteca local y se aplican a futuras
mezclas; una petición directa de algo bloqueado requiere confirmación para
reactivarlo. «Quita la música» pausa el reproductor y no borra la cola. Las
órdenes ambiguas de quitar una canción actual solicitan confirmar si la
exclusión debe durar solo esta lista o ser permanente.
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
**Biblioteca** se seleccionan canciones favoritas o de playlists para quitarlas
o administrarlas.

Las preferencias del perfil se usan como contexto para consultas generales,
como «música para estudiar», y no alteran búsquedas de títulos o artistas
concretos. Si la IA detecta una petición genérica sin título ni artista,
como «reproduce música», se inicia una mezcla personalizada en lugar de buscar
literalmente la palabra «música». Si el perfil no tiene gustos guardados y está
habilitada la pregunta inicial, THANIA pregunta qué canción, género o artista
prefiere antes de reproducir. La primera vez que se inicia el módulo de música,
las preferencias musicales antiguas se copian una sola vez al perfil
predeterminado; los recuerdos originales se conservan. Playlists, preferencias,
favoritos, bloqueos, ajustes de gusto, feedback, historial y sesiones de
reproducción se almacenan por perfil en `~/.thania/music_library.sqlite3`. Las
playlists locales pueden guardar búsquedas o enlaces de YouTube; la importación
normal de una playlist remota crea una copia local y nunca modifica la fuente.
La importación a gustos guarda sus canciones como favoritas del perfil activo.
La migración asigna las playlists existentes al perfil predeterminado. La canción
actual, posición, cola y modo de reproducción se guardan al cerrar y se reanudan
cuando la persona vuelve a pedir música; no se inicia audio automáticamente al abrir la aplicación.
Al restaurar, el reproductor vuelve a validar la pista actual y la cola; sesiones
anteriores sin el permiso explícito guardado no reanudan contenido largo.
La sesión expira según el plazo configurable. Los perfiles se
separan dentro de la app, pero no tienen PIN ni protegen los datos frente a
otras personas con acceso a la misma cuenta de Windows.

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

THANIA no ofrece un catálogo musical con licencia, Spotify Connect ni
reproducción sin conexión. No sincroniza cuentas, biblioteca o cola entre
dispositivos. Las playlists locales permiten crear, listar, añadir, quitar y
reproducir canciones, pero no borrar una playlist completa ni reordenar sus
canciones; sí se puede reordenar la cola de reproducción.

Como referencia de alcance, Spotify ofrece [control entre dispositivos con
Connect](https://support.spotify.com/us/article/spotify-connect/),
[reproducción sin conexión](https://support.spotify.com/us/article/listen-offline/)
y [edición y recomendaciones en playlists](https://support.spotify.com/us/article/create-playlists/).
THANIA mantiene esos datos localmente y sus perfiles separan preferencias, no
son cuentas ni mecanismos de autenticación. Si se distribuye el programa, hay
que revisar las condiciones de uso y los derechos de cada fuente de audio.

## Componentes y ciclo de vida

`adapter.py` implementa el contrato del Core y delega en
`music_controller.py`, que administra los trabajadores de búsqueda y
reproducción. `desktop_player.py` contiene el tipo `Track`, la búsqueda con
yt-dlp y el trabajador que controla VLC. `music_commands/` separa los comandos
slash y el intérprete determinista de lenguaje natural; `library.py` conserva
playlists locales en `~/.thania/music_library.sqlite3`. yt-dlp y VLC se importan
o inicializan únicamente al solicitar música, y la base de playlists se abre
al usar esas operaciones. `recommendations.py` genera sugerencias locales a
partir del perfil activo, sin llamadas de red ni reproducción automática. La
búsqueda y los eventos de reproducción ocurren fuera del hilo de Tkinter. El
trabajador de VLC espera comandos sin sondeo periódico; los eventos de fin y
error se encolan para continuar la cola sin esperar al siguiente ciclo de
consulta. Core mantiene el módulo cargado mientras haya reproducción,
canciones en cola, búsquedas pendientes o una sesión activa que espera
confirmación.

Si VLC no está instalado o el stream falla, THANIA informa el error en el chat
y mantiene abierta la aplicación. La reproducción no elude restricciones del
proveedor del contenido.

Consulta [el contrato del controlador](adapter.md) y
[la estructura del paquete](package.md).
