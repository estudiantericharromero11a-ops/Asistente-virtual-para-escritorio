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
- Modelos de conversación, clasificación y embeddings seleccionables desde la
  interfaz entre los modelos instalados localmente en Ollama.
- Respuestas por streaming en la interfaz.
- Historial de conversación dentro de la sesión.
- Personalidad automática y estilos configurables.
- Ajuste automático de la extensión de las respuestas.
- Nuevas conversaciones y cancelación de la generación.
- Copiado del historial al portapapeles.
- Detección de órdenes para reproducir música o buscar en YouTube.
- Apertura del primer resultado encontrado en el navegador.
- Búsqueda de vacantes en Get on Board y Computrabajo Colombia.
- Clasificación local de stack, seniority, salario y señales de riesgo laboral.
- Perfil laboral y ofertas guardados localmente en SQLite.
- Recuerdos personales guardados localmente y recuperados por similitud.
- Arquitectura modular coordinada por un Core central.
- Registro de actividad y etapas del proceso en consola.

Capacidades mostradas en la interfaz pero todavía no implementadas:

- Biblioteca.
- Adjuntar archivos.
- Configuración de parámetros.
- Documentos y métricas.

> THANIA usa recursos locales, pero el uso de YouTube abre el navegador y
> requiere conexión a Internet. Ollama debe tener disponible el modelo
> conversacional; la memoria semántica requiere además el modelo de embeddings.

## Características

### Conversación

THANIA mantiene el contexto de cada conversación y genera respuestas en
español. Selecciona el tono según el mensaje y puede cambiar entre estilos
como cálido, feliz, empático, formal, sereno, neutral o curioso.

También permite control directo de la generación:

- Botón **Stop** para detener una respuesta.
- Comandos como `silencio`, `detente`, `cállate` o `stop`.
- Comando `/persona` para consultar o cambiar el estilo conversacional.

### Búsqueda de empleo

El módulo laboral busca ofertas públicas y las ordena según las preferencias
del perfil. Comandos disponibles:

```text
Busca empleos de Python remoto
/perfil empleo
/perfil empleo skills=Python,React; seniority=Senior; modality=Remoto; location=Colombia; minimum_salary=5000000
/alertas empleo
```

La base de ofertas y el perfil se guardan en `%USERPROFILE%\.thania\jobs.sqlite3`.
La clasificación con el modelo local seleccionado es orientativa; las fuentes públicas pueden
cambiar o dejar de responder. Consulta [la documentación del módulo de empleo](docs/modules/job_module/README.md)
para los detalles de fuentes y límites.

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

### Música y YouTube

Cuando el usuario solicita reproducir música o buscar un video, THANIA
clasifica la intención y delega la operación al módulo de música. El módulo
usa `yt-dlp` para obtener el primer resultado y abre su reproducción en el
navegador predeterminado.

Ejemplos:

- `Pon Viva la Vida de Coldplay`
- `Busca tutoriales de Python en YouTube`
- `Reproduce música de Fleetwood Mac`

### Arquitectura modular

La aplicación separa la interfaz, la inteligencia artificial, la reproducción
multimedia y la coordinación mediante contratos comunes.

```text
main.py
  |-> Core
       |-> Modulo de memoria
       |-> Modulo IA
       |-> Modulo musica
  |-> Interfaz Tkinter
```

El Core administra el registro, el ciclo de vida y el despacho de acciones.
Los módulos pueden publicar eventos que el lanzador convierte en acciones
visibles o llamadas a otros módulos.

## Tecnologías

- Python
- Tkinter
- Ollama
- Ollama con modelos locales seleccionables desde la interfaz
- Modelo de embeddings local (memoria semántica, opcional)
- `ollama` para integración con el servidor local
- `yt-dlp` para búsqueda de resultados de YouTube
- `requests` para comprobar el servidor local

## Requisitos

- Windows recomendado para la configuración y scripts incluidos.
- Python 3.10 o superior.
- Ollama instalado y disponible desde la terminal.
- Conexión a Internet para obtener o actualizar el modelo y para reproducir
  contenido de YouTube.
- Navegador predeterminado configurado.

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

La aplicación abre una ventana de chat. Al iniciar, THANIA solicita el saludo
de bienvenida al módulo de IA y registra las etapas de arranque en la consola.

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
    búsqueda y reproducción en YouTube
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
- Requiere una conexión de Internet para descargar el modelo y usar YouTube.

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

## Licencia

Este repositorio todavía no incluye un archivo de licencia. Antes de distribuir
el proyecto o sus modelos de uso, conviene definir la licencia aplicable.
