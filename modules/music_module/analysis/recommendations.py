"""Recomendaciones locales basadas en señales observadas del perfil musical."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone

from modules.music_module.storage.library import (
    MusicAudioFeatures,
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
    score: float = 0.0
    score_breakdown: dict[str, float] = field(default_factory=dict)


@dataclass
class _Candidate:
    label: str
    command: str
    score: int
    reasons: list[str] = field(default_factory=list)


def classify_playback_event(
    outcome: str,
    played_seconds: float,
    duration_seconds: float,
    *,
    skip_accidental: bool = False,
    forward_seek_count: int = 0,
) -> tuple[str, float]:
    """Clasifica una reproducción usando tiempo escuchado, no posición."""
    if outcome == "skipped" and skip_accidental:
        return "accidental_skip", 0.0
    if (
        not math.isfinite(played_seconds)
        or not math.isfinite(duration_seconds)
        or played_seconds < 0
        or duration_seconds <= 0
    ):
        return "unknown", 0.0

    ratio = played_seconds / duration_seconds
    if outcome == "completed":
        if ratio < 0.90:
            return "ended_after_seek", 0.0
        if forward_seek_count:
            return "complete_after_forward_seek", -0.1
        return "complete", 1.0
    if outcome != "skipped":
        return "neutral", 0.0
    if ratio < 0.15 or played_seconds < 20:
        label, delta = "early_skip", -1.0
    elif ratio < 0.70:
        label, delta = "mid_skip", -0.4
    else:
        label, delta = "late_skip", -0.1
    if forward_seek_count >= 2:
        delta = min(delta, -1.0)
    return label, delta


def score_track_candidate(
    *,
    title: str,
    artist: str,
    genre: str,
    track_key: str = "",
    history: list[PlaybackHistoryEntry],
    feedback: list[MusicFeedbackEntry],
    favorites: list[MusicFavorite],
    preferences: list[MusicPreference],
    half_life_days: int = 30,
    session_history_limit: int = 12,
    session_weight: int = 30,
    view_count: int | None = None,
    audio_features: Mapping[str, MusicAudioFeatures] | None = None,
    candidate_audio_features: MusicAudioFeatures | None = None,
    now: datetime | None = None,
) -> tuple[float, dict[str, float]]:
    """Puntúa una pista disponible para ordenar cola y explica sus señales."""
    if half_life_days < 1 or session_history_limit < 1:
        raise ValueError("El decaimiento y el contexto de sesión deben ser positivos.")
    if not 0 <= session_weight <= 100:
        raise ValueError("El peso de sesión debe estar entre 0 y 100.")

    current_time = now or datetime.now(timezone.utc)
    features_by_key: Mapping[str, MusicAudioFeatures] = audio_features or {}
    normalized_title = _normalize(title)
    normalized_artist = _normalize(artist)
    normalized_genres = {
        _normalize(item) for item in genre.split(",") if item.strip()
    }

    song_affinity = 0.0
    artist_affinity = 0.0
    genre_affinity = 0.0
    session_signal = 0.0
    song_samples = 0
    artist_samples = 0
    genre_samples = 0
    session_samples = 0
    origin_weights = {
        "manual": 1.0,
        "playlist": 0.8,
        "autoplay": 0.6,
        "unknown": 0.4,
    }
    for index, entry in enumerate(history):
        label, delta = classify_playback_event(
            entry.outcome,
            entry.played_seconds,
            entry.duration,
            skip_accidental=entry.skip_accidental,
            forward_seek_count=entry.forward_seek_count,
        )
        if entry.backward_seek_count and label != "accidental_skip":
            delta += min(0.5, 0.1 * entry.backward_seek_count)
        if label == "unknown" or delta == 0:
            continue
        delta *= origin_weights.get(entry.playback_origin, 0.4)
        decay = _decay_factor(entry.started_at, current_time, half_life_days)
        normalized_entry_artist = _normalize(entry.artist)
        entry_genres = {
            _normalize(item) for item in entry.genre.split(",") if item.strip()
        }
        same_song = (
            track_key == entry.track_key
            if track_key and entry.track_key
            else normalized_title == _normalize(entry.title)
            and (
                not normalized_artist
                or normalized_artist == normalized_entry_artist
            )
        )
        same_artist = bool(normalized_artist) and (
            normalized_artist == normalized_entry_artist
        )
        same_genre = bool(normalized_genres & entry_genres)
        if same_song:
            song_affinity += delta * decay
            song_samples += 1
        if same_artist:
            artist_affinity += delta * decay
            artist_samples += 1
        if same_genre:
            genre_affinity += delta * decay
            genre_samples += 1
        if index < session_history_limit and (same_song or same_artist or same_genre):
            session_signal += delta * (0.8**index)
            session_samples += 1

    audio_similarity = 50.0
    audio_comparison_available = False
    candidate_features = candidate_audio_features or (
        features_by_key.get(track_key) if track_key else None
    )
    if candidate_features is not None:
        positive_samples: list[tuple[float, float, float]] = []
        negative_samples: list[tuple[float, float, float]] = []
        for entry in history:
            features = features_by_key.get(entry.track_key)
            if features is None:
                continue
            label, delta = classify_playback_event(
                entry.outcome,
                entry.played_seconds,
                entry.duration,
                skip_accidental=entry.skip_accidental,
                forward_seek_count=entry.forward_seek_count,
            )
            if label in ("unknown", "accidental_skip") or delta == 0:
                continue
            weighted = abs(delta) * origin_weights.get(entry.playback_origin, 0.4)
            target = positive_samples if delta > 0 else negative_samples
            target.append((features.tempo_bpm, features.energy, weighted))
        if positive_samples:
            audio_comparison_available = True
            preferred_tempo, preferred_energy = _weighted_feature_average(
                positive_samples
            )
            tempo_score = max(
                0.0,
                100.0 - abs(candidate_features.tempo_bpm - preferred_tempo),
            )
            energy_score = max(
                0.0,
                100.0
                - abs(candidate_features.energy - preferred_energy) * 200.0,
            )
            audio_similarity = (tempo_score + energy_score) / 2
            if negative_samples:
                disliked_tempo, disliked_energy = _weighted_feature_average(
                    negative_samples
                )
                disliked_similarity = (
                    max(
                        0.0,
                        100.0
                        - abs(candidate_features.tempo_bpm - disliked_tempo),
                    )
                    + max(
                        0.0,
                        100.0
                        - abs(candidate_features.energy - disliked_energy) * 200.0,
                    )
                ) / 2
                audio_similarity = max(
                    0.0,
                    audio_similarity - disliked_similarity * 0.35,
                )

    for entry in feedback:
        decay = _decay_factor(entry.created_at, current_time, half_life_days)
        same_song = normalized_title == _normalize(entry.title) and (
            not normalized_artist or normalized_artist == _normalize(entry.artist)
        )
        same_artist = bool(normalized_artist) and (
            normalized_artist == _normalize(entry.artist)
        )
        same_genre = bool(normalized_genres & {
            _normalize(item) for item in entry.genre.split(",") if item.strip()
        })
        if entry.response in ("like", "like_strong"):
            delta = 2.0 if entry.response == "like" else 3.0
        elif entry.response == "dislike":
            delta = -3.0
        else:
            delta = 0.0
        if same_song:
            song_affinity += delta * decay
            song_samples += 1
        if same_artist:
            artist_affinity += delta * decay
            artist_samples += 1
        if same_genre:
            genre_affinity += delta * decay
            genre_samples += 1

    for favorite in favorites:
        if normalized_title == _normalize(favorite.title) and (
            not normalized_artist or normalized_artist == _normalize(favorite.artist)
        ):
            song_affinity += 2.0
            song_samples += 1
        if normalized_artist and normalized_artist == _normalize(favorite.artist):
            artist_affinity += 1.0
            artist_samples += 1
        if normalized_genres & {
            _normalize(item) for item in favorite.genre.split(",") if item.strip()
        }:
            genre_affinity += 1.0
            genre_samples += 1

    for preference in preferences:
        normalized_value = _normalize(preference.value)
        if preference.category == "artist" and normalized_artist == normalized_value:
            artist_affinity += 1.5
            artist_samples += 1
        elif preference.category in ("genre", "style") and (
            normalized_value in normalized_genres
        ):
            genre_affinity += 1.5
            genre_samples += 1

    breakdown = {
        "song_affinity": _affinity_score(song_affinity, song_samples),
        "artist_affinity": _affinity_score(artist_affinity, artist_samples),
        "genre_affinity": _affinity_score(genre_affinity, genre_samples),
        "session_fit": _affinity_score(session_signal, session_samples),
    }
    if audio_comparison_available:
        breakdown["audio_similarity"] = round(audio_similarity, 2)
    popularity = _popularity_score(view_count)
    if view_count is not None:
        breakdown["popularity"] = popularity
    session_fraction = session_weight / 100
    score = (
        breakdown["song_affinity"] * 0.35
        + breakdown["artist_affinity"] * 0.25
        + breakdown["genre_affinity"] * 0.15
        + audio_similarity * 0.15
        + popularity * 0.10
    ) * (1 - session_fraction) + breakdown["session_fit"] * session_fraction
    breakdown["final"] = round(score, 2)
    return round(score, 2), breakdown


def build_recommendations(
    preferences: list[MusicPreference],
    favorites: list[MusicFavorite],
    history: list[PlaybackHistoryEntry],
    *,
    limit: int = 5,
    feedback: list[MusicFeedbackEntry] | None = None,
    blocks: list[MusicBlockEntry] | None = None,
    half_life_days: int = 30,
    session_history_limit: int = 12,
    session_weight: int = 30,
    audio_features: Mapping[str, MusicAudioFeatures] | None = None,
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
        behavior, delta = classify_playback_event(
            entry.outcome,
            entry.played_seconds,
            entry.duration,
            skip_accidental=entry.skip_accidental,
            forward_seek_count=entry.forward_seek_count,
        )
        listened = behavior == "complete"
        skip_weight = (
            abs(delta)
            if behavior.endswith("_skip")
            or behavior == "complete_after_forward_seek"
            else 0.0
        )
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
    results: list[MusicRecommendation] = []
    features_by_key = audio_features or {}
    for candidate in ordered:
        command, _, value = candidate.command.partition(" ")
        artist = value if command == "/artist" else ""
        genre = value if command == "/play" else ""
        candidate_features = _candidate_audio_profile(
            artist=artist,
            genre=genre,
            history=history,
            audio_features=features_by_key,
        )
        affinity_score, breakdown = score_track_candidate(
            title="",
            artist=artist,
            genre=genre,
            history=history,
            feedback=feedback_entries,
            favorites=favorites,
            preferences=preferences,
            half_life_days=half_life_days,
            session_history_limit=session_history_limit,
            session_weight=session_weight,
            audio_features=features_by_key,
            candidate_audio_features=candidate_features,
        )
        rank_score = min(100.0, max(0.0, float(candidate.score)))
        score = round(rank_score * 0.65 + affinity_score * 0.35, 2)
        breakdown["candidate_strength"] = round(rank_score, 2)
        breakdown["final"] = score
        results.append(MusicRecommendation(
            label=candidate.label,
            command=candidate.command,
            reason=" ".join(candidate.reasons),
            score=score,
            score_breakdown=breakdown,
        ))
    results.sort(
        key=lambda item: (-item.score, _normalize(item.label))
    )
    return results[:limit]


def _candidate_audio_profile(
    *,
    artist: str,
    genre: str,
    history: list[PlaybackHistoryEntry],
    audio_features: Mapping[str, MusicAudioFeatures],
) -> MusicAudioFeatures | None:
    normalized_artist = _normalize(artist)
    normalized_genres = {
        _normalize(item) for item in genre.split(",") if item.strip()
    }
    samples: list[tuple[float, float, float]] = []
    origin_weights = {
        "manual": 1.0,
        "playlist": 0.8,
        "autoplay": 0.6,
        "unknown": 0.4,
    }
    for entry in history:
        features = audio_features.get(entry.track_key)
        if features is None:
            continue
        matches_artist = bool(normalized_artist) and (
            normalized_artist == _normalize(entry.artist)
        )
        entry_genres = {
            _normalize(item) for item in entry.genre.split(",") if item.strip()
        }
        if not matches_artist and not normalized_genres.intersection(entry_genres):
            continue
        label, delta = classify_playback_event(
            entry.outcome,
            entry.played_seconds,
            entry.duration,
            skip_accidental=entry.skip_accidental,
            forward_seek_count=entry.forward_seek_count,
        )
        if label in ("unknown", "accidental_skip") or delta == 0:
            continue
        weight = abs(delta) * origin_weights.get(entry.playback_origin, 0.4)
        samples.append((features.tempo_bpm, features.energy, weight))
    if not samples:
        return None
    tempo, energy = _weighted_feature_average(samples)
    return MusicAudioFeatures("", tempo, energy)


def _clean(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", value).split()
    ).strip()


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def _decay_factor(timestamp: str, now: datetime, half_life_days: int) -> float:
    try:
        occurred_at = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=timezone.utc)
        age_days = max(
            0.0,
            (now - occurred_at.astimezone(timezone.utc)).total_seconds()
            / 86400,
        )
    except (TypeError, ValueError):
        return 1.0
    return 0.5 ** (age_days / half_life_days)


def _affinity_score(value: float, samples: int) -> float:
    confidence = samples / (samples + 2) if samples else 0.0
    return round(50.0 + 50.0 * math.tanh(value / 2.5) * confidence, 2)


def _weighted_feature_average(
    samples: list[tuple[float, float, float]],
) -> tuple[float, float]:
    weight_total = sum(weight for _, _, weight in samples)
    return (
        sum(tempo * weight for tempo, _, weight in samples) / weight_total,
        sum(energy * weight for _, energy, weight in samples) / weight_total,
    )


def _popularity_score(view_count: int | None) -> float:
    if view_count is None:
        return 50.0
    if isinstance(view_count, bool) or not isinstance(view_count, int) or view_count < 0:
        raise ValueError("La popularidad debe ser un recuento no negativo.")
    if view_count == 0:
        return 0.0
    return round(min(100.0, math.log10(view_count) * 12.5), 2)
