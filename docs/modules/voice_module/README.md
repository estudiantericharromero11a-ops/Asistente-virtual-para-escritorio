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
- Identificación de hablantes mediante embeddings ECAPA-TDNN de SpeechBrain.
- Perfiles cifrados en SQLite, permisos independientes y segundo factor PIN.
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

## Identidad biométrica

El sistema usa `SpeechBrainECAPABackend` con el modelo
`speechbrain/spkrec-ecapa-voxceleb`. El modelo se carga localmente y el
embedding se compara con perfiles registrados. SpeechBrain 1.1.2 y Torch
2.16 fueron comprobados con Python 3.14 en Windows; el modelo de red puede
descargar archivos en la primera ejecución y debe conservarse en la carpeta
local de THANIA. La descarga usa `COPY_SKIP_CACHE`, porque el caché normal
de Hugging Face intenta crear enlaces simbólicos y Windows puede exigir
privilegios de desarrollador. Esta estrategia copia directamente los archivos
al modelo local sin requerir privilegios adicionales.

Cuando la identificación está activada, THANIA solo acepta voces registradas.
Las frases sin coincidencia, controles explícitos de hablantes desconocidos
y coincidencias ambiguas se descartan. El umbral predeterminado es `0.85` y
se exige además un margen de `0.05` frente al segundo perfil más parecido.
Esto reduce falsas aceptaciones, pero no elimina el riesgo de grabaciones,
clonación o audio sintético.

El registro solicita consentimiento explícito, lee cinco frases variadas,
rechaza muestras cortas, silenciosas, saturadas o inconsistentes y crea un
embedding promedio. No guarda el audio original. El propietario puede registrar
usuarios autorizados mediante su PIN; los usuarios no pueden convertirse en
propietarios pronunciando una frase.

La identificación y la transcripción son operaciones independientes sobre el
mismo audio. Una identidad desconocida no recibe permisos. Los controles
seguros como pausa, stop, siguiente y anterior siguen disponibles como
controles explícitos. Las acciones administrativas exigen el PIN del
propietario aunque la voz coincida.

La detección de ataques de presentación incluida es una protección heurística
local, no una garantía contra grabaciones, clonación o audio sintético. Para
acciones críticas se requiere un segundo factor y se recomienda confirmar
desde la interfaz.

### Alternativas evaluadas

- **SpeechBrain ECAPA-TDNN**: opción elegida por su integración local,
  compatibilidad comprobada con Python 3.14 y disponibilidad de un modelo
  especializado. Consume más memoria que una solución ONNX pura.
- **ONNX Runtime**: opción más ligera para un modelo convertido, pero requiere
  distribuir o descargar un archivo ONNX compatible y validar su licencia.
- **WeSpeaker**: alternativa especializada, pero exige revisar el formato del
  modelo, las dependencias y la licencia antes de adoptar una versión.

La precisión final depende del hardware, el ruido y las pruebas reales. No se
deben fijar umbrales de producción solo por popularidad del modelo.

## Permisos y almacenamiento

Los perfiles se guardan en `%APPDATA%\THANIA\voice_biometrics.sqlite3`.
Los embeddings se cifran con Fernet y la clave se conserva en
`%APPDATA%\THANIA\voice_biometrics.key`, separado de la base. Los nombres, permisos y calidad
son metadatos; no se almacena audio biométrico. Los eventos de seguridad
registran solo motivo y perfil, no texto de audio.

Los permisos se separan del reconocedor: música, volumen, controles, memoria
personal, administración y eliminación se pueden configurar por perfil.
El propietario conserva todas las capacidades. Los usuarios autorizados
reciben por defecto música, volumen y controles, pero no memoria personal ni
administración.

## Privacidad en Colombia

Los datos biométricos son datos personales sensibles. Para despliegues en
Colombia, el tratamiento debe cumplir la Ley 1581 de 2012, sus decretos de
reglamentación y la autorización de la persona titular. La aplicación debe
informar finalidad, almacenamiento, responsables, derechos de acceso,
rectificación y eliminación, y conservar el consentimiento. Antes de
desplegar en producción, revisa con asesoría legal la base de tratamiento,
la política de privacidad y la retención de datos. THANIA procesa localmente
y no comparte embeddings con servicios externos por defecto.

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
- El reconocimiento de voz no demuestra identidad de forma infalible.
- Las voces clonadas, grabaciones y audio sintético siguen siendo riesgos;
  el PIN y la confirmación desde interfaz son obligatorios para acciones críticas.
- Los archivos de configuración pueden incluir varias entradas y opciones de
  monitorización; no se modifica el volumen maestro ni el nivel de VLC.
- Las decisiones se registran en el log local, sin guardar texto de audio.

## Limitaciones

- Si no hay micrófono o faltan dependencias, la aplicación sigue funcionando
  normalmente y registra una advertencia.
- El dispositivo seleccionado debe admitir entrada a 16 kHz mono.
- Faster-Whisper puede aumentar el consumo de memoria al cargar el modelo.
