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

El botón **Modelos de IA** abre otro panel para elegir modelos Ollama
instalados para conversación, clasificación y memoria semántica. Las
preferencias se guardan en `%USERPROFILE%\.thania\models.json` y se aplican
al reiniciar. Al cambiar el modelo de embeddings, los vectores que falten se
generan al realizar la primera búsqueda; `/memoria reindexar` permite forzar
su regeneración manual. El campo de embeddings puede quedar vacío para
desactivar la memoria semántica sin borrar los recuerdos almacenados. El
selector valida la capacidad de embeddings declarada por Ollama, pero no
estima la RAM o VRAM disponible en el equipo.

La sección **Música** de **Ajustes de interfaz** ofrece **Configurar YouTube**
para guardar, reemplazar o borrar la clave de YouTube Data API v3. La clave se
conserva en `.env` en la raíz del proyecto, el campo se limpia al guardarla y
el valor existente nunca se muestra en pantalla. El cambio se aplica sin
reiniciar y el archivo `.env` está excluido de Git.
Si se solicita música sin una clave configurada, THANIA abre esta ventana con
pasos para activar YouTube Data API v3 y crear la clave. Los colores y la
tipografía siguen las preferencias activas de la interfaz.

El botón **Buscar en YouTube** abre en el WebView integrado los resultados de
la última canción detectada en el chat. Al seleccionar un resultado, el
reproductor oficial comienza a reproducirlo.

Los cambios se aplican al instante, incluidos los mensajes ya visibles, y se
guardan con las opciones de texto en
`%APPDATA%/THANIA/interface.json` en Windows. Si `APPDATA` no está disponible,
se usa `~/.thania/interface.json`.

El retrato circular de `assets/thania_avatar.png` se usa como avatar de
THANIA en la barra lateral, junto a sus respuestas y como icono de ventana.

Los botones **Enviar** y **Detener** ajustan sus etiquetas al ancho de la
ventana y cambian de apariencia según si hay una respuesta activa.
