"""Carga y persistencia local de la clave de YouTube."""

import os
from pathlib import Path

from dotenv import load_dotenv, set_key

YOUTUBE_API_KEY_NAME = "YOUTUBE_API_KEY"


def youtube_env_path() -> Path:
    """Devuelve la ruta del archivo `.env` en la raíz del proyecto."""
    return Path(__file__).resolve().parents[2] / ".env"


def load_youtube_api_key(env_path: Path | None = None) -> str | None:
    """Carga la clave desde `.env` sin reemplazar una variable del entorno."""
    load_dotenv(env_path or youtube_env_path(), override=False)
    api_key = os.environ.get(YOUTUBE_API_KEY_NAME)
    if not api_key:
        os.environ.pop(YOUTUBE_API_KEY_NAME, None)
        return None
    return api_key


def youtube_api_key_is_configured(env_path: Path | None = None) -> bool:
    """Indica si existe una clave sin devolver ni registrar su valor."""
    return load_youtube_api_key(env_path) is not None


def save_youtube_api_key(
    api_key: str | None,
    env_path: Path | None = None,
) -> None:
    """Guarda o limpia la clave en `.env` y actualiza el entorno del proceso."""
    value = api_key.strip() if api_key is not None else ""
    if api_key is not None and not value:
        raise ValueError("La clave de YouTube no puede estar vacía.")

    success, _, _ = set_key(
        env_path or youtube_env_path(),
        YOUTUBE_API_KEY_NAME,
        value,
        quote_mode="auto",
    )
    if not success:
        raise OSError("No se pudo guardar la clave en el archivo .env.")

    if value:
        os.environ[YOUTUBE_API_KEY_NAME] = value
    else:
        os.environ.pop(YOUTUBE_API_KEY_NAME, None)
