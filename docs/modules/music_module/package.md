# Paquete `modules/music_module`

`adapter.py` implementa el contrato del Core y delega en `music_controller.py`,
que administra los trabajadores de búsqueda y reproducción.
`desktop_player.py` contiene el modelo `Track`, la integración diferida de
yt-dlp y el controlador VLC.
El controlador serializa las operaciones de VLC en un trabajador que espera
comandos y recibe los eventos de fin/error en esa misma cola, sin sondeo
periódico mientras está inactivo.
`music_commands/` separa modelos, comandos slash e interpretación directa de
lenguaje natural. `library.py` persiste perfiles, playlists, preferencias,
favoritos, bloqueos, ajustes de gusto, feedback, historial y sesiones de
reproducción en SQLite. Los datos se separan por perfil, las eliminaciones de
perfil borran sus datos asociados y las playlists antiguas se migran al perfil
predeterminado.
`recommendations.py` produce sugerencias con heurísticas locales a partir de
preferencias, favoritos, feedback, bloqueos e historial del perfil activo; no
consulta otros perfiles ni servicios externos.
`session_manager.py` controla sesiones con duración configurable (30 minutos
por defecto), confirmación para continuar y deduplicación de pistas; el
controlador invalida las búsquedas de sesión vencidas antes de que lleguen a
VLC.

El paquete musical no construye widgets: los avisos y controles se integran en
la interfaz de THANIA, que también aloja el panel de Ajustes de música y el
reproductor compacto flotante. La base local se crea bajo `~/.thania`; los
perfiles son separadores de datos, no mecanismos de autenticación. La búsqueda
y reproducción de streams requiere Internet, yt-dlp y VLC; las URLs de Spotify
solo aportan metadatos para buscar coincidencias en YouTube.

Consulta [el contrato del controlador](adapter.md).
