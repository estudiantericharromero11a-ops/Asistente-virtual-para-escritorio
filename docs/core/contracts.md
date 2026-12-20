# `core/contracts.py` — contratos compartidos

Define los datos que cruzan los límites entre el Core y los módulos, además
del protocolo que debe implementar un módulo.

## `ModuleRequest`

Solicitud inmutable con:

- `action: str`: nombre de la operación que el módulo debe realizar.
- `payload: Mapping[str, object]`: argumentos específicos de esa operación;
  por omisión es un mapa vacío.

La acción debe ser texto no vacío. El payload debe ser un mapa con claves de
texto; al construir la solicitud se copia superficialmente y se expone como un
mapa de solo lectura. Los valores anidados no se copian ni se congelan.
El contrato no valida si una acción existe ni qué claves debe tener el payload.
Cada módulo valida las acciones y los datos que acepta. El Core no normaliza
las cadenas; los nombres son sensibles a mayúsculas. Se recomienda usar
acciones en `snake_case`.

Los campos de dominio permanecen dentro del módulo que los define. Por
ejemplo, el módulo de música asigna el origen de cada reproducción y protege
sus elementos manuales de la cola; Core no necesita conocer esos valores ni
añadirlos al contrato compartido.

## `ModuleResponse`

Respuesta inmutable cuyo `payload` es un `Mapping[str, object]` vacío por
omisión. El payload se copia superficialmente y se expone como mapa de solo
lectura. El Core exige que `handle` devuelva una instancia de
`ModuleResponse`; no interpreta el contenido del payload. El módulo destino
define y valida los campos de dominio que contiene.

## `ModuleEvent`

Evento inmutable con:

- `source`: identificador del módulo que lo originó.
- `name`: nombre del evento.
- `payload`: datos asociados, vacío por omisión.

`source` y `name` deben ser texto no vacío. El payload se copia
superficialmente y se expone como mapa de solo lectura. Al despachar, el Core
también exige que `source` coincida con el `module_id` del módulo que emite el
evento. Se recomienda nombrar eventos con puntos y un prefijo descriptivo, por
ejemplo `chat.chunk`. El consumidor debe validar el nombre y el payload que
espera.

## Alias de callback

- `EventHandler = Callable[[ModuleEvent], None]`: callback síncrono que recibe
  un evento. Su valor de retorno se descarta; debe usar efectos secundarios
  (por ejemplo, actualizar una interfaz) si necesita reaccionar.
- `RequestRouter = Callable[[ModuleRequest], ModuleRequest | None]`: función
  síncrona que inspecciona una solicitud y devuelve una solicitud para su
  módulo destino si la reconoce. `None` significa “esta ruta no coincide”:
  el Core prueba la siguiente ruta y, si ninguna coincide, despacha al módulo
  predeterminado. `None` no cancela ni detiene el flujo.

Si un callback o enrutador lanza una excepción, esta se propaga al llamador.
El Core no ejecuta callbacks en segundo plano.

## Protocolo `Module`

Cada módulo expone un `module_id` de tipo `str` y los métodos `start`,
`handle` y `stop`.

### Orden y fallos del ciclo de vida

- `start()` prepara los recursos. Si falla después de adquirir recursos
  parciales, el propio módulo debe liberarlos antes de propagar el error.
- `handle(request, emit)` solo debe llamarse después de que `start()` haya
  finalizado correctamente; el Core rechaza el despacho a un módulo no iniciado
  con `RuntimeError`.
- El módulo decide qué excepción usar para una acción o payload inválido; no
  hay una excepción de dominio impuesta por el protocolo. Una excepción de
  `handle` se registra y se vuelve a propagar.
- `stop()` libera los recursos. El Core lo llama en orden inverso por cada
  inicio completado; si falla, puede reintentarlo en una llamada posterior.
  Debe tolerar repetición incluso si un intento anterior falló parcialmente.

El protocolo no exige `thread-safety`. El Core llama los métodos y `emit` de
forma síncrona y no serializa llamadas concurrentes; un módulo usado desde
varios hilos debe sincronizar su propio estado.

## Ejemplo de interacción

```python
request = ModuleRequest("greet", {"name": "Ada"})
response = module.handle(request, emit=None)
text = response.payload["text"]
```

Este fragmento representa una interacción posterior a `module.start()`. En el
uso normal, `Core.dispatch` comprueba el estado del módulo y valida que la
respuesta sea `ModuleResponse`.
