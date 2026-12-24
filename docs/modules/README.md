# Módulos funcionales

Estas páginas documentan los módulos de IA, memoria, música, voz e interfaz.

- [IA_module](IA_module/README.md): adaptador, contexto, clasificación de
  intención, Ollama, personalidad, memoria recuperada y política de respuesta.
- [memory_module](memory_module/README.md): recuerdos explícitos y búsqueda
  semántica local con SQLite y Ollama.
- [music_module](music_module/README.md): búsqueda musical en línea,
  reproducción local por streaming y biblioteca separada por perfiles.
- [voice_module](voice_module/README.md): activación por nombre, VAD local,
  filtrado de loopback, transcripción y configuración de entrada de voz.
- [interface](interface/README.md): chat, temas, ajustes, reproductor compacto
  y configuración de voz.
- [Interfaz](interface/README.md): preferencias visuales y personalización de
  tema, colores, tipografía y selección local de modelos Ollama.
- [Preferencias de modelos](../../modules/model_settings.py): catálogo local,
  persistencia y selección de modelos por función; `requests` se carga solo al
  consultar Ollama.
- [Lanzador principal](../main.md): integración y flujo de la aplicación.

## Alcance vigente

- Los chats se guardan localmente y pueden abrirse/eliminarse desde la interfaz.
- Voz usa Faster-Whisper, varias entradas físicas, apodos, VAD, anti-eco,
  supresión de ruido y monitorización de voz a tiempo real.
- Música usa yt-dlp/VLC, perfiles, cola, biblioteca, sesiones y reproductor
  compacto; una petición individual conserva las canciones pendientes.
- Interfaz aplica paletas, tipografía y geometrías persistentes.
