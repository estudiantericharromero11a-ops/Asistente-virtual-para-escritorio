"""Preferencias validadas para el comportamiento del módulo musical."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Mapping


@dataclass(frozen=True)
class MusicBehaviorSettings:
    """Reglas configurables de selección, feedback y conservación de sesiones."""

    mix_length: int = 10
    profile_percent: int = 70
    discovery_percent: int = 20
    surprise_percent: int = 10
    artist_repeat_limit: int = 1
    artist_cooldown: int = 4
    artist_focus_min: int = 3
    artist_focus_max: int = 4
    history_context_limit: int = 5000
    affinity_half_life_days: int = 30
    session_affinity_limit: int = 12
    session_affinity_weight: int = 30
    avoid_disliked_tracks: bool = True
    avoid_recent_tracks: bool = True
    respect_requested_context: bool = True
    feedback_enabled: bool = True
    feedback_interval_min: int = 5
    feedback_interval_max: int = 8
    feedback_timeout_seconds: int = 8
    resume_session: bool = True
    session_expiration_hours: int = 24
    session_duration_minutes: int = 30
    confirm_clear_queue: bool = True
    ask_new_user_preferences: bool = True
    region: str = "Colombia"

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> MusicBehaviorSettings:
        """Valida las opciones recibidas desde almacenamiento o interfaz."""
        if not isinstance(value, Mapping):
            raise TypeError("Las opciones musicales deben ser un objeto.")
        defaults = cls()
        allowed = set(asdict(defaults))
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(
                "Opción musical desconocida: " + ", ".join(sorted(unknown))
            )
        values = {**asdict(defaults), **value}
        integer_ranges = {
            "mix_length": (1, 30),
            "profile_percent": (0, 100),
            "discovery_percent": (0, 100),
            "surprise_percent": (0, 100),
            "artist_repeat_limit": (1, 5),
            "artist_cooldown": (0, 10),
            "artist_focus_min": (1, 10),
            "artist_focus_max": (1, 10),
            "history_context_limit": (1, 5000),
            "affinity_half_life_days": (1, 365),
            "session_affinity_limit": (1, 30),
            "session_affinity_weight": (0, 100),
            "feedback_interval_min": (1, 20),
            "feedback_interval_max": (1, 20),
            "feedback_timeout_seconds": (2, 60),
            "session_expiration_hours": (1, 720),
            "session_duration_minutes": (5, 240),
        }
        for key, (minimum, maximum) in integer_ranges.items():
            item = values[key]
            if (
                isinstance(item, bool)
                or not isinstance(item, int)
                or not minimum <= item <= maximum
            ):
                raise ValueError(
                    f"{key} debe ser un entero entre {minimum} y {maximum}."
                )
        if (
            values["profile_percent"]
            + values["discovery_percent"]
            + values["surprise_percent"]
            != 100
        ):
            raise ValueError("Los porcentajes de la mezcla deben sumar 100.")
        if values["artist_focus_min"] > values["artist_focus_max"]:
            raise ValueError(
                "El mínimo de canciones del artista no puede superar el máximo."
            )
        boolean_keys = (
            "avoid_disliked_tracks",
            "avoid_recent_tracks",
            "respect_requested_context",
            "feedback_enabled",
            "resume_session",
            "confirm_clear_queue",
            "ask_new_user_preferences",
        )
        for key in boolean_keys:
            if not isinstance(values[key], bool):
                raise ValueError(f"{key} debe ser verdadero o falso.")
        region = values["region"]
        if (
            not isinstance(region, str)
            or not region.strip()
            or len(region.strip()) > 80
        ):
            raise ValueError("La región debe tener entre 1 y 80 caracteres.")
        return cls(**{**values, "region": region.strip()})

    def to_dict(self) -> dict[str, object]:
        """Devuelve una copia serializable de las opciones."""
        return asdict(self)
