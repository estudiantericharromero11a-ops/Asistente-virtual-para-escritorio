"""Controlador Core para música de YouTube."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Mapping
from typing import TYPE_CHECKING, Callable

from core.contracts import EventHandler, ModuleRequest, ModuleResponse
from core.process_log import log_process
from modules.music_module.youtube_config import (
    save_youtube_api_key,
    youtube_api_key_is_configured as has_youtube_api_key,
)
if TYPE_CHECKING:
    from modules.music_module.youtube_player import (
        YouTubePlayer,
        YouTubeQueueTrack,
    )

StatusCallback = Callable[[str], None]
MusicPreferencesProvider = Callable[[], list[str]]


class ThaniaMusicController:
    """Módulo Core para reproducción de YouTube y controles de audio."""

    module_id = "musica"

    def __init__(
        self,
        *,
        on_status: StatusCallback | None = None,
    ) -> None:
        self._status_callback = on_status
        self._started = False
        self._closed = False
        self._generation = 0
        self._youtube_player: YouTubePlayer | None = None
        self._theme_colors: dict[str, str] | None = None
        self._current_youtube_query: str | None = None
        self._current_video_id: str | None = None
        self._queue_sources: deque[tuple[str, int, bool | None]] = deque()
        self._queue_tracks: deque[tuple[YouTubeQueueTrack, int]] = deque()
        self._queue_generation = 0
        self._queue_worker_running = False
        self._music_preferences_provider: MusicPreferencesProvider | None = None
        self._activation_ducked = False
        self._duck_applied = False
        self._state_lock = threading.RLock()
        self._playback_lock = threading.RLock()
        self._status_lock = threading.Lock()

    def start(self) -> None:
        """Prepara el módulo sin abrir el reproductor de YouTube."""
        with self._state_lock:
            self._started = True
            self._closed = False
        log_process("music", "Controlador de música preparado", status="OK")

    def set_status_callback(self, callback: StatusCallback | None) -> None:
        """Configura el canal para informar estados de reproducción."""
        with self._status_lock:
            self._status_callback = callback

    def set_music_preferences_provider(
        self,
        provider: MusicPreferencesProvider | None,
    ) -> None:
        """Configura la lectura de preferencias guardadas en memoria."""
        with self._state_lock:
            self._music_preferences_provider = provider

    def set_theme_colors(self, colors: Mapping[str, str]) -> None:
        """Actualiza el tema del reproductor de YouTube."""
        theme = dict(colors)
        with self._state_lock:
            if theme == self._theme_colors:
                return
            self._theme_colors = theme
            player = self._youtube_player
        if player is not None:
            player.set_theme_colors(theme)

    def set_youtube_api_key(self, api_key: str | None) -> None:
        """Guarda la clave y la aplica al reproductor activo, si existe."""
        save_youtube_api_key(api_key)
        normalized = api_key.strip() if api_key is not None else None
        with self._state_lock:
            player = self._youtube_player
        if player is not None:
            player.set_api_key(normalized)

    def youtube_api_key_is_configured(self) -> bool:
        """Indica si hay una clave local sin exponerla a la interfaz."""
        return has_youtube_api_key()

    def play_youtube(self, query: str) -> None:
        """Busca y reproduce un video musical en segundo plano."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("La búsqueda de YouTube requiere una canción.")
        with self._state_lock:
            if not self._started or self._closed:
                raise RuntimeError("El controlador de música no está iniciado")
            self._generation += 1
            generation = self._generation
            self._queue_generation += 1
            queue_generation = self._queue_generation
            self._queue_sources.clear()
            self._queue_tracks.clear()

        threading.Thread(
            target=self._play_youtube_worker,
            args=(query.strip(), generation, queue_generation),
            name="thania-youtube-search",
            daemon=True,
        ).start()

    def enqueue_youtube(
        self,
        source: str,
        *,
        use_preferences: bool | None = None,
    ) -> None:
        """Añade una búsqueda o enlace a la cola y la inicia si está vacía."""
        if not isinstance(source, str) or not source.strip():
            raise ValueError("La cola de YouTube requiere una canción o un enlace.")
        if use_preferences is not None and not isinstance(
            use_preferences,
            bool,
        ):
            raise TypeError("use_preferences debe ser booleano.")
        with self._state_lock:
            if not self._started or self._closed:
                raise RuntimeError("El controlador de música no está iniciado")
            if (
                self._current_youtube_query is not None
                and self._youtube_player is not None
                and not self._youtube_player.is_active
            ):
                self._current_youtube_query = None
                self._current_video_id = None
                self._duck_applied = False
            self._queue_sources.append(
                (source.strip(), self._queue_generation, use_preferences)
            )
            should_start = not self._queue_worker_running
            if should_start:
                self._queue_worker_running = True
        if should_start:
            threading.Thread(
                target=self._queue_worker,
                name="thania-youtube-queue",
                daemon=True,
            ).start()

    def queue_snapshot(self) -> list[str]:
        """Devuelve las canciones pendientes sin incluir la reproducción actual."""
        with self._state_lock:
            pending_sources = [item[0] for item in self._queue_sources]
            pending_tracks = [
                item[0].title or item[0].query
                for item in self._queue_tracks
            ]
        return pending_tracks + pending_sources

    def skip_playback(self) -> bool:
        """Salta la canción actual y continúa con la siguiente de la cola."""
        with self._playback_lock:
            with self._state_lock:
                player = self._youtube_player
                has_current_track = self._current_youtube_query is not None
            if not has_current_track or player is None:
                raise RuntimeError("No hay una canción activa para saltar.")
            if player.is_active or player.is_showing_youtube:
                player.stop()
            with self._state_lock:
                self._current_youtube_query = None
                self._current_video_id = None
                self._duck_applied = False
        with self._state_lock:
            has_next = bool(
                self._queue_sources
                or self._queue_tracks
                or self._queue_worker_running
            )
            should_start = not self._queue_worker_running
            if should_start:
                self._queue_worker_running = True
        if should_start:
            threading.Thread(
                target=self._queue_worker,
                name="thania-youtube-queue",
                daemon=True,
            ).start()
        return has_next

    def open_youtube_search(self, query: str) -> None:
        """Busca resultados en segundo plano y muestra la vista integrada."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("La búsqueda de YouTube requiere una canción.")
        with self._state_lock:
            if not self._started or self._closed:
                raise RuntimeError("El controlador de música no está iniciado")
        threading.Thread(
            target=self._open_youtube_search_worker,
            args=(query.strip(),),
            name="thania-youtube-results",
            daemon=True,
        ).start()

    def pause(self) -> None:
        """Pausa el reproductor actual."""
        with self._playback_lock:
            player = self._require_active_player()
            player.pause()

    def resume(self) -> None:
        """Reanuda el reproductor actual."""
        with self._playback_lock:
            player = self._require_active_player()
            player.resume()

    def stop_playback(self) -> None:
        """Detiene la reproducción actual y descarta las canciones pendientes."""
        with self._state_lock:
            self._generation += 1
            self._queue_generation += 1
            self._queue_sources.clear()
            self._queue_tracks.clear()
        with self._playback_lock:
            with self._state_lock:
                player = self._youtube_player
            if player is not None and (
                player.is_active or player.is_showing_youtube
            ):
                player.stop()
            with self._state_lock:
                self._current_youtube_query = None
                self._current_video_id = None
                self._duck_applied = False

    def set_volume(self, level: int) -> None:
        """Establece el volumen del reproductor activo entre 0 y 100."""
        if not isinstance(level, int) or isinstance(level, bool):
            raise TypeError("El volumen debe ser un entero")
        if not 0 <= level <= 100:
            raise ValueError("El volumen debe estar entre 0 y 100")
        with self._playback_lock:
            player = self._require_active_player()
            player.set_volume(level)

    def duck_audio(self, enable: bool) -> None:
        """Atenúa el audio al 20% y restaura el volumen previo."""
        if not isinstance(enable, bool):
            raise TypeError("El estado de atenuación debe ser booleano")
        with self._state_lock:
            self._activation_ducked = enable
        self._apply_duck_state()

    def media_control(self, action: str) -> None:
        """Despacha pausa, reanudación o detención."""
        controls = {
            "pause": self.pause,
            "resume": self.resume,
            "stop": self.stop_playback,
        }
        try:
            control = controls[action.casefold()]
        except (AttributeError, KeyError) as error:
            raise ValueError(f"Control de música no soportado: {action}") from error
        control()

    def handle(
        self,
        request: ModuleRequest,
        emit: EventHandler | None,
    ) -> ModuleResponse:
        """Implementa el contrato del Core para reproducción de música."""
        _ = emit
        if request.action == "play_youtube":
            query = request.payload.get("query")
            if not isinstance(query, str) or not query.strip():
                raise ValueError(
                    "La solicitud de YouTube requiere una canción o artista."
                )
            self.play_youtube(query)
            return ModuleResponse({"text": "Buscando música en YouTube…"})
        if request.action in ("enqueue_youtube", "queue_youtube"):
            source = request.payload.get("source", request.payload.get("query"))
            if not isinstance(source, str) or not source.strip():
                raise ValueError("La cola requiere una canción o un enlace de YouTube.")
            use_preferences = request.payload.get("use_preferences")
            if use_preferences is not None and not isinstance(
                use_preferences, bool
            ):
                raise ValueError("use_preferences debe ser booleano.")
            self.enqueue_youtube(source, use_preferences=use_preferences)
            return ModuleResponse({"text": f"Encolando «{source.strip()}»."})
        if request.action == "queue_list":
            pending = self.queue_snapshot()
            if not pending:
                return ModuleResponse({"text": "La cola de música está vacía."})
            items = "\n".join(
                f"{index}. {title}"
                for index, title in enumerate(pending, start=1)
            )
            return ModuleResponse({"text": f"Próximas canciones:\n{items}"})
        if request.action == "skip":
            has_next = self.skip_playback()
            return ModuleResponse(
                {
                    "text": (
                        "Saltando a la siguiente canción."
                        if has_next
                        else "La cola está vacía; no hay una siguiente canción."
                    )
                }
            )
        if request.action == "search_youtube":
            query = request.payload.get("query")
            if not isinstance(query, str) or not query.strip():
                raise ValueError(
                    "La búsqueda de YouTube requiere una canción o artista."
                )
            self.open_youtube_search(query)
            return ModuleResponse({"text": "Abriendo resultados de YouTube…"})
        if request.action == "pause":
            self.pause()
            return ModuleResponse({"text": "Música en pausa."})
        if request.action == "resume":
            self.resume()
            return ModuleResponse({"text": "Reanudando la música."})
        if request.action == "stop":
            self.stop_playback()
            return ModuleResponse({"text": "Música detenida."})
        if request.action == "volume":
            level = request.payload.get("level")
            if not isinstance(level, int) or isinstance(level, bool):
                raise ValueError("El volumen debe ser un entero")
            self.set_volume(level)
            return ModuleResponse({"text": f"Volumen ajustado a {level} %."})
        if request.action == "duck":
            enabled = request.payload.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("El estado de atenuación debe ser booleano")
            self.duck_audio(enabled)
            return ModuleResponse({"ducked": enabled})
        raise ValueError(f"Acción de música no soportada: {request.action}")

    def stop(self) -> None:
        """Cierra los reproductores y libera los recursos del módulo."""
        with self._state_lock:
            if self._closed:
                return
            self._closed = True
            self._started = False
            self._generation += 1
        with self._playback_lock:
            youtube_player = self._youtube_player
            self._youtube_player = None
            self._queue_generation += 1
            self._queue_sources.clear()
            self._queue_tracks.clear()
            if youtube_player is not None:
                youtube_player.close()
            with self._state_lock:
                self._current_youtube_query = None
                self._current_video_id = None
                self._duck_applied = False
        log_process("music", "Controlador de música cerrado", status="OK")

    def _play_youtube_worker(
        self,
        query: str,
        generation: int,
        queue_generation: int | None = None,
    ) -> None:
        try:
            if queue_generation is None:
                with self._state_lock:
                    queue_generation = self._queue_generation
            with self._playback_lock:
                if not self._is_current_request(generation):
                    return
                with self._state_lock:
                    self._current_youtube_query = None
                    self._current_video_id = None
                    self._duck_applied = False
                player = self._get_or_create_youtube_player()
                queued_tracks: list[YouTubeQueueTrack] = []
                if _looks_like_youtube_url(query):
                    queued_tracks = player.resolve_queue_input(query)
                    if not queued_tracks:
                        raise RuntimeError(
                            "No encontré contenido reproducible en el enlace."
                        )
                    title = player.play_track(queued_tracks[0])
                else:
                    title = player.play(query)
                with self._state_lock:
                    if (
                        self._closed
                        or generation != self._generation
                        or queue_generation != self._queue_generation
                    ):
                        player.stop()
                        return
                    self._current_youtube_query = query
                    self._current_video_id = player.current_video_id
                    self._queue_tracks.extend(
                        (track, queue_generation)
                        for track in queued_tracks[1:]
                    )
                self._apply_duck_state(force=True)
            log_process(
                "music",
                f"Resultado de YouTube cargado en el reproductor: {title}",
                status="RUN",
            )
            if self._is_current_request(generation):
                self._notify(
                    f"Encontré «{title}» en YouTube; el reproductor se está abriendo."
                )
        except Exception as error:
            with self._playback_lock:
                with self._state_lock:
                    is_current = (
                        not self._closed and generation == self._generation
                    )
                    if is_current:
                        self._current_youtube_query = None
                        self._current_video_id = None
                        self._duck_applied = False
                if (
                    is_current
                    and self._youtube_player is not None
                    and self._current_youtube_query is None
                ):
                    try:
                        self._youtube_player.stop()
                    except RuntimeError:
                        pass
            if is_current:
                log_process(
                    "music",
                    f"No se pudo reproducir desde YouTube: "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                self._notify(f"No pude reproducir desde YouTube: {error}")

    def _queue_worker(self) -> None:
        while True:
            with self._state_lock:
                if self._closed or not self._started:
                    self._queue_worker_running = False
                    return
                if self._queue_sources:
                    source, generation, use_preferences = (
                        self._queue_sources.popleft()
                    )
                    operation = "resolve"
                elif self._current_youtube_query is not None:
                    self._queue_worker_running = False
                    return
                elif self._queue_tracks:
                    track, generation = self._queue_tracks.popleft()
                    operation = "play"
                else:
                    self._queue_worker_running = False
                    return
                if generation != self._queue_generation:
                    continue

            if operation == "resolve":
                try:
                    player = self._get_or_create_youtube_player()
                    search_source = source
                    should_apply_preferences = (
                        _is_broad_music_query(source)
                        if use_preferences is None
                        else use_preferences
                    )
                    should_apply_preferences = (
                        should_apply_preferences
                        and not source.startswith(
                            (
                                "https://",
                                "http://",
                                "www.",
                                "youtube.com/",
                                "m.youtube.com/",
                                "music.youtube.com/",
                                "youtu.be/",
                            )
                        )
                    )
                    if should_apply_preferences:
                        with self._state_lock:
                            preferences_provider = (
                                self._music_preferences_provider
                            )
                        if preferences_provider is not None:
                            preferences = preferences_provider()
                            if preferences:
                                search_source = (
                                    f"{source} {' '.join(preferences[:3])}"
                                )
                    tracks = player.resolve_queue_input(search_source)
                except Exception as error:
                    log_process(
                        "music",
                        "No se pudo resolver una solicitud de la cola: "
                        f"{type(error).__name__}: {error}",
                        status="ERROR",
                    )
                    self._notify(f"No pude agregar música a la cola: {error}")
                    continue
                with self._state_lock:
                    if (
                        self._closed
                        or generation != self._queue_generation
                    ):
                        continue
                    self._queue_tracks.extend(
                        (track, generation) for track in tracks
                    )
                self._notify(
                    f"Añadí {len(tracks)} elemento(s) a la cola de música."
                )
                continue

            try:
                with self._playback_lock:
                    with self._state_lock:
                        if (
                            self._closed
                            or generation != self._queue_generation
                        ):
                            continue
                    player = self._get_or_create_youtube_player()
                    title = player.play_track(track)
                    with self._state_lock:
                        if (
                            self._closed
                            or generation != self._queue_generation
                        ):
                            player.stop()
                            continue
                        self._current_youtube_query = (
                            track.query or track.title or title
                        )
                        self._current_video_id = player.current_video_id
                        self._duck_applied = False
                    self._apply_duck_state(force=True)
                self._notify(f"Reproduciendo «{title}».")
            except Exception as error:
                with self._state_lock:
                    player = self._youtube_player
                    if (
                        not self._closed
                        and generation == self._queue_generation
                    ):
                        self._current_youtube_query = None
                        self._current_video_id = None
                        self._duck_applied = False
                if player is not None and player.is_active:
                    try:
                        player.stop()
                    except RuntimeError:
                        pass
                log_process(
                    "music",
                    "No se pudo reproducir un elemento de la cola: "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                self._notify(f"No pude reproducir la canción en cola: {error}")

    def _open_youtube_search_worker(self, query: str) -> None:
        try:
            with self._playback_lock:
                with self._state_lock:
                    if self._closed or not self._started:
                        return
                player = self._get_or_create_youtube_player()
                player.open_search(query)
            log_process(
                "music",
                f"Resultados de YouTube abiertos para: {query}",
                status="OK",
            )
            self._notify(f"Mostrando resultados de YouTube para «{query}».")
        except Exception as error:
            with self._state_lock:
                is_active = not self._closed
            if is_active:
                log_process(
                    "music",
                    f"No se pudieron abrir los resultados de YouTube: "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                self._notify(f"No pude buscar en YouTube: {error}")

    def _get_or_create_youtube_player(self) -> YouTubePlayer:
        with self._state_lock:
            if self._youtube_player is None:
                from modules.music_module.youtube_player import YouTubePlayer

                self._youtube_player = YouTubePlayer(
                    on_status=self._notify,
                    on_result_selected=self._on_youtube_result_selected,
                    on_track_ended=self._on_track_ended,
                    theme_colors=self._theme_colors,
                )
            return self._youtube_player

    def _on_youtube_result_selected(self, query: str) -> None:
        """Sincroniza con Core la canción elegida desde resultados web."""
        with self._playback_lock:
            with self._state_lock:
                if self._closed:
                    return
                self._current_youtube_query = query
                player = self._youtube_player
                self._current_video_id = (
                    player.current_video_id if player is not None else None
                )
                self._duck_applied = False
            self._apply_duck_state(force=True)

    def _on_track_ended(self, video_id: str) -> None:
        with self._state_lock:
            if self._closed or video_id != self._current_video_id:
                return
            self._current_youtube_query = None
            self._current_video_id = None
            self._duck_applied = False
            should_start = not self._queue_worker_running
            if should_start:
                self._queue_worker_running = True
        if should_start:
            threading.Thread(
                target=self._queue_worker,
                name="thania-youtube-queue",
                daemon=True,
            ).start()

    def _apply_duck_state(self, *, force: bool = False) -> None:
        with self._playback_lock:
            with self._state_lock:
                should_duck = self._activation_ducked
                player = self._active_player_or_none()
                if (
                    player is None
                    or self._current_youtube_query is None
                    or (should_duck == self._duck_applied and not force)
                ):
                    return
            player.duck_audio(should_duck)
            with self._state_lock:
                if self._activation_ducked == should_duck:
                    self._duck_applied = should_duck

    def _require_active_player(self) -> YouTubePlayer:
        with self._state_lock:
            player = self._active_player_or_none()
            if player is None:
                raise RuntimeError("No hay música en reproducción.")
            return player

    def _active_player_or_none(self) -> YouTubePlayer | None:
        if self._current_youtube_query is not None:
            return self._youtube_player
        return None

    def _is_current_request(self, generation: int) -> bool:
        with self._state_lock:
            return not self._closed and generation == self._generation

    def _notify(self, message: str) -> None:
        with self._status_lock:
            callback = self._status_callback
        if callback is not None:
            callback(message)


def _is_broad_music_query(source: str) -> bool:
    if source.startswith(("https://", "http://")):
        return False
    normalized = source.casefold().strip()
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


def _looks_like_youtube_url(source: str) -> bool:
    return source.casefold().startswith(
        (
            "http://",
            "https://",
            "www.",
            "youtube.com/",
            "m.youtube.com/",
            "music.youtube.com/",
            "youtu.be/",
        )
    )
