"""Obtiene géneros de artistas desde MusicBrainz y los conserva en caché local."""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections.abc import Mapping
from typing import Any

import requests

from core.process_log import log_process
from modules.music_module.storage.library import MusicLibrary

_API_ROOT = "https://musicbrainz.org/ws/2"
_USER_AGENT = (
    "THANIA/1.0 "
    "(https://github.com/estudiantericharromero11a-ops/"
    "Asistente-virtual-para-escritorio)"
)
_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0
_MIN_REQUEST_INTERVAL = 1.2


class MusicBrainzGenreResolver:
    """Devuelve hasta tres géneros del artista, usando una caché local."""

    def __init__(self, library: MusicLibrary) -> None:
        self._library = library

    def __call__(self, artist: str) -> str:
        artist_name = artist.strip()
        if not artist_name:
            return ""
        cached = self._library.cached_artist_genres(artist_name)
        if cached is not None:
            return cached
        try:
            genres = self._lookup_genres(artist_name)
        except (
            requests.RequestException,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            log_process(
                "music",
                "No se pudieron consultar los géneros de "
                f"«{artist_name}» en MusicBrainz: "
                f"{type(error).__name__}: {error}",
                status="WARN",
            )
            return ""
        self._library.save_cached_artist_genres(artist_name, genres)
        return genres

    def _lookup_genres(self, artist: str) -> str:
        escaped_artist = _escape_query_phrase(artist)
        search = _request_json(
            f"{_API_ROOT}/artist/",
            {
                "query": f'artist:"{escaped_artist}"',
                "fmt": "json",
                "limit": 5,
            },
        )
        artists = search.get("artists")
        if not isinstance(artists, list):
            return ""
        normalized_artist = _normalize(artist)
        artist_id = next(
            (
                item.get("id")
                for item in artists
                if isinstance(item, dict)
                and isinstance(item.get("id"), str)
                and _artist_matches(item, normalized_artist)
            ),
            None,
        )
        if not isinstance(artist_id, str):
            return ""

        details = _request_json(
            f"{_API_ROOT}/artist/{artist_id}",
            {"inc": "genres", "fmt": "json"},
        )
        genres = details.get("genres")
        if not isinstance(genres, list):
            return ""
        ranked: list[tuple[int, str]] = []
        for item in genres:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            count = item.get("count", 0)
            if not isinstance(name, str) or not name.strip():
                continue
            if isinstance(count, bool):
                continue
            try:
                frequency = int(count)
            except (TypeError, ValueError):
                continue
            if frequency > 0:
                ranked.append((frequency, name.strip()))
        ranked.sort(key=lambda item: (-item[0], item[1].casefold()))
        return ", ".join(name for _, name in ranked[:3])


def _request_json(url: str, params: dict[str, str]) -> dict[str, Any]:
    global _LAST_REQUEST_AT

    with _REQUEST_LOCK:
        elapsed = time.monotonic() - _LAST_REQUEST_AT
        if elapsed < _MIN_REQUEST_INTERVAL:
            time.sleep(_MIN_REQUEST_INTERVAL - elapsed)
        _LAST_REQUEST_AT = time.monotonic()
        response = requests.get(
            url,
            params=params,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "application/json",
            },
            timeout=(2.5, 3.0),
        )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("MusicBrainz devolvió una respuesta JSON no válida.")
    return payload


def _artist_matches(item: Mapping[str, Any], normalized_artist: str) -> bool:
    names = [item.get("name")]
    aliases = item.get("aliases")
    if isinstance(aliases, list):
        names.extend(
            alias.get("name")
            for alias in aliases
            if isinstance(alias, dict)
        )
    return any(
        isinstance(name, str) and _normalize(name) == normalized_artist
        for name in names
    )


def _escape_query_phrase(value: str) -> str:
    return re.sub(r'([\\"])', r"\\\1", value)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(
        "".join(
            character
            for character in decomposed
            if not unicodedata.combining(character)
        ).split()
    )
