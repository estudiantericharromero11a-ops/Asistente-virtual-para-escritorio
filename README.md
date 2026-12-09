# THANIA

**THANIA** es un asistente personal local con interfaz gráfica, conversación
con inteligencia artificial y capacidades multimedia. Está construido en
Python y busca que el usuario pueda conversar con un modelo ejecutado en su
propio equipo, sin depender de una API de IA externa.

El proyecto se encuentra en una **fase de desarrollo activa**, cercana a un
MVP funcional. Las funciones principales ya están implementadas, pero todavía
hay áreas preparadas en la interfaz y módulos que requieren más pruebas,
pulido y nuevas capacidades.

## Estado del proyecto

**Fase actual: MVP funcional / prototipo avanzado.**

Actualmente disponible:

- Chat local mediante Ollama.
- Ollama se inicia al abrir THANIA y permanece activo durante la sesión.
- Modelos de conversación, clasificación y embeddings seleccionables desde la
  interfaz entre los modelos instalados localmente en Ollama.
- Respuestas por streaming en la interfaz.
- Contexto de conversación durante la sesión; el historial completo no se
  conserva al cerrar la aplicación.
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

El módulo de empleo está temporalmente desactivado; las peticiones laborales
se envían al chat normal y no inician búsquedas.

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

### Empleo

La integración de búsqueda de empleo está temporalmente desactivada. El código
y la documentación del módulo se conservan para una posible reactivación, pero
los mensajes sobre vacantes se tratan como conversación normal: no se ejecutan
búsquedas, scrapers ni operaciones sobre el perfil laboral. Consulta
[la documentación del módulo](docs/modules/job_module/README.md) para conocer
su estado y capacidades previstas.

### Memoria personal

THANIA puede guardar recuerdos que indiques explícitamente, buscarlos por
significado y añadir los más relevantes al contexto de una respuesta. Los
recuerdos se guardan en `%USERPROFILE%\.thania\memory.sqlite3`; no se suben a
un servicio externo. El archivo SQLite no está cifrado: no guardes contraseñas
ni datos altamente sensibles. El historial completo de chat todavía no se
conserva entre ejecuciones.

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
Se necesita conexión a Internet, `yt-dlp`, `python-vlc` y VLC Media Player
instalado en el equipo; no se necesita una clave de API ni Google Chrome.

Las órdenes reconocidas, como «pon música», «pon salsa» o «reproduce [título]»,
se procesan en el módulo musical en vez de enviarse al chat general. La mezcla
personalizada usa los gustos y el historial del perfil activo, evita señales
negativas y recientes según los ajustes, y puede diversificar artistas. Las
recopilaciones largas identificadas como mix, medley o compilación se omiten en
búsquedas normales; para escucharlas hay que pedirlas explícitamente. También
puedes dar instrucciones como «no recomiendes esta canción» o «no pongas más a
[artista]» para ajustar lo que se recomienda.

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
pip install -r requirements.txt
```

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
  job_module/
    código de búsqueda laboral conservado, pero desactivado en la aplicación
  music_module/
    reproductor, perfiles, biblioteca persistente, recomendaciones y sesiones
  interface/
    chat Tkinter, reproductor compacto y ventanas de ajustes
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
- [Módulo de empleo](docs/modules/job_module/README.md)

## Limitaciones conocidas

- El proyecto está diseñado principalmente para Windows.
- La API de Ollama debe estar disponible en `http://localhost:11434`.
- El arranque puede tardar mientras Ollama carga el modelo de conversación
  seleccionado.
- La conversación no conserva el historial completo entre ejecuciones; la
  memoria persistente solo guarda lo que se solicita expresamente con
  `/memoria recordar`. Los datos musicales sí se guardan por perfil en SQLite.
- SQLite no cifra las bases locales. No guardes contraseñas ni información
  altamente sensible en la memoria o biblioteca musical.
- La búsqueda y reproducción musical dependen de Internet, yt-dlp, VLC y de la
  disponibilidad de los contenidos en las plataformas de origen.
- Los modelos de Ollama y el programa Ollama se instalan por separado; no están
  incluidos en el código de THANIA.
- La búsqueda de empleo permanece desactivada. Biblioteca general, adjuntos,
  documentos y métricas todavía no están implementados en la aplicación.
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
