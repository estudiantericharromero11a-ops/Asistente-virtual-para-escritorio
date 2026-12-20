"""Funciones puras de normalización, matching y formato musical."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from difflib import SequenceMatcher
from urllib.parse import parse_qs, urlsplit

from modules.music_module.desktop_player import Track, format_duration
from modules.music_module.storage.library import (
    MusicPreference,
    MusicProfile,
    PlaybackHistoryEntry,
)


def _normalize_music_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(
        "".join(
            character
            for character in decomposed
            if not unicodedata.combining(character)
        ).split()
    )


def _artist_history_key(value: str) -> str:
    normalized = _normalize_music_text(value)
    normalized = re.sub(r"\s*-\s*topic$", "", normalized)
    normalized = re.split(
        r"\s+(?:feat(?:uring)?|ft)\.?\s+",
        normalized,
        maxsplit=1,
    )[0]
    return normalized.strip(" ,.-")


def _is_explicit_media_url(value: str) -> bool:
    stripped = value.strip()
    parsed = urlsplit(stripped)
    return parsed.scheme.casefold() in {"http", "https"} or stripped.casefold().startswith(
        ("www.youtube.com/", "youtu.be/", "music.youtube.com/")
    )


def _rank_single_track_candidates(
    query: str,
    tracks: Iterable[Track],
) -> list[Track]:
    candidates = list(tracks)
    if not candidates:
        raise LookupError("No se encontraron candidatos reproducibles.")
    ranked = sorted(
        candidates,
        key=lambda track: _single_track_match_score(query, track),
        reverse=True,
    )
    if _single_track_match_score(query, ranked[0]) < 0.65:
        raise LookupError(
            "Los resultados no coinciden con suficiente confianza con el título "
            "solicitado. Prueba a incluir el artista o pegar el enlace exacto."
        )
    return [ranked[0]]


def _single_track_match_score(query: str, track: Track) -> float:
    token_aliases = {"to": "too"}

    def tokens(value: str) -> set[str]:
        normalized = _normalize_music_text(value)
        return {
            token_aliases.get(token, token)
            for token in re.findall(r"[a-z0-9]+", normalized)
            if token not in {
                "pon",
                "ponme",
                "reproduce",
                "reproducir",
                "play",
                "busca",
                "cancion",
                "canciones",
                "tema",
                "musica",
                "de",
                "del",
                "la",
                "el",
                "los",
                "las",
                "una",
                "un",
                "quiero",
                "escuchar",
                "por",
                "favor",
                "by",
            }
        }

    requested = tokens(query)
    if not requested:
        return 0.0
    title_tokens = tokens(track.title)
    artist_tokens = tokens(track.artist)
    candidate_tokens = title_tokens | artist_tokens
    matched = requested & candidate_tokens
    available_tokens = candidate_tokens - matched
    for requested_token in sorted(requested - matched, key=len, reverse=True):
        if len(requested_token) < 5 or not available_tokens:
            continue
        closest_token = max(
            available_tokens,
            key=lambda candidate_token: SequenceMatcher(
                None,
                requested_token,
                candidate_token,
            ).ratio(),
        )
        if (
            SequenceMatcher(None, requested_token, closest_token).ratio()
            >= 0.75
        ):
            matched.add(requested_token)
            available_tokens.remove(closest_token)
    score = len(matched) / len(requested)
    version_markers = {
        "acustico",
        "acoustic",
        "cover",
        "karaoke",
        "live",
        "remix",
        "remasterizado",
        "remastered",
        "slowed",
        "sped",
        "instrumental",
    }
    requested_versions = requested & version_markers
    candidate_versions = (title_tokens | artist_tokens) & version_markers
    unexpected_versions = candidate_versions - requested_versions
    return max(0.0, score - min(0.5, 0.2 * len(unexpected_versions)))


def _find_music_profile(
    profiles: list[MusicProfile],
    requested_name: str,
) -> MusicProfile | None:
    normalized_name = " ".join(requested_name.casefold().split())
    exact_matches = [
        profile
        for profile in profiles
        if " ".join(profile.name.casefold().split()) == normalized_name
    ]
    if exact_matches:
        return exact_matches[0]

    def canonical_name(value: str) -> str:
        normalized = " ".join(value.casefold().split())
        if normalized.startswith("perfil "):
            return normalized[7:].strip()
        return normalized

    requested_key = canonical_name(requested_name)
    matches = [
        profile
        for profile in profiles
        if canonical_name(profile.name) == requested_key
    ]
    if len(matches) > 1:
        raise LookupError(
            f"Hay varios perfiles que coinciden con «{requested_name.strip()}»."
        )
    return matches[0] if matches else None


def _format_playlist_import_error(error: Exception) -> str:
    detail = str(error).strip()
    normalized_detail = detail.casefold()
    if "playlist does not exist" in normalized_detail or (
        "playlist not found" in normalized_detail
    ):
        return (
            "YouTube no encuentra esa playlist. Revisa el enlace y confirma "
            "que sea pública o no listada."
        )
    return detail or "Ocurrió un error inesperado."


def _music_track_matches(
    entity_type: str,
    value: str,
    track: Mapping[str, object],
) -> bool:
    field = {
        "song": "title",
        "artist": "artist",
        "genre": "genre",
    }.get(entity_type)
    if field is None:
        return False
    target = _normalize_music_text(value)
    candidate = _normalize_music_text(str(track.get(field, "")))
    if entity_type == "song":
        return target == candidate
    return bool(target) and (
        target == candidate or f" {target} " in f" {candidate} "
    )


def _format_history(history: list[PlaybackHistoryEntry]) -> str:
    outcomes = {
        "playing": "en reproducción",
        "completed": "completada",
        "skipped": "omitida",
        "stopped": "detenida",
        "error": "con error",
    }
    origins = {
        "manual": "manual",
        "playlist": "playlist",
        "autoplay": "mezcla automática",
        "unknown": "desconocido",
    }
    lines = []
    for item in history:
        artist = f" — {item.artist}" if item.artist else ""
        outcome = outcomes.get(item.outcome, item.outcome)
        origin = origins.get(item.playback_origin, item.playback_origin)
        played = format_duration(item.played_seconds)
        lines.append(
            f"- {item.title}{artist} ({outcome}; escuchada {played}; "
            f"origen: {origin})"
        )
    return "Historial musical reciente:\n" + "\n".join(lines)


def _format_music_preferences(preferences: list[MusicPreference]) -> str:
    if not preferences:
        return (
            "¡Todavía estoy conociendo tus gustos! No hay preferencias "
            "musicales guardadas en el perfil activo. ¿Qué artista o género "
            "disfrutas más? Así puedo afinar mis recomendaciones."
        )

    category_labels = {
        "artist": "artistas",
        "genre": "géneros",
        "style": "estilos",
    }
    grouped: dict[str, list[str]] = {}
    for preference in preferences:
        if preference.category not in category_labels:
            raise ValueError(
                f"Categoría musical no reconocida: {preference.category}"
            )
        grouped.setdefault(preference.category, []).append(preference.value)

    categories = tuple(category_labels.items())
    taste_details = [
        f"{label} como {_join_naturally(grouped[category])}"
        for category, label in categories
        if grouped.get(category)
    ]
    response = (
        "¡Claro! Por lo que tengo guardado, te gustan "
        + taste_details[0]
        + "."
    )
    for detail in taste_details[1:]:
        response += f" También disfrutas de {detail}."

    missing = [
        label
        for category, label in categories
        if not grouped.get(category)
    ]
    if missing:
        response += (
            " Todavía no tengo datos sobre "
            + " ni ".join(missing)
            + ", así que no me los invento."
        )

    if grouped.get("artist"):
        response += (
            " ¿Qué te atrae más de esos artistas: sus letras, su voz o su estilo?"
        )
    else:
        response += " ¿Qué artistas te gustaría añadir a tu perfil?"
    return response


def _join_naturally(values: list[str]) -> str:
    if len(values) == 1:
        return values[0]
    if len(values) == 2:
        return f"{values[0]} y {values[1]}"
    return f"{', '.join(values[:-1])} y {values[-1]}"


def _is_broad_music_query(source: str) -> bool:
    normalized = source.casefold().strip()
    if normalized in {
        "musica",
        "música",
        "canciones",
        "algo de musica",
        "algo de música",
        "algo que me guste",
    }:
        return True
    genres = {
        "rock",
        "jazz",
        "pop",
        "metal",
        "salsa",
        "electrónica",
        "electronica",
        "lo-fi",
        "lofi",
        "instrumental",
    }
    return normalized in genres or any(
        phrase in normalized
        for phrase in (
            "mix",
            "playlist",
            "lo-fi",
            "lofi",
            "instrumental",
            "música para",
            "musica para",
            "canciones para",
            "concentrar",
            "estudiar",
            "trabajar",
            "relajar",
            "relajante",
            "dormir",
            "fiesta",
            "triste",
            "feliz",
            "alegre",
            "energía",
            "energia",
            "motivación",
            "motivacion",
            "romántica",
            "romantica",
            "ambiente",
        )
    )


def _is_media_url(source: str) -> bool:
    host = source.partition("/")[0]
    return "." in host and " " not in host


def _validate_youtube_playlist_url(source: str) -> str:
    if not isinstance(source, str) or not source.strip():
        raise ValueError("El enlace de la playlist no puede estar vacío.")
    target = source.strip().rstrip(".,!?")
    parsed = urlsplit(target)
    if (
        parsed.scheme.casefold() not in ("http", "https")
        or parsed.hostname is None
        or parsed.hostname.casefold()
        not in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com")
        or parsed.path.rstrip("/") != "/playlist"
        or not any(parse_qs(parsed.query).get("list", []))
    ):
        raise ValueError(
            "Usa un enlace de playlist de YouTube con el parámetro «list»."
        )
    return target


def _is_playlist_playback_source(source: str) -> bool:
    parsed = urlsplit(source)
    hostname = (parsed.hostname or "").casefold()
    if hostname in (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    ):
        return bool(parse_qs(parsed.query).get("list"))
    if hostname in ("spotify.com", "open.spotify.com", "www.spotify.com"):
        return any(
            segment.casefold() in ("playlist", "album")
            for segment in parsed.path.split("/")
        )
    return False
