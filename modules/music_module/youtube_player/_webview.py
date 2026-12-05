"""Estado HTTP y presentacion web del reproductor de YouTube."""

import json
import os
import re
import threading
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from ._page import _normalize_player_theme, _render_player_html

__all__ = [
    "YOUTUBE_PLAYLIST_ITEMS_URL",
    "YOUTUBE_SEARCH_URL",
    "YOUTUBE_VIDEOS_URL",
    "_DIRECT_YOUTUBE_ERROR_CODES",
    "_MAX_PLAYLIST_TRACKS",
    "_PlayerHTTPServer",
    "_PlayerState",
    "_VIDEO_ID_PATTERN",
    "_YOUTUBE_HOSTS",
    "_is_relevant_lyric_video",
    "_parse_timestamp",
    "_show_player",
]

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
YOUTUBE_PLAYLIST_ITEMS_URL = (
    "https://www.googleapis.com/youtube/v3/playlistItems"
)
_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}
_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
_MAX_PLAYLIST_TRACKS = 250
_WEBVIEW_AUTOPLAY_ARGUMENT = "--autoplay-policy=no-user-gesture-required"
_LYRIC_TITLE_PATTERN = re.compile(r"\b(?:lyrics?|letras?)\b", re.IGNORECASE)
_DIRECT_YOUTUBE_ERROR_CODES = {101, 150, 153}
_TITLE_STOP_WORDS = {
    "a",
    "an",
    "and",
    "de",
    "del",
    "el",
    "en",
    "la",
    "las",
    "los",
    "of",
    "official",
    "the",
    "to",
    "video",
    "y",
}


def _is_relevant_lyric_video(query: str, title: str) -> bool:
    if not _LYRIC_TITLE_PATTERN.search(title):
        return False
    query_terms = {
        term
        for term in re.findall(r"[^\W_]+", query.casefold())
        if term not in _TITLE_STOP_WORDS
    }
    title_terms = set(re.findall(r"[^\W_]+", title.casefold()))
    minimum_matches = min(2, len(query_terms))
    return bool(query_terms) and len(query_terms & title_terms) >= minimum_matches


def _parse_timestamp(value: str) -> int:
    if not value:
        return 0
    if value.isdigit():
        return int(value)
    match = re.fullmatch(
        r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?",
        value.casefold(),
    )
    if match is None:
        return 0
    hours, minutes, seconds = (
        int(part or 0) for part in match.groups()
    )
    return hours * 3600 + minutes * 60 + seconds


class _PlayerState:
    def __init__(
        self,
        on_embed_error: Callable[[str, int], None] | None = None,
        on_select_result: Callable[[str], bool] | None = None,
        on_open_youtube: Callable[[str], str | None] | None = None,
        on_track_ended: Callable[[str], None] | None = None,
        theme_colors: Mapping[str, str] | None = None,
    ) -> None:
        self.video_id = ""
        self.title = ""
        self.start_seconds = 0
        self.watch_url: str | None = None
        self.mode = "player"
        self.query = ""
        self.results: list[dict[str, str]] = []
        self.commands: list[str] = []
        self.theme_colors = _normalize_player_theme(theme_colors)
        self.lock = threading.Lock()
        self._on_embed_error = on_embed_error
        self._on_select_result = on_select_result
        self._on_open_youtube = on_open_youtube
        self._on_track_ended = on_track_ended

    def set_video(
        self,
        video_id: str,
        title: str,
        start_seconds: int = 0,
    ) -> None:
        with self.lock:
            self.video_id = video_id
            self.title = title
            self.start_seconds = start_seconds
            self.watch_url = None
            self.mode = "player"
            self.commands.clear()

    def set_search(
        self,
        query: str,
        candidates: list[tuple[str, str]],
    ) -> None:
        with self.lock:
            self.mode = "search"
            self.query = query
            self.watch_url = None
            self.results = [
                {"video_id": video_id, "title": title}
                for video_id, title in candidates
            ]

    def set_view(self, mode: str) -> bool:
        with self.lock:
            if mode not in ("player", "search"):
                return False
            if mode == "search" and not self.results:
                return False
            self.mode = mode
            return True

    def set_theme_colors(self, colors: Mapping[str, str]) -> None:
        theme = _normalize_player_theme(colors)
        with self.lock:
            self.theme_colors = theme

    def snapshot(
        self,
        *,
        consume_commands: bool,
        consume_watch_url: bool = False,
    ) -> dict[str, Any]:
        with self.lock:
            commands = list(self.commands)
            if consume_commands:
                self.commands.clear()
            watch_url = self.watch_url
            if consume_watch_url:
                self.watch_url = None
            return {
                "video_id": self.video_id,
                "title": self.title,
                "start_seconds": self.start_seconds,
                "watch_url": watch_url,
                "mode": self.mode,
                "query": self.query,
                "results": list(self.results),
                "commands": commands,
                "theme": dict(self.theme_colors),
            }

    def add_command(self, command: str) -> None:
        with self.lock:
            self.commands.append(command)

    def report_embed_error(self, video_id: str, error_code: int) -> bool:
        with self.lock:
            if video_id != self.video_id or self._on_embed_error is None:
                return False
            callback = self._on_embed_error
        callback(video_id, error_code)
        return True

    def report_track_ended(self, video_id: str) -> bool:
        with self.lock:
            if video_id != self.video_id or self._on_track_ended is None:
                return False
            callback = self._on_track_ended
        callback(video_id)
        return True

    def select_result(self, video_id: str) -> bool:
        with self.lock:
            if not any(
                result["video_id"] == video_id
                for result in self.results
            ):
                return False
            callback = self._on_select_result
        return callback(video_id) if callback is not None else False

    def set_watch_url(self, url: str) -> None:
        with self.lock:
            self.watch_url = url

    def clear_watch_url(self, url: str) -> None:
        with self.lock:
            if self.watch_url == url:
                self.watch_url = None

    def open_on_youtube(self, video_id: str) -> str | None:
        with self.lock:
            if video_id != self.video_id:
                return None
            callback = self._on_open_youtube
        return callback(video_id) if callback is not None else None


class _PlayerHTTPServer(ThreadingHTTPServer):
    def __init__(self, state: _PlayerState) -> None:
        self.state = state
        super().__init__(("127.0.0.1", 0), _PlayerRequestHandler)
        self.daemon_threads = True


class _PlayerRequestHandler(BaseHTTPRequestHandler):
    server: _PlayerHTTPServer

    def do_GET(self) -> None:
        route = urlsplit(self.path).path
        if route == "/player":
            state = self.server.state.snapshot(consume_commands=False)
            body = _render_player_html(state["theme"]).encode("utf-8")
            self._respond(body, "text/html; charset=utf-8")
            return
        if route in ("/initial", "/state"):
            state = self.server.state.snapshot(
                consume_commands=route == "/state",
                consume_watch_url=True,
            )
            body = json.dumps(state).encode("utf-8")
            self._respond(body, "application/json; charset=utf-8")
            return
        if route == "/error":
            parameters = parse_qs(urlsplit(self.path).query)
            video_id = parameters.get("video_id", [""])[0]
            try:
                error_code = int(parameters.get("code", [""])[0])
            except ValueError:
                self.send_error(400)
                return
            reported = self.server.state.report_embed_error(
                video_id,
                error_code,
            )
            body = json.dumps({"reported": reported}).encode("utf-8")
            self._respond(body, "application/json; charset=utf-8")
            return
        if route == "/ended":
            parameters = parse_qs(urlsplit(self.path).query)
            video_id = parameters.get("video_id", [""])[0]
            if not video_id:
                self.send_error(400)
                return
            reported = self.server.state.report_track_ended(video_id)
            body = json.dumps({"reported": reported}).encode("utf-8")
            self._respond(body, "application/json; charset=utf-8")
            return
        if route == "/select":
            parameters = parse_qs(urlsplit(self.path).query)
            video_id = parameters.get("video_id", [""])[0]
            if not video_id:
                self.send_error(400)
                return
            selected = self.server.state.select_result(video_id)
            body = json.dumps({"selected": selected}).encode("utf-8")
            self._respond(body, "application/json; charset=utf-8")
            return
        if route == "/watch":
            parameters = parse_qs(urlsplit(self.path).query)
            video_id = parameters.get("video_id", [""])[0]
            if not video_id:
                self.send_error(400)
                return
            watch_url = self.server.state.open_on_youtube(video_id)
            if watch_url is not None:
                self.server.state.clear_watch_url(watch_url)
            body = json.dumps({"url": watch_url}).encode("utf-8")
            self._respond(body, "application/json; charset=utf-8")
            return
        if route == "/view":
            parameters = parse_qs(urlsplit(self.path).query)
            mode = parameters.get("mode", [""])[0]
            if mode not in ("player", "search"):
                self.send_error(400)
                return
            changed = self.server.state.set_view(mode)
            body = json.dumps({"changed": changed}).encode("utf-8")
            self._respond(body, "application/json; charset=utf-8")
            return
        self.send_error(404)

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def _respond(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def _show_player(url: str, errors: Any, close_event: Any) -> None:
    try:
        _enable_webview_autoplay()
        import webview

        window = webview.create_window(
            "THANIA | Música",
            url,
            width=520,
            height=390,
            min_size=(400, 300),
            resizable=True,
            focus=True,
            on_top=True,
        )
        window.events.closing += close_event.set
        window.events.shown += lambda: _activate_player_window(
            window,
            close_event,
        )
        webview.start(gui="edgechromium")
    except Exception as error:
        errors.put(
            "No se pudo abrir el mini reproductor. Verifica que pywebview "
            f"y el runtime de Microsoft Edge WebView2 estén disponibles: {error}"
        )


def _enable_webview_autoplay() -> None:
    variable = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
    arguments = os.environ.get(variable, "")
    if _WEBVIEW_AUTOPLAY_ARGUMENT not in arguments.split():
        os.environ[variable] = " ".join(
            part
            for part in (arguments.strip(), _WEBVIEW_AUTOPLAY_ARGUMENT)
            if part
        )


def _activate_player_window(window: Any, close_event: Any) -> None:
    window.restore()
    timer = threading.Timer(
        1.0,
        _release_player_topmost,
        args=(window, close_event),
    )
    timer.daemon = True
    timer.start()


def _release_player_topmost(window: Any, close_event: Any) -> None:
    if not close_event.is_set():
        window.on_top = False
