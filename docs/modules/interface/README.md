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
  personalizables se muestran en un panel dedicado a la derecha y también
  admiten desplazamiento con la rueda.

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
instalados para conversación, clasificación y memoria semántica. Las
preferencias se guardan en `%USERPROFILE%\.thania\models.json` y se aplican
al reiniciar. Al cambiar el modelo de embeddings, los vectores que falten se
generan al realizar la primera búsqueda; `/memoria reindexar` permite forzar
su regeneración manual. El campo de embeddings puede quedar vacío para
desactivar la memoria semántica sin borrar los recuerdos almacenados. El
selector valida la capacidad de embeddings declarada por Ollama, pero no
estima la RAM o VRAM disponible en el equipo.

La sección **Música** de **Ajustes de interfaz** ofrece controles rápidos para
pausar, reanudar, volver a la canción anterior, repetir la canción actual,
saltar y detener la reproducción, y abre **Configuración de música**, un panel
independiente para controlar reproducción, búsqueda y volumen; administrar
perfiles y preferencias; revisar favoritos, historial reciente y
recomendaciones; organizar playlists; y controlar sesiones musicales. Las
acciones se envían al mismo enrutador del módulo musical que usa el chat y sus
respuestas se muestran en el panel. El estado y el volumen se consultan fuera
del hilo gráfico; el diálogo adopta la paleta y tipografía actuales de THANIA.
Al terminar la última canción, el botón
central permite reproducirla otra vez. El botón **Cola de música**
de la barra lateral muestra los temas pendientes. Las consultas se escriben en
el chat con `/play canción` o `/queue canción`; los avisos del reproductor
aparecen junto con la conversación. El reproductor visual es un panel flotante
compacto, opaco y sin barra de título, situado inicialmente en la esquina
inferior derecha. Se puede arrastrar desde la portada o las etiquetas; THANIA
guarda la posición y la restaura al abrir el reproductor de nuevo. El botón
**Reproductor de música** lo muestra u oculta.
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
La cola se consulta desde **Cola de música** y las búsquedas se envían desde el
chat. No requiere una ventana externa ni claves de API.

Los cambios se aplican al instante, incluidos los mensajes ya visibles, y se
guardan con las opciones de texto en
`%APPDATA%/THANIA/interface.json` en Windows. Si `APPDATA` no está disponible,
se usa `~/.thania/interface.json`.

El retrato circular de `assets/thania_avatar.png` se usa como avatar de
THANIA en la barra lateral, junto a sus respuestas y como icono de ventana.

Los botones **Enviar** y **Detener** ajustan sus etiquetas al ancho de la
ventana y cambian de apariencia según si hay una respuesta activa.
