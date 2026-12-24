# Módulo de voz

El módulo de voz permite activar THANIA con el nombre «Thania» y procesar
órdenes sin depender del foco de la ventana. Solo se inicia si la escucha está
activada en **Ajustes de voz**.

## Requisitos

- Windows con un dispositivo de entrada disponible.
- `faster-whisper`, `sounddevice`, `numpy` y, opcionalmente, `pyttsx3`.
- El modelo local se carga perezosamente y no requiere una API externa.
- La implementación actual usa el modelo Faster-Whisper `tiny` para reducir
  carga y latencia; la precisión puede variar por ruido y dispositivo.
- Faster-Whisper se usa para español, inglés y modo combinado.
- Se pueden seleccionar varias entradas de audio y una entrada principal.
- Hay VAD local configurable, supresión de ruido y **Monitorear voz a tiempo
  real** con volumen independiente.
- Las entradas de loopback o mezcla del sistema se excluyen antes de abrir el
  micrófono; solo se permiten entradas físicas reales.
- Se pueden registrar apodos además de `Thania`; apodos ambiguos se rechazan.

Instalación:

```powershell
python -m pip install -r requirements.txt
```

## Uso

Di una variante reconocida del nombre y después la orden:

```text
Thania, volumen al treinta
Thania, abre los ajustes de música
Thania, abre la cola de canciones
Thania, play Blinding Lights
```

Las órdenes se reconocen solo después de «Thania». Las frases sin activación se
ignoran. Las acciones destructivas, como vaciar la cola, requieren «sí» o «no»
explícito dentro de 15 segundos.

El detector usa Faster-Whisper/Silero VAD antes de transcribir. Cuando hay
música activa, eleva el umbral y descarta eco coincidente con título o artista.
Los controles explícitos como «Thania pausa» y «stop» siguen pasando. Los
motivos de descarte se registran localmente como `loopback`, `no-voz/VAD` o
`eco de reproducción`.

## Configuración

**Ajustes de voz** permite actualizar el catálogo de dispositivos, seleccionar
varias entradas activas y una entrada principal, activar la escucha y TTS,
elegir español, inglés, detección automática o el modo combinado
**Español + English (mezclado)**, añadir apodos separados por comas, activar
supresión de ruido con una intensidad configurable y activar **Monitorear voz
a tiempo real** con un volumen propio. El modo combinado deja que Whisper detecte el
idioma y reconoce órdenes como «sube volume al thirty» o
«play canción Shape of You». Las órdenes claras usan el parser local directo;
Ollama queda fuera de la ruta rápida. La prueba de micrófono usa las entradas
seleccionadas y puede reproducirlas localmente si el monitor está activado.
Los valores se guardan sin cifrado en
`%USERPROFILE%\.thania\THANIA\voice.json` o en
`%USERPROFILE%\.thania\voice.json` si no existe APPDATA.

## Privacidad y audio

- El audio se procesa en memoria.
- No se escribe audio grabado en disco.
- El reconocimiento local no envía el audio a un servicio externo.
- El volumen de VLC no controla el mezclador maestro ni el nivel del micrófono.
- El reconocimiento usa 16 kHz mono, VAD local, normalización por pico y
  umbral adaptativo.
- Las entradas loopback se rechazan antes de iniciar el stream.
- El anti-eco consulta el estado del reproductor sin iniciar música al abrir
  THANIA.
- Los archivos de configuración pueden incluir varias entradas y opciones de
  monitorización; no se modifica el volumen maestro ni el nivel de VLC.
- Las decisiones se registran en el log local, sin guardar texto de audio.

## Limitaciones

- Si no hay micrófono o faltan dependencias, la aplicación sigue funcionando
  normalmente y registra una advertencia.
- El dispositivo seleccionado debe admitir entrada a 16 kHz mono.
- Faster-Whisper puede aumentar el consumo de memoria al cargar el modelo.
