# `modules/music_module/adapter.py` — adaptador `MusicModule`

`MusicModule` implementa el contrato del Core y tiene el identificador
`musica`. Usa `yt_dlp` para buscar y `webbrowser` para abrir el resultado.

## Ciclo de vida

`start()` no abre conexiones ni prepara recursos persistentes; solo registra
que el módulo está listo. `stop()` registra el cierre. El Core debe llamar
`start()` antes del despacho. El módulo no mantiene estado propio entre
solicitudes y no necesita que `stop()` libere recursos adquiridos durante
`handle`.

## `handle(request, emit)`

1. Ignora `emit`; este módulo no genera eventos.
2. Rechaza acciones distintas de `play` con `ValueError`.
3. Exige que `payload["query"]` sea `str`; de lo contrario, lanza `ValueError`.
4. Si la consulta está vacía tras `strip()`, devuelve un `ModuleResponse` con
   un mensaje de ayuda y no realiza búsqueda.
5. Busca `ytsearch1:<consulta>` con opciones para no descargar el video y
   suprimir salida informativa.
6. Elige la primera entrada con forma de diccionario. Si no hay entrada o no
   tiene un ID de video no vacío, lanza `LookupError`.
7. Usa el título encontrado o, si no es válido, la consulta como título
   alternativo; abre la URL del video con reproducción automática solicitada.
8. Si `webbrowser.open` devuelve `False`, lanza `RuntimeError`. Si devuelve
   valor verdadero, devuelve un mensaje en `ModuleResponse({"text": ...})`.

No traduce excepciones de `yt-dlp`, de `webbrowser` ni errores del sistema.
La URL se construye a partir del ID y se codifica con `quote`; la consulta se
recorta antes de buscar.

## Concurrencia

Las llamadas a búsqueda y navegador son síncronas. La clase no coordina ni
serializa llamadas simultáneas; el Core tampoco promete seguridad entre hilos.
