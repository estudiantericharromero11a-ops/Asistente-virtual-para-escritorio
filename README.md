# THANIA

**THANIA** es un asistente personal local con interfaz gráfica, conversación
con inteligencia artificial y capacidades multimedia. Está construido en
Python y busca que el usuario pueda conversar con un modelo ejecutado en su
propio equipo, sin depender de una API de IA externa.

El proyecto se encuentra en una fase activa de MVP avanzado. Los módulos de
chat, memoria, música, voz e interfaz están integrados; las capacidades siguen
en evolución y pueden requerir Ollama, VLC, Internet y permisos de audio.

## Estado del proyecto

**Fase actual: MVP funcional / prototipo avanzado.**

Actualmente disponible:

- Chat local mediante Ollama.
- Ollama se inicia al abrir THANIA y permanece activo durante la sesión.
- Modelos de conversación, clasificación y embeddings seleccionables desde la
  interfaz entre los modelos instalados localmente en Ollama.
- Respuestas por streaming en la interfaz.
- Conversaciones persistentes localmente en SQLite, con historial, apertura,
  selección y eliminación desde la interfaz.
- Personalidad automática y estilos configurables.
- Ajuste automático de la extensión de las respuestas.
- Nuevas conversaciones y cancelación de la generación.
- Copiado del historial al portapapeles.
- Ventanas redimensionables con tamaño y posición recordados por ventana.
- Búsqueda y reproducción de música por streaming con yt-dlp y VLC, con cola,
  controles, perfiles y ajustes musicales.
- Favoritos, preferencias, feedback e historial musical persistentes y
  separados por perfil.
- Importación de playlists como gustos de un perfil sin reproducir ni encolar
  sus canciones.
- Recuerdos personales guardados localmente y recuperados por similitud.
- Arquitectura modular coordinada por un Core central.
- Registro de actividad y etapas del proceso en consola.
- Entrada de voz local activada por «Thania», con ajustes de micrófono,
  idioma, TTS, VAD y monitorización de voz a tiempo real.
- Identificación local de hablantes con perfiles biométricos cifrados,
  permisos por usuario y segundo factor para acciones críticas.

Capacidades mostradas en la interfaz pero todavía no implementadas:

- Biblioteca general de conversaciones.
- Adjuntar archivos.
- Configuración de parámetros de generación del modelo.
- Documentos y métricas.

> Ollama debe tener disponible el modelo conversacional; la memoria semántica
> requiere además el modelo de embeddings.

## Características

### Conversación

THANIA mantiene el contexto de cada conversación y genera respuestas en
español. Selecciona el tono según el mensaje y puede cambiar entre estilos
como cálido, feliz, empático, formal, sereno, neutral o curioso.

También permite control directo de la generación:

- Botón **Stop** para detener una respuesta.
- Comandos como `silencio`, `detente`, `cállate` o `stop`.
- Comando `/persona` para consultar o cambiar el estilo conversacional.

### Interfaz adaptable

El chat se abre inicialmente en 900 × 560 píxeles. Las ventanas guardan su
tamaño y posición de forma independiente; **Restablecer ventanas**, en Ajustes
de interfaz, devuelve los valores predeterminados. El panel de Ajustes de
interfaz reorganiza sus secciones al estrechar la ventana y permite desplazarse
por el contenido. Las pestañas de Ajustes de música también tienen
desplazamiento y la ventana mantiene un tamaño mínimo de 720 × 600 para que sus
controles sigan accesibles.

### Memoria personal

THANIA puede guardar recuerdos que indiques explícitamente, buscarlos por
significado y añadir los más relevantes al contexto de una respuesta. Los
recuerdos se guardan en `%USERPROFILE%\.thania\memory.sqlite3`; no se suben a
un servicio externo. El archivo SQLite no está cifrado: no guardes contraseñas
ni datos altamente sensibles. Las conversaciones se conservan localmente en
SQLite y pueden abrirse o eliminarse desde la barra lateral.

```text
/memoria recordar Prefiero respuestas breves y directas.
/memoria buscar ¿Qué estilo de respuesta prefiero?
/memoria listar
/memoria borrar 1
```

La búsqueda semántica utiliza Ollama y un modelo de embeddings local. El
predeterminado es `embeddinggemma`; puedes instalarlo con
`ollama pull embeddinggemma` y seleccionarlo en **Modelos de IA**. Si cambias
el modelo, los vectores que falten se generan al buscar por primera vez después
de reiniciar; `/memoria reindexar` permite regenerarlos manualmente. El selector
comprueba la capacidad de embeddings de Ollama, pero no estima el ajuste en RAM
o VRAM.

### Música

THANIA integra la reproducción en la aplicación de escritorio: yt-dlp busca o
resuelve canciones y VLC reproduce sus streams sin descargar el audio a disco.
Se necesita conexión a Internet, `yt-dlp`, `python-vlc` y VLC Media Player de
escritorio instalado en el equipo; `python-vlc` por sí solo no incluye
`libvlc.dll`. En Windows, instala VLC con la misma arquitectura que Python
(normalmente 64 bits). No se necesita una clave de API ni Google Chrome.
Las funciones musicales aceptan instrucciones en lenguaje natural; para
paráfrasis y errores de escritura, el modelo local las traduce a comandos
musicales admitidos.

Las órdenes reconocidas, como «pon música», «pon salsa» o «reproduce [título]»,
se procesan en el módulo musical en vez de enviarse al chat general. La mezcla
personalizada usa los gustos y el historial del perfil activo, evita señales
negativas y recientes según los ajustes, y puede diversificar artistas. Las
recopilaciones largas identificadas como mix, medley o compilación se omiten en
búsquedas normales; para escucharlas hay que pedirlas explícitamente. También
puedes dar instrucciones como «no recomiendes esta canción» o «no pongas más a
[artista]» para ajustar lo que se recomienda.

Una petición individual como «reproduce to sweet» sustituye la pista actual,
pero conserva la cola y la playlist activa. Si la canción ya estaba pendiente,
se mueve al actual sin duplicarla. Al terminar, continúa con la siguiente
canción pendiente. Limpiar la cola o iniciar una playlist completa son acciones
separadas y solo se ejecutan cuando se solicitan explícitamente.

Desde la barra lateral, **Ajustes de música** —debajo de **Ajustes de
interfaz**— abre el panel de reproducción, cola e historial, perfiles,
preferencias, sesiones y biblioteca musical. El botón del reproductor en ese
panel alterna entre abrir y cerrar el reproductor flotante compacto, que ofrece
controles, progreso, volumen, favorito y perfil activo. Su tamaño se adapta a
la tipografía seleccionada y al título y perfil actuales para mantener visibles
sus controles.

Los perfiles musicales son locales y separados: cada uno tiene sus propios
favoritos, preferencias, feedback, bloqueos e historial. El historial conserva
hasta 100 canciones por perfil. Puedes importar una playlist de YouTube como
favoritos de cualquier perfil existente; esto guarda sus metadatos y no
reproduce ni agrega canciones a la cola. También puedes consultar las canciones
guardadas de un perfil sin activarlo. La canción actual, su posición, la cola y
el modo de reproducción se guardan al cerrar; el audio no se inicia
automáticamente al abrir la aplicación, y la sesión se restaura al pedir música.
Pregunta «háblame un poco de mis gustos musicales» para recibir un resumen
conversacional de los artistas, géneros y estilos registrados en el perfil
activo. Si falta información, THANIA lo indica en vez de inventar preferencias.

Se aceptan URLs públicas de YouTube y Spotify. Las playlists de YouTube se
pueden importar como playlists locales o como gustos de un perfil. Para Spotify
se leen metadatos públicos y cada título se resuelve como búsqueda de YouTube;
no se reproduce directamente el catálogo protegido de Spotify. Consulta la
[guía del módulo de música](docs/modules/music_module/README.md) para los
comandos, las reglas y las limitaciones detalladas.

### Voz

THANIA puede escuchar órdenes por micrófono desde **Ajustes de voz**. Puedes
elegir varias entradas, una entrada principal, apodos de activación, español,
inglés o el modo combinado **Español + English (mezclado)**. La escucha está
desactivada por defecto y solo acepta frases que pasan la activación por nombre
o apodo. Faster-Whisper procesa el reconocimiento localmente a 16 kHz mono;
el audio no se guarda en disco ni se envía a una API externa.
También incluye VAD local, supresión configurable de ruido, exclusión de
entradas loopback/sistema, prueba de micrófono y **Monitorear voz a tiempo
real** con volumen independiente. Cuando hay música activa, aumenta el umbral
de voz y descarta eco coincidente con título o artista, salvo controles
explícitos como «Thania pausa» o «stop».

La identificación biométrica está desactivada hasta que el propietario
registre explícitamente su voz. SpeechBrain ECAPA genera embeddings locales;
no se conservan grabaciones originales. Los perfiles se cifran en SQLite y
los permisos se aplican por separado. Una coincidencia de voz no autoriza
acciones administrativas: esas acciones exigen el PIN del propietario.

Ejemplos:

```text
Thania, volumen al treinta
Thania, abre los ajustes de música
Thania, abre la cola de canciones
Thania, play Blinding Lights
```

Las acciones destructivas siempre requieren confirmación explícita por voz.
Consulta la [guía del módulo de voz](docs/modules/voice_module/README.md).

### Arquitectura modular

La aplicación separa la interfaz, la inteligencia artificial, la reproducción
multimedia y la coordinación mediante contratos comunes.

```text
main.py
  |-> application/
       |-> bootstrap.py
       |-> chat_router.py
       |-> module_factories.py
  |-> Core
       |-> módulos funcionales bajo demanda
  |-> Interfaz Tkinter
```

`main.py` solo delega el arranque a `application.bootstrap`; el enrutamiento del
chat y las fábricas de módulos viven en archivos separados. El Core registra
fábricas y crea/inicia cada módulo únicamente al recibir su primera solicitud.
Tras dos minutos sin solicitudes activas, descarga el módulo; la música se
mantiene mientras haya reproducción o elementos en cola. Ollama se inicia en
segundo plano al abrir la interfaz y permanece activo durante la sesión. Al
descargar IA, el contexto conversacional se conserva y Ollama sigue activo;
al cerrar THANIA, solo se detiene el servidor si lo inició la aplicación.

## Tecnologías

- Python
- Tkinter
- yt-dlp y python-vlc para la reproducción musical
- Ollama con modelos locales seleccionables desde la interfaz
- Modelo de embeddings local (memoria semántica, opcional)
- `requests` para comprobar el servidor local
- Faster-Whisper y sounddevice para reconocimiento de voz local
- pyttsx3 opcional para lectura de respuestas

## Requisitos

- Windows recomendado para la configuración y scripts incluidos.
- Python 3.10 o superior.
- Ollama instalado y disponible desde la terminal.
- Conexión a Internet para obtener o actualizar el modelo.

## Instalación

Clona el repositorio y entra en la carpeta del proyecto:

```powershell
git clone <URL_DEL_REPOSITORIO>
cd Thania
```

Crea y activa un entorno virtual:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Instala las dependencias:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Usa el mismo comando `python` para instalar las dependencias y ejecutar
THANIA; así `requests` queda instalado en el entorno correcto.

Instala el modelo predeterminado de conversación en Ollama:

```powershell
ollama pull gemma3:270m
ollama pull embeddinggemma
```

`embeddinggemma` solo se necesita para usar la memoria semántica y requiere
Ollama 0.11.10 o superior; puedes instalarlo más adelante. En la aplicación,
abre **Modelos de IA** para instalar modelos y elegir uno para conversación,
clasificación o embeddings. También puedes ajustar temperatura, contexto y
longitud máxima de las respuestas. Los cambios se guardan en
`%USERPROFILE%\.thania\models.json` y se aplican sin reiniciar; el modelo nuevo
se carga al enviar el siguiente mensaje. Los embeddings semánticos funcionan
con modelos locales que Ollama anuncie con capacidad `embedding`; no se limitan
a la familia Gemma. Si el modelo de conversación guardado ya no está instalado,
THANIA usa otro modelo compatible disponible solo para esa sesión.
Verifica que
Ollama pueda iniciar el servidor:

```powershell
ollama serve
```

THANIA también intenta iniciar el servidor local automáticamente si no está
activo. Si Ollama ya está ejecutándose, la aplicación lo reutiliza. El modelo
de embeddings es opcional para el arranque y se carga al guardar o recuperar
recuerdos.

## Ejecución

Desde la raíz del proyecto, con el entorno virtual activo:

```powershell
python main.py
```

La ventana de chat aparece de inmediato mientras THANIA inicia Ollama y prepara
el saludo de bienvenida en segundo plano. El chat se habilita cuando termina la
carga; si el inicio falla, la ventana muestra el error.

## Uso

1. Escribe un mensaje en el compositor.
2. Presiona Enter o el botón de envío.
3. Observa la respuesta mientras se genera por streaming.
4. Usa **Stop** o escribe una orden de silencio para detenerla.
5. Pulsa **Nuevo chat** o **Limpiar chat** para reiniciar el contexto.
6. Usa `Limpiar chat` o el portapapeles para conservar una conversación fuera
   del programa según sea necesario.

Cambios de personalidad:

```text
/persona
/persona auto
/persona formal
/persona empatica
/persona juguetona
```

## Estructura del proyecto

```text
core/
  contratos y coordinación del sistema modular

modules/
  IA_module/
    conversación, Ollama, personalidad y clasificación de intenciones
  memory_module/
    recuerdos explícitos y recuperación semántica local
  music_module/
    reproductor, perfiles, biblioteca persistente, recomendaciones y sesiones
  interface/
    chat Tkinter, reproductor compacto y ventanas de ajustes
  voice_module/
    captura, reconocimiento, activación, apodos y configuración de voz
  model_settings.py
    preferencias locales de modelos Ollama por función

docs/
  documentación técnica por componente

main.py
  punto de entrada de la aplicación

requirements.txt
  dependencias principales de Python
```

## Documentación

La documentación técnica se encuentra en [`docs/README.md`](docs/README.md):

- [Core](docs/core/README.md)
- [Módulos funcionales](docs/modules/README.md)
- [Lanzador principal](docs/main.md)
- [Módulo de IA](docs/modules/IA_module/README.md)
- [Módulo de música](docs/modules/music_module/README.md)
- [Módulo de voz](docs/modules/voice_module/README.md)

## Limitaciones conocidas

- El proyecto está diseñado principalmente para Windows.
- La API de Ollama debe estar disponible en `http://localhost:11434`.
- El arranque puede tardar mientras Ollama carga el modelo de conversación
  seleccionado.
- Las conversaciones se guardan localmente en SQLite; eliminar o reemplazar
  la base elimina su historial. La memoria personal solo guarda datos que se
  solicitan expresamente con `/memoria recordar`. Los datos musicales también
  se guardan por perfil en SQLite.
- SQLite no cifra las bases locales. No guardes contraseñas ni información
  altamente sensible en la memoria o biblioteca musical.
- La búsqueda y reproducción musical dependen de Internet, yt-dlp, VLC y de la
  disponibilidad de los contenidos en las plataformas de origen.
- Los modelos de Ollama y el programa Ollama se instalan por separado; no están
  incluidos en el código de THANIA.
- Biblioteca general, adjuntos, documentos y métricas todavía no están
  implementados en la aplicación.
- El repositorio aún no incluye una configuración de empaquetado probada. Un
  ejecutable de THANIA no incluiría automáticamente Ollama, sus modelos ni el
  motor nativo de VLC.

## Desarrollo futuro

Posibles líneas de evolución:

- Persistencia del historial de conversaciones.
- Configuración editable de servidor y parámetros.
- Adjuntar documentos y otros archivos.
- Biblioteca y organización de conversaciones.
- Métricas de uso y generación.
- Empaquetado como aplicación ejecutable.
- Preparación para Linux y macOS.
- Mejor gestión de errores y recuperación ante fallos de Ollama o Internet.

Para distribuir una versión de escritorio, primero se debe definir y probar un
proceso de empaquetado en Windows que incluya los recursos de la interfaz y
verifique Ollama, sus modelos y VLC como dependencias externas.

## Licencia

Este repositorio todavía no incluye un archivo de licencia. Antes de distribuir
el proyecto o sus modelos de uso, conviene definir la licencia aplicable.
