# `core/registry.py` — registro de módulos y rutas

`ModuleRegistry` almacena instancias, fábricas diferidas y enrutadores. No
inicia ni detiene módulos y no ejecuta rutas al registrarlas.

## Registro de módulos

`register_module(module)` exige un `module_id` de texto no vacío, sin espacios
al principio o al final. También valida que `start`, `handle` y `stop` sean
invocables antes de guardar el módulo.

- Un identificador inválido o duplicado produce `ValueError`.
- Un módulo sin alguno de los métodos requeridos produce `TypeError`.
- `register_factory(module_id, factory)` guarda una fábrica invocable sin
  ejecutarla. Al primer `get_module(module_id)`, se crea y valida una instancia
  cuyo `module_id` debe coincidir; si la fábrica falla, se propaga el error.
- `get_module(module_id)` devuelve la instancia registrada o creada, o lanza
  `KeyError`.
- `has_module(module_id)` comprueba si existe una instancia o fábrica.
- `modules()` devuelve una instantánea de las instancias ya creadas.

No se impone formato sintáctico. Se recomienda un identificador estable en
`snake_case`, en minúsculas, por ejemplo `music_player`; las búsquedas son
sensibles a mayúsculas.

## Registro de rutas

`register_route(module_id, router)` requiere que el módulo destino (o su
fábrica) esté registrado y que `router` sea invocable. Un destino ausente produce `KeyError`;
un enrutador no invocable produce `TypeError`. Las rutas se conservan en orden
de registro, y `routes()` devuelve una instantánea de ese orden.

El registro no comprueba el tipo de retorno del enrutador ni que el destino
esté iniciado. En despacho, `ModuleDispatcher` exige que el resultado sea
`ModuleRequest` o `None`, y que el módulo destino esté activo.

## Mutabilidad y concurrencia

Las instantáneas de `modules()` y `routes()` no exponen directamente las listas
internas, aunque los módulos y callbacks referenciados siguen siendo los
objetos originales. El registro no usa bloqueos y no ofrece garantías de
seguridad entre hilos. La fachada `Core` impide altas mientras está iniciada;
`ModuleRegistry`, usado directamente, no impone esa regla.
