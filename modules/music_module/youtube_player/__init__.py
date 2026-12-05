"""API pública de YouTube con carga diferida de la implementación."""

from importlib import import_module
from typing import Any

__all__ = ["YouTubePlayer", "YouTubeQueueTrack"]


def __getattr__(name: str) -> Any:
    if name == "YouTubePlayer":
        module = import_module(".player", __name__)
        return module.YouTubePlayer
    if name == "YouTubeQueueTrack":
        module = import_module("._models", __name__)
        return module.YouTubeQueueTrack
    if name == "requests":
        module = import_module("._api", __name__)
        return module.requests
    if name == "load_youtube_api_key":
        module = import_module(".player", __name__)
        return module.load_youtube_api_key
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
