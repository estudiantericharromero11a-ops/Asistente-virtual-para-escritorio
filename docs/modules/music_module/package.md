# Paquete `modules/music_module`

El paquete no inicia reproductores ni mantiene estado global. La integración
del Core vive en `music_controller.py`. El reproductor de YouTube está
organizado en `youtube_player/`: `player.py` coordina búsqueda y reproducción,
`_webview.py` contiene el estado HTTP y la interfaz, y `_models.py` define los
elementos de la cola.

La API pública de `youtube_player` se carga al solicitar `YouTubePlayer`; el
controlador importa esa clase al crear el reproductor, no al iniciar la
aplicación. Los comandos rápidos están en `music_commands/`, separados entre
`parser.py` y `models.py`; la aplicación carga el parser solo para mensajes que
empiezan por `/`.

Consulta [el contrato del controlador](adapter.md).
