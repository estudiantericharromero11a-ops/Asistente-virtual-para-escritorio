# Interfaz de THANIA

La interfaz de escritorio está implementada en `modules/interface/chat_ui.py`.
Los tokens, paletas y reglas de contraste se centralizan en
`modules/interface/theme.py`. El botón **Ajustes de interfaz** permite:

- Elegir las paletas Cielo, Lavanda, Oscura, Océano, Bosque y Ámbar.
- Usar **Cielo** como tema predeterminado: superficies claras, texto azul
  profundo y acento azul accesible.
- Cambiar individualmente cada color de la paleta.
- Personalizar por separado el texto principal, secundario y los números; los
  números siguen el texto principal por defecto.
- Elegir texto automático de alto contraste para botones con color de acento,
  revisar el contraste WCAG y corregir o restablecer tokens individuales.
- Seleccionar una familia tipográfica instalada y el estilo normal, cursivo o
  negrita.
- Ajustar el tamaño general del texto y de los números entre 70% y 160%.
- Configurar el desplazamiento del chat al enviar mensajes y durante la
  respuesta de THANIA; si se desactiva el seguimiento en vivo, el chat baja al
  terminar la respuesta.
- Desplazarse por la conversación con una barra vertical más amplia o con la
  rueda del ratón y el trackpad sobre el área principal del chat. Los colores
  personalizables se muestran en un panel dedicado y admiten desplazamiento
  con la rueda. El panel de Ajustes de interfaz apila sus secciones al
  estrecharse y permite recorrer verticalmente su contenido en ventanas de al
  menos 720 × 500.
- Ver todas las conversaciones guardadas en una lista lateral con selección
  visible y desplazamiento. Un clic selecciona; doble clic o Enter abre el
  chat. **Eliminar chat seleccionado** elimina el elemento elegido.
- Abrir el chat inicialmente en 900 × 560 píxeles. El tamaño y la posición se
  recuerdan por separado para el chat, Ajustes de interfaz, Ajustes de música,
  Modelos de IA, el reproductor flotante y los resultados de música. Redimensiona
  o mueve las ventanas que lo permitan; el reproductor ajusta su tamaño para
  mantener visibles los controles al cambiar la tipografía o mostrar títulos
  largos. Usa **Restablecer ventanas** para volver a los valores
  predeterminados.

## Rendimiento y límites de la interfaz

El número de líneas de un archivo no determina el tiempo de ejecución de Python.
La latencia depende del trabajo que se hace y de dónde se ejecuta. `ChatUI`
mantiene las operaciones de Tkinter en el hilo principal y procesa las
respuestas en un trabajador, que entrega fragmentos mediante una cola. Los
diálogos de modelos y música y sus dependencias opcionales se importan al
abrirlos. Al agregar un mensaje se aplica el tema al nuevo contenido, no a
toda la ventana; el repintado global queda para cambios reales de tema.

El Core continúa desacoplado de Tkinter: la interfaz usa callbacks de la capa
de aplicación y el Core conserva la coordinación y el ciclo de vida de los
módulos. No se crean procesos separados para construir o actualizar widgets,
porque Tkinter debe manipularse desde su hilo de interfaz.

El botón **Modelos de IA** abre otro panel para elegir modelos Ollama
instalados para conversación, clasificación y memoria semántica. El panel
también descarga modelos de Ollama mostrando el progreso y permite cambiar
temperatura, tamaño de contexto y longitud máxima de respuesta. Las
preferencias se guardan en `%USERPROFILE%\.thania\models.json` y los cambios
se aplican a los siguientes mensajes sin reiniciar. Los modelos instalados
pueden seleccionarse por sus capacidades anunciadas por Ollama. El campo de
embeddings puede quedar vacío para desactivar la memoria semántica sin borrar
los recuerdos almacenados. El selector valida que Ollama anuncie la capacidad
`embedding`, pero no estima la RAM o VRAM disponible en el equipo.

La sección **Música** de **Ajustes de interfaz** ofrece controles rápidos para
pausar, reanudar, volver a la canción anterior, repetir la canción actual,
saltar y detener la reproducción, y abre **Ajustes de música**. Este panel
permite controlar la reproducción y las búsquedas; crear, seleccionar y
eliminar perfiles; administrar preferencias; revisar favoritos, historial y
recomendaciones; gestionar playlists locales; y controlar sesiones musicales.
Al eliminar un perfil se borran sus datos asociados y se pide confirmación; no
se puede borrar el último perfil.
Las acciones se envían al mismo enrutador del módulo musical que usa el chat y
sus respuestas se muestran en el panel. El estado y el volumen se consultan
fuera del hilo gráfico; el diálogo adopta la paleta y tipografía actuales de
THANIA.
Al terminar la última canción, el botón
central permite reproducirla otra vez. El botón **Ajustes de música**, debajo
de **Ajustes de interfaz** en la barra lateral, abre el panel musical completo.
El comando `/queue` abre directamente su pestaña de cola sin imprimirla en el
chat. Las consultas se escriben en
el chat con `/play canción` o `/queue canción`; el chat conserva la respuesta
inicial y los avisos continuos de búsqueda, reproducción y cola aparecen en
**Actividad de reproducción y cola** dentro de Ajustes de música. Todas
las pestañas musicales permiten desplazamiento vertical; la ventana conserva
un tamaño mínimo de 720 × 600 para que los controles sigan siendo accesibles.
La actividad también muestra la canción en reproducción aunque el panel se abra
después de iniciar la música. La pestaña de cola incluye la canción actual
antes de las canciones pendientes, y actualiza el estado al abrirse. El
contenido de las pestañas muestra perfiles, preferencias, bloqueos, favoritos,
playlists y canciones de cada playlist en listas seleccionables. Desde estas
listas se puede activar un perfil, desbloquear un elemento, quitar un favorito
o escoger una canción local. Las consultas de perfiles, gustos, favoritos,
historial, recomendaciones y playlists muestran sus resultados completos en
una ventana desplazable; también quedan registrados en la actividad. Para
importar una playlist, pega su enlace de YouTube en el campo indicado y pulsa
**Importar**. El
reproductor visual es un panel flotante
compacto, opaco y sin barra de título, situado inicialmente en la esquina
inferior derecha. Se puede arrastrar desde la portada o las etiquetas; THANIA
guarda la posición y la restaura al abrir el reproductor de nuevo. El botón
de reproducción está en **Ajustes de música** y cambia entre **Abrir
reproductor de música** y **Cerrar reproductor de música** según su estado.
El comando `/player hide` lo oculta sin detener la música y el botón permite
mostrarlo otra vez. Adopta la portada de la canción y genera una paleta oscura
con sus colores, conservando la tipografía y escala configuradas en THANIA. El
fondo del panel y el área de la portada usan esa superficie adaptativa; los
controles se distinguen sobre una superficie alternativa opaca. La barra de
progreso permite adelantar o retroceder la canción haciendo clic o arrastrando.
El ajuste **Esquinas del reproductor** ofrece tres niveles: cuadrado,
redondeo pequeño y redondeo estándar. Windows 11 dibuja las esquinas con su
composición nativa antialiasada; el cambio se aplica al instante sin usar el
recorte pixelado de GDI. La opción **Mantener el reproductor sobre otras
ventanas** controla si permanece en primer plano mientras se usan otras
aplicaciones y está activada de forma predeterminada.
La cola está en la pestaña correspondiente de Ajustes de música y las búsquedas
se envían desde el chat. El reproductor y los ajustes permanecen integrados en
THANIA; no se necesita configurar claves de API.

Los cambios se aplican al instante, incluidos los mensajes ya visibles, y se
guardan con las opciones de texto en
`%APPDATA%/THANIA/interface.json` en Windows. Si `APPDATA` no está disponible,
se usa `~/.thania/interface.json`.

El retrato circular de `assets/thania_avatar.png` se usa como avatar de
THANIA en la barra lateral, junto a sus respuestas y como icono de ventana.

Los botones **Enviar** y **Detener** ajustan sus etiquetas al ancho de la
ventana y cambian de apariencia según si hay una respuesta activa.

## Ajustes de voz

**Ajustes de voz** usa el tema y la tipografía activos y ofrece una ventana
desplazable. Permite seleccionar varias entradas de audio, una entrada
principal, apodos de activación, idioma, TTS, supresión de ruido,
monitoreo de voz a tiempo real y prueba de micrófono. La opción visible se
llama **Monitorear voz a tiempo real** y usa el volumen de monitorización
propio; no cambia el volumen maestro ni el volumen de VLC.

La sección **Identidad vocal** permite registrar el propietario con
consentimiento explícito, registrar usuarios autorizados mediante el PIN del
propietario, consultar perfiles y calidad, ajustar sensibilidad, configurar
permisos, suspender/reactivar perfiles y eliminar datos biométricos. El
registro muestra frases de prueba y procesa el audio localmente sin guardar
grabaciones originales.

## Reproductor compacto

El reproductor flotante conserva posición y opciones visuales. Puede fijarse
para impedir el arrastre y sigue la paleta/tipografía de THANIA. Los controles
de banear artista, repetir/bucle y no recomendar están separados de la barra
de tiempo y volumen para no alterar su geometría. Las acciones se mantienen
dentro del diseño compacto sin cambiar el tamaño de la ventana principal.
