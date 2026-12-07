# `core/core.py` — fachada `Core`

`Core` es el punto público de coordinación. Compone internamente un registro,
un gestor de ciclo de vida y un despachador; las aplicaciones normalmente
interactúan solo con esta clase.

## API pública

- `Core(idle_timeout=120)`: crea un coordinador vacío y define los segundos
  sin solicitudes antes de descargar un módulo.
- `register_module(module)`: registra un módulo antes del inicio. Si se llama
  mientras está iniciado, lanza `RuntimeError`; el registro valida el
  identificador, la interfaz requerida y los duplicados.
- `register_module_factory(module_id, factory)`: registra una fábrica; el
  módulo se crea en el primer despacho hacia ese identificador.
- `register_route(module_id, router)`: registra una ruta hacia un módulo que
  ya está registrado (como instancia o fábrica). También está prohibido
  mientras el Core está iniciado.
- `start()`: activa el coordinador, sin iniciar los módulos registrados.
- `dispatch(module_id, request, emit=None)`: envía una solicitud a un módulo.
  Inicia el módulo bajo demanda y lo descarga tras el tiempo de inactividad.
- `dispatch_routed(default_module_id, request, emit=None)`: aplica las rutas
  en orden de registro; usa el módulo predeterminado si ninguna devuelve una
  solicitud.
- `stop()`: intenta detener los módulos iniciados; conserva los que fallen para
que una llamada posterior pueda reintentar su cierre.

## Orden de uso y ciclo de vida

El flujo requerido es registrar módulos/fábricas y rutas, llamar a `start` y
después despachar. `start` no se puede invocar dos veces sin un `stop`
intermedio: el segundo inicio lanza `RuntimeError`. El primer despacho inicia
el módulo destino; solicitudes simultáneas evitan que se descargue hasta que
todas terminen. Tras `idle_timeout` segundos sin solicitudes, el Core lo
detiene, salvo que el módulo exponga `is_busy()` y reporte trabajo en segundo
plano. Después de `stop`, se puede iniciar el Core de nuevo.

Si falla el inicio de un módulo, el despacho propaga el error y el módulo no
queda marcado como iniciado. El módulo debe limpiar los recursos parciales
antes de propagarlo.

`stop` intenta detener todos los módulos iniciados aunque algunos fallen.
Conserva como activos los módulos cuya detención falló, para que se puedan
reintentar en una llamada posterior, y lanza un `ExceptionGroup` por cada
intento fallido. Mientras queden módulos pendientes, no se permite reiniciar o
registrar componentes. Tras una detención normal, llamadas adicionales a
`stop` no tienen efecto.

## Errores visibles al llamador

- `RuntimeError`: registro después del inicio, inicio repetido o despacho antes
  de iniciar el Core.
- `KeyError`: módulo destino inexistente.
- `TypeError`: una solicitud no es `ModuleRequest`, una ruta devuelve algo
  distinto de `ModuleRequest`/`None`, un módulo emite algo distinto de
  `ModuleEvent` o devuelve algo distinto de `ModuleResponse`.
- `ValueError`: un evento declara un `source` distinto del módulo que lo emitió.
- Errores de detención: se agrupan en `ExceptionGroup`; los módulos que fallan
  permanecen activos para permitir reintentar `stop`.
- Excepciones del módulo, enrutador o consumidor de eventos: se propagan sin
  convertirse en una respuesta exitosa.
- `ExceptionGroup`: errores de detención; los módulos también pueden agrupar
  fallos propios durante su inicio o limpieza.

Los mensajes de diagnóstico del Core se escriben en la salida estándar.

## Concurrencia

El Core sincroniza el inicio, el conteo de solicitudes y las descargas; no
serializa los métodos `handle` de un módulo. Las operaciones y callbacks son
síncronos, por lo que la aplicación y cada módulo deben controlar el acceso
concurrente a su propio estado.

El Core no conoce Tkinter ni gestiona ventanas. La capa de aplicación conserva
ese límite y la interfaz debe mantener las operaciones de widgets en su hilo
principal; el trabajo que pueda bloquearse se ejecuta en trabajadores y sus
resultados se devuelven a la interfaz mediante una cola o callback apropiado.

Consulta [los contratos](contracts.md), [el despacho](dispatcher.md),
[el ciclo de vida](lifecycle.md) y [el registro](registry.md) para el detalle
de cada componente.
