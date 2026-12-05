# `modules/music_module`

El módulo implementa el contrato del Core con el identificador `musica` y
busca canciones mediante YouTube Data API v3 y las reproduce con el iframe
oficial de YouTube en una ventana compacta.

## Uso desde la aplicación

El clasificador de intenciones de IA detecta solicitudes explícitas de música,
separa el título del artista y envía la consulta al módulo. La búsqueda se hace
con YouTube Data API v3; el video se reproduce mediante el iframe oficial de
YouTube, que conserva los controles y recomendaciones de la plataforma.
Si YouTube no permite insertar el video original, el módulo busca una versión
con letra que coincida con la canción y descarta resultados irrelevantes.
Si YouTube también bloquea su inserción, abre esa versión directamente en
YouTube dentro de la ventana compacta de THANIA. Al pedir otra canción, THANIA
vuelve a cargar su mini reproductor en esa ventana.
Para contenido con restricción de edad, usa **Abrir en YouTube** e inicia
sesión para completar la verificación oficial; THANIA no omite ese control.
Algunos videos solo se pueden ver desde
youtube.com; si todas las opciones tienen esa restricción, usa **Mirar en
YouTube** dentro del reproductor.
El botón **Buscar en YouTube** muestra en el WebView integrado los resultados
de la última canción solicitada en el chat; selecciona un resultado para
reproducirlo en el reproductor oficial. Si se abre para la misma consulta que
acaba de iniciar la reproducción, se reutilizan los resultados obtenidos.
Los controles de pausa, reanudación, detención, volumen y atenuación se envían
al reproductor de YouTube activo.
La ventana compacta usa la paleta activa de la interfaz y se actualiza si el
usuario cambia los colores mientras está abierta.
Si el usuario cierra esa ventana, la siguiente solicitud de música descarta
el estado de reproducción anterior, vuelve a abrir el reproductor y reproduce
la nueva solicitud.
La implementación está dividida entre el controlador, el reproductor y sus
componentes de interfaz/modelos; el reproductor y el parser de comandos se
cargan de forma diferida cuando se necesitan.

## Cola y formas de pedir música

Las solicitudes musicales naturales se reproducen de inmediato si no hay una
canción activa; si ya hay una, se añaden al final de la cola. Al terminar el
video, el reproductor oficial avanza automáticamente. En el chat también están
disponibles:

- `/play <canción, enlace o playlist>`: inicia esa reproducción y reemplaza la
  cola pendiente.
- `/queue <canción, enlace o playlist>`: añade contenido al final de la cola.
- `/queue`: muestra lo que sigue.
- `/skip`: salta la reproducción actual y continúa con la cola.
- `/music prefer <artistas, géneros o estilos>`: guarda una preferencia en la
  memoria local de THANIA.
- `/music preferences`: muestra las preferencias musicales guardadas.

Las preferencias se usan como contexto para pedidos generales, como «música
para estudiar» o «un mix lo-fi»; no se añaden a búsquedas de títulos/artistas
concretos. La cola actual vive solo en memoria y no se conserva al cerrar la
aplicación.

Se aceptan enlaces `youtube.com`, `music.youtube.com` y `youtu.be` a videos,
Shorts y playlists. Los tiempos `t=60s` o `t=1m5s` se aplican al primer video
seleccionado. Las playlists se leen en orden con YouTube Data API y se limita
la carga a sus primeras 250 entradas. Los Mix automáticos solo funcionarán si
YouTube Data API permite consultar su ID; algunos Mix no se exponen como
playlists normales. En ese caso THANIA muestra el error recibido y no puede
extraer sus recomendaciones automáticamente.

Las búsquedas por fragmento de letra, referencia o estado de ánimo se envían a
YouTube como texto de búsqueda; el resultado depende de la indexación de
YouTube y no implica reconocimiento garantizado de la canción. Si se abre un
video en youtube.com para completar una verificación de edad, la página
externa no informa al reproductor cuando termina: usa `/skip` para continuar
con la cola.

## YouTube API y WebView

Instala `pywebview` y Microsoft Edge WebView2 Runtime. Configura una clave de
YouTube Data API v3 desde **Configurar YouTube**, en la sección **Música** de
**Ajustes de interfaz**. Obtén la clave en Google Cloud tras activar YouTube
Data API v3. THANIA la guarda en `YOUTUBE_API_KEY` dentro del
archivo `.env` de la raíz del proyecto; también puedes editar ese archivo
manualmente:

```dotenv
YOUTUBE_API_KEY=tu_clave
```

El campo de la interfaz se limpia después de guardar y la clave existente no
se muestra. Se usa únicamente para consultar resultados y no se inserta en la
ventana del reproductor. No compartas ni subas el archivo `.env` al repositorio.
Si falta la clave al solicitar una canción, THANIA abre una guía con enlaces
a Google Cloud y explica cómo volver a intentar la búsqueda después de
guardarla. El iframe oficial requiere conexión a internet.

## Ciclo de vida y errores

`start()` prepara el controlador sin abrir reproductores. El WebView se crea
de forma diferida al iniciar una búsqueda y `stop()` lo cierra al finalizar la
aplicación.

- `ValueError` o `TypeError` para acciones o valores inválidos.
- `RuntimeError` si el módulo no está iniciado, falta la clave, falla la
  conexión/API, no hay resultados o no hay música activa al solicitar un
  control.
- Los errores en la reproducción de fondo se registran y notifican mediante el
  callback de estado sin cerrar la aplicación.

Consulta [el contrato del controlador](adapter.md) y
[la integración del lanzador](../../main.md).
