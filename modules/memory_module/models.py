"""Tipos públicos de la memoria local."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Memory:
    """Recuerdo persistido, con similitud opcional para resultados de búsqueda."""

    id: int
    content: str
    created_at: str
    similarity: float | None = None
