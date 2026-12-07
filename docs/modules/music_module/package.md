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
favoritos e historial en SQLite; conserva los datos separados por perfil y
migra las playlists antiguas al perfil predeterminado.
`recommendations.py` deriva sugerencias reproducibles únicamente de las
preferencias, favoritos e historial del perfil activo, sin llamadas externas.
`session_manager.py` controla sesiones con un máximo de 30 minutos, confirmación
para continuar y deduplicación de pistas entre periodos; el controlador invalida
las búsquedas de sesión vencidas antes de que puedan llegar a VLC.

El paquete no abre una ventana propia. Los avisos y controles se integran en la
interfaz de chat de THANIA. La base local se crea bajo `~/.thania`; los perfiles
son separadores de datos y no mecanismos de autenticación.

Consulta [el contrato del controlador](adapter.md).
