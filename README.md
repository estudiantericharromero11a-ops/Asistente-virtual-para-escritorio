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
- Historial de conversación dentro de la sesión.
- Personalidad automática y estilos configurables.
- Ajuste automático de la extensión de las respuestas.
- Nuevas conversaciones y cancelación de la generación.
- Copiado del historial al portapapeles.
- Búsqueda y reproducción de música por streaming con yt-dlp y VLC.
- Recuerdos personales guardados localmente y recuperados por similitud.
- Arquitectura modular coordinada por un Core central.
- Registro de actividad y etapas del proceso en consola.

El módulo de empleo está temporalmente desactivado; las peticiones laborales
se envían al chat normal y no inician búsquedas.

Capacidades mostradas en la interfaz pero todavía no implementadas:

- Biblioteca.
- Adjuntar archivos.
- Configuración de parámetros.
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

THANIA integra un reproductor de escritorio en la interfaz de chat: yt-dlp
busca el stream y VLC lo reproduce sin descargar la canción a disco. No se
necesita una clave de API, Google Chrome ni parámetros adicionales. Instala
VLC Media Player en el equipo y las dependencias Python desde
`requirements.txt`. Se requiere conexión a Internet.

También acepta URLs de YouTube y Spotify. Las playlists de YouTube se resuelven
entrada por entrada; las URLs públicas de Spotify se leen desde su reproductor
embebido y cada canción se busca en YouTube antes de enviarla a VLC. Por tanto,
la reproducción usa el audio encontrado por yt-dlp y no reproduce directamente
el catálogo privado de Spotify.

Pide canciones en el chat o usa `/play canción`, `/queue canción`, `/queue`,
`/pause`, `/resume`, `/skip` y `/stop`. Los controles rápidos también están en
**Ajustes de interfaz**. Abre **Reproductor de música** desde la barra lateral
para ver la canción actual, el progreso y ajustar el volumen. El botón
**Cola de música** muestra los temas pendientes. Consulta la
[guía del módulo de música](docs/modules/music_module/README.md) para más
detalles.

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
- Ollama
- Ollama con modelos locales seleccionables desde la interfaz
- Modelo de embeddings local (memoria semántica, opcional)
- `ollama` para integración con el servidor local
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
ollama pull gemma3:4b
ollama pull embeddinggemma
```

`embeddinggemma` solo se necesita para usar la memoria semántica y requiere
Ollama 0.11.10 o superior; puedes instalarlo más adelante. En la aplicación,
abre **Modelos de IA** para elegir entre los modelos instalados. Las
preferencias se guardan en `%USERPROFILE%\.thania\models.json` y se aplican
al reiniciar. Si el modelo de conversación guardado ya no está instalado,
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
    búsqueda laboral, perfil y análisis de ofertas
  music_module/
    búsqueda y reproducción por streaming mediante yt-dlp y VLC
  interface/
    interfaz gráfica con Tkinter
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
- La clasificación multimedia depende de otra llamada al modelo.
- El historial completo de conversación se mantiene en memoria y no tiene
  persistencia entre ejecuciones; la memoria persistente solo conserva los
  datos guardados expresamente con `/memoria recordar`.
- Las operaciones principales son síncronas dentro de sus módulos.
- La interfaz puede realizar cambios visuales desde el hilo principal y tiene
  todavía funciones deshabilitadas.
- Requiere una conexión de Internet para descargar el modelo.

## Desarrollo futuro

Posibles líneas de evolución:

- Persistencia del historial de conversaciones.
- Configuración editable de servidor y parámetros.
- Adjuntar documentos y otros archivos.
- Biblioteca y organización de conversaciones.
- Métricas de uso y generación.
- Mejoras de pruebas automatizadas.
- Separación más flexible entre la interfaz y los módulos.
- Empaquetado como aplicación ejecutable.
- Preparación para Linux y macOS.
- Mejor gestión de errores y recuperación ante fallos de Ollama o Internet.

### Registro temporal de mejoras — 05/12/2026

Pendientes identificados en la revisión general:

- [ ] **Empleos:** decidir si se reactiva el módulo en la aplicación o si se
  mantiene deshabilitado; validar los scrapers antes de habilitarlo.
- [ ] **IA:** limitar o resumir el historial de chat y medir la latencia de
  clasificación y respuesta.
- [ ] **Memoria:** definir controles de privacidad y añadir opciones de
  exportación y borrado completo de recuerdos.
- [ ] **Música:** evaluar persistencia opcional de la cola y mejorar la
  recuperación ante errores del stream o del reproductor.
- [ ] **Core:** definir y probar garantías de concurrencia y cancelación entre
  módulos.
- [ ] **Interfaz:** ampliar pruebas de accesibilidad y ventanas; separar
  responsabilidades conforme crezcan las funciones.
- [ ] **Pruebas:** añadir pruebas de aceptación opcionales con Ollama y streams
  reales, sin hacer depender de la red la suite normal.

> Registro temporal: al implementar o modificar un pendiente, actualiza esta
> lista y elimina el punto cuando quede resuelto. Cuando no queden puntos,
> elimina esta sección.

## Licencia

Este repositorio todavía no incluye un archivo de licencia. Antes de distribuir
el proyecto o sus modelos de uso, conviene definir la licencia aplicable.
