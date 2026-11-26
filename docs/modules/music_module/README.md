# `modules/music_module`

El módulo de música implementa el contrato del Core con el identificador
`musica`. Busca el primer resultado de YouTube mediante `yt-dlp` y pide al
navegador predeterminado que lo abra.

## Ciclo de vida y operación

`start()` no reserva recursos persistentes; registra que está preparado.
`handle()` requiere que el Core ya haya iniciado el módulo y acepta únicamente
la acción `play`.

La acción exige `payload["query"]` de tipo `str`. Si la cadena está vacía o
solo contiene espacios, devuelve un mensaje de ayuda sin consultar YouTube.
En otro caso busca un resultado con `ytsearch1`, valida que haya una entrada
con un ID de video y abre su URL con `autoplay=1`. Devuelve `{"text": ...}`
para que la aplicación pueda mostrar el resultado.

El evento `emit` se acepta por el contrato común, pero no se usa. Las
operaciones de búsqueda y apertura del navegador son síncronas. El módulo no
implementa bloqueos ni ofrece garantías de seguridad entre hilos.

## Errores

- `ValueError` para una acción distinta de `play` o para una consulta que no
  sea una cadena.
- `LookupError` si no existe un resultado utilizable o si falta el ID del
  video.
- `RuntimeError` si `webbrowser.open` informa que no pudo abrir el destino.
- Los errores de `yt-dlp` y del sistema de navegador se propagan.

## Archivos

- [Paquete](package.md)
- [Adaptador `MusicModule`](adapter.md)

## Ejemplo

```python
from core.contracts import ModuleRequest
from modules.music_module.adapter import MusicModule

module = MusicModule()
module.start()
try:
    result = module.handle(
        ModuleRequest("play", {"query": "Viva la Vida - Coldplay"}),
        emit=None,
    )
    print(result.payload["text"])
finally:
    module.stop()
```

En el flujo de la aplicación, la solicitud llega desde `main.py` al detectar
un evento multimedia de IA.
