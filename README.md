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
- Modelo conversacional `gemma3:4b`.
- Respuestas por streaming en la interfaz.
- Historial de conversación dentro de la sesión.
- Personalidad automática y estilos configurables.
- Ajuste automático de la extensión de las respuestas.
- Nuevas conversaciones y cancelación de la generación.
- Copiado del historial al portapapeles.
- Detección de órdenes para reproducir música o buscar en YouTube.
- Apertura del primer resultado encontrado en el navegador.
- Arquitectura modular coordinada por un Core central.
- Registro de actividad y etapas del proceso en consola.

Capacidades mostradas en la interfaz pero todavía no implementadas:

- Biblioteca.
- Adjuntar archivos.
- Configuración de parámetros.
- Documentos y métricas.

> THANIA usa recursos locales, pero el uso de YouTube abre el navegador y
> requiere conexión a Internet. Ollama debe tener disponible el modelo
> configurado en el proyecto.

## Características

### Conversación

THANIA mantiene el contexto de cada conversación y genera respuestas en
español. Selecciona el tono según el mensaje y puede cambiar entre estilos
como cálido, feliz, empático, formal, sereno, neutral o curioso.

También permite control directo de la generación:

- Botón **Stop** para detener una respuesta.
- Comandos como `silencio`, `detente`, `cállate` o `stop`.
- Comando `/persona` para consultar o cambiar el estilo conversacional.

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
- Modelo Gemma 3 4B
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

Instala el modelo configurado en Ollama:

```powershell
ollama pull gemma3:4b
```

Verifica que Ollama pueda iniciar el servidor:

```powershell
ollama serve
```

THANIA también intenta iniciar el servidor local automáticamente si no está
activo. Si Ollama ya está ejecutándose, la aplicación lo reutiliza.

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
  music_module/
    búsqueda y reproducción en YouTube
  interface/
    interfaz gráfica con Tkinter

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

## Limitaciones conocidas

- El proyecto está diseñado principalmente para Windows.
- La API de Ollama debe estar disponible en `http://localhost:11434`.
- El arranque puede tardar mientras Ollama carga `gemma3:4b`.
- La clasificación multimedia depende de otra llamada al modelo.
- El contexto de conversación se mantiene en memoria y no tiene persistencia
  entre ejecuciones.
- Las operaciones principales son síncronas dentro de sus módulos.
- La interfaz puede realizar cambios visuales desde el hilo principal y tiene
  todavía funciones deshabilitadas.
- Requiere una conexión de Internet para descargar el modelo y usar YouTube.

## Desarrollo futuro

Posibles líneas de evolución:

- Persistencia del historial de conversaciones.
- Configuración editable de modelo, servidor y parámetros.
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
