# Módulo de búsqueda de empleo

El módulo `empleos` amplía THANIA mediante el contrato del Core. Busca ofertas
públicas en Get on Board y Computrabajo Colombia, las normaliza, las clasifica
con el modelo de clasificación seleccionado en **Modelos de IA** y las guarda
junto con el perfil local del usuario en
`%USERPROFILE%\.thania\jobs.sqlite3`.

En la aplicación principal está temporalmente desactivado: no se registra su
fábrica, no se abre la base de datos ni se inician scrapers. Los mensajes de
empleo se procesan como conversación normal; no se buscan vacantes ni se
ejecutan comandos de perfil. El código de este módulo se conserva para una
posible reactivación posterior.

El módulo está preparado para la aplicación de escritorio y no añade un
servidor FastAPI ni una interfaz Next.js. Mientras esté desactivado, los
comandos de ejemplo de esta página no se reconocen como comandos laborales.

## Comandos previstos si se reactiva

- `Busca empleos de Python remoto`
- `Encuentra vacantes de React en Colombia`
- `/perfil empleo`: muestra el perfil guardado.
- `/perfil empleo skills=Python,React; seniority=Senior; modality=Remoto; location=Colombia; minimum_salary=5000000`: actualiza sus preferencias.
- `/alertas empleo`: muestra el radar, la evidencia textual y el ranking de empresas por número de alertas.

El perfil se almacena localmente. La búsqueda normal muestra ofertas sin
alertas y las ordena por coincidencia de tecnologías, seniority, modalidad,
ubicación y salario visible; las ofertas marcadas se consultan desde el radar.
Los datos no se envían a servicios de IA externos: Ollama procesa la
clasificación localmente. Los scrapers sí realizan solicitudes HTTP a las
páginas públicas de origen.

## Pipeline

1. `JobModule` expone las acciones `search`, `search.begin`, `stop`,
   `profile.get`, `profile.update` y `red_flags.list`. La interfaz usa
   `search.begin` para limpiar el estado de cancelación antes de cada turno y
   `stop` para solicitar una cancelación cooperativa por el Core.
2. `GetOnBoardScraper` lee tarjetas del listado público de programación y
   consulta la ficha pública para completar la descripción. La API anterior de
   empleos remotos respondió 404 y la colección de empleos requiere
   autenticación; por eso esta implementación no depende de esa API.
   `ComputrabajoScraper` lee solo objetos JSON-LD `JobPosting` presentes en la
   respuesta pública.
3. Las ofertas se normalizan a `Job`; el identificador se deriva de la fuente
   y la URL para evitar duplicados.
4. `JobClassifier` solicita salida JSON estructurada al modelo de
   clasificación configurado y valida
   categorías, tipos, rangos, alertas y evidencia. Reintenta hasta dos veces
   si el JSON o su contenido no son válidos.
5. SQLite persiste ofertas y perfil. Las búsquedas siguientes reutilizan la
   clasificación guardada mientras el contenido fuente no haya cambiado.

Las fuentes pueden cambiar su API, HTML o controles de acceso. El módulo usa
solo páginas públicas, espera al menos un segundo entre solicitudes al mismo
host y define tiempos de espera; no inicia sesión, evita bloqueos ni garantiza
disponibilidad de terceros. Un fallo de fuente como un 403 se reporta y las
demás fuentes continúan. Si Ollama no puede validar una oferta, esa oferta se
omite de la lista limpia y se informa el motivo; si Ollama deja de responder,
se detiene la clasificación restante para evitar demoras repetidas. La
cancelación del chat se propaga al módulo y detiene el trabajo entre solicitudes
de red y fragmentos de clasificación. Una petición HTTP que ya está en curso
termina al recibir respuesta o alcanzar su timeout. La clasificación de riesgo
es una ayuda orientativa, no asesoría legal ni una garantía sobre una empresa.

## Campos analizados

Cada oferta conserva título, empresa, fuente, URL, ubicación, modalidad,
salario y contrato originales, descripción y fecha de extracción. La IA añade
categoría, seniority, stack, transparencia salarial, tipo de contrato,
puntaje/nivel de riesgo, alertas con evidencia y una explicación breve.

## Archivos

- `adapter.py`: contrato y acciones del Core.
- `database.py`: esquema y persistencia SQLite.
- `classifier.py`: prompt, esquema JSON y validación de Ollama.
- `service.py`: búsqueda, ranking según perfil y coordinación.
- `intent.py`: detección de búsquedas y comandos de perfil.
- `scrapers/base.py`: contrato extensible para nuevas fuentes.
- `scrapers/getonboard.py`: listado y fichas públicas de Get on Board.
- `scrapers/computrabajo.py`: JSON-LD público de Computrabajo Colombia.

Pruebas: `python -m unittest discover -s tests`.
