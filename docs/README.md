# Documentación

- [Core](core/README.md): contratos, registro, ciclo de vida y despacho de módulos.
- [Módulos](modules/README.md): documentación de IA, música, memoria, voz e interfaz.
- [Lanzador principal](main.md): inicio de la aplicación e integración del Core con la interfaz.

## Estado actual

La documentación describe la implementación vigente: conversaciones
persistentes, chat por streaming, memoria local, reproducción musical,
reconocimiento de voz local, ajustes temáticos y reproductor compacto.
Las funciones que dependan de Ollama, VLC, Internet o dispositivos de entrada
requieren esas dependencias externas.

## Actualización documental

La documentación principal fue alineada con las capacidades vigentes:
conversaciones SQLite persistentes, voz con apodos y entradas múltiples,
VAD local, exclusión de loopback, supresión y monitorización de voz a tiempo
real, reproductor flotante temático y controles musicales independientes.
Las páginas técnicas específicas deben seguir consultándose para contratos y
formatos internos.
