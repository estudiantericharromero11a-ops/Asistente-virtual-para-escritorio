# `core/lifecycle.py` — ciclo de vida

`ModuleLifecycle` lleva el estado de ejecución del Core y el orden de los
módulos que iniciaron correctamente.

## Inicio

`start()` lanza `RuntimeError` si el Core ya está iniciado. En otro caso, marca
el Core como activo e inicia los módulos en orden de registro. Un módulo solo
se considera iniciado después de que su `start()` retorna normalmente.

Si falla un inicio, el Core intenta detener, en orden inverso, los módulos que
sí habían iniciado. El error original se propaga si la limpieza termina; si
esta también falla, se lanza un `ExceptionGroup` que contiene ambos errores.
El módulo cuyo `start()` falló no se añade a la lista de módulos que Core
detiene. Por tanto, ese módulo debe limpiar sus propios recursos parciales
antes de propagar el error.

## Detención

`stop()` intenta detener todos los módulos iniciados en orden inverso, incluso
si alguno lanza una excepción. Los módulos detenidos correctamente se retiran
del estado activo; los que fallan se conservan para que una llamada posterior
a `stop()` pueda reintentar su cierre. Si queda algún módulo pendiente, el Core
permanece marcado como activo y no permite iniciar de nuevo ni registrar
módulos. Cada intento lanza un `ExceptionGroup` con los errores recopilados.

Tras una detención normal, `stop()` puede llamarse otra vez sin efectos. Para
que los reintentos sean seguros, la implementación de `stop()` de cada módulo
debe tolerar repetición incluso si un intento anterior falló parcialmente.

## Estado

- `running`: indica si el Core está marcado como activo.
- `is_started(module_id)`: indica si el inicio de ese módulo terminó
  correctamente y todavía requiere limpieza, incluido un cierre que falló.

El estado y la lista interna no están protegidos para acceso concurrente.
`start` y `stop` son operaciones síncronas; deben coordinarse desde un único
hilo o sincronizarse externamente.
