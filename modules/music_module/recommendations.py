"""Recomendaciones locales basadas en señales observadas del perfil musical."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from modules.music_module.library import (
    MusicBlockEntry,
    MusicFavorite,
    MusicFeedbackEntry,
    MusicPreference,
    PlaybackHistoryEntry,
)


@dataclass(frozen=True)
class MusicRecommendation:
    label: str
    command: str
    reason: str


@dataclass
class _Candidate:
    label: str
    command: str
    score: int
    reasons: list[str] = field(default_factory=list)


def build_recommendations(
    preferences: list[MusicPreference],
    favorites: list[MusicFavorite],
    history: list[PlaybackHistoryEntry],
    *,
    limit: int = 5,
    feedback: list[MusicFeedbackEntry] | None = None,
    blocks: list[MusicBlockEntry] | None = None,
) -> list[MusicRecommendation]:
    """Construye sugerencias trazables, sin consultas externas ni auto-reproducción."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10:
        raise ValueError("El límite de recomendaciones debe estar entre 1 y 10.")

    candidates: dict[str, _Candidate] = {}

    def add(
        label: str,
        command: str,
        reason: str,
        score: int,
    ) -> None:
        clean_label = _clean(label)
        clean_command = _clean(command)
        clean_reason = _clean(reason)
        if not clean_label or not clean_command or not clean_reason:
            return
        key = _normalize(clean_command)
        candidate = candidates.get(key)
        if candidate is None:
            candidates[key] = _Candidate(
                label=clean_label,
                command=clean_command,
                score=score,
                reasons=[clean_reason],
            )
            return
        candidate.score = max(candidate.score, score) + min(score, 10)
        if clean_reason not in candidate.reasons:
            candidate.reasons.append(clean_reason)

    for preference in preferences:
        value = _clean(preference.value)
        if not value:
            continue
        if preference.category == "artist":
            add(
                f"Más de {value}",
                f"/artist {value}",
                "Lo guardaste como artista preferido.",
                100,
            )
        elif preference.category in ("genre", "style"):
            add(
                f"Música {value}",
                f"/play {value}",
                f"Lo guardaste como preferencia de {preference.category}.",
                90,
            )

    for favorite in favorites:
        artist = _clean(favorite.artist)
        if artist:
            add(
                f"Más de {artist}",
                f"/artist {artist}",
                f"Tienes «{_clean(favorite.title)}» de {artist} en favoritos.",
                75,
            )
        elif favorite.genre:
            genre = _clean(favorite.genre)
            add(
                f"Música {genre}",
                f"/play {genre}",
                f"Un favorito tuyo está asociado con {genre}.",
                65,
            )

    completed_by_artist: dict[str, tuple[str, int, float]] = {}
    completed_by_genre: dict[str, tuple[str, int, float]] = {}
    for entry in history:
        if entry.outcome not in ("completed", "skipped"):
            continue
        listened = entry.outcome == "completed"
        skip_weight = 0.0
        if not listened:
            listened_fraction = (
                min(1.0, max(0.0, entry.played_seconds / entry.duration))
                if entry.duration > 0
                else 0.5
            )
            skip_weight = 1.0 - listened_fraction
        artist = _clean(entry.artist)
        if artist:
            key = _normalize(artist)
            display, completed, skipped = completed_by_artist.get(
                key,
                (artist, 0, 0),
            )
            completed_by_artist[key] = (
                display,
                completed + int(listened),
                skipped + skip_weight,
            )
        genre = _clean(entry.genre)
        if genre:
            key = _normalize(genre)
            display, completed, skipped = completed_by_genre.get(
                key,
                (genre, 0, 0),
            )
            completed_by_genre[key] = (
                display,
                completed + int(listened),
                skipped + skip_weight,
            )

    for artist, completed, skipped in completed_by_artist.values():
        if not completed:
            continue
        score = int(min(70, 45 + 5 * completed - 7 * skipped))
        if score > 0:
            add(
                f"Más de {artist}",
                f"/artist {artist}",
                f"Completaste {completed} pista(s) de {artist}.",
                score,
            )

    for genre, completed, skipped in completed_by_genre.values():
        if not completed:
            continue
        score = int(min(55, 35 + 3 * completed - 5 * skipped))
        if score > 0:
            add(
                f"Música {genre}",
                f"/play {genre}",
                f"Completaste {completed} pista(s) de este género.",
                score,
            )

    feedback_entries = feedback or []
    artist_feedback: dict[str, tuple[str, int, float]] = {}
    genre_feedback: dict[str, tuple[str, int, float]] = {}
    for entry in feedback_entries:
        if entry.response not in (
            "like",
            "like_strong",
            "dislike",
            "skip",
        ):
            continue
        positive = entry.response in ("like", "like_strong")
        positive_weight = 2 if entry.response == "like_strong" else 1
        negative_weight = 1.0 if entry.response == "dislike" else 0.25
        artist = _clean(entry.artist)
        if artist:
            key = _normalize(artist)
            display, likes, dislikes = artist_feedback.get(
                key,
                (artist, 0, 0),
            )
            artist_feedback[key] = (
                display,
                likes + (positive_weight if positive else 0),
                dislikes + (0.0 if positive else negative_weight),
            )
        genre = _clean(entry.genre)
        if genre:
            key = _normalize(genre)
            display, likes, dislikes = genre_feedback.get(
                key,
                (genre, 0, 0),
            )
            genre_feedback[key] = (
                display,
                likes + (positive_weight if positive else 0),
                dislikes + (0.0 if positive else negative_weight),
            )

    for artist, likes, dislikes in artist_feedback.values():
        if likes:
            add(
                f"Más de {artist}",
                f"/artist {artist}",
                f"Marcaste {likes} canción(es) de {artist} como favoritas.",
                min(95, 70 + 5 * likes),
            )
    for genre, likes, dislikes in genre_feedback.values():
        if likes:
            add(
                f"Música {genre}",
                f"/play {genre}",
                f"Te gustaron {likes} canción(es) de este estilo.",
                min(85, 60 + 5 * likes),
            )

    for candidate in candidates.values():
        command = _normalize(candidate.command)
        for block in blocks or []:
            target = _normalize(block.value)
            if not target:
                continue
            if (
                block.entity_type == "artist"
                and command == _normalize(f"/artist {block.value}")
            ):
                candidate.score = 0
                break
            if block.entity_type == "genre" and (
                target in command
                and command.startswith("/play ")
            ):
                candidate.score = 0
                break

    for candidate in candidates.values():
        command = _normalize(candidate.command)
        for artist, likes, dislikes in artist_feedback.values():
            if command == _normalize(f"/artist {artist}"):
                if dislikes >= 3:
                    candidate.score = 0
                else:
                    candidate.score -= int(35 * dislikes)
                break
        for genre, likes, dislikes in genre_feedback.values():
            if command == _normalize(f"/play {genre}"):
                candidate.score -= int(15 * dislikes)
                break

    ordered = sorted(
        (
            candidate
            for candidate in candidates.values()
            if candidate.score > 0
        ),
        key=lambda candidate: (-candidate.score, _normalize(candidate.label)),
    )
    return [
        MusicRecommendation(
            label=candidate.label,
            command=candidate.command,
            reason=" ".join(candidate.reasons),
        )
        for candidate in ordered[:limit]
    ]


def _clean(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", value).split()
    ).strip()


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()
