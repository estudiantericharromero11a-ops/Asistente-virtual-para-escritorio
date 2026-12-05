"""Tipos para los comandos rápidos de música."""

from dataclasses import dataclass
from typing import Literal

MusicCommandAction = Literal[
    "play",
    "queue",
    "queue_list",
    "skip",
    "remember_preference",
    "list_preferences",
]


@dataclass(frozen=True)
class MusicCommand:
    action: MusicCommandAction
    argument: str = ""
