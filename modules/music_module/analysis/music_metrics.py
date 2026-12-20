"""Métricas locales de escucha para comparar periodos consecutivos."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from modules.music_module.storage.library import PlaybackHistoryEntry
from modules.music_module.analysis.recommendations import classify_playback_event


@dataclass(frozen=True)
class ListeningMetrics:
    plays: int
    completed: int
    skipped: int
    completion_rate: float
    favorites_added: int
    unique_artists: int
    artist_diversity: float
    outcomes_by_origin: dict[str, tuple[int, int]]


def calculate_listening_metrics(
    history: list[PlaybackHistoryEntry],
    favorite_dates: list[str],
    *,
    start: datetime,
    end: datetime,
) -> ListeningMetrics:
    if start.tzinfo is None or end.tzinfo is None or start >= end:
        raise ValueError("El intervalo de métricas debe tener fechas con zona horaria.")
    completed = 0
    skipped = 0
    artists: set[str] = set()
    origins: dict[str, list[int]] = {}
    plays = 0
    for entry in history:
        if entry.outcome not in ("completed", "skipped"):
            continue
        timestamp = _parse_timestamp(entry.finished_at or entry.started_at)
        if timestamp is None or not start <= timestamp < end:
            continue
        label, _ = classify_playback_event(
            entry.outcome,
            entry.played_seconds,
            entry.duration,
            skip_accidental=entry.skip_accidental,
            forward_seek_count=entry.forward_seek_count,
        )
        if label == "accidental_skip" or label in ("unknown", "neutral", "ended_after_seek"):
            continue
        if label.startswith("complete"):
            completed += 1
            artist = _normalize(entry.artist)
            if artist:
                artists.add(artist)
            counts = origins.setdefault(entry.playback_origin, [0, 0])
            counts[0] += 1
        elif label.endswith("skip"):
            skipped += 1
            artist = _normalize(entry.artist)
            if artist:
                artists.add(artist)
            counts = origins.setdefault(entry.playback_origin, [0, 0])
            counts[1] += 1
        else:
            continue
        plays += 1

    favorites_added = sum(
        1
        for value in favorite_dates
        if (timestamp := _parse_timestamp(value)) is not None
        and start <= timestamp < end
    )
    return ListeningMetrics(
        plays=plays,
        completed=completed,
        skipped=skipped,
        completion_rate=completed / plays if plays else 0.0,
        favorites_added=favorites_added,
        unique_artists=len(artists),
        artist_diversity=len(artists) / plays if plays else 0.0,
        outcomes_by_origin={
            origin: (counts[0], counts[1]) for origin, counts in origins.items()
        },
    )


def _parse_timestamp(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())
