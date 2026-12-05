"""Controlador de reproduccion para la ventana oficial de YouTube."""

import multiprocessing
import queue
import threading
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlsplit

from modules.music_module.youtube_config import load_youtube_api_key
from ._api import YouTubeDataAPI
from ._models import YouTubeQueueTrack
from ._webview import (
    _DIRECT_YOUTUBE_ERROR_CODES,
    _VIDEO_ID_PATTERN,
    _YOUTUBE_HOSTS,
    _PlayerState,
    _PlayerHTTPServer,
    _is_relevant_lyric_video,
    _parse_timestamp,
    _show_player,
)


class YouTubePlayer:
    """Busca música con la API oficial y la reproduce en una ventana WebView."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        on_status: Callable[[str], None] | None = None,
        on_result_selected: Callable[[str], None] | None = None,
        on_track_ended: Callable[[str], None] | None = None,
        theme_colors: Mapping[str, str] | None = None,
    ) -> None:
        self._api_key = api_key or load_youtube_api_key()
        self._on_status = on_status
        self._youtube_api = YouTubeDataAPI(self._api_key, on_status)
        self._on_result_selected = on_result_selected
        self._state = _PlayerState(
            on_embed_error=self._handle_embed_error,
            on_select_result=self._select_search_result,
            on_open_youtube=self._open_video_on_youtube,
            on_track_ended=on_track_ended,
            theme_colors=theme_colors,
        )
        self._candidates: list[tuple[str, str]] = []
        self._candidate_index = 0
        self._attempted_video_ids: set[str] = set()
        self._failed_video_ids: set[str] = set()
        self._lyric_fallback_video_ids: set[str] = set()
        self._lyric_fallback_searched = False
        self._server: _PlayerHTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._context = multiprocessing.get_context("spawn")
        self._errors = self._context.Queue()
        self._window_process: multiprocessing.Process | None = None
        self._window_close_event: Any | None = None
        self._lock = threading.RLock()
        self._closed = False
        self._active_video = False
        self._window_showing_youtube = False
        self._search_query = ""
        self._volume = 100
        self._ducked = False

    @property
    def current_video_id(self) -> str:
        """Identificador del video actualmente mostrado."""
        return self._state.snapshot(consume_commands=False)["video_id"]

    @property
    def is_active(self) -> bool:
        """Indica si el iframe de YouTube aún controla una reproducción."""
        with self._lock:
            process = self._window_process
            close_event = self._window_close_event
            if (
                not self._active_video
                or process is None
                or not process.is_alive()
                or (
                    close_event is not None
                    and close_event.is_set()
                )
            ):
                self._active_video = False
                self._window_showing_youtube = False
                return False
            return True

    @property
    def is_showing_youtube(self) -> bool:
        """Indica si la ventana navegó al sitio oficial de YouTube."""
        with self._lock:
            return self._window_showing_youtube

    def set_theme_colors(self, colors: Mapping[str, str]) -> None:
        """Sincroniza la paleta actual de THANIA con la ventana de música."""
        self._state.set_theme_colors(colors)

    def _open_video_on_youtube(self, video_id: str) -> str | None:
        with self._lock:
            current_video_id = self._state.snapshot(
                consume_commands=False
            )["video_id"]
            if self._closed or current_video_id != video_id:
                return None
            self._active_video = False
            self._window_showing_youtube = True
            url = (
                "https://www.youtube.com/watch?v="
                f"{quote(video_id, safe='')}&autoplay=1"
            )
            self._state.set_watch_url(url)
        if self._on_status is not None:
            self._on_status(
                "Abrí el video dentro de la ventana de THANIA. Si tiene "
                "restricción de edad, inicia sesión y completa la "
                "verificación oficial en YouTube."
            )
        return url

    def set_api_key(self, api_key: str | None) -> None:
        """Actualiza la clave sin revelar su valor ni reiniciar el WebView."""
        if api_key is not None and not isinstance(api_key, str):
            raise TypeError("La clave de YouTube debe ser texto.")
        normalized = api_key.strip() if api_key is not None else None
        if api_key is not None and not normalized:
            raise ValueError("La clave de YouTube no puede estar vacía.")
        with self._lock:
            self._api_key = normalized
            self._youtube_api.set_api_key(normalized)
            self._search_query = ""
            self._candidates = []
            self._candidate_index = 0
            self._attempted_video_ids.clear()
            self._failed_video_ids.clear()
            self._lyric_fallback_video_ids.clear()
            self._lyric_fallback_searched = False

    def play(self, query: str) -> str:
        """Busca la primera coincidencia musical y la carga en YouTube."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Escribe el nombre de la canción o del artista.")
        if not self._api_key:
            raise RuntimeError(
                "Falta configurar YOUTUBE_API_KEY para buscar música en YouTube."
            )
        normalized_query = query.strip()
        candidates = self._search_candidates_for_query(normalized_query)
        video_id, title = candidates[0]
        with self._lock:
            if self._closed:
                raise RuntimeError("El reproductor de YouTube está cerrado.")
            self._candidates = candidates
            self._candidate_index = 0
            self._attempted_video_ids = {video_id}
            self._failed_video_ids = set()
            self._lyric_fallback_video_ids = set()
            self._lyric_fallback_searched = False
            self._search_query = normalized_query
            self._state.set_search(normalized_query, candidates)
            self._state.set_video(video_id, title)
            self._active_video = True
            self._ensure_server()
            self._ensure_window()
            if self._ducked:
                self._state.add_command(f"volume:{self._volume // 5}")
            else:
                self._state.add_command(f"volume:{self._volume}")
        return title

    def resolve_queue_input(self, source: str) -> list[YouTubeQueueTrack]:
        """Convierte una consulta, URL de video o playlist en elementos de cola."""
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Escribe una canción, un artista o un enlace de YouTube.")
        if not self._api_key:
            raise RuntimeError(
                "Falta configurar YOUTUBE_API_KEY para buscar música en YouTube."
            )

        normalized = source.strip()
        candidate_url = normalized
        if normalized.startswith(
            (
                "www.",
                "youtube.com/",
                "m.youtube.com/",
                "music.youtube.com/",
                "youtu.be/",
            )
        ):
            candidate_url = f"https://{normalized}"
        parsed = urlsplit(candidate_url)
        if parsed.scheme or parsed.netloc:
            if parsed.scheme not in ("http", "https"):
                raise ValueError("El enlace debe usar HTTP o HTTPS.")
            hostname = (parsed.hostname or "").casefold()
            if hostname not in _YOUTUBE_HOSTS:
                raise ValueError("Solo se admiten enlaces de YouTube.")

            parameters = parse_qs(parsed.query)
            playlist_id = parameters.get("list", [""])[0].strip()
            start_seconds = _parse_timestamp(
                parameters.get("t", parameters.get("start", [""]))[0]
            )
            if playlist_id:
                tracks = self._get_playlist_tracks(playlist_id)
                starting_video_id = parameters.get("v", [""])[0]
                if not starting_video_id and hostname == "youtu.be":
                    starting_video_id = parsed.path.strip("/").split(
                        "/", maxsplit=1
                    )[0]
                if not starting_video_id:
                    path_parts = parsed.path.strip("/").split("/")
                    if len(path_parts) == 2 and path_parts[0] in (
                        "shorts",
                        "live",
                    ):
                        starting_video_id = path_parts[1]
                if starting_video_id:
                    starting_index = next(
                        (
                            index
                            for index, track in enumerate(tracks)
                            if track.video_id == starting_video_id
                        ),
                        None,
                    )
                    if starting_index is not None:
                        tracks = tracks[starting_index:]
                if start_seconds and tracks:
                    tracks[0] = replace(
                        tracks[0],
                        start_seconds=start_seconds,
                    )
                return tracks

            if hostname == "youtu.be":
                video_id = parsed.path.strip("/").split("/", maxsplit=1)[0]
            else:
                video_id = parameters.get("v", [""])[0]
                if not video_id:
                    path_parts = parsed.path.strip("/").split("/")
                    if len(path_parts) == 2 and path_parts[0] in (
                        "shorts",
                        "live",
                        "embed",
                    ):
                        video_id = path_parts[1]
            if not _VIDEO_ID_PATTERN.fullmatch(video_id):
                raise ValueError("No encontré un ID de video válido en el enlace.")
            return [self._get_video_track(video_id, start_seconds)]

        return [YouTubeQueueTrack(query=normalized)]

    def play_track(self, track: YouTubeQueueTrack) -> str:
        """Carga un elemento de cola ya resuelto o busca su consulta de texto."""
        if not isinstance(track, YouTubeQueueTrack):
            raise TypeError("El elemento de cola de YouTube no es válido.")
        if (
            not isinstance(track.start_seconds, int)
            or isinstance(track.start_seconds, bool)
            or track.start_seconds < 0
        ):
            raise ValueError("El punto de inicio debe ser un entero no negativo.")
        if track.query:
            return self.play(track.query)
        if not _VIDEO_ID_PATTERN.fullmatch(track.video_id):
            raise ValueError("El elemento de cola no contiene un ID de video válido.")
        if not track.title:
            raise ValueError("El elemento de cola no contiene el título del video.")
        with self._lock:
            if self._closed:
                raise RuntimeError("El reproductor de YouTube está cerrado.")
            self._candidates = [(track.video_id, track.title)]
            self._candidate_index = 0
            self._attempted_video_ids = {track.video_id}
            self._failed_video_ids = set()
            self._lyric_fallback_video_ids = set()
            self._lyric_fallback_searched = False
            self._search_query = track.title
            self._state.set_search(track.title, self._candidates)
            self._state.set_video(
                track.video_id,
                track.title,
                track.start_seconds,
            )
            self._active_video = True
            self._ensure_server()
            self._ensure_window()
            self._state.add_command(
                f"volume:{self._volume // 5 if self._ducked else self._volume}"
            )
        return track.title

    def open_search(self, query: str) -> None:
        """Abre la búsqueda integrada con resultados para una canción."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Escribe el nombre de la canción o del artista.")
        if not self._api_key:
            raise RuntimeError(
                "Falta configurar YOUTUBE_API_KEY para buscar música en YouTube."
            )
        normalized_query = query.strip()
        candidates = self._search_candidates_for_query(normalized_query)
        with self._lock:
            if self._closed:
                raise RuntimeError("El reproductor de YouTube está cerrado.")
            if normalized_query != self._search_query:
                self._attempted_video_ids = set()
                self._failed_video_ids = set()
                self._lyric_fallback_video_ids = set()
                self._lyric_fallback_searched = False
            self._candidates = candidates
            self._candidate_index = 0
            self._search_query = normalized_query
            self._state.set_search(normalized_query, candidates)
            self._ensure_server()
            self._ensure_window()

    def pause(self) -> None:
        self._send_command("pause")

    def resume(self) -> None:
        self._send_command("resume")

    def stop(self) -> None:
        with self._lock:
            if self._active_video:
                self._state.add_command("stop")
                self._active_video = False
                return
            if not self._window_showing_youtube:
                raise RuntimeError("No hay un video de YouTube en reproducción.")
            process = self._window_process
            self._window_process = None
            self._window_showing_youtube = False
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=3)
            if process.is_alive():
                raise RuntimeError(
                    "No se pudo cerrar el video de YouTube para detenerlo."
                )

    def set_volume(self, level: int) -> None:
        if not isinstance(level, int) or isinstance(level, bool):
            raise TypeError("El volumen debe ser un entero.")
        if not 0 <= level <= 100:
            raise ValueError("El volumen debe estar entre 0 y 100.")
        with self._lock:
            self._volume = level
            if self._active_video:
                self._state.add_command(
                    f"volume:{level // 5 if self._ducked else level}"
                )

    def duck_audio(self, enable: bool) -> None:
        if not isinstance(enable, bool):
            raise TypeError("El estado de atenuación debe ser booleano.")
        with self._lock:
            self._ducked = enable
            if self._active_video:
                self._state.add_command(
                    f"volume:{self._volume // 5 if enable else self._volume}"
                )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            process = self._window_process
            server = self._server
            self._server = None
            self._active_video = False
            self._window_close_event = None
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=3)
        if server is not None:
            server.shutdown()
            server.server_close()

    def _search(self, query: str) -> tuple[str, str]:
        return self._search_candidates(query)[0]

    def _search_candidates(self, query: str) -> list[tuple[str, str]]:
        return self._youtube_api._search_candidates(query)

    def _get_video_track(
        self,
        video_id: str,
        start_seconds: int = 0,
    ) -> YouTubeQueueTrack:
        return self._youtube_api._get_video_track(video_id, start_seconds)

    def _get_playlist_tracks(self, playlist_id: str) -> list[YouTubeQueueTrack]:
        return self._youtube_api._get_playlist_tracks(playlist_id)

    def _data_api_items(
        self,
        url: str,
        parameters: dict[str, str | int],
        resource: str,
    ) -> list[dict[str, Any]]:
        return self._youtube_api._data_api_items(url, parameters, resource)

    def _data_api_payload(
        self,
        url: str,
        parameters: dict[str, str | int],
        resource: str,
    ) -> dict[str, Any]:
        return self._youtube_api._data_api_payload(
            url,
            parameters,
            resource,
        )

    def _search_candidates_for_query(
        self, query: str
    ) -> list[tuple[str, str]]:
        with self._lock:
            if query == self._search_query and self._candidates:
                return list(self._candidates)
        return self._search_candidates(query)

    def _handle_embed_error(self, video_id: str, _error_code: int) -> None:
        query = ""
        search_for_lyrics = False
        open_video_on_youtube = False
        advance_queue = False
        message = ""
        with self._lock:
            state = self._state.snapshot(consume_commands=False)
            if (
                self._closed
                or state["video_id"] != video_id
                or video_id in self._failed_video_ids
            ):
                return
            self._failed_video_ids.add(video_id)
            self._attempted_video_ids.add(video_id)
            query = self._search_query
            excluded_video_ids = set(self._attempted_video_ids)

            if (
                video_id in self._lyric_fallback_video_ids
                and _error_code in _DIRECT_YOUTUBE_ERROR_CODES
            ):
                open_video_on_youtube = True
            else:
                next_candidate = self._next_lyric_candidate()
                if next_candidate is not None:
                    next_video_id, next_title = next_candidate
                    self._state.set_video(next_video_id, next_title)
                    self._state.add_command(
                        f"volume:{self._volume // 5 if self._ducked else self._volume}"
                    )
                    message = (
                        "El video no se puede insertar; probando la versión "
                        f"con letra «{next_title}»."
                    )
                elif self._lyric_fallback_searched:
                    self._active_video = False
                    advance_queue = True
                    message = (
                        f"No pude insertar una versión con letra de «{query}»."
                    )
                else:
                    self._lyric_fallback_searched = True
                    search_for_lyrics = True

        if open_video_on_youtube:
            self._open_video_on_youtube(video_id)
            return

        if search_for_lyrics:
            try:
                alternatives = self._search_candidates(f"{query} lyrics")
            except RuntimeError as error:
                with self._lock:
                    current_video_id = self._state.snapshot(
                        consume_commands=False
                    )["video_id"]
                    if self._closed or current_video_id != video_id:
                        return
                    self._active_video = False
                advance_queue = True
                message = (
                    "El video original no se puede insertar y no pude buscar "
                    f"una alternativa con letra: {error}"
                )
            else:
                lyric_candidates = [
                    candidate
                    for candidate in alternatives
                    if candidate[0] not in excluded_video_ids
                    and _is_relevant_lyric_video(query, candidate[1])
                ]
                with self._lock:
                    current_video_id = self._state.snapshot(
                        consume_commands=False
                    )["video_id"]
                    if self._closed or current_video_id != video_id:
                        return
                    if not lyric_candidates:
                        self._active_video = False
                        advance_queue = True
                        message = (
                            "El video original no se puede insertar y no "
                            f"encontré una versión con letra de «{query}»."
                        )
                    else:
                        self._candidates = lyric_candidates
                        self._candidate_index = 0
                        self._lyric_fallback_video_ids.update(
                            candidate_id for candidate_id, _ in lyric_candidates
                        )
                        next_video_id, next_title = lyric_candidates[0]
                        self._attempted_video_ids.add(next_video_id)
                        self._state.set_search(query, lyric_candidates)
                        self._state.set_video(next_video_id, next_title)
                        self._state.add_command(
                            f"volume:{self._volume // 5 if self._ducked else self._volume}"
                        )
                        message = (
                            "El video original no se puede insertar; "
                            f"probando la versión con letra «{next_title}»."
                        )

        if self._on_status is not None:
            self._on_status(message)
        if advance_queue and self._on_track_ended is not None:
            self._on_track_ended(video_id)

    def _next_lyric_candidate(self) -> tuple[str, str] | None:
        for index in range(self._candidate_index + 1, len(self._candidates)):
            video_id, title = self._candidates[index]
            if (
                video_id in self._attempted_video_ids
                or not _is_relevant_lyric_video(self._search_query, title)
            ):
                continue
            self._candidate_index = index
            self._attempted_video_ids.add(video_id)
            self._lyric_fallback_video_ids.add(video_id)
            return video_id, title
        return None

    def _select_search_result(self, video_id: str) -> bool:
        selected_query = ""
        with self._lock:
            if self._closed:
                return False
            for index, (candidate_id, title) in enumerate(self._candidates):
                if candidate_id != video_id:
                    continue
                self._candidate_index = index
                self._attempted_video_ids.add(video_id)
                self._failed_video_ids.discard(video_id)
                if _is_relevant_lyric_video(self._search_query, title):
                    self._lyric_fallback_video_ids.add(video_id)
                self._state.set_video(video_id, title)
                self._active_video = True
                self._state.add_command(
                    f"volume:{self._volume // 5 if self._ducked else self._volume}"
                )
                self._state.add_command("resume")
                selected_query = self._search_query
                break
            else:
                return False
        if self._on_result_selected is not None:
            self._on_result_selected(selected_query)
        return True

    def _ensure_server(self) -> None:
        if self._server is not None:
            return
        self._server = _PlayerHTTPServer(self._state)
        self._server_thread = threading.Thread(
            target=self._server.serve_forever,
            name="thania-youtube-http",
            daemon=True,
        )
        self._server_thread.start()

    def _ensure_window(self) -> None:
        process = self._window_process
        close_event = self._window_close_event
        close_requested = (
            close_event is not None and close_event.is_set()
        )
        if process is not None and process.is_alive():
            if close_requested:
                process.join(timeout=3)
            elif not self._window_showing_youtube:
                return
            if process.is_alive():
                process.terminate()
                process.join(timeout=3)
                if process.is_alive():
                    raise RuntimeError(
                        "No se pudo reiniciar la ventana de música de THANIA."
                    )
        self._window_process = None
        self._window_close_event = None
        self._window_showing_youtube = False
        if self._server is None:
            raise RuntimeError("El servidor local del reproductor no está activo.")
        address = self._server.server_address
        url = f"http://{address[0]}:{address[1]}/player"
        close_event = self._context.Event()
        process = self._context.Process(
            target=_show_player,
            args=(url, self._errors, close_event),
            name="thania-youtube-player",
            daemon=True,
        )
        process.start()
        self._window_process = process
        self._window_close_event = close_event
        threading.Thread(
            target=self._watch_window,
            args=(process,),
            name="thania-youtube-window-monitor",
            daemon=True,
        ).start()

    def _watch_window(self, process: multiprocessing.Process) -> None:
        process.join()
        try:
            error = self._errors.get(timeout=0.5)
        except queue.Empty:
            error = None
        if error is not None and not self._closed and self._on_status is not None:
            self._on_status(error)

    def _send_command(self, command: str) -> None:
        with self._lock:
            self._require_active_video()
            self._state.add_command(command)

    def _require_active_video(self) -> None:
        if not self._active_video:
            raise RuntimeError("No hay un video de YouTube en reproducción.")
