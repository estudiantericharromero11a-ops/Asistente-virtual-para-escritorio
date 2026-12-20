"""API pública de comandos musicales con carga diferida del parser."""

from importlib import import_module
from typing import Any

__all__ = [
    "MusicCommand",
    "MusicCommandAction",
    "interpret_compound_music_commands",
    "interpret_music_text",
    "parse_music_command",
]


def __getattr__(name: str) -> Any:
    if name in ("MusicCommand", "MusicCommandAction"):
        module = import_module(".models", __name__)
        return getattr(module, name)
    if name == "parse_music_command":
        module = import_module(".parser", __name__)
        return module.parse_music_command
    if name == "interpret_music_text":
        module = import_module(".interpreter", __name__)
        return module.interpret_music_text
    if name == "interpret_compound_music_commands":
        module = import_module(".interpreter", __name__)
        return module.interpret_compound_music_commands
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
