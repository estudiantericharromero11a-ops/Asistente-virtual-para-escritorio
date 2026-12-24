"""Motor de reproducción de escritorio basado en yt-dlp y VLC."""

from __future__ import annotations

import html
import queue
import random
import re
import threading
import time
import unicodedata
from collections import deque
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests

from core.process_log import log_process
from modules.music_module.storage.library import music_track_key


class _SilentYDLLogger:
    def debug(self, _message: str) -> None:
        return

    def warning(self, _message: str) -> None:
        return

    def error(self, _message: str) -> None:
        return


@dataclass(frozen=True)
class Track:
    """Metadatos y URL temporal del stream de audio."""

    title: str
    duration: float
    stream_url: str
    thumbnail_url: str | None = None
    artist: str = ""
    genre: str = ""
    source_id: str | None = None
    source_url: str | None = None
    playlist_title: str = field(default="", compare=False, repr=False)
    longform_allowed: bool = field(default=False, compare=False, repr=False)
    playback_origin: str = field(default="unknown", compare=False, repr=False)
    view_count: int | None = None


def resolve_track(query: str) -> Track:
    """Busca una canción y devuelve el primer resultado reproducible."""
    tracks = iter_tracks(query)
    try:
        return next(tracks)
    except StopIteration as error:
        raise LookupError("No se encontraron pistas reproducibles.") from error
    finally:
        tracks.close()


def resolve_tracks(query: str, *, result_limit: int = 1) -> list[Track]:
    """Resuelve una canción o playlist sin descargar el audio al disco."""
    return list(iter_tracks(query, result_limit=result_limit))


def iter_playlist_tracks(query: str) -> Generator[Track, None, None]:
    """Lee metadatos de una playlist sin resolver streams de audio."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("El enlace de la playlist debe ser texto.")
    try:
        import yt_dlp
    except ImportError as error:
        raise RuntimeError(
            "Falta yt-dlp; instálalo con «python -m pip install yt-dlp»."
        ) from error

    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "logger": _SilentYDLLogger(),
        "socket_timeout": 15,
        "retries": 1,
        "extractor_retries": 1,
    }
    skipped_entries = 0
    resolved_count = 0
    with yt_dlp.YoutubeDL(options) as downloader:
        try:
            info = downloader.extract_info(
                query.strip(),
                download=False,
                process=False,
            )
        except Exception as error:
            detail = str(error).casefold()
            if "sign in" in detail or "not a bot" in detail or "cookies" in detail:
                raise LookupError(
                    "YouTube requiere verificar el acceso o iniciar sesión "
                    "en el navegador; no pude resolver esa playlist."
                ) from error
            raise LookupError(
                "No se pudo resolver la playlist de YouTube."
            ) from error
        if not info:
            raise LookupError("No se encontró la playlist de YouTube.")
        entries = info.get("entries")
        if entries is None:
            raise LookupError("El enlace no contiene una playlist.")
        playlist_title = (
            info.get("title", "").strip()
            if isinstance(info.get("title"), str)
            else ""
        )
        for item in entries:
            if not isinstance(item, dict):
                skipped_entries += 1
                continue
            title = str(item.get("title") or "").strip()
            source_id = _track_source_id(item)
            if not title or not source_id:
                skipped_entries += 1
                continue
            resolved_count += 1
            yield Track(
                title=title,
                duration=float(item.get("duration") or 0),
                stream_url="",
                thumbnail_url=_thumbnail_url(item),
                artist=_track_artist(item),
                genre=_track_genre(item),
                source_id=source_id,
                source_url=_track_source_url(item),
                playlist_title=playlist_title,
                view_count=_track_view_count(item),
            )
    if skipped_entries:
        log_process(
            "music",
            f"Se omitieron {skipped_entries} entradas sin metadatos.",
            status="WARN",
        )
    if not resolved_count:
        raise LookupError("La playlist no contiene canciones importables.")


def iter_tracks(
    query: str,
    *,
    result_limit: int = 1,
) -> Generator[Track, None, None]:
    """Resuelve pistas de forma incremental para iniciar una playlist rápido."""
    if (
        not isinstance(result_limit, int)
        or isinstance(result_limit, bool)
        or not 1 <= result_limit <= 50
    ):
        raise ValueError("El límite de resultados debe estar entre 1 y 50.")
    try:
        import yt_dlp
    except ImportError as error:
        raise RuntimeError(
            "Falta yt-dlp; instálalo con «python -m pip install yt-dlp»."
        ) from error

    target = query.strip()
    parsed = urlsplit(target)
    if not parsed.scheme and _looks_like_media_url(target):
        target = f"https://{target}"
        parsed = urlsplit(target)
    if parsed.scheme.casefold() in {"http", "https"}:
        source = target
    elif "://" in target:
        raise ValueError("El enlace debe usar HTTP o HTTPS.")
    else:
        source = f"ytsearch{result_limit}:{target}"

    spotify_queries: list[str] | None = None
    if _is_spotify_url(target):
        spotify_queries = _resolve_spotify_queries(target)
        if not spotify_queries:
            raise LookupError(
                "No se encontraron canciones accesibles en el enlace de Spotify."
            )
        source = "spotify"

    options = {
        "format": "bestaudio/best",
        "noplaylist": not _is_explicit_youtube_playlist(target),
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "logger": _SilentYDLLogger(),
        "socket_timeout": 15,
        "retries": 1,
        "extractor_retries": 1,
    }
    skipped_entries = 0
    resolved_count = 0
    with yt_dlp.YoutubeDL(options) as downloader:
        if spotify_queries is not None:
            for search_query in spotify_queries:
                try:
                    info = downloader.extract_info(
                        f"ytsearch1:{search_query}",
                        download=False,
                        process=False,
                    )
                    if not info:
                        skipped_entries += 1
                        continue
                    entries = info.get("entries")
                    items = list(entries) if entries is not None else [info]
                    item = next((entry for entry in items if entry), None)
                    if not isinstance(item, dict):
                        skipped_entries += 1
                        continue
                    item = downloader.process_ie_result(item, download=False)
                    if not isinstance(item, dict):
                        skipped_entries += 1
                        continue
                    stream_url = item.get("url")
                    if not isinstance(stream_url, str) or not stream_url:
                        skipped_entries += 1
                        continue
                    resolved_count += 1
                    yield Track(
                        title=str(item.get("title") or search_query),
                        duration=float(item.get("duration") or 0),
                        stream_url=stream_url,
                        thumbnail_url=_thumbnail_url(item),
                        artist=_track_artist(item),
                        genre=_track_genre(item),
                        source_id=_track_source_id(item),
                        source_url=_track_source_url(item),
                        view_count=_track_view_count(item),
                    )
                except Exception as error:
                    skipped_entries += 1
                    log_process(
                        "music",
                        "Se omitió una canción de Spotify que no se pudo "
                        f"resolver: {type(error).__name__}: {error}",
                        status="WARN",
                    )
            if skipped_entries:
                log_process(
                    "music",
                    f"Se omitieron {skipped_entries} canciones de Spotify "
                    "sin stream reproducible.",
                    status="WARN",
                )
            if not resolved_count:
                raise LookupError(
                    "No se encontraron pistas reproducibles para esa URL de Spotify."
                )
            return

        try:
            info = downloader.extract_info(
                source,
                download=False,
                process=False,
            )
        except Exception as error:
            detail = str(error).casefold()
            if "sign in" in detail or "not a bot" in detail or "cookies" in detail:
                raise LookupError(
                    "YouTube requiere verificar el acceso o iniciar sesión "
                    "en el navegador; intenta nuevamente o usa otro contenido."
                ) from error
            if "unavailable" in detail or "not available" in detail:
                raise LookupError(
                    "El contenido de YouTube no está disponible."
                ) from error
            raise LookupError(
                "No se pudo resolver la búsqueda de YouTube."
            ) from error
        if not info:
            raise LookupError("No se encontraron resultados.")
        entries = info.get("entries")
        playlist_title = (
            info.get("title", "").strip()
            if entries is not None and isinstance(info.get("title"), str)
            else ""
        )
        if entries is None:
            items = [info]
        elif source.startswith("ytsearch1:"):
            first_entry = next((entry for entry in entries if entry), None)
            items = [first_entry] if first_entry is not None else []
        else:
            items = entries

        for item in items:
            if not isinstance(item, dict):
                skipped_entries += 1
                continue
            try:
                if item.get("_type") in ("url", "url_transparent"):
                    item_url = _playlist_entry_url(item)
                    if item_url is None:
                        skipped_entries += 1
                        continue
                    item = downloader.extract_info(item_url, download=False)
                else:
                    item = downloader.process_ie_result(item, download=False)
            except Exception as error:
                detail = str(error).casefold()
                if "requested format" in detail and item.get("_type") not in (
                    "url",
                    "url_transparent",
                ):
                    try:
                        downloader.params["format"] = "bestaudio/best"
                        item = downloader.process_ie_result(item, download=False)
                    except Exception:
                        item = None
                elif "requested format" in detail:
                    item = None
                else:
                    item = None
                if item is not None and isinstance(item, dict):
                    pass
                else:
                    skipped_entries += 1
                    log_process(
                        "music",
                        "Se omitió una entrada de playlist sin formato "
                        "reproducible.",
                        status="WARN",
                    )
                    continue
            if not isinstance(item, dict):
                skipped_entries += 1
                continue
            stream_url = item.get("url")
            if not isinstance(stream_url, str) or not stream_url:
                skipped_entries += 1
                continue
            resolved_count += 1
            yield Track(
                title=str(item.get("title") or "Título desconocido"),
                duration=float(item.get("duration") or 0),
                stream_url=stream_url,
                thumbnail_url=_thumbnail_url(item),
                artist=_track_artist(item),
                genre=_track_genre(item),
                source_id=_track_source_id(item),
                source_url=_track_source_url(item),
                playlist_title=playlist_title,
                view_count=_track_view_count(item),
            )
    if skipped_entries:
        log_process(
            "music",
            f"Se omitieron {skipped_entries} entradas sin stream reproducible.",
            status="WARN",
        )
    if not resolved_count:
        raise LookupError("No se encontraron pistas reproducibles.")


def is_long_compilation(track: Track) -> bool:
    """Identifica mezclas y recopilaciones que no son canciones individuales."""
    title = "".join(
        character
        for character in unicodedata.normalize(
            "NFKD",
            track.title.casefold(),
        )
        if not unicodedata.combining(character)
    )
    if re.search(
        r"\b(?:mix(?:es)?|medley|non[\s-]?stop|compilacion|"
        r"recopilacion|playlist|best of|greatest hits|los exitos|"
        r"exitos mas grandes|canciones mas escuchadas|"
        r"canciones mas populares|las mas romanticas|"
        r"mejores canciones|lo mejor de|full album|album completo|"
        r"vol(?:ume|umen)?\.?[\s._-]*\d+)\b",
        title,
    ):
        return True
    if len(re.findall(r"(?<!\w)#\w+", title)) >= 2:
        return True
    return track.duration > 10 * 60


def _playlist_entry_url(item: dict[str, Any]) -> str | None:
    url = item.get("url")
    if isinstance(url, str) and urlsplit(url).scheme in {"http", "https"}:
        return url

    extractor_key = item.get("ie_key")
    video_id = item.get("id")
    if (
        extractor_key in {"Youtube", "YoutubeTab"}
        and isinstance(video_id, str)
        and video_id
    ):
        return f"https://www.youtube.com/watch?v={video_id}"

    webpage_url = item.get("webpage_url")
    if isinstance(webpage_url, str) and urlsplit(webpage_url).scheme in {
        "http",
        "https",
    }:
        return webpage_url
    return None


def _is_explicit_youtube_playlist(source: str) -> bool:
    parsed = urlsplit(source)
    if (parsed.hostname or "").casefold() not in {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    }:
        return False
    return bool(parse_qs(parsed.query).get("list"))


def _is_spotify_url(value: str) -> bool:
    parsed = urlsplit(value)
    return (
        parsed.scheme in {"http", "https"}
        and parsed.hostname in {"open.spotify.com", "spotify.com"}
        and bool(re.search(r"/(?:track|album|playlist|episode)/[^/?#]+", parsed.path))
    )


def _resolve_spotify_queries(url: str) -> list[str]:
    """Obtiene títulos públicos de Spotify y los convierte en búsquedas."""
    parsed = urlsplit(url)
    kind_match = re.search(
        r"/(track|album|playlist|episode)/([^/?#]+)",
        parsed.path,
    )
    if kind_match is None:
        return []
    kind, spotify_id = kind_match.groups()

    if kind == "track":
        try:
            response = requests.get(
                "https://open.spotify.com/oembed",
                params={"url": url},
                timeout=15,
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError):
            data = {}
        title = data.get("title") if isinstance(data, dict) else None
        if isinstance(title, str) and title.strip():
            return [_clean_spotify_text(title)]
        return []

    embed_url = f"https://open.spotify.com/embed/{kind}/{spotify_id}"
    try:
        response = requests.get(embed_url, timeout=20)
        response.raise_for_status()
    except requests.RequestException:
        return []

    return _parse_spotify_embed_tracklist(response.text)


def _parse_spotify_embed_tracklist(html_text: str) -> list[str]:
    queries: list[str] = []
    rows = re.findall(
        r'<li[^>]*data-testid="tracklist-row-\d+"[^>]*>(.*?)</li>',
        html_text,
        flags=re.DOTALL,
    )
    for row in rows:
        title_match = re.search(r"<h3[^>]*>(.*?)</h3>", row, flags=re.DOTALL)
        artist_match = re.search(r"<h4[^>]*>(.*?)</h4>", row, flags=re.DOTALL)
        if title_match is None:
            continue
        title = _strip_html(title_match.group(1))
        artist = (
            _strip_html(artist_match.group(1))
            if artist_match is not None
            else ""
        )
        artist = re.sub(r"^(?:E)\s*", "", artist).strip()
        title = title.strip()
        if not title:
            continue
        query = f"{title} {artist}".strip()
        if query not in queries:
            queries.append(query)
    return queries


def _strip_html(value: str) -> str:
    without_explicit_marker = re.sub(
        r'<span[^>]*aria-label=["\']Explicit["\'][^>]*>.*?</span>',
        "",
        value,
        flags=re.DOTALL | re.IGNORECASE,
    )
    text = re.sub(r"<[^>]+>", " ", without_explicit_marker)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _clean_spotify_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def format_duration(seconds: float) -> str:
    """Devuelve mm:ss o h:mm:ss para canciones largas."""
    total = max(0, int(seconds or 0))
    hours, remainder = divmod(total, 3600)
    minutes, seconds_left = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds_left:02d}"
    return f"{minutes}:{seconds_left:02d}"


def _looks_like_media_url(value: str) -> bool:
    host = value.partition("/")[0]
    return "." in host and " " not in host


def _thumbnail_url(info: dict[str, Any]) -> str | None:
    candidates: list[tuple[int, str]] = []
    thumbnail = info.get("thumbnail")
    if isinstance(thumbnail, str):
        candidates.append((0, thumbnail))

    thumbnails = info.get("thumbnails")
    if isinstance(thumbnails, list):
        for item in thumbnails:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if not isinstance(url, str):
                continue
            width = item.get("width", 0)
            height = item.get("height", 0)
            quality = (
                width * height
                if isinstance(width, int)
                and not isinstance(width, bool)
                and isinstance(height, int)
                and not isinstance(height, bool)
                else 0
            )
            candidates.append((quality, url))

    for _, url in sorted(candidates, reverse=True):
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.netloc:
            return url
    return None


def _track_artist(info: dict[str, Any]) -> str:
    for key in ("artist", "creator", "uploader"):
        value = info.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, list):
            artists = [item.strip() for item in value if isinstance(item, str) and item.strip()]
            if artists:
                return ", ".join(artists)
    return ""


def _track_view_count(info: dict[str, Any]) -> int | None:
    value = info.get("view_count")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _track_source_id(info: dict[str, Any]) -> str | None:
    source_id = info.get("id")
    return source_id.strip() if isinstance(source_id, str) and source_id.strip() else None


def _track_source_url(info: dict[str, Any]) -> str | None:
    for key in ("webpage_url", "original_url"):
        value = info.get(key)
        if isinstance(value, str) and urlsplit(value).scheme in {"http", "https"}:
            return value
    return None


def _track_genre(info: dict[str, Any]) -> str:
    for key in ("genre", "genres"):
        genre = info.get(key)
        if isinstance(genre, str) and genre.strip():
            return genre.strip()
        if isinstance(genre, list):
            genres = [
                item.strip()
                for item in genre
                if isinstance(item, str) and item.strip()
            ]
            if genres:
                return ", ".join(genres)
    return ""


class PlaybackController:
    """Serializa los controles de VLC en un hilo de trabajo."""

    def __init__(
        self,
        *,
        on_status: Callable[[str], None],
        on_track_event: Callable[[Track, str, float], None] | None = None,
        on_seek_event: Callable[[Track, float, float], None] | None = None,
    ) -> None:
        self._on_status = on_status
        self._on_track_event = on_track_event
        self._on_seek_event = on_seek_event
        self._commands: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._state_lock = threading.Lock()
        self._state: dict[str, Any] = {
            "title": "",
            "duration": 0.0,
            "elapsed": 0.0,
            "paused": False,
            "queued": [],
            "active": False,
            "volume": 70,
            "thumbnail_url": None,
            "artist": "",
            "genre": "",
            "track_key": "",
        }
        self._thread = threading.Thread(
            target=self._run,
            name="thania-music-playback",
            daemon=True,
        )
        self._thread.start()

    def send(self, action: str, value: Any = None) -> None:
        self._commands.put((action, value))

    def add_track(self, track: Track) -> None:
        """Añade un track y espera a que el hilo de VLC lo acepte."""
        self.add_tracks([track])

    def add_tracks(
        self,
        tracks: list[Track],
        *,
        session_id: int | None = None,
        play_next: bool = False,
    ) -> None:
        """Añade varios tracks en un solo comando al hilo de VLC."""
        if not tracks:
            raise ValueError("Se requiere al menos una canción para añadir.")
        if not isinstance(play_next, bool):
            raise TypeError("play_next debe ser booleano.")
        completed = threading.Event()
        self._commands.put(("add", (tracks, completed, session_id, play_next)))
        if not completed.wait(timeout=10):
            raise TimeoutError("VLC no respondió al añadir las canciones.")

    def interrupt_track(self, track: Track) -> None:
        """Reproduce una pista temporal sin modificar la cola existente."""
        if not isinstance(track, Track):
            raise TypeError("La interrupción requiere una pista válida.")
        if is_long_compilation(track) and not track.longform_allowed:
            raise ValueError(
                "La pista supera el límite musical y no fue solicitada "
                "explícitamente."
            )
        completed = threading.Event()
        errors: list[str] = []
        self._commands.put(("interrupt", (track, completed, errors)))
        if not completed.wait(timeout=10):
            raise TimeoutError("VLC no respondió al interrumpir la reproducción.")
        if errors:
            raise RuntimeError(errors[0])

    def play_solo_track(self, track: Track) -> None:
        """Reproduce una pista y descarta la cola y la interrupción actuales."""
        if not isinstance(track, Track):
            raise TypeError("Se requiere una pista válida.")
        if is_long_compilation(track) and not track.longform_allowed:
            raise ValueError(
                "La pista supera el límite musical y no fue solicitada "
                "explícitamente."
            )
        completed = threading.Event()
        errors: list[str] = []
        self._commands.put(("solo", (track, completed, errors)))
        if not completed.wait(timeout=10):
            raise TimeoutError("VLC no respondió al iniciar la canción solicitada.")
        if errors:
            raise RuntimeError(errors[0])

    def replace_current_track(self, track: Track) -> None:
        """Reemplaza la pista actual y conserva la cola pendiente."""
        if not isinstance(track, Track):
            raise TypeError("Se requiere una pista válida.")
        if is_long_compilation(track) and not track.longform_allowed:
            raise ValueError(
                "La pista supera el límite y no fue solicitada explícitamente."
            )
        completed = threading.Event()
        errors: list[str] = []
        self._commands.put(("replace_current", (track, completed, errors)))
        if not completed.wait(timeout=10):
            raise TimeoutError(
                "VLC no respondió al reemplazar la canción actual."
            )
        if errors:
            raise RuntimeError(errors[0])

    def restore_session(
        self,
        current_track: Track,
        queued_tracks: list[Track],
        history_tracks: list[Track],
        position_seconds: float,
        repeat_mode: str,
        shuffle: bool,
        volume: int,
    ) -> None:
        """Restaura y reproduce una sesión al recibir una orden explícita."""
        completed = threading.Event()
        errors: list[str] = []
        self._commands.put(
            (
                "restore_session",
                (
                    current_track,
                    queued_tracks,
                    history_tracks,
                    position_seconds,
                    repeat_mode,
                    shuffle,
                    volume,
                    completed,
                    errors,
                ),
            )
        )
        if not completed.wait(timeout=8):
            raise TimeoutError("VLC no respondió al restaurar la sesión musical.")
        if errors:
            raise RuntimeError(errors[0])

    def restore_history(self, tracks: list[Track]) -> None:
        """Añade el historial previo sin detener la pista actual."""
        if tracks:
            self._commands.put(("restore_history", tuple(tracks)))

    def move_queue_item(self, source_index: int, target_index: int) -> None:
        completed = threading.Event()
        errors: list[str] = []
        self._commands.put(
            ("queue_move", (source_index, target_index, completed, errors))
        )
        if not completed.wait(timeout=2):
            raise TimeoutError("VLC no respondió al reordenar la cola.")
        if errors:
            raise ValueError(errors[0])

    def remove_queue_item(self, index: int) -> None:
        completed = threading.Event()
        errors: list[str] = []
        self._commands.put(("queue_remove", (index, completed, errors)))
        if not completed.wait(timeout=2):
            raise TimeoutError("VLC no respondió al quitar la canción de la cola.")
        if errors:
            raise ValueError(errors[0])

    def clear_queue(self) -> None:
        completed = threading.Event()
        self._commands.put(("queue_clear", completed))
        if not completed.wait(timeout=2):
            raise TimeoutError("VLC no respondió al vaciar la cola.")

    def begin_session(self, session_id: int) -> None:
        self._commands.put(("session_start", session_id))

    def end_session(self, session_id: int) -> None:
        self._commands.put(("session_stop", session_id))

    def continue_session(self, session_id: int) -> None:
        self._commands.put(("session_continue", session_id))

    def snapshot(self) -> dict[str, Any]:
        completed = threading.Event()
        result: list[dict[str, Any]] = []
        self._commands.put(("snapshot", (completed, result)))
        if not completed.wait(timeout=2):
            raise TimeoutError("El reproductor no respondió a la consulta de estado.")
        return result[0]

    def reset_navigation(self) -> None:
        completed = threading.Event()
        result: list[bool] = []
        self._commands.put(("reset_navigation", (completed, result)))
        if not completed.wait(timeout=2):
            raise TimeoutError("El reproductor no respondió al cambio de perfil.")
        if not result or not result[0]:
            raise RuntimeError(
                "No se puede cambiar de perfil mientras haya reproducción activa."
            )

    def close(self) -> None:
        self.send("shutdown")
        self._thread.join(timeout=2)

    @property
    def is_busy(self) -> bool:
        with self._state_lock:
            return bool(
                self._state["active"]
                or self._state["queued"]
            )

    def _notify(self, message: str) -> None:
        self._on_status(message)

    def _publish_state(
        self,
        current: Track | None,
        pending: deque[Track],
        paused: bool,
    ) -> None:
        state = {
            "title": current.title if current else "",
            "duration": current.duration if current else 0.0,
            "thumbnail_url": current.thumbnail_url if current else None,
            "artist": current.artist if current else "",
            "genre": current.genre if current else "",
            "track_key": (
                music_track_key(current.source_id, current.title, current.artist)
                if current
                else ""
            ),
            "paused": paused,
            "queued": [track.title for track in pending],
            "active": current is not None,
        }
        with self._state_lock:
            self._state = state

    def _run(self) -> None:
        pending: deque[Track] = deque()
        history: list[Track] = []
        current: Track | None = None
        replay_track: Track | None = None
        interrupted_tracks: list[tuple[Track, float, bool, bool]] = []
        current_is_interrupted = False
        repeat_mode = "off"
        shuffle = False
        active_session_id: int | None = None
        paused = False
        volume = 70
        generation = 0
        player = None
        vlc_module = None
        vlc_instance = None
        end_callback = None
        error_callback = None
        running = True
        listened_seconds = 0.0
        last_listening_tick = time.monotonic()
        last_playback_active = False
        interrupted_listening: dict[int, float] = {}

        def accrue_listening_time() -> None:
            nonlocal listened_seconds, last_listening_tick, last_playback_active
            now = time.monotonic()
            if current is not None and not paused and last_playback_active:
                listened_seconds += max(0.0, now - last_listening_tick)
            last_playback_active = (
                current is not None
                and not paused
                and player is not None
                and bool(player.is_playing())
            )
            last_listening_tick = now

        def detach_callbacks() -> None:
            nonlocal end_callback, error_callback
            if player is None:
                return
            manager = player.event_manager()
            for event_type, callback in (
                (vlc_module.EventType.MediaPlayerEndReached, end_callback),
                (
                    vlc_module.EventType.MediaPlayerEncounteredError,
                    error_callback,
                ),
            ):
                if callback is not None:
                    try:
                        manager.event_detach(event_type)
                    except Exception as error:
                        self._notify(f"No se pudo liberar un evento de VLC: {error}")
            end_callback = None
            error_callback = None

        def ensure_player() -> None:
            nonlocal player, vlc_module, vlc_instance
            if player is not None:
                return
            try:
                import vlc

                instance = vlc.Instance("--no-video", "--quiet")
                if instance is None:
                    raise RuntimeError("VLC no pudo crear una instancia.")
                vlc_module = vlc
                vlc_instance = instance
                player = instance.media_player_new()
                player.audio_set_volume(volume)
            except Exception as error:
                raise RuntimeError(
                    "No se pudo iniciar VLC. Instala VLC Media Player y "
                    f"python-vlc. Detalle: {error}"
                ) from error

        def report_track_event(
            track: Track,
            event: str,
            played_seconds: float | None = None,
        ) -> None:
            if self._on_track_event is None:
                return
            if played_seconds is None:
                accrue_listening_time()
                played_seconds = listened_seconds if track is current else 0.0
            try:
                self._on_track_event(track, event, played_seconds)
            except Exception as error:
                log_process(
                    "music",
                    f"No se pudo guardar el evento de reproducción: {error}",
                    status="ERROR",
                )
                self._notify(f"No pude guardar el historial musical: {error}")

        def report_seek_event(
            track: Track,
            from_seconds: float,
            to_seconds: float,
        ) -> None:
            if self._on_seek_event is None:
                return
            try:
                self._on_seek_event(track, from_seconds, to_seconds)
            except Exception as error:
                log_process(
                    "music",
                    f"No se pudo guardar el adelanto de reproducción: {error}",
                    status="ERROR",
                )
                self._notify(f"No pude guardar el adelanto musical: {error}")

        def clear_current(
            stop_player: bool,
            outcome: str | None = None,
            preserve_listening: bool = False,
        ) -> None:
            nonlocal current, paused, generation, current_is_interrupted
            nonlocal listened_seconds, last_listening_tick
            nonlocal last_playback_active
            if current is not None and outcome is not None:
                accrue_listening_time()
                report_track_event(current, outcome, listened_seconds)
            elif current is not None and preserve_listening:
                accrue_listening_time()
                interrupted_listening[id(current)] = listened_seconds
            generation += 1
            detach_callbacks()
            if stop_player and player is not None:
                try:
                    player.stop()
                except Exception as error:
                    self._notify(f"Error al detener VLC: {error}")
            current = None
            paused = False
            current_is_interrupted = False
            listened_seconds = 0.0
            last_listening_tick = time.monotonic()
            last_playback_active = False

        def track_is_playable(track: Track) -> bool:
            return not is_long_compilation(track) or track.longform_allowed

        def omit_unrequested_longform(track: Track) -> None:
            self._notify(
                f"Omití «{track.title}»: supera diez minutos o parece una "
                "recopilación no solicitada."
            )

        def start_next(
            *,
            restore_position: float = 0.0,
            start_paused: bool = False,
            error_sink: list[str] | None = None,
            track_override: Track | None = None,
            is_interrupted: bool = False,
            record_started: bool = True,
        ) -> None:
            nonlocal current, paused, replay_track, current_is_interrupted
            nonlocal end_callback, error_callback, generation
            nonlocal listened_seconds, last_listening_tick
            nonlocal last_playback_active
            if current is not None or (
                not pending and track_override is None
            ):
                return
            if track_override is None:
                while pending and not track_is_playable(pending[0]):
                    omit_unrequested_longform(pending.popleft())
                if not pending:
                    return
            elif not track_is_playable(track_override):
                omit_unrequested_longform(track_override)
                if error_sink is not None:
                    error_sink.append(
                        "La pista supera el límite y no fue solicitada explícitamente."
                    )
                return
            started_reported = False
            try:
                ensure_player()
                track = (
                    pending.popleft()
                    if track_override is None
                    else track_override
                )
                current = track
                listened_seconds = (
                    interrupted_listening.pop(id(track), 0.0)
                    if not record_started
                    else 0.0
                )
                last_listening_tick = time.monotonic()
                paused = False
                current_is_interrupted = is_interrupted
                track_generation = generation + 1
                media = vlc_instance.media_new(track.stream_url)
                player.set_media(media)

                def on_end(_event: Any, token: int = track_generation) -> None:
                    self._commands.put(("ended", (token, "ended")))

                def on_error(_event: Any, token: int = track_generation) -> None:
                    self._commands.put(("ended", (token, "error")))

                end_callback = on_end
                error_callback = on_error
                manager = player.event_manager()
                manager.event_attach(
                    vlc_module.EventType.MediaPlayerEndReached,
                    end_callback,
                )
                manager.event_attach(
                    vlc_module.EventType.MediaPlayerEncounteredError,
                    error_callback,
                )
                if player.play() == -1:
                    raise RuntimeError("VLC no pudo iniciar el stream de audio.")
                if restore_position > 0:
                    seek_ms = round(restore_position * 1000)
                    seek_deadline = time.monotonic() + 4
                    while player.set_time(seek_ms) == -1:
                        if time.monotonic() >= seek_deadline:
                            raise RuntimeError(
                                "VLC no pudo restaurar la posición guardada."
                            )
                        time.sleep(0.1)
                if start_paused:
                    player.pause()
                    paused = True
                generation = track_generation
                last_listening_tick = time.monotonic()
                last_playback_active = (
                    not start_paused and bool(player.is_playing())
                )
                if record_started:
                    report_track_event(track, "started", restore_position)
                    started_reported = True
                if start_paused:
                    self._notify(f"Restauré «{track.title}» en pausa.")
                else:
                    self._notify(
                        f"Reproduciendo ahora: {track.title} "
                        f"({format_duration(track.duration)})."
                    )
            except Exception as error:
                if error_sink is not None:
                    error_sink.append(str(error))
                title = current.title if current else "la canción"
                self._notify(f"No se pudo reproducir «{title}»: {error}")
                if current is not None and not started_reported:
                    report_track_event(current, "error")
                if current is None and track_override is None:
                    pending.clear()
                replay_track = None
                clear_current(stop_player=True)

        def resume_interrupted_track() -> bool:
            while interrupted_tracks:
                track, position, was_paused, was_interrupted = (
                    interrupted_tracks.pop()
                )
                start_next(
                    track_override=track,
                    restore_position=position,
                    start_paused=was_paused,
                    is_interrupted=was_interrupted,
                    record_started=False,
                )
                if current is not None:
                    self._notify(
                        f"Retomé «{track.title}» y conservé la cola."
                    )
                    return True
            return False

        while running:
            try:
                action, value = self._commands.get(timeout=0.25)
            except queue.Empty:
                accrue_listening_time()
                continue
            accrue_listening_time()

            add_completed = None
            if action == "add":
                tracks, add_completed, session_id, *options = value
                play_next = bool(options[0]) if options else False
                if session_id is not None and session_id != active_session_id:
                    add_completed.set()
                else:
                    playable_tracks = []
                    for track in tracks:
                        if track_is_playable(track):
                            playable_tracks.append(track)
                        else:
                            omit_unrequested_longform(track)
                    if play_next:
                        for track in reversed(playable_tracks):
                            pending.appendleft(track)
                    elif shuffle:
                        for track in playable_tracks:
                            pending.insert(random.randrange(len(pending) + 1), track)
                    else:
                        pending.extend(playable_tracks)
                    if current is not None:
                        if len(playable_tracks) == 1:
                            self._notify(
                                f"Añadido a la cola: {playable_tracks[0].title}."
                            )
                        elif playable_tracks:
                            self._notify(
                                f"Añadidas {len(playable_tracks)} canciones a la cola."
                            )
                    else:
                        start_next()
                        if len(playable_tracks) > 1 and (
                            current is not None or pending
                        ):
                            self._notify(
                                f"Playlist cargada: {len(playable_tracks)} canciones."
                            )
            elif action == "interrupt":
                track, completed, errors = value
                if current is not None:
                    if track_is_playable(current):
                        position = max(0.0, player.get_time() / 1000)
                        interrupted_tracks.append(
                            (
                                current,
                                position,
                                paused,
                                current_is_interrupted,
                            )
                        )
                        if not paused:
                            player.pause()
                    else:
                        omit_unrequested_longform(current)
                    clear_current(
                        stop_player=True,
                        preserve_listening=True,
                    )
                start_next(
                    track_override=track,
                    is_interrupted=bool(interrupted_tracks),
                    error_sink=errors,
                )
                if current is None and interrupted_tracks:
                    resume_interrupted_track()
                if current is None and not errors:
                    errors.append("No se pudo iniciar la pista solicitada.")
                completed.set()
            elif action == "solo":
                track, completed, errors = value
                if current is not None:
                    clear_current(stop_player=True, outcome="stopped")
                pending.clear()
                interrupted_tracks.clear()
                replay_track = None
                repeat_mode = "off"
                if track_is_playable(track):
                    start_next(track_override=track, error_sink=errors)
                else:
                    omit_unrequested_longform(track)
                if current is None and not errors:
                    errors.append("No se pudo iniciar la pista solicitada.")
                completed.set()
            elif action == "replace_current":
                track, completed, errors = value
                if current is not None:
                    clear_current(stop_player=True, outcome="stopped")
                track_key = music_track_key(
                    track.source_id,
                    track.title,
                    track.artist,
                )
                pending = deque(
                    queued_track
                    for queued_track in pending
                    if music_track_key(
                        queued_track.source_id,
                        queued_track.title,
                        queued_track.artist,
                    )
                    != track_key
                )
                interrupted_tracks.clear()
                replay_track = None
                if track_is_playable(track):
                    start_next(track_override=track, error_sink=errors)
                else:
                    omit_unrequested_longform(track)
                if current is None and not errors:
                    errors.append("No se pudo iniciar la pista solicitada.")
                completed.set()
            elif action == "pause":
                if current is None:
                    self._notify("No hay ninguna canción para pausar.")
                elif not paused:
                    player.pause()
                    paused = True
                    last_listening_tick = time.monotonic()
                    last_playback_active = False
                    self._notify("Reproducción pausada.")
            elif action == "resume":
                if current is None:
                    self._notify("No hay ninguna canción para reanudar.")
                elif paused:
                    player.pause()
                    paused = False
                    last_listening_tick = time.monotonic()
                    last_playback_active = bool(player.is_playing())
                    self._notify("Reproducción reanudada.")
            elif action == "skip":
                if current is None:
                    self._notify("No hay ninguna canción para saltar.")
                else:
                    was_interrupted = (
                        current_is_interrupted and bool(interrupted_tracks)
                    )
                    history.append(current)
                    replay_track = None
                    clear_current(stop_player=True, outcome="skipped")
                    self._notify("Canción saltada.")
                    if not was_interrupted or not resume_interrupted_track():
                        start_next()
            elif action == "previous":
                if current_is_interrupted and interrupted_tracks:
                    clear_current(
                        stop_player=True,
                        outcome="skipped",
                    )
                    replay_track = None
                    resume_interrupted_track()
                elif not history:
                    self._notify("No hay una canción anterior para reproducir.")
                else:
                    if current is not None:
                        pending.appendleft(current)
                        clear_current(stop_player=True, outcome="skipped")
                    else:
                        clear_current(stop_player=True)
                    replay_track = None
                    if not resume_interrupted_track():
                        pending.appendleft(history.pop())
                        start_next()
            elif action == "replay":
                if current is not None or replay_track is None:
                    self._notify("No hay una canción terminada para repetir.")
                else:
                    pending.appendleft(replay_track)
                    start_next()
            elif action == "reset_navigation":
                completed, result = value
                can_reset = current is None and not pending
                if can_reset:
                    history.clear()
                    replay_track = None
                result.append(can_reset)
                completed.set()
            elif action == "queue_move":
                source_index, target_index, completed, errors = value
                if not (
                    0 <= source_index < len(pending)
                    and 0 <= target_index < len(pending)
                ):
                    errors.append("La posición indicada no existe en la cola.")
                else:
                    items = list(pending)
                    items.insert(target_index, items.pop(source_index))
                    pending = deque(items)
                completed.set()
            elif action == "queue_remove":
                index, completed, errors = value
                if not 0 <= index < len(pending):
                    errors.append("La posición indicada no existe en la cola.")
                else:
                    items = list(pending)
                    items.pop(index)
                    pending = deque(items)
                completed.set()
            elif action == "queue_clear":
                pending.clear()
                completed = value
                completed.set()
            elif action == "restore_session":
                (
                    restored_current,
                    restored_queue,
                    restored_history,
                    restored_position,
                    restored_repeat_mode,
                    restored_shuffle,
                    restored_volume,
                    completed,
                    errors,
                ) = value
                if current is not None or pending:
                    errors.append(
                        "No se puede restaurar una sesión mientras hay "
                        "reproducción activa."
                    )
                else:
                    for track in restored_queue:
                        if track_is_playable(track):
                            pending.append(track)
                        else:
                            omit_unrequested_longform(track)
                    restore_current = track_is_playable(restored_current)
                    if restore_current:
                        pending.appendleft(restored_current)
                    else:
                        omit_unrequested_longform(restored_current)
                    history.extend(restored_history)
                    repeat_mode = restored_repeat_mode
                    shuffle = restored_shuffle
                    volume = restored_volume
                    if pending:
                        ensure_player()
                        player.audio_set_volume(volume)
                        start_next(
                            restore_position=(
                                restored_position if restore_current else 0.0
                            ),
                            error_sink=errors,
                        )
                completed.set()
            elif action == "restore_history":
                history[0:0] = value
            elif action == "session_start":
                if current is not None:
                    clear_current(stop_player=True, outcome="stopped")
                pending.clear()
                history.clear()
                interrupted_tracks.clear()
                replay_track = None
                repeat_mode = "off"
                active_session_id = value
            elif action == "session_stop":
                if active_session_id == value:
                    if current is not None and not paused:
                        player.pause()
                        paused = True
                    active_session_id = None
                    self._notify(
                        "La sesión terminó; conservé la canción y la cola."
                    )
            elif action == "session_continue":
                active_session_id = value
                if current is not None and paused:
                    player.pause()
                    paused = False
                self._notify("Continuamos la sesión donde quedó.")
            elif action == "repeat":
                if active_session_id is not None:
                    repeat_mode = "off"
                    self._notify(
                        "La repetición está desactivada durante una sesión musical."
                    )
                elif isinstance(value, bool):
                    repeat_mode = "track" if value else "off"
                else:
                    self._notify("El estado de repetición debe ser booleano.")
            elif action == "repeat_mode":
                if active_session_id is not None:
                    repeat_mode = "off"
                    self._notify(
                        "La repetición está desactivada durante una sesión musical."
                    )
                elif value in ("off", "track", "playlist"):
                    repeat_mode = value
                else:
                    self._notify("El modo de repetición no es válido.")
            elif action == "shuffle":
                if isinstance(value, bool):
                    shuffle = value
                    if shuffle:
                        shuffled = list(pending)
                        random.shuffle(shuffled)
                        pending = deque(shuffled)
                else:
                    self._notify("El estado aleatorio debe ser booleano.")
            elif action == "stop":
                if current is not None and not paused:
                    player.pause()
                    paused = True
                    last_playback_active = False
                self._notify("Reproducción pausada; conservé la canción y la cola.")
            elif action == "volume":
                volume = value
                if player is not None:
                    player.audio_set_volume(volume)
            elif action == "seek":
                if current is None:
                    self._notify("No hay una canción activa para buscar.")
                elif (
                    not isinstance(value, int)
                    or isinstance(value, bool)
                    or not 0 <= value <= round(current.duration * 1000)
                ):
                    self._notify("La posición está fuera de la canción.")
                else:
                    old_position = max(0.0, player.get_time() / 1000)
                    if player.set_time(value) == -1:
                        self._notify("VLC no pudo cambiar la posición.")
                    else:
                        report_seek_event(
                            current,
                            old_position,
                            max(0.0, value / 1000),
                        )
            elif action == "ended":
                event_generation, event_kind = value
                if current is not None and event_generation == generation:
                    title = current.title
                    ended_track = current
                    if current_is_interrupted and interrupted_tracks:
                        if event_kind == "ended":
                            report_track_event(
                                ended_track,
                                "completed",
                                listened_seconds,
                            )
                            if not history or history[-1] is not ended_track:
                                history.append(ended_track)
                            replay_track = ended_track
                        else:
                            report_track_event(ended_track, "error")
                            replay_track = None
                        clear_current(
                            stop_player=event_kind == "error",
                        )
                        resumed = resume_interrupted_track()
                        if event_kind == "error":
                            self._notify(
                                f"Falló el stream de «{title}»; "
                                "volví a la canción pausada."
                            )
                        if not resumed:
                            start_next()
                    else:
                        if event_kind == "ended":
                            report_track_event(
                                ended_track,
                                "completed",
                                listened_seconds,
                            )
                            if repeat_mode == "track":
                                pending.appendleft(ended_track)
                            elif repeat_mode == "playlist":
                                pending.append(ended_track)
                            else:
                                if not history or history[-1] is not ended_track:
                                    history.append(ended_track)
                                replay_track = ended_track
                        else:
                            report_track_event(ended_track, "error")
                            replay_track = None
                        clear_current(stop_player=event_kind == "error")
                        if event_kind == "error":
                            self._notify(
                                f"Falló el stream de «{title}»; "
                                "continuaré con la cola."
                            )
                        else:
                            self._notify(f"Finalizó: {title}.")
            elif action == "snapshot":
                completed, result = value
                elapsed_ms = (
                    player.get_time()
                    if current is not None and player is not None
                    else 0
                )
                state = {
                    "title": current.title if current else "",
                    "duration": current.duration if current else 0.0,
                    "thumbnail_url": (
                        current.thumbnail_url if current else None
                    ),
                    "artist": current.artist if current else "",
                    "genre": current.genre if current else "",
                    "track_key": (
                        music_track_key(
                            current.source_id,
                            current.title,
                            current.artist,
                        )
                        if current
                        else ""
                    ),
                    "elapsed": max(0.0, elapsed_ms / 1000),
                    "paused": paused,
                    "queued": [track.title for track in pending],
                    "active": current is not None,
                    "volume": volume,
                    "repeat_current": repeat_mode == "track",
                    "repeat_mode": repeat_mode,
                    "shuffle": shuffle,
                    "can_previous": bool(history),
                    "can_replay": current is None and replay_track is not None,
                    "current_track": (
                        {
                            "title": current.title,
                            "artist": current.artist,
                            "genre": current.genre,
                            "duration": current.duration,
                            "thumbnail_url": current.thumbnail_url,
                            "source_id": current.source_id,
                            "source_url": current.source_url,
                            "longform_allowed": current.longform_allowed,
                            "playback_origin": current.playback_origin,
                            "view_count": current.view_count,
                        }
                        if current is not None
                        else None
                    ),
                    "queued_tracks": [
                        {
                            "title": track.title,
                            "artist": track.artist,
                            "genre": track.genre,
                            "duration": track.duration,
                            "thumbnail_url": track.thumbnail_url,
                            "source_id": track.source_id,
                            "source_url": track.source_url,
                            "longform_allowed": track.longform_allowed,
                            "playback_origin": track.playback_origin,
                            "view_count": track.view_count,
                        }
                        for track in pending
                    ],
                    "history_tracks": [
                        {
                            "title": track.title,
                            "artist": track.artist,
                            "genre": track.genre,
                            "duration": track.duration,
                            "thumbnail_url": track.thumbnail_url,
                            "source_id": track.source_id,
                            "source_url": track.source_url,
                            "longform_allowed": track.longform_allowed,
                            "playback_origin": track.playback_origin,
                            "view_count": track.view_count,
                        }
                        for track in history
                    ],
                }
                snapshot_track = current or replay_track
                if snapshot_track is not None:
                    state["title"] = snapshot_track.title
                    state["duration"] = snapshot_track.duration
                    state["thumbnail_url"] = snapshot_track.thumbnail_url
                    state["artist"] = snapshot_track.artist
                    state["genre"] = snapshot_track.genre
                    state["track_key"] = music_track_key(
                        snapshot_track.source_id,
                        snapshot_track.title,
                        snapshot_track.artist,
                    )
                result.append(state)
                completed.set()
            elif action == "shutdown":
                clear_current(stop_player=True, outcome="stopped")
                pending.clear()
                active_session_id = None
                running = False

            if current is None and pending and running:
                start_next()
            self._publish_state(current, pending, paused)
            if add_completed is not None:
                add_completed.set()

        detach_callbacks()
        if player is not None:
            try:
                player.stop()
            except Exception as error:
                self._notify(f"Error al cerrar VLC: {error}")
