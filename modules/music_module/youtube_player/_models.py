"""Modelos de datos de la cola de YouTube."""

from dataclasses import dataclass


@dataclass(frozen=True)
class YouTubeQueueTrack:
    """Elemento de cola resuelto o pendiente de búsqueda."""

    query: str = ""
    video_id: str = ""
    title: str = ""
    start_seconds: int = 0
