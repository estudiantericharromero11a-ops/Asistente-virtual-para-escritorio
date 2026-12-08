# `core/lifecycle.py` — ciclo de vida

`ModuleLifecycle` activa módulos únicamente cuando Core despacha una solicitud.
`start()` marca el coordinador como disponible, sin iniciar los módulos
registrados; `acquire(module_id)` crea la instancia diferida si corresponde,
ejecuta su `start()` y registra el despacho en curso. `release(module_id)`
programa la descarga cuando termina la última solicitud activa.

## Inactividad y trabajo en segundo plano

El tiempo predeterminado es de 120 segundos, configurable al construir `Core`.
Una nueva solicitud cancela el temporizador anterior. Cuando vence, el módulo
se detiene solo si no hay solicitudes activas. Si implementa `is_busy()` y
devuelve `True`, Core conserva el módulo y vuelve a comprobarlo tras el mismo
intervalo. THANIA usa esta protección para la reproducción, la cola y la
ventana del reproductor musical.

Los errores de inicio se propagan al despacho que intentó activar el módulo.
Los errores de descarga automática se registran y se reintentan en el siguiente
intervalo. El cierre explícito con `stop()` cancela los temporizadores, rechaza nuevos
despachos y espera a que terminen los que ya están en curso. Después detiene en
orden inverso todos los módulos activos; conserva los fallidos para permitir un
nuevo intento.

## Estado y concurrencia

- `running`: indica que el Core acepta despachos.
- `is_started(module_id)`: indica que el módulo ya inició y requiere descarga.
- El ciclo de vida protege transiciones, solicitudes en curso, temporizadores y
  cierre con un bloqueo. `stop()` deja de aceptar nuevos despachos y espera a
  que terminen los que ya están en curso antes de detener módulos. No serializa
  `handle`; cada módulo debe proteger su propio estado frente a despachos
  concurrentes. El trabajo en segundo plano posterior al retorno de `handle`
  debe gestionarse en el propio módulo y liberarse desde `stop()`.
- `stop()` no puede invocarse desde un despacho activo en el mismo hilo; hacerlo
  lanza `RuntimeError` en vez de bloquear esperando a que termine esa solicitud.
