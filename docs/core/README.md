# Core

El Core coordina módulos sin depender de sus implementaciones concretas. Su
responsabilidad se divide entre contratos, registro, ciclo de vida y despacho.

## Recorrido recomendado

1. Crear una instancia de `Core`.
2. Registrar todos los módulos con `register_module`.
3. Registrar las rutas opcionales con `register_route`.
4. Llamar a `start` y esperar a que finalice correctamente.
5. Usar `dispatch` o `dispatch_routed`.
6. Llamar a `stop` al terminar, normalmente desde un bloque `finally`.

No se deben registrar módulos ni rutas mientras el Core está iniciado. El Core
no impone un formato sintáctico a los identificadores, acciones o eventos: son
cadenas sensibles a mayúsculas y minúsculas. Como convención del proyecto, se
recomienda usar `snake_case` para `module_id` y acciones, y nombres de evento
con espacio de nombres separados por puntos, como `chat.chunk`. Las rutas y
los consumidores deben acordar los nombres y el contenido de cada payload.

## Ejemplo mínimo

```python
from core.contracts import ModuleRequest, ModuleResponse
from core.core import Core


class Greeter:
    module_id = "greeter"

    def start(self) -> None:
        pass

    def handle(self, request, emit) -> ModuleResponse:
        if request.action != "greet":
            raise ValueError(f"Acción no soportada: {request.action}")
        return ModuleResponse({"text": f"Hola, {request.payload['name']}"})

    def stop(self) -> None:
        pass


core = Core()
core.register_module(Greeter())
try:
    core.start()
    response = core.dispatch(
        "greeter", ModuleRequest("greet", {"name": "Ada"})
    )
    print(response.payload["text"])
finally:
    core.stop()
```

En código de aplicación, los métodos del módulo deben implementar los tipos
indicados en los contratos. El ejemplo omite anotaciones en `handle` únicamente
para mantenerlo breve.

## Concurrencia y callbacks

La API es síncrona: `start`, `handle`, `stop`, los enrutadores y los callbacks
de eventos se ejecutan en el hilo que realiza la llamada. El Core no crea
tareas ni hilos, no usa bloqueos y no garantiza seguridad entre hilos. Si varias
llamadas concurrentes acceden al mismo Core o módulo, la aplicación y cada
módulo deben gestionar la sincronización necesaria. No se debe asumir que
`handle` se serializa frente a otras llamadas.

Los eventos emitidos durante `handle` se entregan inmediatamente al callback
`emit`. Si no se proporciona callback, se cuentan pero no se entregan a ningún
consumidor.

## Referencia por archivo

- [Contratos y tipos compartidos](contracts.md)
- [Fachada `Core`](core.md)
- [Despacho y enrutamiento](dispatcher.md)
- [Ciclo de vida](lifecycle.md)
- [Registro](registry.md)
- [Salida de procesos](process_log.md)
