# `modules/IA_module/personality.py` — perfiles conversacionales

Define los estilos de respuesta y la selección automática por mensaje.

## Tipos

- `ModoPersonalidad`: enum con `auto`, `calida`, `feliz`, `sarcastica`,
  `empatica`, `juguetona`, `formal`, `serena`, `neutral` y `curiosa`.
- `PerfilPersonalidad`: dataclass inmutable con un modo (por omisión,
  `calida`) y la propiedad `instrucciones`, que devuelve el texto de estilo
  asociado.

Los valores de los modos son los identificadores usados en comandos y
configuración. La detección normaliza mayúsculas y diacríticos; no cambia el
valor original del enum.

## Comandos

`detectar_comando_personalidad(mensaje)` reconoce solo una línea completa con
forma `/persona modo` o `/personalidad modo`, sin distinguir mayúsculas.
Devuelve `(False, None)` si no es comando; `(True, modo)` si el modo o alias
es válido; y `(True, None)` si el comando está incompleto o el nombre no se
reconoce.

Los alias admitidos son `auto`; `amable`/`calida`; `alegre`/`feliz`;
`ironica`/`sarcastica`; `empatica`; `juguetona`; `formal`; `serena`;
`neutral`; `curiosa`/`exploradora`.

`modos_disponibles()` devuelve los valores de todos los modos salvo `auto`
como una lista textual separada por comas.

## Selección automática

`seleccionar_personalidad(mensaje, modo_preferido=None)` devuelve el modo
preferido cuando es concreto y no es `auto`. Si no hay preferencia o es
`auto`, compara el texto normalizado con señales en este orden:

1. Preocupación, ansiedad, estrés, nervios o miedo: `serena`.
2. Tristeza, malestar, pérdida u otras señales sensibles: `empatica`.
3. Petición explícita de sarcasmo: `sarcastica`.
4. Petición de tono formal: `formal`.
5. Señales de alegría o celebración: `feliz`.
6. Petición de humor o juego: `juguetona`.
7. Preguntas exploratorias: `curiosa`.
8. Saludo o agradecimiento: `calida`.
9. Si no se detecta señal: `neutral`.

Las señales son patrones y frases definidos en el código, no un clasificador
semántico general. El orden importa si un mensaje coincide con más de una
categoría. La función no llama a Ollama ni modifica estado compartido.
