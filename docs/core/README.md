# Core

El Core coordina módulos sin depender de sus implementaciones concretas. Su
responsabilidad se divide entre contratos, registro, ciclo de vida y despacho.

## Recorrido recomendado

1. Crear una instancia de `Core`.
2. Registrar módulos con `register_module` o fábricas diferidas con
   `register_module_factory`.
3. Registrar las rutas opcionales con `register_route`.
4. Llamar a `start`; esto deja al Core listo sin iniciar módulos.
5. Usar `dispatch` o `dispatch_routed`; el módulo destino se inicia bajo
   demanda y se descarga tras el tiempo de inactividad configurado.
6. Llamar a `stop` al terminar, normalmente desde un bloque `finally`.

No se deben registrar módulos ni rutas mientras el Core está iniciado. Los
identificadores deben ser texto no vacío y no tener espacios externos; las
acciones y nombres de evento también deben ser texto no vacío. Todos son
sensibles a mayúsculas y minúsculas. Como convención del proyecto, se recomienda
usar `snake_case` para `module_id`, acciones simples en `snake_case` y acciones
compuestas con segmentos separados por puntos, como `profile.get` o
`search.begin`. Los nombres de evento usan el mismo estilo compuesto, como
`chat.chunk`. Los payloads se copian superficialmente y se exponen como mapas
de solo lectura.

El Core es intencionalmente independiente de los módulos de THANIA: no carga
preferencias de modelos ni conoce sus bases de datos. El lanzador compone esas
dependencias e inyecta despachadores cuando un módulo necesita solicitar
operaciones de otro. Los módulos usan `Core.dispatch` en vez de invocar
directamente métodos de otros módulos.

Los contratos compartidos tampoco incorporan campos específicos de un módulo.
Por ejemplo, el origen de una reproducción (manual, playlist o autoplay) y la
protección de las canciones añadidas por la persona pertenecen al módulo de
música: el controlador musical asigna y conserva esos datos, mientras que Core
solo valida y despacha las solicitudes y respuestas genéricas.

El ciclo de vida conserva el contrato de carga bajo demanda. La música se
mantiene activa mientras haya reproducción, cola, búsquedas o una sesión
pendiente; la voz solo inicia su trabajador si la escucha está habilitada.
Los módulos que consultan estado de otro módulo deben hacerlo por
`Core.dispatch`, sin acoplar sus tipos internos.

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
de eventos se ejecutan en el hilo que realiza la llamada. Core usa temporizadores
para descargar módulos inactivos y bloqueos para coordinar transiciones; el
cierre espera a que terminen los despachos síncronos activos, pero no serializa
llamadas simultáneas a `handle`. Cada módulo debe sincronizar su propio estado
cuando se use desde varios hilos y liberar su trabajo en segundo plano desde
`stop()`.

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
