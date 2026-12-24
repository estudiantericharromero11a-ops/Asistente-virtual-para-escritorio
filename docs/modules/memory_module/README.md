# `modules/memory_module`

`MemoryModule` es un módulo local del Core que almacena recuerdos elegidos
explícitamente por el usuario y busca recuerdos relevantes por similitud
semántica. Usa SQLite para los datos y Ollama para generar embeddings; no
necesita PostgreSQL ni un servicio remoto.

## Almacenamiento y modelo

La base se crea en `%USERPROFILE%\.thania\memory.sqlite3` en Windows (o en
`~/.thania/memory.sqlite3` en otros sistemas). Se abre durante el inicio del
módulo, pero no requiere el modelo de embeddings para arrancar. SQLite no cifra
el archivo por defecto; no guardes contraseñas ni información altamente
sensible en este prototipo.

El modelo predeterminado es `embeddinggemma`, un modelo multilingüe de 300M
parámetros. Requiere Ollama 0.11.10 o superior y descarga aproximadamente
622 MB. En **Modelos de IA** se puede seleccionar cualquier modelo de
embeddings instalado o dejar el campo vacío para desactivar la memoria
semántica. Para habilitarla con el modelo predeterminado, instálalo:

```powershell
ollama pull embeddinggemma
```

El módulo admite cualquier modelo local que Ollama anuncie con capacidad
`embedding`; no está limitado a Gemma. Usa los prefijos de consulta y documento
recomendados por [EmbeddingGemma](https://gemma.ai/models/embeddinggemma/model-card-v1/)
solo cuando se selecciona esa familia. Otros modelos reciben el texto sin esos
prefijos específicos. Las consultas de más de 2000 caracteres se recortan para
respetar el límite de entrada del modelo.

La documentación vigente conserva el contrato de `Core` y la separación entre
memoria semántica, conversaciones SQLite y datos musicales por perfil. La
memoria no recibe audio de voz ni estado del reproductor; esos datos se
procesan en sus módulos correspondientes.

Si el modelo no está disponible, los comandos que necesiten embeddings
informan el error; la conversación normal continúa sin recuerdos cuando falla
la recuperación automática. Se buscan como máximo tres recuerdos con una
similitud coseno mínima de `0.35`. La búsqueda recorre los recuerdos locales,
lo que es suficiente para un prototipo personal de tamaño pequeño.
El selector comprueba que Ollama anuncie la capacidad de embeddings; no estima
si el modelo cabe en la RAM o VRAM disponible. Una GPU puede acelerar modelos
mayores, pero no convierte un modelo de conversación en uno compatible con
embeddings.

## Comandos en el chat

```text
/memoria recordar Prefiero respuestas breves.
/memoria buscar ¿Qué estilo de respuesta prefiero?
/memoria listar
/memoria borrar 1
/memoria reindexar
```

El contenido solo se guarda cuando el usuario utiliza `recordar`. Al generar
cada respuesta conversacional, el módulo busca recuerdos pertinentes y los
añade al prompt como datos de contexto, no como instrucciones. `Nuevo chat`
reinicia la conversación temporal, pero no elimina los recuerdos guardados.
Si se cambia el modelo de embeddings, ejecuta `/memoria reindexar` después de
reiniciar solo si quieres regenerar sus vectores manualmente. No es
obligatorio: cada recuerdo conserva su vector por modelo y la primera búsqueda
con un modelo nuevo genera y almacena los vectores que falten, en lotes de
hasta 32. Si vuelves a un modelo anterior, sus vectores almacenados se
reutilizan. `/memoria reindexar` fuerza la regeneración para el modelo actual;
calcula todos los vectores antes de actualizar la base, por lo que un error de
Ollama no deja un reindexado parcial.

El historial completo de mensajes se gestiona aparte de los recuerdos:
las conversaciones se guardan en su propia base SQLite y pueden abrirse o
eliminarse desde la interfaz. Los recuerdos pueden listarse y borrarse desde el
chat; eliminar o reemplazar la
base también elimina todos los recuerdos.

## Contrato del Core

El identificador del módulo es `memoria`. Las acciones disponibles son:

| Acción | Payload | Resultado |
| --- | --- | --- |
| `remember` | `{"text": str}` | Guarda un recuerdo y devuelve su ID |
| `search` | `{"query": str}` | Devuelve recuerdos ordenados por similitud |
| `reindex` | Sin campos requeridos | Regenera todos los embeddings guardados |
| `list` | Sin campos requeridos | Devuelve los últimos 100 recuerdos |
| `delete` | `{"id": int}` | Elimina el recuerdo indicado |

`IAModule` recibe la misma instancia para procesar los comandos del chat y
recuperar contexto. El lanzador enruta ambas operaciones con `core.dispatch`;
el Core inicia la memoria antes que IA y la cierra después de detener IA. La
migración del esquema anterior conserva los recuerdos y sus embeddings.
