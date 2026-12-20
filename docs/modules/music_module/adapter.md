# Adaptador de música

`adapter.py` expone `MusicModule`, el adaptador concreto registrado en Core con
el identificador lógico `musica`. Este delega el ciclo de vida y las
solicitudes a `ThaniaMusicController`; el controlador coordina las búsquedas y
la cola, y `desktop_player.py` resuelve y reproduce los streams mediante
yt-dlp y VLC. Así, Core trabaja con el adaptador de módulo y no con el
controlador interno.

## Acciones

| Acción | Entrada | Resultado |
| --- | --- | --- |
| `play`, `enqueue`, `queue` | `payload["source"]` o `payload["query"]`: canción, enlace o playlist; opcionales `use_preferences`, `artist`, `interrupt_current` y `allow_longform`: booleanos | Busca resultados; una interrupción de pista única conserva y retoma la canción actual sin modificar la cola; `artist=True` busca entre 3 y 4 pistas por defecto, dentro del mínimo y máximo configurados |
| `play_personalized` | Sin campos | Construye una mezcla del perfil; si no hay gustos guardados y está activada la pregunta inicial, pide una canción, género o artista antes de reproducir |
| `queue_list` | Sin campos | Muestra los elementos pendientes |
| `skip` | Sin campos | Salta la reproducción actual y continúa con la cola |
| `previous` | Sin campos | Reproduce la canción anterior del historial |
| `replay` | Sin campos | Reproduce de nuevo la última canción que terminó |
| `repeat` | `payload["enabled"]`: booleano | Activa o desactiva el bucle de la canción actual |
| `repeat_mode` | `payload["mode"]`: `off`, `track` o `playlist` | Configura la repetición |
| `shuffle` | `payload["enabled"]`: booleano | Mezcla las canciones pendientes o deja de mezclarlas, conservando el orden actual |
| `playlist_create` | `payload["name"]`: nombre local | Crea una playlist local |
| `playlist_list` | Sin campos | Lista playlists locales y cantidad de canciones |
| `playlist_show` | `payload["name"]`: opcional | Muestra las canciones de una playlist; si se omite y solo hay una, la elige; con varias solicita el nombre |
| `playlist_add` | `payload["name"]`, `payload["query"]` | Guarda una búsqueda en una playlist local |
| `playlist_import` | `payload["source"]`: URL de playlist de YouTube | Importa en segundo plano las entradas accesibles con metadatos a una playlist local llamada como la playlist remota, sin reproducirlas |
| `playlist_remove` | `payload["name"]`, `payload["query"]` | Quita una coincidencia inequívoca de una playlist local |
| `playlist_play` | `payload["name"]`, opcional `payload["shuffle"]` | Encola las búsquedas guardadas |
| `profile_list`, `profile_current` | Sin campos | Lista perfiles o muestra el activo |
| `profile_create` | `payload["name"]` | Crea un perfil local |
| `profile_use` | `payload["name"]` | Selecciona un perfil; falla si hay reproducción, cola, búsqueda o importación activa |
| `profile_delete` | `payload["name"]` | Elimina el perfil y sus datos asociados en cascada; si era el activo, activa otro perfil. Rechaza eliminar el último perfil o el perfil activo durante reproducción/trabajos |
| `preference_set` | `payload["category"]`: `artist`, `genre` o `style`; `payload["value"]` | Guarda una preferencia para el perfil activo |
| `preferences_list` | Sin campos | Resume en lenguaje natural las preferencias del perfil activo y reconoce si aún no hay datos |
| `preference_remove` | `payload["category"]`, `payload["value"]` | Elimina una preferencia del perfil |
| `favorite_toggle` | Sin campos | Alterna la canción actual en los favoritos del perfil |
| `favorite_list` | Sin campos | Lista las canciones favoritas |
| `favorite_remove` | `payload["query"]` | Elimina una coincidencia inequívoca de favoritos |
| `taste_adjust` | Ajuste con `action`, `entity_type`, `reference`, `value`, `scope` y `phrase`; `duration_hours`, `position` y `ask_scope` son opcionales | Quita, bloquea, desbloquea o restaura un objetivo musical; los cambios se registran por perfil |
| `taste_confirmation` | `payload["response"]`: `yes` o `no` | Resuelve una confirmación pendiente de alcance o de reactivación |
| `music_feedback_reply` | `payload["response"]`: `like`, `like_strong`, `dislike` o `neutral` | Guarda la respuesta a una pregunta de gustos pendiente |
| `history_list` | Opcional `payload["limit"]`: entero de 1 a 100 | Muestra reproducciones recientes del perfil |
| `recommendations_list` | Sin campos | Genera hasta cinco sugerencias del perfil activo, sin reproducir automáticamente |
| `session_start` | Opcionales `payload["source"]`, `payload["duration_minutes"]` y `payload["auto_stop"]` | Inicia una sesión desde esa búsqueda o las sugerencias del perfil activo; duración predeterminada de 30 minutos, configurable entre 5 y 240 en Ajustes. Una duración enviada en la solicitud admite 1–720 minutos. Con `auto_stop=True`, finaliza al vencer; si no, pide confirmación para continuar |
| `session_continue` | Sin campos | Reinicia el límite configurado tras confirmación y conserva la deduplicación de la sesión |
| `session_status` | Sin campos | Indica si la sesión está activa, vencida y esperando confirmación, o detenida |
| `session_stop` | Sin campos | Detiene la generación automática, invalida búsquedas pendientes y pausa la reproducción conservando la canción y la cola ya cargada |
| `seek` | `payload["position"]`: tiempo en segundos | Mueve la reproducción a esa posición |
| `pause` | Sin campos | Pausa el audio activo |
| `resume` | Sin campos | Reanuda el audio pausado o, si no hay pista ni búsquedas pendientes, inicia una mezcla personalizada |
| `stop` | Sin campos | Pausa el audio y conserva la canción y la cola |
| `volume` | `payload["level"]`: entero entre 0 y 100 | Cambia el volumen |

`media_control()` acepta `pause`, `resume` o `stop`. Las búsquedas ocurren en
un trabajador; los controles de VLC se serializan en otro. Los errores de
búsqueda o reproducción se registran y notifican mediante el callback de
estado, sin cerrar la aplicación.
`allow_longform=True` permite pistas de más de diez minutos y formatos
colectivos cuando el usuario pide una canción concreta, solicita ese formato o
proporciona su enlace directo. Ese permiso se conserva por pista en la sesión
guardada; las pistas largas de sesiones antiguas, sin permiso registrado, se
omiten al restaurar la canción activa o la cola. Las frases de silencio pausan
el reproductor activo sin alterar la cola.

Las búsquedas de sesión llevan un identificador hasta el actor de VLC, que
rechaza resultados tardíos después de cancelar o vencer la sesión. Al vencer el
límite sin `auto_stop`, el reproductor pausa la canción y conserva la cola
mientras espera confirmación; con `auto_stop=True`, la pausa es automática y la
sesión finaliza.

La cola vive en memoria y se guarda como parte de la sesión al cerrar.
Perfiles, playlists locales, preferencias, favoritos, bloqueos, ajustes de
gusto, feedback, historial y sesiones se conservan en
`~/.thania/music_library.sqlite3`, separados por perfil. La base anterior de
playlists se migra al perfil `Predeterminado`; las preferencias de memoria se
copian una vez sin borrar los recuerdos originales. Las playlists locales
guardan búsquedas o enlaces de YouTube que se
vuelven a resolver al reproducirlas. Una importación de YouTube crea una copia
local asociada al perfil activo; no modifica la playlist remota ni inicia
reproducción. Las playlists remotas de YouTube y Spotify son de solo lectura.
Los perfiles no tienen PIN ni son una barrera de seguridad
del sistema operativo. Las recomendaciones usan heurísticas locales sobre
preferencias explícitas, favoritos, feedback, bloqueos e historial del perfil
activo; las reproducciones completadas y los saltos influyen en la puntuación.
No consultan otros perfiles ni servicios externos. La resolución de búsquedas
sí requiere conexión a Internet.

Las URLs de YouTube se delegan a `yt-dlp`. Las URLs públicas de Spotify se
resuelven mediante oEmbed o el reproductor embebido; sus metadatos se convierten
en búsquedas independientes de YouTube antes de enviarlas a VLC. No se reproduce
desde Spotify ni se garantiza que la coincidencia sea la misma versión. Las
playlists locales no tienen actualmente operaciones para borrar la playlist
completa o reordenar sus entradas; esas operaciones sí existen para la cola.

## Dependencias

Se requiere conexión a Internet, `yt-dlp`, `python-vlc` y VLC Media Player
instalado en el sistema. No se usa una clave de API ni un navegador externo.
