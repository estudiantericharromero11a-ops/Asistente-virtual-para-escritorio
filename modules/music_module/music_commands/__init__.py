"""API pública de comandos musicales con carga diferida del parser."""

from importlib import import_module
from typing import Any

__all__ = ["MusicCommand", "MusicCommandAction", "parse_music_command"]


def __getattr__(name: str) -> Any:
    if name in ("MusicCommand", "MusicCommandAction"):
        module = import_module(".models", __name__)
        return getattr(module, name)
    if name == "parse_music_command":
        module = import_module(".parser", __name__)
        return module.parse_music_command
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
