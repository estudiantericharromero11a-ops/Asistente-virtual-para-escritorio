# `modules/IA_module/main.py` — puente de compatibilidad

Este archivo no implementa el lanzador de la aplicación. Importa y delega a
`main.main` en la raíz del proyecto.

Cuando se ejecuta directamente y no forma parte de un paquete, añade a
`sys.path` el directorio `modules` (el segundo padre de este archivo), luego
ejecuta `from main import main`. Esa importación resuelve un módulo llamado
`main` según el orden actual de `sys.path`; el archivo no garantiza por sí
mismo que se importe el `main.py` de la raíz si el directorio del proyecto no
está disponible antes en el path. Si se ejecuta como módulo de un paquete, no
modifica `sys.path`.

El bloque `__main__` llama a la función importada. La lógica de inicio,
integración y cierre de la aplicación está en [el lanzador principal](../../main.md).
Los errores de importación y las excepciones de `main()` se propagan.
