# `modules/music_module/music_controller.py` — `ThaniaMusicController`

`ThaniaMusicController` implementa el contrato del Core con el identificador
`musica`. `adapter.py` exporta `MusicModule` como alias público de la clase.
`YouTubePlayer` busca canciones con YouTube Data API v3 y muestra el iframe
oficial en una ventana compacta de WebView.

## Ciclo de vida y concurrencia

El Core llama `start()` antes de despachar solicitudes. El WebView se crea de
forma diferida al procesar la primera búsqueda. `stop()` cierra el reproductor
y libera sus recursos.

`play_youtube` consulta hasta cinco resultados de YouTube Data API v3 y prueba
el siguiente si el iframe rechaza uno; reemplaza la cola pendiente. `enqueue_youtube`
resuelve búsquedas, videos o playlists en segundo plano. Los elementos de una
playlist se añaden en orden y la reproducción avanza al terminar el video
actual. Algunos videos solo permiten reproducción en youtube.com; en ese modo
el usuario debe usar `skip` porque esa página no informa cuándo termina.
La búsqueda y apertura de resultados ocurren en hilos daemon y no bloquean el
chat. Los errores de fondo se registran y notifican mediante el callback de
estado.

## Acciones

| Acción | Entrada | Resultado |
| --- | --- | --- |
| `play_youtube` | `payload["query"]`: texto, URL o playlist | Reproducción inmediata y reemplazo de la cola |
| `enqueue_youtube` | `payload["source"]`: texto, URL o playlist; opcional `use_preferences`: booleano | Añade contenido al final; inicia si el reproductor está inactivo |
| `queue_list` | Sin campos | Muestra los elementos pendientes |
| `skip` | Sin campos | Salta la reproducción y continúa con la cola |
| `search_youtube` | `payload["query"]`: título y/o artista | Abre resultados de búsqueda |
| `pause` | Sin campos | Pausa el video activo |
| `resume` | Sin campos | Reanuda el video activo |
| `stop` | Sin campos | Detiene el video activo |
| `volume` | `payload["level"]`: entero entre 0 y 100 | Cambia el volumen |
| `duck` | `payload["enabled"]`: booleano | Atenúa al 20% o restaura el volumen previo |

`pause()`, `resume()`, `stop_playback()`, `set_volume()` y `duck_audio()` son
los métodos públicos de control. `media_control()` acepta `pause`, `resume` o
`stop`. La cola activa solo vive en memoria. Las preferencias explícitas se
guardan aparte usando el módulo de memoria y se aplican únicamente a búsquedas
generales de música.

## Requisitos

Para YouTube se necesita `pywebview`, Microsoft Edge WebView2 Runtime,
conexión a internet y la variable de entorno `YOUTUBE_API_KEY` con acceso a
YouTube Data API v3. La búsqueda usa la API oficial y la reproducción utiliza
el iframe oficial, sin descargar el stream.
