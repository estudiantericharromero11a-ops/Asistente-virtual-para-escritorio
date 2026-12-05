# `core/dispatcher.py` — despacho y enrutamiento

`ModuleDispatcher` aplica las verificaciones de destino y estado antes de
llamar al método `handle` del módulo.

## Despacho directo: `dispatch`

1. Comprueba que `request` sea `ModuleRequest`; si no, lanza `TypeError`.
2. Comprueba que `module_id` esté registrado; si no, lanza `KeyError`.
3. Comprueba que el Core esté iniciado y que el módulo haya completado
   `start`; si no, lanza `RuntimeError`.
4. Llama sincrónicamente a `module.handle(request, reenviar_evento)`.
5. Verifica que el resultado sea `ModuleResponse`; de lo contrario, lanza
   `TypeError`.

Los errores que ocurren dentro de `handle` (incluidos errores del callback
`emit`) y el tipo de respuesta incorrecto se registran en la salida estándar y
se vuelven a lanzar.

El Core siempre proporciona al módulo un callback interno. Cada evento debe ser
`ModuleEvent` y su `source` debe coincidir con `module_id`; de lo contrario,
lanza `TypeError` o `ValueError`. Cada evento válido se cuenta; si el llamador
proporcionó `emit`, se reenvía inmediatamente. Si no lo proporcionó, no se
entrega al consumidor. Una excepción de `emit` se propaga dentro de `handle` y
puede interrumpir el procesamiento del módulo.

## Despacho enrutado: `dispatch_routed`

Valida que la solicitud sea `ModuleRequest` y requiere que el Core esté
iniciado. Recorre las rutas en el orden en que se registraron:

- `None`: la ruta no coincide; se prueba la siguiente.
- `ModuleRequest`: se despacha esa solicitud al módulo asociado a la ruta.
- Otro tipo: lanza `TypeError`.

Si ninguna ruta coincide, se despacha la solicitud original al
`default_module_id`. Una excepción del enrutador se propaga y detiene el
recorrido. El destino de cada ruta se valida al registrarla como existente,
pero también debe estar iniciado al despachar; de lo contrario, se lanza
`RuntimeError`.

Los nombres de módulo son cadenas sensibles a mayúsculas y el componente no
aplica convenciones ni transforma identificadores, acciones o eventos.

## Garantías de ejecución

El despacho, los enrutadores y los callbacks de evento son síncronos y se
ejecutan en el hilo llamador. No hay cola, tarea asíncrona, bloqueo ni garantía
de que llamadas concurrentes a `handle` se serialicen.
