"""Reconocimiento de solicitudes de búsqueda laboral en el chat."""

import json
import re

from modules.model_settings import load_model_preferences

_CANDIDATE = re.compile(
    r"\b(?:trabajos?|empleos?|vacantes?|ofertas?\s+laborales?)\b",
    flags=re.IGNORECASE,
)
_SEARCH_ACTION = re.compile(
    r"\b(?:busca(?:r|ndo)?|busco|busque|encuentra|encontrar|"
    r"muestra|mu[eé]strame|revisa|revisar)\b",
    flags=re.IGNORECASE,
)
_FORMAT = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["job_search", "chat"]},
        "query": {"type": "string"},
    },
    "required": ["intent", "query"],
    "additionalProperties": False,
}
_PROFILE_PREFIX = "/perfil empleo"


def parse_job_command(texto: str) -> tuple[str, dict[str, object]] | None:
    """Interpreta comandos locales para consultar perfil o alertas."""
    command = texto.strip()
    if command.casefold() == "/alertas empleo":
        return "jobs.red_flags", {}
    if command.casefold() == _PROFILE_PREFIX:
        return "jobs.profile.get", {}
    if not command.casefold().startswith(_PROFILE_PREFIX + " "):
        return None

    fields: dict[str, object] = {}
    raw_fields = command[len(_PROFILE_PREFIX):].strip()
    for pair in raw_fields.split(";"):
        if "=" not in pair:
            raise ValueError(
                "Formato de perfil: /perfil empleo skills=Python,React; "
                "seniority=Senior; modality=Remoto; location=Colombia"
            )
        key, value = (part.strip() for part in pair.split("=", 1))
        if key not in {"skills", "seniority", "modality", "location", "minimum_salary"}:
            raise ValueError(f"Campo de perfil desconocido: {key}")
        if key in fields:
            raise ValueError(f"Campo de perfil repetido: {key}")
        if key == "minimum_salary":
            if value.casefold() in {"", "ninguno", "null"}:
                fields[key] = None
            else:
                try:
                    fields[key] = int(value)
                except ValueError as error:
                    raise ValueError("minimum_salary debe ser un entero") from error
        else:
            fields[key] = value
    return "jobs.profile.update", fields


def detectar_busqueda_empleo(
    texto: str,
    *,
    model: str | None = None,
) -> str | None:
    """Reconoce búsquedas explícitas y clasifica menciones laborales ambiguas."""
    termino = _CANDIDATE.search(texto)
    if termino is None:
        return None

    if _SEARCH_ACTION.search(texto) is not None:
        query = texto[termino.end():]
        query = re.sub(
            r"^\s*(?:(?:para?|de|como)\s+)+",
            "",
            query,
            flags=re.IGNORECASE,
        )
        return query.strip(" \t\r\n,.;:!?¿¡")

    response = _ollama_chat(
        model=model or load_model_preferences().classification_model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Decide si el usuario pide buscar, encontrar o revisar "
                    "vacantes/ofertas de empleo. Una pregunta conceptual sobre "
                    "trabajo no es búsqueda. Responde JSON. Si solicita una "
                    "búsqueda, query contiene tecnologías, cargo, ubicación o "
                    "modalidad mencionados; si no menciona ninguno, usa cadena "
                    "vacía para buscar según el perfil guardado."
                ),
            },
            {"role": "user", "content": texto},
        ],
        format=_FORMAT,
        options={"temperature": 0, "num_predict": 120, "num_ctx": 2048},
    )
    try:
        result = json.loads(response["message"]["content"])
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("Ollama devolvió una intención laboral inválida") from error
    if not isinstance(result, dict):
        raise ValueError("La intención laboral debe ser un objeto JSON")
    if result.get("intent") == "chat":
        return None
    if result.get("intent") != "job_search":
        raise ValueError("Ollama devolvió una intención laboral desconocida")
    query = result.get("query")
    if not isinstance(query, str):
        raise ValueError("La consulta laboral debe ser texto")
    return query.strip()


def _ollama_chat(**kwargs: object) -> object:
    from modules.IA_module.ollama_server import chat_ollama

    return chat_ollama(**kwargs)
