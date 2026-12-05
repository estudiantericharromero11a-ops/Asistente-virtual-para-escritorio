# `core/core.py` — fachada `Core`

`Core` es el punto público de coordinación. Compone internamente un registro,
un gestor de ciclo de vida y un despachador; las aplicaciones normalmente
interactúan solo con esta clase.

## API pública

- `Core()`: crea un coordinador vacío.
- `register_module(module)`: registra un módulo antes del inicio. Si se llama
  mientras está iniciado, lanza `RuntimeError`; el registro valida el
  identificador, la interfaz requerida y los duplicados.
- `register_route(module_id, router)`: registra una ruta hacia un módulo que
  ya existe. También está prohibido mientras el Core está iniciado.
- `start()`: inicia los módulos registrados en orden de registro.
- `dispatch(module_id, request, emit=None)`: envía una solicitud a un módulo.
- `dispatch_routed(default_module_id, request, emit=None)`: aplica las rutas
  en orden de registro; usa el módulo predeterminado si ninguna devuelve una
  solicitud.
- `stop()`: intenta detener los módulos iniciados; conserva los que fallen para
que una llamada posterior pueda reintentar su cierre.

## Orden de uso y ciclo de vida

El flujo requerido es registrar módulos y rutas, llamar a `start` y solo
entonces despachar. `start` no se puede invocar dos veces sin un `stop`
intermedio: el segundo inicio lanza `RuntimeError`. Después de `stop`, se puede
iniciar el Core de nuevo; también se pueden registrar módulos y rutas mientras
está detenido.

Si falla el inicio de un módulo, `start` propaga el error original tras intentar
detener los que ya habían iniciado. Si también falla esa limpieza, se lanza un
`ExceptionGroup` con ambos errores. En Python anterior a 3.11,
`ExceptionGroup` no está disponible.

`stop` intenta detener todos los módulos iniciados aunque algunos fallen.
Conserva como activos los módulos cuya detención falló, para que se puedan
reintentar en una llamada posterior, y lanza un `ExceptionGroup` por cada
intento fallido. Mientras queden módulos pendientes, no se permite reiniciar o
registrar componentes. Tras una detención normal, llamadas adicionales a
`stop` no tienen efecto.

## Errores visibles al llamador

- `RuntimeError`: registro después del inicio, inicio repetido o despacho antes
  de que el Core/módulo esté iniciado.
- `KeyError`: módulo destino inexistente.
- `TypeError`: una solicitud no es `ModuleRequest`, una ruta devuelve algo
  distinto de `ModuleRequest`/`None`, un módulo emite algo distinto de
  `ModuleEvent` o devuelve algo distinto de `ModuleResponse`.
- `ValueError`: un evento declara un `source` distinto del módulo que lo emitió.
- Errores de detención: se agrupan en `ExceptionGroup`; los módulos que fallan
  permanecen activos para permitir reintentar `stop`.
- Excepciones del módulo, enrutador o consumidor de eventos: se propagan sin
  convertirse en una respuesta exitosa.
- `ExceptionGroup`: errores de detención, o combinación de fallo de inicio y
  fallo de limpieza.

Los mensajes de diagnóstico del Core se escriben en la salida estándar.

## Concurrencia

La fachada no ofrece seguridad entre hilos ni garantiza exclusión mutua entre
despachos. Las operaciones y callbacks son síncronos; la aplicación debe
controlar el acceso concurrente si comparte un Core o un módulo entre hilos.

Consulta [los contratos](contracts.md), [el despacho](dispatcher.md),
[el ciclo de vida](lifecycle.md) y [el registro](registry.md) para el detalle
de cada componente.
