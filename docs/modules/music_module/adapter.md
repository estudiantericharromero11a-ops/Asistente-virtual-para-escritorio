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
| `play`, `enqueue`, `queue` | `payload["source"]` o `payload["query"]`: canción, enlace o playlist; opcionales `use_preferences` y `artist`: booleanos | Busca y añade resultados; `artist=True` limita la búsqueda a 10 pistas |
| `queue_list` | Sin campos | Muestra los elementos pendientes |
| `skip` | Sin campos | Salta la reproducción actual y continúa con la cola |
| `previous` | Sin campos | Reproduce la canción anterior del historial |
| `replay` | Sin campos | Reproduce de nuevo la última canción que terminó |
| `repeat` | `payload["enabled"]`: booleano | Activa o desactiva el bucle de la canción actual |
| `repeat_mode` | `payload["mode"]`: `off`, `track` o `playlist` | Configura la repetición |
| `shuffle` | `payload["enabled"]`: booleano | Mezcla las canciones pendientes o deja de mezclarlas, conservando el orden actual |
| `playlist_create` | `payload["name"]`: nombre local | Crea una playlist local |
| `playlist_list` | Sin campos | Lista playlists locales y cantidad de canciones |
| `playlist_add` | `payload["name"]`, `payload["query"]` | Guarda una búsqueda en una playlist local |
| `playlist_import` | `payload["source"]`: URL de playlist de YouTube | Importa en segundo plano todas las canciones a una playlist local llamada como la playlist remota, sin reproducirlas |
| `playlist_remove` | `payload["name"]`, `payload["query"]` | Quita una coincidencia inequívoca de una playlist local |
| `playlist_play` | `payload["name"]`, opcional `payload["shuffle"]` | Encola las búsquedas guardadas |
| `profile_list`, `profile_current` | Sin campos | Lista perfiles o muestra el activo |
| `profile_create` | `payload["name"]` | Crea un perfil local |
| `profile_use` | `payload["name"]` | Selecciona un perfil; falla si hay reproducción, cola, búsqueda o importación activa |
| `preference_set` | `payload["category"]`: `artist`, `genre` o `style`; `payload["value"]` | Guarda una preferencia para el perfil activo |
| `preferences_list` | Sin campos | Lista las preferencias del perfil |
| `preference_remove` | `payload["category"]`, `payload["value"]` | Elimina una preferencia del perfil |
| `favorite_toggle` | Sin campos | Alterna la canción actual en los favoritos del perfil |
| `favorite_list` | Sin campos | Lista las canciones favoritas |
| `favorite_remove` | `payload["query"]` | Elimina una coincidencia inequívoca de favoritos |
| `taste_adjust` | Ajuste con `action`, `entity_type`, `reference`, `value`, `scope` y `phrase`; `duration_hours`, `position` y `ask_scope` son opcionales | Quita, bloquea, desbloquea o restaura un objetivo musical; los cambios se registran por perfil |
| `taste_confirmation` | `payload["response"]`: `yes` o `no` | Resuelve una confirmación pendiente de alcance o de reactivación |
| `music_feedback_reply` | `payload["response"]`: `like`, `like_strong`, `dislike` o `neutral` | Guarda la respuesta a una pregunta de gustos pendiente |
| `history_list` | Opcional `payload["limit"]`: entero de 1 a 100 | Muestra reproducciones recientes del perfil |
| `recommendations_list` | Sin campos | Genera hasta cinco sugerencias del perfil activo, sin reproducir automáticamente |
| `session_start` | Opcional `payload["source"]`: búsqueda de música | Inicia hasta 30 minutos de reproducción desde esa búsqueda o las sugerencias del perfil activo |
| `session_continue` | Sin campos | Reinicia el límite de 30 minutos tras confirmación y conserva la deduplicación de la sesión |
| `session_status` | Sin campos | Indica si la sesión está activa, vencida y esperando confirmación, o detenida |
| `session_stop` | Sin campos | Detiene la sesión y descarta sus búsquedas y cola |
| `seek` | `payload["position"]`: tiempo en segundos | Mueve la reproducción a esa posición |
| `pause` | Sin campos | Pausa el audio activo |
| `resume` | Sin campos | Reanuda el audio pausado |
| `stop` | Sin campos | Detiene el audio y descarta las canciones y búsquedas pendientes |
| `volume` | `payload["level"]`: entero entre 0 y 100 | Cambia el volumen |

`media_control()` acepta `pause`, `resume` o `stop`. Las búsquedas ocurren en
un trabajador; los controles de VLC se serializan en otro. Los errores de
búsqueda o reproducción se registran y notifican mediante el callback de
estado, sin cerrar la aplicación.

Las búsquedas de sesión llevan un identificador hasta el actor de VLC, que
rechaza resultados tardíos después de cancelar o vencer la sesión. Al vencer el
límite, el reproductor se detiene y espera la orden explícita de continuación.

La cola vive en memoria. Perfiles, playlists locales, preferencias, favoritos
e historial se conservan en `~/.thania/music_library.sqlite3`, separados por
perfil. La base anterior de playlists se migra al perfil `Predeterminado`, y
las preferencias de memoria se copian una vez sin borrar los recuerdos
originales. Las playlists locales guardan búsquedas o enlaces de YouTube que se
vuelven a resolver al reproducirlas. Una importación de YouTube crea una copia
local asociada al perfil activo; no modifica la playlist remota ni inicia
reproducción. Las playlists remotas de YouTube y Spotify son de solo lectura.
Los perfiles no tienen PIN ni son una barrera de seguridad
del sistema operativo. Las recomendaciones combinan preferencias explícitas,
favoritos y reproducciones completadas del perfil activo; los saltos tempranos
reducen la puntuación. No consultan otros perfiles ni servicios externos.

Las URLs de YouTube se delegan a `yt-dlp`. Las URLs públicas de Spotify se
resuelven mediante oEmbed o el reproductor embebido, y sus canciones se buscan
como pistas independientes en YouTube antes de enviarlas a VLC.

## Dependencias

Se requiere conexión a Internet, `yt-dlp`, `python-vlc` y VLC Media Player
instalado en el sistema. No se usa una clave de API ni un navegador externo.
