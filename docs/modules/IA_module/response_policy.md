# `modules/IA_module/response_policy.py` — extensión de respuesta

Define categorías de longitud y selecciona la política que `ContextoChat`
incluye en las instrucciones para Ollama.

## Tipos y valores

`NivelRespuesta` tiene `breve`, `normal` y `detallada`. `PoliticaRespuesta` es
un dataclass inmutable con:

- `nivel`: categoría elegida.
- `max_caracteres`: objetivo aproximado, no un límite aplicado al texto final.
- `max_tokens`: límite de generación enviado como `num_predict`.
- `instrucciones`: texto que guía la respuesta.

| Nivel | Objetivo aproximado | `num_predict` |
| --- | ---: | ---: |
| `breve` | 350 caracteres | 64 |
| `normal` | 2200 caracteres | 320 |
| `detallada` | 5000 caracteres | 700 |

El límite de tokens no garantiza que la respuesta resultante tenga una cantidad
exacta de caracteres. En **Modelos de IA**, el límite máximo configurable
escala proporcionalmente los límites por nivel; temperatura y tamaño de
contexto también se toman de esas preferencias y se aplican al siguiente turno.

## Selección con `graduar_respuesta(mensaje)`

Primero normaliza el texto para comparar señales. Devuelve `breve` de inmediato
si el mensaje coincide con un saludo reconocido o contiene una petición breve
(por ejemplo, “en pocas palabras”, “respuesta corta”, “solo la respuesta”,
“resúmelo”, “breve” o “en una frase”).

Después detecta peticiones explícitas de entregas extensas, como código,
programas, proyectos, guías, manuales o documentación completos, guías largas,
novelas e historias extensas. Estas reciben una política detallada por partes:
una primera entrega acotada, con un cierre natural y una pregunta para continuar.
Una petición breve tiene prioridad sobre estas señales.

En otro caso acumula complejidad:

- +2 por señales explicativas (por ejemplo, “paso a paso”, “detallado”,
  “con ejemplos”, “analiza”, “por qué” o “explica”).
- +1 por señales técnicas como `codigo`, `programa`, `algoritmo`, `funcion`,
  `clase`, `sql`, `api` o `error`.
- +1 por conectores multiparte o más de un signo `?`.
- +2 si el mensaje supera 500 caracteres; +1 si supera 250.

Una puntuación de 2 o más elige `detallada`. Si no llega a ese nivel, las
señales de resumen eligen `breve`; el resto elige `normal`. Por tanto, si un
mensaje incluye señales detalladas y de resumen, la clasificación detallada
tiene prioridad. Las señales de entrega extensa son explícitas y textuales; no
predicen con exactitud cuánto contenido generará el modelo para una solicitud
ambigua.

La función no llama al modelo ni conserva estado. La extensión efectiva queda
sujeta al comportamiento de Ollama y al modelo.
