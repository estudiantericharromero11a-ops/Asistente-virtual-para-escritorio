# `core/process_log.py` — salida de procesos

Este módulo centraliza los mensajes de proceso de THANIA para que la consola
muestre un formato consistente sin cambiar el flujo de la aplicación.

## Formato

Las líneas de proceso incluyen fecha y hora con milisegundos, componente,
nivel y un indicador visual opcional:

```text
2026-11-25 23:17:12,778 - ia.adapter            - INFO  - [OK] Contexto preparado
```

`log_process(componente, mensaje, status=...)` admite `RUN`, `OK`, `WARN` y
`ERROR`. No se registran automáticamente los textos enviados por el usuario;
los mensajes existentes informan metadatos de proceso, como cantidad de
caracteres, componente y tipo de operación.

`print_banner(titulo)` muestra encabezados para inicio y cierre.
`print_stage(actual, total, descripción)` muestra etapas numeradas y valida
que el índice esté dentro del total. Un bloqueo compartido evita que las
líneas generadas desde hilos diferentes se mezclen.

## Uso en THANIA

El lanzador muestra tres etapas de preparación y la IA muestra etapas de
análisis, generación y finalización por cada solicitud conversacional. Core,
Ollama, interfaz y música emplean el mismo formato para informar actividad,
éxitos, advertencias y errores.
