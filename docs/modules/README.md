# Módulos funcionales

Estas páginas documentan los módulos de IA, memoria, música, búsqueda laboral
e interfaz.

- [IA_module](IA_module/README.md): adaptador, contexto, clasificación de
  intención, Ollama, personalidad, memoria recuperada y política de respuesta.
- [memory_module](memory_module/README.md): recuerdos explícitos y búsqueda
  semántica local con SQLite y Ollama.
- [music_module](music_module/README.md): búsqueda musical en línea,
  reproducción local por streaming y biblioteca separada por perfiles.
- [job_module](job_module/README.md): búsqueda, perfil local y análisis de
  ofertas con Ollama. Está temporalmente desactivado en la aplicación.
- [Interfaz](interface/README.md): preferencias visuales y personalización de
  tema, colores, tipografía y selección local de modelos Ollama.
- [Preferencias de modelos](../../modules/model_settings.py): catálogo local,
  persistencia y selección de modelos por función; `requests` se carga solo al
  consultar Ollama.
- [Lanzador principal](../main.md): integración y flujo de la aplicación.
