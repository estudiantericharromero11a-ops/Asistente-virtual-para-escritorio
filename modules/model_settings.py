"""Preferencias de modelos Ollama compartidas por la aplicación."""

import json
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Literal

from core.process_log import log_process

OLLAMA_URL = "http://localhost:11434"
DEFAULT_CHAT_MODEL = "gemma3:270m"
DEFAULT_CLASSIFICATION_MODEL = DEFAULT_CHAT_MODEL
DEFAULT_EMBEDDING_MODEL = "embeddinggemma"
DEFAULT_TEMPERATURE = 0.7
DEFAULT_NUM_CTX = 2048
DEFAULT_MAX_RESPONSE_TOKENS = 700


@dataclass
class ModelPreferences:
    """Modelos configurables para conversación, clasificación y embeddings."""

    chat_model: str = DEFAULT_CHAT_MODEL
    classification_model: str = DEFAULT_CLASSIFICATION_MODEL
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    temperature: float = DEFAULT_TEMPERATURE
    num_ctx: int = DEFAULT_NUM_CTX
    max_response_tokens: int = DEFAULT_MAX_RESPONSE_TOKENS


@dataclass(frozen=True)
class LocalModel:
    """Modelo instalado localmente y capacidades que anuncia Ollama."""

    name: str
    capabilities: tuple[str, ...] = ()

    def supports(self, role: Literal["chat", "classification", "embedding"]) -> bool:
        if not self.capabilities:
            if role == "embedding":
                return "embed" in self.name.casefold()
            return True
        capabilities = {capability.casefold() for capability in self.capabilities}
        if role == "embedding":
            return bool(capabilities & {"embedding", "embeddings"})
        return bool(capabilities & {"completion", "chat"})


def model_settings_path() -> Path:
    """Devuelve la ruta de preferencias de modelos para el usuario actual."""
    return Path.home() / ".thania" / "models.json"


def default_model_preferences() -> ModelPreferences:
    """Devuelve las opciones de modelos iniciales de THANIA."""
    return ModelPreferences()


def validate_model_preferences(value: object) -> ModelPreferences:
    """Valida las etiquetas Ollama configuradas por el usuario."""
    if isinstance(value, ModelPreferences):
        settings = asdict(value)
    elif isinstance(value, dict):
        settings = value
    else:
        raise ValueError("Las preferencias de modelos deben ser un objeto JSON")

    defaults = default_model_preferences()
    chat_model = _validate_model_name(
        settings.get("chat_model", defaults.chat_model),
        "chat_model",
    )
    classification_model = _validate_model_name(
        settings.get("classification_model", defaults.classification_model),
        "classification_model",
    )
    embedding_model = _validate_model_name(
        settings.get("embedding_model", defaults.embedding_model),
        "embedding_model",
        allow_empty=True,
    )
    temperature = settings.get("temperature", defaults.temperature)
    if (
        isinstance(temperature, bool)
        or not isinstance(temperature, (int, float))
        or not math.isfinite(temperature)
        or not 0 <= temperature <= 2
    ):
        raise ValueError("'temperature' debe ser un número entre 0 y 2")
    num_ctx = _validate_integer_setting(
        settings.get("num_ctx", defaults.num_ctx),
        "num_ctx",
        minimum=512,
        maximum=32768,
    )
    max_response_tokens = _validate_integer_setting(
        settings.get("max_response_tokens", defaults.max_response_tokens),
        "max_response_tokens",
        minimum=64,
        maximum=4096,
    )
    return ModelPreferences(
        chat_model=chat_model,
        classification_model=classification_model,
        embedding_model=embedding_model,
        temperature=float(temperature),
        num_ctx=num_ctx,
        max_response_tokens=max_response_tokens,
    )


def update_model_preferences(
    target: ModelPreferences,
    source: ModelPreferences,
) -> None:
    """Actualiza una instancia compartida sin romper las referencias activas."""
    for field in fields(ModelPreferences):
        setattr(target, field.name, getattr(source, field.name))


def install_local_model(
    name: str,
    on_progress: Callable[[str, int | None, int | None], None] | None = None,
) -> None:
    """Descarga un modelo desde Ollama e informa el progreso si se solicita."""
    model_name = _validate_model_name(name, "model_name")
    import ollama

    from modules.IA_module.ollama_server import asegurar_ollama

    asegurar_ollama()
    progress_stream = ollama.pull(model_name, stream=True)
    for progress in progress_stream:
        if on_progress is None:
            continue
        completed = getattr(progress, "completed", None)
        total = getattr(progress, "total", None)
        on_progress(
            str(getattr(progress, "status", "Descargando")),
            completed if isinstance(completed, int) else None,
            total if isinstance(total, int) else None,
        )


def load_model_preferences(path: Path | None = None) -> ModelPreferences:
    """Carga las preferencias locales o devuelve los valores iniciales."""
    target = path or model_settings_path()
    try:
        value = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default_model_preferences()
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        log_process(
            "model.settings",
            f"No se pudieron leer las preferencias de modelos: {error}",
            status="WARN",
        )
        return default_model_preferences()

    try:
        return validate_model_preferences(value)
    except ValueError as error:
        log_process(
            "model.settings",
            f"Se ignoraron preferencias de modelos no válidas: {error}",
            status="WARN",
        )
        return default_model_preferences()


def save_model_preferences(
    value: object,
    path: Path | None = None,
) -> None:
    """Guarda las preferencias de modelos con reemplazo atómico."""
    target = path or model_settings_path()
    normalized = validate_model_preferences(value)
    temporary = target.with_name(target.name + ".tmp")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        temporary.write_text(
            json.dumps(asdict(normalized), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(target)
    except OSError:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def list_local_models() -> tuple[LocalModel, ...]:
    """Consulta los modelos disponibles en el servidor Ollama local."""
    import requests

    try:
        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        response.raise_for_status()
    except requests.RequestException as error:
        raise RuntimeError(
            "No se pudo consultar la lista de modelos de Ollama."
        ) from error

    try:
        data = response.json()
    except requests.exceptions.JSONDecodeError as error:
        raise RuntimeError("Ollama devolvió una lista de modelos inválida") from error
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise RuntimeError("Ollama devolvió una lista de modelos inválida")

    models = []
    for entry in data["models"]:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name") or entry.get("model")
        if not isinstance(name, str) or not name.strip():
            continue
        raw_capabilities = entry.get("capabilities")
        if not isinstance(raw_capabilities, list) or not raw_capabilities:
            raw_capabilities = _fetch_model_capabilities(name)
        capabilities = (
            tuple(item for item in raw_capabilities if isinstance(item, str))
            if isinstance(raw_capabilities, list)
            else ()
        )
        models.append(LocalModel(name=name.strip(), capabilities=capabilities))
    return tuple(sorted(models, key=lambda model: model.name.casefold()))


def models_for_role(
    models: tuple[LocalModel, ...],
    role: Literal["chat", "classification", "embedding"],
) -> tuple[LocalModel, ...]:
    """Filtra los modelos instalados según la capacidad que necesita cada tarea."""
    return tuple(model for model in models if model.supports(role))


def resolve_installed_model_name(
    name: str,
    models: tuple[LocalModel, ...],
    role: Literal["chat", "classification", "embedding"],
) -> str | None:
    """Devuelve el nombre local que coincide, incluido el alias implícito :latest."""
    for model in models_for_role(models, role):
        if model.name == name or (
            model.name.endswith(":latest") and model.name[:-7] == name
        ) or (name.endswith(":latest") and name[:-7] == model.name):
            return model.name
    return None


def _validate_model_name(
    value: object,
    key: str,
    *,
    allow_empty: bool = False,
) -> str:
    if not isinstance(value, str):
        raise ValueError(f"'{key}' debe ser texto")
    model_name = value.strip()
    if (
        (not model_name and not allow_empty)
        or len(model_name) > 256
        or any(character.isspace() or ord(character) < 32 for character in model_name)
    ):
        raise ValueError(f"El modelo '{key}' no es válido")
    return model_name


def _validate_integer_setting(
    value: object,
    key: str,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not minimum <= value <= maximum
    ):
        raise ValueError(f"'{key}' debe ser un entero entre {minimum} y {maximum}")
    return value


def _fetch_model_capabilities(name: str) -> list[str]:
    import requests

    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/show",
            json={"model": name},
            timeout=5,
        )
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.JSONDecodeError as error:
        log_process(
            "model.settings",
            f"Ollama devolvió capacidades inválidas para '{name}': {error}",
            status="WARN",
        )
        return []
    except requests.RequestException as error:
        log_process(
            "model.settings",
            f"No se pudieron consultar las capacidades de '{name}': {error}",
            status="WARN",
        )
        return []
    if not isinstance(data, dict):
        return []
    capabilities = data.get("capabilities")
    if not isinstance(capabilities, list):
        return []
    return [item for item in capabilities if isinstance(item, str)]
