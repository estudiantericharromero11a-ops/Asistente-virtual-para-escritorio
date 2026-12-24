"""Controlador de búsquedas y reproducción musical de THANIA."""

from __future__ import annotations

import math
import queue
import random
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from core.contracts import EventHandler, ModuleRequest, ModuleResponse
from core.process_log import log_process
from modules.music_module.analysis.audio_features import analyze_track_audio
from modules.music_module.desktop_player import (
    PlaybackController,
    Track,
    iter_playlist_tracks,
    is_long_compilation,
    iter_tracks,
)
from modules.music_module.storage.library import (
    MUSIC_HISTORY_LIMIT,
    MusicLibrary,
    PLAYBACK_ORIGINS,
    PlaybackHistoryEntry,
    music_track_key,
    music_track_signature,
)
from modules.music_module.analysis.recommendations import (
    build_recommendations,
    classify_playback_event,
    score_track_candidate,
)
from modules.music_module.analysis.music_metrics import (
    ListeningMetrics,
    calculate_listening_metrics,
)
from modules.music_module.sessions.manager import MusicSessionManager
from modules.music_module.storage.settings import MusicBehaviorSettings
from modules.music_module.controller_support.helpers import (
    _artist_history_key,
    _find_music_profile,
    _format_history,
    _format_music_preferences,
    _format_playlist_import_error,
    _is_broad_music_query,
    _is_explicit_media_url,
    _is_media_url,
    _is_playlist_playback_source,
    _music_track_matches,
    _normalize_music_text,
    _rank_single_track_candidates,
    _validate_youtube_playlist_url,
)

StatusCallback = Callable[[str], None]
MusicPreferencesProvider = Callable[[], list[str]]
GenreResolver = Callable[[str], str]
SearchJob = tuple[
    int,
    int,
    str,
    bool | None,
    int,
    bool,
    bool,
    bool,
    bool,
    bool,
    str,
]
ARTIST_SEARCH_LIMIT = 10
MAX_AUDIO_ANALYSIS_DURATION_SECONDS = 600


class ThaniaMusicController:
    """Gestiona búsquedas, cola y controles de reproducción de escritorio."""

    def __init__(
        self,
        *,
        on_status: StatusCallback | None = None,
        music_library: MusicLibrary | None = None,
        genre_resolver: GenreResolver | None = None,
    ) -> None:
        self._status_callback = on_status
        self._music_library = music_library
        self._genre_resolver = genre_resolver
        self._started = False
        self._closed = False
        self._profile_generation = 0
        self._queue_generation = 0
        self._next_request_id = 0
        self._search_active = 0
        self._pending_sources: deque[tuple[int, str]] = deque()
        self._session_search_jobs: dict[int, int] = {}
        self._playlist_import_jobs: dict[
            int,
            tuple[int, int, bool, str],
        ] = {}
        self._search_jobs: queue.Queue[SearchJob | None] = queue.Queue()
        self._audio_analysis_jobs: queue.Queue[
            tuple[int, str, str, str] | None
        ] = queue.Queue(maxsize=100)
        self._search_thread: threading.Thread | None = None
        self._audio_analysis_thread: threading.Thread | None = None
        self._playback: PlaybackController | None = None
        self._music_preferences_provider: MusicPreferencesProvider | None = None
        self._behavior_settings = MusicBehaviorSettings()
        self._saved_playback_session: dict[str, object] | None = None
        self._restoring_saved_playback_session = False
        self._saved_session_restore_thread: threading.Thread | None = None
        self._last_mix_is_new_profile = False
        self._feedback_pending: tuple[Track, str, threading.Timer] | None = None
        self._queue_refill_timer: threading.Timer | None = None
        self._queue_rerank_timer: threading.Timer | None = None
        self._recent_short_skip: tuple[str, float] | None = None
        self._queue_clear_confirmation: threading.Timer | None = None
        self._pending_taste_confirmation: dict[str, object] | None = None
        self._taste_confirmation_timer: threading.Timer | None = None
        self._feedback_tracks_since_prompt = 0
        self._feedback_next_prompt = random.randint(5, 8)
        self._mix_artist_history: deque[str] = deque(maxlen=20)
        self._mix_seen_generation = -1
        self._mix_seen_track_signatures: set[str] = set()
        self._queue_seen_generation = -1
        self._queue_seen_track_signatures: set[str] = set()
        self._session_duration_minutes = 30
        self._auto_stop_session_id: int | None = None
        self._track_contexts: dict[str, str] = {}
        self._stream_refresh_attempted: set[str] = set()
        self._stream_refresh_requests: dict[int, str] = {}
        self._single_track_requests: set[int] = set()
        self._single_track_pending_keys: set[str] = set()
        self._single_track_keys: set[str] = set()
        self._current_track_context = ""
        self._state_lock = threading.RLock()
        self._history_lock = threading.RLock()
        self._suppressed_history_track_keys: set[str] = set()
        self._active_history_track_key = ""
        self._status_lock = threading.Lock()
        self._last_status_message: tuple[str, float] | None = None
        self._session_manager = MusicSessionManager(
            self._on_session_limit_reached,
        )

    def start(self) -> None:
        """Inicia los trabajadores sin cargar VLC hasta pedir reproducción."""
        with self._state_lock:
            if self._started and not self._closed:
                return
            self._started = True
            self._closed = False
            self._restoring_saved_playback_session = False
            self._saved_session_restore_thread = None
            self._queue_generation += 1
            self._search_jobs = queue.Queue()
            self._pending_sources.clear()
            self._stream_refresh_attempted.clear()
            self._stream_refresh_requests.clear()
            self._single_track_requests.clear()
            self._single_track_pending_keys.clear()
            self._single_track_keys.clear()
            self._suppressed_history_track_keys.clear()
            self._active_history_track_key = ""
            self._search_active = 0
            self._playback = PlaybackController(
                on_status=self._notify,
                on_track_event=self._record_track_event,
                on_seek_event=self._record_seek_event,
            )
            if self._music_library is not None:
                self._behavior_settings = (
                    self._music_library.load_behavior_settings()
                )
                self._session_manager.set_duration(
                    self._behavior_settings.session_duration_minutes * 60
                )
                self._saved_playback_session = (
                    self._load_saved_playback_session()
                )
            self._search_thread = threading.Thread(
                target=self._search_worker,
                name="thania-music-search",
                daemon=True,
            )
            self._search_thread.start()
            self._audio_analysis_jobs = queue.Queue(maxsize=100)
            if self._music_library is not None:
                self._audio_analysis_thread = threading.Thread(
                    target=self._audio_analysis_worker,
                    args=(self._audio_analysis_jobs,),
                    name="thania-music-audio-analysis",
                    daemon=True,
                )
                self._audio_analysis_thread.start()
        log_process("music", "Reproductor de escritorio preparado", status="OK")
        self._import_legacy_preferences()

    def set_status_callback(self, callback: StatusCallback | None) -> None:
        """Configura dónde se muestran los estados de música."""
        with self._status_lock:
            self._status_callback = callback

    def set_music_preferences_provider(
        self,
        provider: MusicPreferencesProvider | None,
    ) -> None:
        """Configura la lectura de preferencias musicales guardadas."""
        with self._state_lock:
            self._music_preferences_provider = provider

    def music_behavior_settings(self) -> MusicBehaviorSettings:
        """Devuelve las reglas musicales actualmente activas."""
        with self._state_lock:
            return self._behavior_settings

    def update_music_behavior_settings(
        self,
        value: Mapping[str, object],
    ) -> MusicBehaviorSettings:
        """Valida, persiste y aplica reglas musicales nuevas."""
        settings = MusicBehaviorSettings.from_mapping(value)
        with self._state_lock:
            if self._music_library is not None:
                self._music_library.save_behavior_settings(settings)
            self._behavior_settings = settings
            self._session_manager.set_duration(
                settings.session_duration_minutes * 60
            )
            if not settings.feedback_enabled:
                pending = self._feedback_pending
                self._feedback_pending = None
                if pending is not None:
                    pending[2].cancel()
        self._schedule_queue_rerank()
        return settings

    def is_busy(self) -> bool:
        """Mantiene activo el módulo mientras haya búsquedas, cola o audio."""
        with self._state_lock:
            if (
                self._pending_sources
                or self._search_active
                or self._playlist_import_jobs
                or self._restoring_saved_playback_session
                or self._session_manager.has_session()
                or self._feedback_pending is not None
                or self._pending_taste_confirmation is not None
            ):
                return True
            playback = self._playback
        return playback is not None and playback.is_busy

    def enqueue(
        self,
        source: str,
        *,
        use_preferences: bool | None = None,
        artist: bool = False,
        play_next: bool = False,
        avoid_negative: bool = False,
        announce: bool = True,
        allow_longform: bool = False,
        interrupt_current: bool = False,
        single_track: bool = False,
        playback_origin: str = "manual",
    ) -> None:
        """Busca una canción en segundo plano y la añade a la cola."""
        if not isinstance(source, str) or not source.strip():
            raise ValueError("La búsqueda requiere una canción o un enlace.")
        if use_preferences is not None and not isinstance(use_preferences, bool):
            raise TypeError("use_preferences debe ser booleano.")
        if not isinstance(artist, bool):
            raise TypeError("artist debe ser booleano.")
        if not isinstance(play_next, bool):
            raise TypeError("play_next debe ser booleano.")
        if not isinstance(avoid_negative, bool) or not isinstance(announce, bool):
            raise TypeError("Las opciones de mezcla deben ser booleanas.")
        if not isinstance(allow_longform, bool):
            raise TypeError("allow_longform debe ser booleano.")
        if not isinstance(interrupt_current, bool):
            raise TypeError("interrupt_current debe ser booleano.")
        if not isinstance(single_track, bool):
            raise TypeError("single_track debe ser booleano.")
        if playback_origin not in PLAYBACK_ORIGINS:
            raise ValueError(f"Origen de reproducción no válido: {playback_origin}.")
        blocked_message = ""
        blocked_suggestion = False
        query = source.strip()
        if (
            playback_origin == "manual"
            and _is_playlist_playback_source(query)
        ):
            playback_origin = "playlist"
        with self._state_lock:
            self._ensure_started()
            block = (
                self._music_library.matching_music_query(query)
                if self._music_library is not None
                else None
            )
            if block is not None and avoid_negative:
                blocked_suggestion = True
            elif block is not None:
                self._set_pending_taste_confirmation(
                    {
                        "kind": "reactivate",
                        "entity_type": block.entity_type,
                        "value": block.value,
                        "source": query,
                        "phrase": query,
                    }
                )
                blocked_message = (
                    f"«{block.value}» está bloqueado. "
                    "¿Quieres desbloquearlo y reproducirlo?"
                )
            else:
                if single_track:
                    self._cancel_active_session_locked()
                    if self._queue_refill_timer is not None:
                        self._queue_refill_timer.cancel()
                        self._queue_refill_timer = None
                elif not interrupt_current:
                    self._cancel_active_session_locked()
                request_id = self._next_request_id
                self._next_request_id += 1
                generation = self._queue_generation
                self._pending_sources.append((request_id, query))
                if single_track:
                    self._single_track_requests.add(request_id)
                if artist:
                    artist_result_limit = random.randint(
                        self._behavior_settings.artist_focus_min,
                        self._behavior_settings.artist_focus_max,
                    )
                else:
                    artist_result_limit = (
                        5
                        if single_track or avoid_negative or use_preferences is True
                        else 1
                    )
                self._search_jobs.put(
                    (
                        request_id,
                        generation,
                        query,
                        use_preferences,
                        artist_result_limit,
                        play_next,
                        avoid_negative,
                        allow_longform,
                        interrupt_current,
                        single_track,
                        playback_origin,
                    )
                )
        if blocked_suggestion:
            log_process(
                "music",
                f"Se omitió una búsqueda automática bloqueada: {query}",
                status="WARN",
            )
            return
        if blocked_message:
            self._notify(blocked_message)
            return
        if announce:
            self._notify(f"Buscando «{query}»…")

    def queue_snapshot(self) -> list[str]:
        """Devuelve las canciones pendientes, incluidas las búsquedas activas."""
        with self._state_lock:
            playback = self._playback
            pending_sources = [source for _, source in self._pending_sources]
        if playback is None:
            return pending_sources
        state = playback.snapshot()
        return state["queued"] + pending_sources

    def player_state(self) -> dict[str, object]:
        """Devuelve el estado reproducible del motor para la interfaz."""
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
            pending_sources = [source for _, source in self._pending_sources]
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        state = playback.snapshot()
        state["queued"] = state["queued"] + pending_sources
        with self._state_lock:
            saved_session = self._saved_playback_session
        if saved_session is not None and not state["active"]:
            current_track = saved_session.get("current_track")
            state["current_track"] = current_track
            if isinstance(current_track, Mapping):
                state["title"] = current_track.get("title", "")
                state["artist"] = current_track.get("artist", "")
                state["genre"] = current_track.get("genre", "")
                state["duration"] = current_track.get("duration", 0.0)
                state["thumbnail_url"] = current_track.get("thumbnail_url")
            state["elapsed"] = saved_session.get("position_seconds", 0.0)
            state["paused"] = True
            pending_searches = saved_session.get("pending_searches", [])
            state["active"] = bool(
                current_track is not None
                or saved_session.get("queued_tracks")
                or pending_searches
            )
            saved_queue = saved_session.get("queued_tracks", [])
            if isinstance(saved_queue, list):
                state["queued_tracks"] = saved_queue
                state["queued"] = [
                    str(item.get("title", ""))
                    for item in saved_queue
                    if isinstance(item, Mapping)
                ] + pending_sources
            if isinstance(pending_searches, list):
                state["queued"] += [
                    query for query in pending_searches if isinstance(query, str)
                ]
            state["history_tracks"] = saved_session.get("history_tracks", [])
            state["volume"] = saved_session.get("volume", 70)
            state["repeat_mode"] = saved_session.get("repeat_mode", "off")
            state["repeat_current"] = state["repeat_mode"] == "track"
            state["shuffle"] = saved_session.get("shuffle", False)
            state["can_previous"] = bool(state["history_tracks"])
        state["profile_name"] = ""
        state["is_favorite"] = False
        if self._music_library is not None:
            state["profile_name"] = self._music_library.active_profile().name
            state["history_tracks"] = [
                {
                    "title": entry.title,
                    "artist": entry.artist,
                    "genre": entry.genre,
                    "outcome": entry.outcome,
                    "playback_origin": entry.playback_origin,
                }
                for entry in self._music_library.list_history(
                    20
                )
            ]
            track_key = state.get("track_key")
            if isinstance(track_key, str) and track_key:
                state["is_favorite"] = self._music_library.is_favorite(track_key)
        return state

    def skip_playback(self) -> bool:
        """Salta la canción actual y reporta si queda contenido en cola."""
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
            has_pending_search = bool(self._pending_sources)
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        state = playback.snapshot()
        if not state["active"]:
            raise RuntimeError("No hay una canción activa para saltar.")
        playback.send("skip")
        return has_pending_search or bool(state["queued"])

    def reorder_queue(self, source_index: int, target_index: int) -> None:
        """Cambia el orden de dos canciones pendientes de reproducción."""
        for value in (source_index, target_index):
            if not isinstance(value, int) or isinstance(value, bool):
                raise TypeError("Las posiciones de la cola deben ser enteras.")
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        playback.move_queue_item(source_index, target_index)

    def remove_queue_item(self, index: int) -> None:
        """Quita una canción pendiente de la cola de reproducción."""
        if not isinstance(index, int) or isinstance(index, bool):
            raise TypeError("La posición de la cola debe ser entera.")
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        playback.remove_queue_item(index)

    def move_queue_track_to_front(self, query: str) -> None:
        index, playback = self._find_queue_track(query)
        if index != 0:
            playback.move_queue_item(index, 0)

    def remove_queue_track(self, query: str) -> None:
        index, playback = self._find_queue_track(query)
        playback.remove_queue_item(index)

    def _set_pending_taste_confirmation(
        self,
        pending: dict[str, object],
    ) -> None:
        with self._state_lock:
            if self._taste_confirmation_timer is not None:
                self._taste_confirmation_timer.cancel()
            self._pending_taste_confirmation = pending
            timer = threading.Timer(
                30,
                self._expire_taste_confirmation,
            )
            timer.daemon = True
            self._taste_confirmation_timer = timer
            timer.start()

    def _expire_taste_confirmation(self) -> None:
        with self._state_lock:
            self._clear_taste_confirmation_locked()
            self._taste_confirmation_timer = None

    def _clear_taste_confirmation_locked(self) -> None:
        self._pending_taste_confirmation = None
        timer = self._taste_confirmation_timer
        self._taste_confirmation_timer = None
        if timer is not None:
            timer.cancel()

    def apply_taste_adjustment(
        self,
        payload: Mapping[str, object],
    ) -> ModuleResponse:
        action = payload.get("action")
        entity_type = payload.get("entity_type", "")
        reference = payload.get("reference", "")
        value = payload.get("value", "")
        scope = payload.get("scope", "")
        duration_hours = payload.get("duration_hours")
        intensity = payload.get("intensity", "")
        phrase = payload.get("phrase", "")
        position = payload.get("position")
        ask_scope = payload.get("ask_scope", False)
        if not isinstance(action, str) or not isinstance(phrase, str):
            raise ValueError("La orden de ajuste de gustos no es válida.")
        if action == "block_many":
            targets = payload.get("targets")
            if not isinstance(targets, list) or not targets:
                return ModuleResponse(
                    {"text": "No pude identificar qué géneros o artistas quieres excluir."}
                )
            state = self.player_state()
            labels: list[str] = []
            for target in targets:
                if not isinstance(target, Mapping):
                    continue
                entity_type = target.get("entity_type")
                value = target.get("value")
                if (
                    entity_type not in ("song", "artist", "genre")
                    or not isinstance(value, str)
                    or not value.strip()
                ):
                    continue
                clean_value = value.strip()
                self._require_music_library().add_music_block(
                    entity_type=entity_type,
                    value=clean_value,
                    scope="permanent",
                    duration_hours=None,
                    phrase=phrase,
                    intensity="strong",
                )
                self._remove_taste_matches(
                    entity_type,
                    clean_value,
                    state,
                )
                labels.append(clean_value)
            if not labels:
                return ModuleResponse(
                    {"text": "No pude identificar qué quieres excluir."}
                )
            return ModuleResponse(
                {
                    "text": (
                        f"Entendido. Excluiré permanentemente "
                        f"{', '.join(labels)}."
                    )
                }
            )
        if action == "pause":
            self.pause()
            return ModuleResponse({"text": "Pausada. Cuando quieras, seguimos."})
        if action == "clarify":
            return ModuleResponse(
                {"text": "¿Pauso la música o quito esta canción?"}
            )
        if action == "undo":
            with self._state_lock:
                pending = self._pending_taste_confirmation
                if pending is not None:
                    self._clear_taste_confirmation_locked()
            if pending is not None:
                pending_track = pending.get("track")
                if isinstance(pending_track, Mapping):
                    return self._restore_taste_track(pending_track)
                return ModuleResponse(
                    {"text": "Cancelé el ajuste que estaba esperando confirmación."}
                )
            undone = self._require_music_library().undo_last_taste_adjustment()
            if undone is None:
                return ModuleResponse(
                    {"text": "No hay un ajuste musical reciente para deshacer."}
                )
            if undone.get("action") == "remove_queue":
                details = undone.get("details")
                tracks = (
                    details.get("tracks", [])
                    if isinstance(details, Mapping)
                    else details
                )
                if isinstance(tracks, list):
                    for track in reversed(tracks):
                        if isinstance(track, Mapping):
                            self._enqueue_saved_taste_track(track)
                return ModuleResponse(
                    {"text": "Deshice el cambio y devolví las canciones a la cola."}
                )
            if undone.get("action") == "remove_favorite":
                return ModuleResponse(
                    {"text": f"Restauré «{undone['value']}» en tus favoritas."}
                )
            if undone.get("action") == "block":
                details = undone.get("details")
                removed_tracks = (
                    details.get("removed_tracks", [])
                    if isinstance(details, Mapping)
                    else []
                )
                if isinstance(removed_tracks, list):
                    for track in reversed(removed_tracks):
                        if isinstance(track, Mapping):
                            self._enqueue_saved_taste_track(track)
                return ModuleResponse(
                    {
                        "text": (
                            f"Deshice el bloqueo de {undone['value']}; "
                            "puede volver a aparecer."
                        )
                    }
                )
            return ModuleResponse(
                {
                    "text": (
                        f"Deshice el bloqueo de {undone['value']}; "
                        "puede volver a aparecer."
                    )
                }
            )
        if action == "restore":
            with self._state_lock:
                pending = self._pending_taste_confirmation
                self._clear_taste_confirmation_locked()
            track = pending.get("track") if pending is not None else None
            if not isinstance(track, Mapping):
                return ModuleResponse(
                    {"text": "No hay una canción pendiente para restaurar."}
                )
            return self._restore_taste_track(track)
        if action == "confirm_scope":
            if scope not in ("session", "permanent"):
                raise ValueError("El alcance de la confirmación no es válido.")
            return self._confirm_taste_scope(scope)
        if action == "unblock":
            if not isinstance(value, str) or not value.strip():
                return ModuleResponse(
                    {"text": "Indica qué canción, artista o género desbloqueo."}
                )
            if entity_type not in ("song", "artist", "genre"):
                entity_type = "artist"
            removed = self._require_music_library().remove_music_block(
                entity_type=entity_type,
                value=value,
                phrase=phrase,
            )
            return ModuleResponse(
                {
                    "text": (
                        f"Listo, {value} vuelve a sonar."
                        if removed
                        else f"{value} no estaba bloqueado."
                    )
                }
            )
        if action == "remove_favorite":
            target = value
            if reference == "current":
                state = self.player_state()
                current = state.get("current_track")
                if not isinstance(current, Mapping):
                    return ModuleResponse(
                        {"text": "No hay una canción actual para quitar de favoritas."}
                    )
                target = str(current.get("title", ""))
            if not isinstance(target, str) or not target.strip():
                return ModuleResponse(
                    {"text": "No pude identificar la canción favorita."}
                )
            title = self._require_music_library().remove_favorite(target)
            return ModuleResponse(
                {"text": f"Ya no está «{title}» en tus favoritas."}
            )
        if action not in ("remove", "block"):
            raise ValueError(f"Ajuste de gustos no soportado: {action}")
        if entity_type not in ("song", "artist", "genre"):
            raise ValueError("Indica una canción, artista o género.")
        if not isinstance(reference, str) or not isinstance(value, str):
            raise ValueError("La referencia del objetivo debe ser texto.")
        if not isinstance(scope, str) or not isinstance(phrase, str):
            raise ValueError("El alcance debe ser texto.")
        if not isinstance(ask_scope, bool):
            raise TypeError("ask_scope debe ser booleano.")

        state = self.player_state()
        resolved_value, target_track, queue_index, error = (
            self._resolve_taste_target(
                entity_type,
                reference,
                value,
                position,
                state,
                allow_unknown_name=action == "block",
            )
        )
        if error:
            return ModuleResponse({"text": error})
        if not resolved_value:
            return ModuleResponse(
                {"text": "No encontré ese objetivo en la música actual."}
            )
        if action == "block":
            if scope not in ("session", "temporary", "permanent"):
                raise ValueError("El alcance del bloqueo no es válido.")
            if intensity not in ("soft", "medium", "strong"):
                intensity = "strong" if scope == "permanent" else "medium"
            block = self._require_music_library().add_music_block(
                entity_type=entity_type,
                value=resolved_value,
                scope=scope,
                duration_hours=(
                    duration_hours
                    if isinstance(duration_hours, int)
                    and not isinstance(duration_hours, bool)
                    else None
                ),
                phrase=phrase,
                intensity=intensity,
            )
            _, removed_tracks = self._remove_taste_matches(
                entity_type,
                resolved_value,
                state,
                queue_index=queue_index,
            )
            feedback_ids: list[int] = []
            if scope == "permanent" and entity_type == "song":
                feedback_ids = self._record_taste_adjustment_feedback(
                    [dict(target_track)]
                    if target_track is not None
                    else removed_tracks,
                    response="dislike",
                    phrase=phrase,
                )
            self._require_music_library().attach_block_removed_tracks(
                entity_type=entity_type,
                value=resolved_value,
                tracks=removed_tracks,
                feedback_ids=feedback_ids,
            )
            if block.expires_at is not None:
                message = (
                    f"Entendido, excluiré {resolved_value} durante "
                    f"{duration_hours} horas."
                )
            elif scope == "session":
                message = (
                    f"Listo, en esta lista no suena más {resolved_value}."
                )
            else:
                message = (
                    f"Hecho, no pondré más {resolved_value}. "
                    "Si cambias de idea, dime «desbloquea»."
                )
            return ModuleResponse({"text": message})

        removed_count, removed_tracks = self._remove_taste_matches(
            entity_type,
            resolved_value,
            state,
            queue_index=queue_index,
        )
        if scope == "session":
            self._require_music_library().add_music_block(
                entity_type=entity_type,
                value=resolved_value,
                scope="session",
                duration_hours=None,
                phrase=phrase,
                intensity="soft",
            )
            self._require_music_library().attach_block_removed_tracks(
                entity_type=entity_type,
                value=resolved_value,
                tracks=removed_tracks,
            )
            return ModuleResponse(
                {
                    "text": (
                        f"Listo, {resolved_value} queda fuera de esta lista."
                    )
                }
            )
        if removed_count == 0:
            return ModuleResponse(
                {"text": f"No encontré {resolved_value} en la cola actual."}
            )
        feedback_ids = self._record_taste_adjustment_feedback(
            removed_tracks,
            response="skip",
            phrase=phrase,
        )
        self._require_music_library().record_taste_adjustment(
            action="remove_queue",
            entity_type=entity_type,
            value=resolved_value,
            scope="queue",
            phrase=phrase,
            details={
                "tracks": removed_tracks,
                "feedback_ids": feedback_ids,
            },
        )
        self._refill_queue_if_needed()
        if ask_scope:
            self._set_pending_taste_confirmation(
                {
                    "entity_type": entity_type,
                    "value": resolved_value,
                    "phrase": phrase,
                    "track": dict(target_track)
                    if target_track is not None
                    else None,
                }
            )
            return ModuleResponse(
                {
                    "text": (
                        "Listo, la quité. ¿Solo de esta lista o no la pongo más? "
                        "Di «solo esta vez» o «no la pongas más»."
                    )
                }
            )
        return ModuleResponse(
            {
                "text": (
                    f"Listo, quité {removed_count} elemento(s) de la cola."
                )
            }
        )

    def _record_taste_adjustment_feedback(
        self,
        tracks: list[dict[str, object]],
        *,
        response: str,
        phrase: str,
    ) -> list[int]:
        library = self._music_library
        if library is None:
            return []
        recorded_keys: set[str] = set()
        feedback_ids: list[int] = []
        for track in tracks:
            title = track.get("title")
            artist = track.get("artist", "")
            genre = track.get("genre", "")
            source_id = track.get("source_id")
            if (
                not isinstance(title, str)
                or not title.strip()
                or not isinstance(artist, str)
                or not isinstance(genre, str)
            ):
                continue
            track_key = music_track_key(
                source_id if isinstance(source_id, str) else None,
                title,
                artist,
            )
            if track_key in recorded_keys:
                continue
            recorded_keys.add(track_key)
            feedback_ids.append(
                library.record_feedback(
                    track_key=track_key,
                    title=title,
                    artist=artist,
                    genre=genre,
                    response=response,
                    context=phrase,
                )
            )
        return feedback_ids

    def respond_to_taste_confirmation(self, response: object) -> ModuleResponse:
        if response not in ("yes", "no"):
            raise ValueError("La respuesta debe ser afirmativa o negativa.")
        with self._state_lock:
            pending = self._pending_taste_confirmation
            if pending is not None and pending.get("kind") == "reactivate":
                self._clear_taste_confirmation_locked()
        if pending is None:
            return ModuleResponse({"handled": False})
        if pending.get("kind") == "reactivate":
            value = pending.get("value")
            source = pending.get("source")
            entity_type = pending.get("entity_type")
            if response != "yes":
                return ModuleResponse(
                    {
                        "handled": True,
                        "text": "De acuerdo, lo mantengo bloqueado.",
                    }
                )
            if (
                not isinstance(value, str)
                or not isinstance(source, str)
                or not isinstance(entity_type, str)
            ):
                raise RuntimeError("La solicitud de reactivación está incompleta.")
            self._require_music_library().remove_music_block(
                entity_type=entity_type,
                value=value,
                phrase=source,
            )
            self.enqueue(source, use_preferences=False)
            return ModuleResponse(
                {
                    "handled": True,
                    "text": f"Desbloqueado. Buscando «{source}».",
                }
            )
        return self._confirm_taste_scope(
            "session" if response == "yes" else "permanent"
        )

    def _confirm_taste_scope(self, scope: str) -> ModuleResponse:
        with self._state_lock:
            pending = self._pending_taste_confirmation
            self._clear_taste_confirmation_locked()
        if pending is None:
            return ModuleResponse(
                {"text": "No hay un ajuste pendiente para confirmar."}
            )
        if pending.get("kind") == "reactivate":
            self._set_pending_taste_confirmation(pending)
            return ModuleResponse(
                {
                    "text": (
                        "Responde «sí» para desbloquearlo o «no» "
                        "para mantenerlo bloqueado."
                    )
                }
            )
        entity_type = pending.get("entity_type")
        value = pending.get("value")
        phrase = pending.get("phrase")
        if (
            not isinstance(entity_type, str)
            or entity_type not in ("song", "artist", "genre")
            or not isinstance(value, str)
            or not isinstance(phrase, str)
        ):
            raise RuntimeError("El ajuste de gustos pendiente está incompleto.")
        if scope == "session":
            self._require_music_library().add_music_block(
                entity_type=entity_type,
                value=value,
                scope="session",
                duration_hours=None,
                phrase=phrase,
                intensity="soft",
            )
            return ModuleResponse(
                {"text": f"Entendido, {value} queda fuera de esta lista."}
            )
        self._require_music_library().add_music_block(
            entity_type=entity_type,
            value=value,
            scope="permanent",
            duration_hours=None,
            phrase=phrase,
            intensity="strong",
        )
        track = pending.get("track")
        feedback_ids: list[int] = []
        if entity_type == "song" and isinstance(track, Mapping):
            feedback_ids = self._record_taste_adjustment_feedback(
                [dict(track)],
                response="dislike",
                phrase=phrase,
            )
        self._require_music_library().attach_block_removed_tracks(
            entity_type=entity_type,
            value=value,
            tracks=[],
            feedback_ids=feedback_ids,
        )
        return ModuleResponse(
            {
                "text": (
                    f"Anotado, no pondré más {value}. "
                    "Si cambias de idea, di «desbloquea»."
                )
            }
        )

    def _restore_taste_track(
        self,
        track: Mapping[str, object],
    ) -> ModuleResponse:
        self._enqueue_saved_taste_track(track)
        return ModuleResponse({"text": "De acuerdo, la devolví a la cola."})

    def _enqueue_saved_taste_track(
        self,
        track: Mapping[str, object],
    ) -> None:
        source = track.get("source_url")
        source_id = track.get("source_id")
        if not isinstance(source, str) or not source.strip():
            source = (
                f"https://www.youtube.com/watch?v={source_id}"
                if isinstance(source_id, str) and source_id
                else " ".join(
                    part
                    for part in (
                        str(track.get("title", "")),
                        str(track.get("artist", "")),
                    )
                    if part
                )
            )
        if not source.strip():
            raise ValueError("No puedo restaurar una canción sin una búsqueda.")
        self.enqueue(
            source,
            use_preferences=False,
            play_next=True,
            allow_longform=True,
        )

    def _resolve_taste_target(
        self,
        entity_type: str,
        reference: str,
        value: str,
        position: object,
        state: Mapping[str, object],
        *,
        allow_unknown_name: bool = False,
    ) -> tuple[str, Mapping[str, object] | None, int | None, str]:
        current = state.get("current_track")
        queued = state.get("queued_tracks", [])
        history = state.get("history_tracks", [])
        queued_tracks = queued if isinstance(queued, list) else []
        history_tracks = history if isinstance(history, list) else []

        if reference == "name" and entity_type in ("artist", "genre"):
            return value.strip(), None, None, ""
        if (
            reference == "name"
            and entity_type == "song"
            and allow_unknown_name
        ):
            return value.strip(), None, None, ""
        if reference == "position":
            if (
                isinstance(position, bool)
                or not isinstance(position, int)
                or position < 1
                or position > len(queued_tracks)
            ):
                return "", None, None, "No existe esa posición en la cola."
            candidate = queued_tracks[position - 1]
            queue_index = position - 1
        elif reference == "next":
            if not queued_tracks:
                return "", None, None, "No hay una siguiente canción en la cola."
            candidate = queued_tracks[0]
            queue_index = 0
        elif reference == "previous":
            if not history_tracks:
                library_history = self._require_music_library().list_history(100)
                if not library_history:
                    return "", None, None, "No hay una canción anterior en el historial."
                entry = library_history[0]
                candidate = {
                    "title": entry.title,
                    "artist": entry.artist,
                    "genre": entry.genre,
                }
            else:
                candidate = history_tracks[-1]
            queue_index = None
        elif reference == "current":
            if not isinstance(current, Mapping):
                return "", None, None, "No hay una canción sonando ahora."
            candidate = current
            queue_index = None
        elif reference == "name" and entity_type == "song":
            needle = _normalize_music_text(value)
            candidates: list[tuple[Mapping[str, object], int | None]] = []
            if isinstance(current, Mapping):
                candidates.append((current, None))
            candidates.extend(
                (track, index)
                for index, track in enumerate(queued_tracks)
                if isinstance(track, Mapping)
            )
            candidates.extend(
                (track, None)
                for track in history_tracks
                if isinstance(track, Mapping)
            )
            library_history = self._require_music_library().list_history(100)
            candidates.extend(
                (
                    {
                        "title": entry.title,
                        "artist": entry.artist,
                        "genre": entry.genre,
                    },
                    None,
                )
                for entry in library_history
            )
            matches = [
                (track, index)
                for track, index in candidates
                if needle
                and needle in _normalize_music_text(
                    str(track.get("title", ""))
                )
            ]
            unique = {
                (
                    _normalize_music_text(str(track.get("title", ""))),
                    _normalize_music_text(str(track.get("artist", ""))),
                )
                for track, _ in matches
            }
            if not matches:
                return "", None, None, f"No encontré «{value}» en cola o historial."
            if len(unique) > 1:
                return "", None, None, (
                    f"Encontré varias canciones con «{value}». "
                    "Indícame el título completo."
                )
            candidate, queue_index = matches[0]
        else:
            return value.strip(), None, None, ""
        if not isinstance(candidate, Mapping):
            return "", None, None, "No pude identificar esa canción."
        field = {
            "song": "title",
            "artist": "artist",
            "genre": "genre",
        }[entity_type]
        resolved_value = candidate.get(field, "")
        if not isinstance(resolved_value, str) or not resolved_value.strip():
            return "", None, None, "No pude identificar el objetivo musical."
        return resolved_value.strip(), candidate, queue_index, ""

    def _remove_taste_matches(
        self,
        entity_type: str,
        value: str,
        state: Mapping[str, object],
        *,
        queue_index: int | None = None,
    ) -> tuple[int, list[dict[str, object]]]:
        current = state.get("current_track")
        queued = state.get("queued_tracks", [])
        queued_tracks = queued if isinstance(queued, list) else []
        if queue_index is not None:
            indices = [queue_index]
        else:
            indices = [
                index
                for index, track in enumerate(queued_tracks)
                if isinstance(track, Mapping)
                and _music_track_matches(entity_type, value, track)
            ]
        removed_tracks: list[dict[str, object]] = []
        current_matches = (
            isinstance(current, Mapping)
            and _music_track_matches(entity_type, value, current)
        )
        if current_matches and isinstance(current, Mapping):
            removed_tracks.append(dict(current))
        removed_tracks.extend(
            dict(queued_tracks[index])
            for index in indices
            if 0 <= index < len(queued_tracks)
            and isinstance(queued_tracks[index], Mapping)
        )
        for index in reversed(indices):
            self.remove_queue_item(index)
        removed_count = len(removed_tracks)
        if current_matches:
            self.skip_playback()
        return removed_count, removed_tracks

    def _refill_queue_if_needed(self) -> None:
        with self._state_lock:
            if (
                self._closed
                or not self._started
                or self._playback is None
                or self._single_track_requests
                or self._single_track_keys
                or (
                    self._music_library is not None
                    and not self._music_library.recommendations_enabled()
                )
            ):
                return
        state = self.player_state()
        queued_tracks = state.get("queued_tracks", [])
        queued_count = len(queued_tracks) if isinstance(queued_tracks, list) else 0
        with self._state_lock:
            queued_count += len(self._pending_sources)
            status, session_id, _ = self._session_manager.status()
        if status == "awaiting_confirmation":
            return
        needed = max(0, 5 - queued_count)
        if not needed:
            return
        sources = self._recommendation_sources()[:needed]
        if not sources:
            sources = self._personalized_mix_sources(
                [],
                [],
                [],
                [],
                self._behavior_settings,
            )[:needed]
        with self._state_lock:
            if (
                self._music_library is not None
                and not self._music_library.recommendations_enabled()
            ):
                return
            if status == "active" and session_id is not None:
                for source in sources:
                    self._enqueue_session_search_locked(session_id, source)
            else:
                for source in sources:
                    self.enqueue(
                        source,
                        use_preferences=False,
                        avoid_negative=True,
                        announce=False,
                        playback_origin="autoplay",
                    )

    def _schedule_queue_refill(self) -> None:
        with self._state_lock:
            if self._closed or not self._started:
                return
            if self._queue_refill_timer is not None:
                self._queue_refill_timer.cancel()
            timer = threading.Timer(0.1, self._refill_queue_if_needed)
            timer.daemon = True
            self._queue_refill_timer = timer
            timer.start()

    def record_feedback_for_track(
        self,
        title: str,
        artist: str,
        genre: str,
        response: str,
    ) -> None:
        """Guarda un like o dislike sobre cualquier pista de la cola o historial."""
        if response not in ("like", "dislike"):
            raise ValueError("El feedback debe ser like o dislike.")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("La canción debe tener un título válido.")
        if not isinstance(artist, str) or not isinstance(genre, str):
            raise TypeError("El artista y el género deben ser texto.")
        library = self._require_music_library()
        with self._state_lock:
            context = self._current_track_context
        library.record_feedback(
            track_key=music_track_key(None, title.strip(), artist.strip()),
            title=title.strip(),
            artist=artist.strip(),
            genre=genre.strip(),
            response=response,
            context=context,
        )
        self._schedule_queue_rerank()

    def _find_queue_track(self, query: str) -> tuple[int, PlaybackController]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Indica el nombre de una canción de la cola.")
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        normalized_query = query.casefold().strip()
        queued_tracks = playback.snapshot().get("queued_tracks", [])
        if not isinstance(queued_tracks, list):
            raise RuntimeError("No pude leer las canciones de la cola.")
        matches = [
            index
            for index, track in enumerate(queued_tracks)
            if isinstance(track, Mapping)
            and isinstance(track.get("title"), str)
            and normalized_query in track["title"].casefold()
        ]
        if not matches:
            raise ValueError(f"No encontré «{query}» en la cola.")
        if len(matches) > 1:
            raise ValueError(
                f"Hay varias canciones con «{query}»; indica una posición."
            )
        return matches[0], playback

    def clear_queue(self) -> None:
        """Vacía las búsquedas pendientes y las pistas aún no reproducidas."""
        with self._state_lock:
            self._ensure_started()
            session_id = self._session_manager.cancel()
            self._queue_generation += 1
            self._pending_sources.clear()
            self._session_search_jobs.clear()
            playback = self._playback
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        if session_id is not None:
            playback.end_session(session_id)
        playback.clear_queue()

    def request_queue_clear(self, confirmed: bool = False) -> ModuleResponse:
        """Pide confirmación antes de vaciar la cola cuando así está configurado."""
        if not isinstance(confirmed, bool):
            raise TypeError("La confirmación de la cola debe ser booleana.")
        with self._state_lock:
            if self._behavior_settings.confirm_clear_queue and not confirmed:
                if self._queue_clear_confirmation is not None:
                    return ModuleResponse(
                        {
                            "confirmation_required": True,
                            "text": "¿Confirmas que vacíe las canciones pendientes?",
                        }
                    )
                timer = threading.Timer(
                    15,
                    self._expire_queue_clear_confirmation,
                )
                timer.daemon = True
                self._queue_clear_confirmation = timer
                timer.start()
                return ModuleResponse(
                    {
                        "confirmation_required": True,
                        "text": "¿Confirmas que vacíe las canciones pendientes?",
                    }
                )
        self.clear_queue()
        return ModuleResponse(
            {"confirmation_required": False, "text": "Vacié las canciones pendientes."}
        )

    def respond_to_queue_clear(self, confirmed: bool) -> ModuleResponse:
        """Aplica o cancela una confirmación activa para vaciar la cola."""
        if not isinstance(confirmed, bool):
            raise TypeError("La confirmación de la cola debe ser booleana.")
        with self._state_lock:
            timer = self._queue_clear_confirmation
            if timer is None:
                return ModuleResponse({"handled": False})
            self._queue_clear_confirmation = None
            timer.cancel()
        if confirmed:
            self.clear_queue()
            return ModuleResponse(
                {"handled": True, "text": "Vacié las canciones pendientes."}
            )
        return ModuleResponse(
            {"handled": True, "text": "De acuerdo, conservé la cola."}
        )

    def previous_playback(self) -> None:
        """Vuelve a reproducir la canción anterior del historial."""
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
            profile_generation = self._profile_generation
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        if not playback.snapshot()["can_previous"]:
            raise ValueError("No hay una canción anterior para reproducir.")
        with self._state_lock:
            if profile_generation != self._profile_generation:
                raise ValueError("El perfil cambió; no hay una canción anterior.")
            playback.send("previous")

    def replay_last(self) -> None:
        """Vuelve a reproducir la última canción que terminó."""
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
            profile_generation = self._profile_generation
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        if not playback.snapshot()["can_replay"]:
            raise ValueError("No hay una canción terminada para repetir.")
        with self._state_lock:
            if profile_generation != self._profile_generation:
                raise ValueError("El perfil cambió; no hay una canción para repetir.")
            playback.send("replay")

    def set_repeat_current(self, enabled: bool) -> None:
        """Activa o desactiva el bucle de la canción en reproducción."""
        if not isinstance(enabled, bool):
            raise TypeError("El estado de repetición debe ser booleano.")
        self._send_control("repeat", enabled)

    def set_repeat_mode(self, mode: str) -> None:
        """Configura repetición apagada, de pista o de cola."""
        if mode not in ("off", "track", "playlist"):
            raise ValueError("La repetición debe ser off, track o playlist.")
        self._send_control("repeat_mode", mode)

    def set_shuffle(self, enabled: bool) -> None:
        """Activa o desactiva el orden aleatorio de las canciones pendientes."""
        if not isinstance(enabled, bool):
            raise TypeError("El estado aleatorio debe ser booleano.")
        self._send_control("shuffle", enabled)

    def play_playlist(self, name: str, *, shuffle: bool = False) -> int:
        """Encola las búsquedas guardadas de una playlist local."""
        if not isinstance(shuffle, bool):
            raise TypeError("El estado aleatorio debe ser booleano.")
        with self._state_lock:
            library = self._require_music_library()
            entries = library.get_entries(name)
            if not entries:
                raise ValueError(f"La playlist «{name}» está vacía.")
            if shuffle:
                random.shuffle(entries)
            self.set_shuffle(shuffle)
            for entry in entries:
                self.enqueue(
                    entry.source,
                    use_preferences=False,
                    allow_longform=True,
                    playback_origin="playlist",
                )
        return len(entries)

    def import_youtube_playlist(
        self,
        source: str,
        *,
        save_as_favorites: bool = False,
        profile_name: str | None = None,
    ) -> None:
        """Importa una playlist al perfil activo o guarda sus canciones como favoritas."""
        playlist_url = _validate_youtube_playlist_url(source)
        if not isinstance(save_as_favorites, bool):
            raise TypeError("save_as_favorites debe ser booleano.")
        if profile_name is not None and (
            not isinstance(profile_name, str) or not profile_name.strip()
        ):
            raise ValueError("El nombre del perfil no puede estar vacío.")
        with self._state_lock:
            self._ensure_started()
            library = self._require_music_library()
            active_profile = library.active_profile()
            target_profile = active_profile
            if profile_name is not None:
                target_profile = _find_music_profile(
                    library.list_profiles(),
                    profile_name,
                )
                if target_profile is None:
                    raise ValueError(
                        f"No existe el perfil musical «{profile_name.strip()}»."
                    )
            request_id = self._next_request_id
            self._next_request_id += 1
            generation = self._queue_generation
            self._playlist_import_jobs[request_id] = (
                self._profile_generation,
                target_profile.id,
                save_as_favorites,
                target_profile.name,
            )
            self._search_jobs.put(
                (request_id, generation, playlist_url, False, 1)
            )

    def seek(self, position: float) -> None:
        """Mueve la reproducción a una posición expresada en segundos."""
        if (
            isinstance(position, bool)
            or not isinstance(position, (int, float))
            or not math.isfinite(position)
            or position < 0
        ):
            raise ValueError("La posición debe ser un tiempo válido.")
        self._send_control("seek", round(position * 1000))

    def stop_playback(self) -> None:
        """Pausa el audio conservando canción, posición, cola e historial."""
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
        if playback is not None:
            playback.send("pause")

    def start_session(
        self,
        source: str | None = None,
        *,
        duration_minutes: int | None = None,
        auto_stop: bool = False,
    ) -> tuple[int, int] | None:
        """Inicia una sesión limitada con una búsqueda o sugerencias del perfil."""
        if source is not None and (not isinstance(source, str) or not source.strip()):
            raise ValueError("La búsqueda de la sesión no puede estar vacía.")
        if duration_minutes is not None and (
            not isinstance(duration_minutes, int)
            or isinstance(duration_minutes, bool)
            or not 1 <= duration_minutes <= 720
        ):
            raise ValueError("La duración debe estar entre 1 y 720 minutos.")
        if not isinstance(auto_stop, bool):
            raise TypeError("auto_stop debe ser booleano.")
        with self._state_lock:
            self._ensure_started()
            if (
                source is None
                and self._music_library is not None
                and not self._music_library.recommendations_enabled()
            ):
                return None
            if self._music_library is not None:
                self._music_library.clear_session_music_blocks()
            if source is None:
                sources = self._recommendation_sources()
                if not sources:
                    sources = [
                        f"canciones populares "
                        f"{self._behavior_settings.region}"
                    ]
            else:
                sources = [source.strip()]
            if not sources:
                return None
            self._cancel_active_session_locked()
            library = self._music_library
            seen_track_keys = (
                library.recent_track_keys()
                if library is not None
                else set()
            )
            session_id = self._session_manager.start(
                sources,
                seen_track_keys=seen_track_keys,
                duration_seconds=(
                    duration_minutes * 60
                    if duration_minutes is not None
                    else None
                ),
            )
            self._session_duration_minutes = (
                duration_minutes
                if duration_minutes is not None
                else self._behavior_settings.session_duration_minutes
            )
            self._auto_stop_session_id = (
                session_id if auto_stop else None
            )
            self._queue_generation += 1
            self._pending_sources.clear()
            playback = self._playback
            if playback is None:
                self._session_manager.cancel()
                raise RuntimeError("El reproductor de música no está disponible.")
            playback.begin_session(session_id)
            for query in sources:
                self._enqueue_session_search_locked(session_id, query)
        return session_id, len(sources)

    def play_personalized(self) -> str:
        """Busca música a partir de las señales guardadas del perfil activo."""
        with self._state_lock:
            self._ensure_started()
            library = self._music_library
            provider = self._music_preferences_provider
            settings = self._behavior_settings
        if library is not None and not library.recommendations_enabled():
            self._last_mix_is_new_profile = False
            return ""
        self._last_mix_is_new_profile = False
        state = self.player_state()
        if state["active"] and state["paused"] and settings.resume_session:
            self.resume()
            self._refill_queue_if_needed()
            return ""

        if library is not None:
            library.clear_session_music_blocks()
        self._last_mix_is_new_profile = False
        sources: list[str] = []
        if library is not None:
            self._import_legacy_preferences()
            preferences = library.list_preferences()
            favorites = library.list_favorites()
            history = library.list_history(settings.history_context_limit)
            feedback = library.list_feedback(100)
            sources = self._personalized_mix_sources(
                preferences,
                favorites,
                history,
                feedback,
                settings,
            )
            self._last_mix_is_new_profile = not (
                preferences or favorites or history or feedback
            )

        if not sources and provider is not None:
            preferences = provider()
            sources = [
                value.strip()
                for value in preferences
                if isinstance(value, str) and value.strip()
            ][: settings.mix_length]
            if not sources:
                self._last_mix_is_new_profile = True
        if not sources:
            self._last_mix_is_new_profile = True
        if self._last_mix_is_new_profile and settings.ask_new_user_preferences:
            return ""
        if not sources:
            sources = self._personalized_mix_sources(
                [],
                [],
                [],
                [],
                settings,
            )

        with self._state_lock:
            self._mix_artist_history.clear()
            recent_artist_entries = (
                library.list_history(max(1, settings.artist_cooldown))
                if library is not None and settings.artist_cooldown
                else []
            )
            for entry in reversed(recent_artist_entries):
                if entry.artist:
                    self._mix_artist_history.append(
                        _artist_history_key(entry.artist)
                    )
        for index, source in enumerate(sources):
            self.enqueue(
                source,
                use_preferences=False,
                avoid_negative=True,
                announce=index == 0,
                playback_origin="autoplay",
            )
        return sources[0]

    @staticmethod
    def _personalized_mix_sources(
        preferences: list[object],
        favorites: list[object],
        history: list[PlaybackHistoryEntry],
        feedback: list[object],
        settings: MusicBehaviorSettings,
    ) -> list[str]:
        profile_candidates: list[tuple[str, str]] = []
        discovery_candidates: list[tuple[str, str]] = []
        surprise_candidates: list[tuple[str, str]] = [
            (f"canciones populares {settings.region}", ""),
            (f"éxitos variados {settings.region}", ""),
        ]
        known_genres: list[str] = []
        known_artists: list[str] = []

        def append_unique(
            target: list[tuple[str, str]],
            query: str,
            artist: str = "",
        ) -> None:
            cleaned_query = " ".join(query.split()).strip()
            cleaned_artist = " ".join(artist.split()).strip()
            if cleaned_query and all(
                cleaned_query.casefold() != existing.casefold()
                for existing, _ in profile_candidates
                + discovery_candidates
                + surprise_candidates
                + target
            ):
                target.append((cleaned_query, cleaned_artist))

        for preference in preferences:
            category = getattr(preference, "category", "")
            value = getattr(preference, "value", "")
            if not isinstance(value, str) or not value.strip():
                continue
            if category == "artist":
                artist = value.strip()
                known_artists.append(artist)
                append_unique(profile_candidates, artist, artist)
            elif category in ("genre", "style"):
                genre = value.strip()
                known_genres.append(genre)
                append_unique(profile_candidates, genre)

        for favorite in favorites:
            title = getattr(favorite, "title", "")
            artist = getattr(favorite, "artist", "")
            genre = getattr(favorite, "genre", "")
            if isinstance(genre, str) and genre.strip():
                known_genres.append(genre.strip())
            if isinstance(artist, str) and artist.strip():
                known_artists.append(artist.strip())
            if isinstance(title, str) and title.strip():
                query = " ".join(
                    part
                    for part in (
                        title.strip(),
                        artist.strip() if isinstance(artist, str) else "",
                    )
                    if part
                )
                append_unique(
                    profile_candidates,
                    query,
                    artist if isinstance(artist, str) else "",
                )

        for entry in feedback:
            title = getattr(entry, "title", "")
            artist = getattr(entry, "artist", "")
            genre = getattr(entry, "genre", "")
            response = getattr(entry, "response", "")
            if response not in ("like", "like_strong"):
                continue
            if isinstance(genre, str) and genre.strip():
                known_genres.append(genre.strip())
            if isinstance(artist, str) and artist.strip():
                known_artists.append(artist.strip())
            if isinstance(title, str) and title.strip():
                query = " ".join(
                    part
                    for part in (
                        title.strip(),
                        artist.strip() if isinstance(artist, str) else "",
                    )
                    if part
                )
                append_unique(
                    profile_candidates,
                    query,
                    artist if isinstance(artist, str) else "",
                )

        for entry in history:
            if entry.outcome not in ("completed", "skipped"):
                continue
            behavior, _ = classify_playback_event(
                entry.outcome,
                entry.played_seconds,
                entry.duration,
                skip_accidental=entry.skip_accidental,
                forward_seek_count=entry.forward_seek_count,
            )
            if entry.outcome == "completed" and behavior != "complete":
                continue
            if entry.outcome == "skipped" and behavior != "late_skip":
                continue
            if entry.genre:
                known_genres.append(entry.genre)
            if entry.artist:
                known_artists.append(entry.artist)
            query = " ".join(
                part for part in (entry.title, entry.artist) if part
            )
            append_unique(profile_candidates, query, entry.artist)

        for artist in known_artists:
            append_unique(
                discovery_candidates,
                f"música parecida a {artist}",
            )
        for genre in known_genres:
            append_unique(
                discovery_candidates,
                f"nuevos artistas de {genre}",
            )
        for genre in (
            "vallenato",
            "salsa",
            "cumbia",
            "pop latino",
            "reguetón",
        ):
            append_unique(
                discovery_candidates,
                f"{genre} canciones populares",
            )
            surprise_query = f"{genre} éxitos de {settings.region}"
            if all(
                surprise_query.casefold() != existing.casefold()
                for existing, _ in surprise_candidates
            ):
                surprise_candidates.append((surprise_query, ""))

        def take(
            candidates: list[tuple[str, str]],
            count: int,
            chosen: list[str],
            artist_counts: dict[str, int],
        ) -> int:
            if count <= 0:
                return 0
            pool = list(candidates)
            random.shuffle(pool)
            added = 0
            chosen_artists: list[str] = []
            for query, artist in pool:
                artist_key = _artist_history_key(artist)
                if artist_key:
                    if (
                        artist_counts.get(artist_key, 0)
                        >= settings.artist_repeat_limit
                        or (
                            settings.artist_cooldown
                            and artist_key
                            in chosen_artists[-settings.artist_cooldown :]
                        )
                    ):
                        continue
                    artist_counts[artist_key] = (
                        artist_counts.get(artist_key, 0) + 1
                    )
                    chosen_artists.append(artist_key)
                if query not in chosen:
                    chosen.append(query)
                    added += 1
                if added >= count:
                    break
            return added

        chosen: list[str] = []
        artist_counts: dict[str, int] = {}
        profile_count = round(
            settings.mix_length * settings.profile_percent / 100
        )
        discovery_count = round(
            settings.mix_length * settings.discovery_percent / 100
        )
        surprise_count = settings.mix_length - profile_count - discovery_count
        take(profile_candidates, profile_count, chosen, artist_counts)
        take(discovery_candidates, discovery_count, chosen, artist_counts)
        take(surprise_candidates, surprise_count, chosen, artist_counts)
        if len(chosen) < settings.mix_length:
            for candidates in (
                profile_candidates,
                discovery_candidates,
                surprise_candidates,
            ):
                take(
                    candidates,
                    settings.mix_length - len(chosen),
                    chosen,
                    artist_counts,
                )
                if len(chosen) >= settings.mix_length:
                    break
        return chosen[: settings.mix_length]

    def continue_session(self) -> tuple[int, int]:
        """Reanuda una sesión expirada conservando las pistas ya consultadas."""
        with self._state_lock:
            self._ensure_started()
            session_id, sources = self._session_manager.continue_session()
            self._auto_stop_session_id = None
            self._queue_generation += 1
            self._pending_sources.clear()
            playback = self._playback
            if playback is None:
                self._session_manager.cancel()
                raise RuntimeError("El reproductor de música no está disponible.")
            playback.continue_session(session_id)
            for query in sources:
                self._enqueue_session_search_locked(session_id, query)
        return session_id, len(sources)

    def session_status(self) -> tuple[str, int | None]:
        status, session_id, _ = self._session_manager.status()
        return status, session_id

    def cancel_session(self) -> bool:
        with self._state_lock:
            session_id = self._session_manager.cancel()
            if session_id is None:
                return False
            self._auto_stop_session_id = None
            self._queue_generation += 1
            self._pending_sources.clear()
            playback = self._playback
            if playback is not None:
                playback.end_session(session_id)
        return True

    def media_control(self, action: str) -> None:
        """Despacha pausa, reanudación o detención."""
        controls = {
            "pause": self.pause,
            "resume": self.resume,
            "stop": self.stop_playback,
        }
        try:
            controls[action.casefold()]()
        except (AttributeError, KeyError) as error:
            raise ValueError(f"Control de música no soportado: {action}") from error

    def pause(self) -> None:
        self._send_control("pause")

    def resume(self) -> None:
        with self._state_lock:
            self._ensure_started()
            if self._restoring_saved_playback_session:
                return
            playback = self._playback
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        state = playback.snapshot()
        session_to_restore: dict[str, object] | None = None
        with self._state_lock:
            if self._restoring_saved_playback_session:
                return
            saved_session = self._saved_playback_session
            has_pending_searches = bool(
                self._pending_sources or self._search_active
            )
            if (
                saved_session is not None
                and not state["active"]
                and not state["queued"]
                and not has_pending_searches
            ):
                session_to_restore = saved_session
                self._restoring_saved_playback_session = True
        if session_to_restore is not None:
            restore_thread = threading.Thread(
                target=self._restore_saved_playback_session_in_background,
                args=(session_to_restore, playback),
                name="thania-music-session-restore",
                daemon=True,
            )
            with self._state_lock:
                self._saved_session_restore_thread = restore_thread
            try:
                restore_thread.start()
            except Exception:
                with self._state_lock:
                    if self._saved_session_restore_thread is restore_thread:
                        self._saved_session_restore_thread = None
                        self._restoring_saved_playback_session = False
                raise
            return
        if not state["active"]:
            with self._state_lock:
                pending_searches = bool(self._pending_sources)
                session_status, _, _ = self._session_manager.status()
            if state["queued"] or pending_searches:
                return
            if session_status == "idle":
                self.play_personalized()
            return
        self._send_control("resume")

    def set_volume(self, level: int) -> None:
        """Establece el volumen del reproductor entre 0 y 100."""
        if not isinstance(level, int) or isinstance(level, bool):
            raise TypeError("El volumen debe ser un entero.")
        if not 0 <= level <= 100:
            raise ValueError("El volumen debe estar entre 0 y 100.")
        self._send_control("volume", level)

    def handle(
        self,
        request: ModuleRequest,
        emit: EventHandler | None,
    ) -> ModuleResponse:
        """Implementa el contrato del Core para acciones de música."""
        _ = emit
        if request.action in ("play", "enqueue", "queue", "play_next"):
            source = request.payload.get("source", request.payload.get("query"))
            if not isinstance(source, str) or not source.strip():
                raise ValueError("La solicitud requiere una canción o un enlace.")
            use_preferences = request.payload.get("use_preferences")
            if use_preferences is not None and not isinstance(
                use_preferences, bool
            ):
                raise ValueError("use_preferences debe ser booleano.")
            artist = request.payload.get("artist", False)
            if not isinstance(artist, bool):
                raise ValueError("artist debe ser booleano.")
            play_next = request.action == "play_next" or request.payload.get(
                "play_next",
                False,
            )
            if not isinstance(play_next, bool):
                raise ValueError("play_next debe ser booleano.")
            allow_longform = request.payload.get("allow_longform", False)
            if not isinstance(allow_longform, bool):
                raise ValueError("allow_longform debe ser booleano.")
            interrupt_current = request.payload.get(
                "interrupt_current",
                False,
            )
            if not isinstance(interrupt_current, bool):
                raise ValueError("interrupt_current debe ser booleano.")
            single_track = request.payload.get("single_track", False)
            if not isinstance(single_track, bool):
                raise ValueError("single_track debe ser booleano.")
            if (
                self._music_library is not None
                and (
                    request.action == "play"
                    or (
                        request.action == "enqueue"
                        and single_track
                        and not artist
                    )
                )
            ):
                matching_playlist = next(
                    (
                        name
                        for name, _ in self._music_library.list_playlists()
                        if name.casefold() == source.strip().casefold()
                    ),
                    None,
                )
                if matching_playlist is not None:
                    count = self.play_playlist(matching_playlist)
                    song_label = "canción" if count == 1 else "canciones"
                    return ModuleResponse(
                        {
                            "text": (
                                f"Buscando {count} {song_label} de la playlist "
                                f"local «{matching_playlist}»."
                            )
                        }
                    )
            self.enqueue(
                source,
                use_preferences=use_preferences,
                artist=artist,
                play_next=play_next,
                allow_longform=allow_longform,
                interrupt_current=interrupt_current,
                single_track=single_track,
            )
            return ModuleResponse({"text": f"Buscando «{source.strip()}»."})
        if request.action == "play_personalized":
            if (
                self._music_library is not None
                and not self._music_library.recommendations_enabled()
            ):
                return ModuleResponse(
                    {
                        "text": (
                            "Las recomendaciones están desactivadas en este "
                            "perfil. Puedes pedir una canción o artista concreto, "
                            "o decir «vuelve a recomendar música»."
                        )
                    }
                )
            source = self.play_personalized()
            if not source:
                if (
                    self._last_mix_is_new_profile
                    and self._behavior_settings.ask_new_user_preferences
                ):
                    return ModuleResponse(
                        {
                            "text": (
                                "Claro. ¿Qué canción o género te gustaría "
                                "escuchar? También puedes decirme un artista "
                                "que te guste."
                            ),
                            "requires_user_input": True,
                        }
                    )
                return ModuleResponse(
                    {"text": "Seguimos donde la dejamos."}
                )
            text = "Preparando una mezcla personalizada para ti."
            settings = self._behavior_settings
            if (
                settings.ask_new_user_preferences
                and self._last_mix_is_new_profile
            ):
                text = (
                    f"Te propongo música popular de {settings.region}. "
                    "¿Qué géneros o artistas te gustan?"
                )
            return ModuleResponse(
                {"text": text}
            )
        if request.action == "music_settings_get":
            return ModuleResponse(
                {"settings": self.music_behavior_settings().to_dict()}
            )
        if request.action == "music_settings_set":
            settings = request.payload.get("settings")
            if not isinstance(settings, Mapping):
                raise ValueError("Las opciones musicales deben ser un objeto.")
            updated = self.update_music_behavior_settings(settings)
            return ModuleResponse(
                {
                    "settings": updated.to_dict(),
                    "text": "Guardé la configuración del módulo musical.",
                }
            )
        if request.action == "music_feedback_reply":
            response = request.payload.get("response")
            return self._respond_to_feedback(response)
        if request.action == "unsupported_request":
            return ModuleResponse(
                {
                    "text": (
                        "El reproductor controla música en este equipo. "
                        "Todavía no admite alarmas, horarios, temporizadores "
                        "ni selección de otros dispositivos."
                    )
                }
            )
        if request.action == "session_start":
            source = request.payload.get("source")
            duration = request.payload.get("duration_minutes")
            if source is not None and not isinstance(source, str):
                raise ValueError("La búsqueda de la sesión debe ser texto.")
            if duration is not None and not isinstance(duration, int):
                raise ValueError("La duración debe ser un entero en minutos.")
            auto_stop = request.payload.get("auto_stop", False)
            if not isinstance(auto_stop, bool):
                raise TypeError("auto_stop debe ser booleano.")
            started = self.start_session(
                source,
                duration_minutes=duration,
                auto_stop=auto_stop,
            )
            if started is None:
                recommendations_enabled = (
                    self._music_library is None
                    or self._music_library.recommendations_enabled()
                )
                return ModuleResponse(
                    {
                        "text": (
                            (
                                "Aún no tengo recomendaciones para iniciar una "
                                "sesión. Guarda un artista o género como "
                                "preferencia, añade favoritos o escucha algunas "
                                "pistas."
                            )
                            if recommendations_enabled
                            else (
                                "Las recomendaciones están desactivadas en este "
                                "perfil. Puedes iniciar una sesión con una "
                                "búsqueda concreta o decir «vuelve a recomendar "
                                "música»."
                            )
                        )
                    }
                )
            _, count = started
            duration = (
                duration
                if duration is not None
                else self._behavior_settings.session_duration_minutes
            )
            message = (
                f"Programé la música para {duration} minutos; se pausará al terminar."
                if auto_stop
                else f"Sesión musical iniciada por hasta {duration} minutos."
            )
            return ModuleResponse(
                {
                    "text": f"{message} ({count} búsqueda(s))."
                }
            )
        if request.action == "session_continue":
            status, _ = self.session_status()
            if status == "active":
                return ModuleResponse({"text": "La sesión musical ya está activa."})
            if status != "awaiting_confirmation":
                return ModuleResponse(
                    {"text": "No hay una sesión esperando para continuar."}
                )
            _, count = self.continue_session()
            duration = self._behavior_settings.session_duration_minutes
            return ModuleResponse(
                {
                    "text": (
                        f"Sesión musical reanudada por hasta {duration} minutos "
                        f"({count} búsqueda(s))."
                    )
                }
            )
        if request.action == "session_stop":
            stopped = self.cancel_session()
            return ModuleResponse(
                {
                    "text": (
                        "Sesión musical detenida."
                        if stopped
                        else "No hay una sesión musical activa."
                    )
                }
            )
        if request.action == "session_status":
            status, _ = self.session_status()
            duration = self._behavior_settings.session_duration_minutes
            messages = {
                "idle": "No hay una sesión musical activa.",
                "active": "La sesión musical está activa.",
                "awaiting_confirmation": (
                    f"La sesión llegó a su límite de {duration} minutos. "
                    "Escribe /music session continue para seguir."
                ),
            }
            return ModuleResponse({"text": messages[status]})
        if request.action == "playlist_create":
            name = request.payload.get("name")
            if not isinstance(name, str):
                raise ValueError("El nombre de la playlist debe ser texto.")
            library = self._require_music_library()
            library.create_playlist(name)
            return ModuleResponse(
                {"text": f"Playlist local «{name.strip()}» creada."}
            )
        if request.action == "playlist_delete":
            name = request.payload.get("name")
            if not isinstance(name, str):
                raise ValueError("El nombre de la playlist debe ser texto.")
            track_count = self._require_music_library().delete_playlist(name)
            return ModuleResponse(
                {
                    "text": (
                        f"Eliminé la playlist local «{name.strip()}» "
                        f"y sus {track_count} canciones guardadas."
                    )
                }
            )
        if request.action == "playlist_rename":
            name = request.payload.get("name")
            new_name = request.payload.get("new_name")
            if not isinstance(name, str) or not isinstance(new_name, str):
                raise ValueError(
                    "El nombre actual y el nuevo nombre deben ser texto."
                )
            track_count = self._require_music_library().rename_playlist(
                name,
                new_name,
            )
            return ModuleResponse(
                {
                    "text": (
                        f"Cambié el nombre de la playlist local "
                        f"«{name.strip()}» a «{new_name.strip()}»; "
                        f"conserva sus {track_count} canciones."
                    )
                }
            )
        if request.action == "playlist_import":
            source = request.payload.get("source")
            if not isinstance(source, str):
                raise ValueError("El enlace de la playlist debe ser texto.")
            save_as_favorites = request.payload.get(
                "save_as_favorites",
                False,
            )
            profile_name = request.payload.get("profile_name")
            if not isinstance(save_as_favorites, bool):
                raise TypeError("save_as_favorites debe ser booleano.")
            if profile_name is not None and not isinstance(profile_name, str):
                raise TypeError("El nombre del perfil debe ser texto.")
            profile_label = (
                f"«{profile_name.strip()}»"
                if profile_name is not None
                else "activo"
            )
            self.import_youtube_playlist(
                source,
                save_as_favorites=save_as_favorites,
                profile_name=profile_name,
            )
            return ModuleResponse(
                {
                    "text": (
                        (
                            "Estoy guardando las canciones de la playlist "
                            f"como gustos del perfil {profile_label}."
                            if save_as_favorites
                            else "Importación iniciada en segundo plano."
                        )
                        + " No se reproducirá ninguna canción."
                    )
                }
            )
        if request.action == "playlist_list":
            playlists = self._require_music_library().list_playlists()
            if not playlists:
                return ModuleResponse(
                    {"text": "Todavía no tienes playlists locales."}
                )
            lines = [
                f"- {name} ({count} canciones)"
                for name, count in playlists
            ]
            return ModuleResponse(
                {"text": "Tus playlists locales:\n" + "\n".join(lines)}
            )
        if request.action == "playlist_show":
            library = self._require_music_library()
            name = request.payload.get("name", "")
            if not isinstance(name, str):
                raise ValueError("El nombre de la playlist debe ser texto.")
            playlists = library.list_playlists()
            if not playlists:
                return ModuleResponse(
                    {"text": "Todavía no tienes playlists locales."}
                )
            playlist_name = name.strip()
            if not playlist_name:
                if len(playlists) != 1:
                    names = "\n".join(f"- {item[0]}" for item in playlists)
                    return ModuleResponse(
                        {
                            "text": (
                                "¿De cuál playlist quieres ver las canciones? "
                                "Tienes estas:\n" + names
                            ),
                            "requires_user_input": True,
                        }
                    )
                playlist_name = playlists[0][0]
            entries = library.get_entries(playlist_name)
            if not entries:
                return ModuleResponse(
                    {
                        "text": (
                            f"La playlist local «{playlist_name}» "
                            "no tiene canciones guardadas."
                        )
                    }
                )
            lines = [
                f"{index}. {entry.title}"
                for index, entry in enumerate(entries, start=1)
            ]
            return ModuleResponse(
                {
                    "text": (
                        f"Canciones en la playlist local "
                        f"«{playlist_name}»:\n" + "\n".join(lines)
                    )
                }
            )
        if request.action == "playlist_add":
            name = request.payload.get("name")
            query = request.payload.get("query")
            if not isinstance(name, str) or not isinstance(query, str):
                raise ValueError(
                    "La playlist y la búsqueda deben ser texto."
                )
            self._require_music_library().add_entry(name, query)
            return ModuleResponse(
                {
                    "text": (
                        f"Guardé «{query.strip()}» en la playlist local "
                        f"«{name.strip()}». Se verificará al reproducirla."
                    )
                }
            )
        if request.action == "playlist_remove":
            name = request.payload.get("name")
            query = request.payload.get("query")
            if not isinstance(name, str) or not isinstance(query, str):
                raise ValueError(
                    "La playlist y la canción deben ser texto."
                )
            title = self._require_music_library().remove_entry(name, query)
            return ModuleResponse(
                {
                    "text": (
                        f"Quité «{title}» de la playlist local "
                        f"«{name.strip()}»."
                    )
                }
            )
        if request.action == "playlist_play":
            name = request.payload.get("name")
            shuffle = request.payload.get("shuffle", False)
            if not isinstance(name, str) or not isinstance(shuffle, bool):
                raise ValueError(
                    "La playlist debe ser texto y shuffle debe ser booleano."
                )
            count = self.play_playlist(name, shuffle=shuffle)
            return ModuleResponse(
                {
                    "text": (
                        f"Buscando {count} canciones de la playlist local "
                        f"«{name.strip()}»"
                        + (" en orden aleatorio." if shuffle else ".")
                    )
                }
            )
        if request.action == "queue_list":
            pending = self.queue_snapshot()
            if not pending:
                return ModuleResponse({"text": "La cola de música está vacía."})
            items = "\n".join(
                f"{index}. {title}"
                for index, title in enumerate(pending, start=1)
            )
            return ModuleResponse({"text": f"Próximas canciones:\n{items}"})
        if request.action == "queue_move":
            source_index = request.payload.get("source_index")
            target_index = request.payload.get("target_index")
            if (
                not isinstance(source_index, int)
                or isinstance(source_index, bool)
                or not isinstance(target_index, int)
                or isinstance(target_index, bool)
            ):
                raise ValueError("Las posiciones de la cola deben ser enteras.")
            self.reorder_queue(source_index, target_index)
            return ModuleResponse({"text": "Actualicé el orden de la cola."})
        if request.action == "queue_remove":
            index = request.payload.get("index")
            if not isinstance(index, int) or isinstance(index, bool):
                raise ValueError("La posición de la cola debe ser entera.")
            self.remove_queue_item(index)
            return ModuleResponse({"text": "Quité la canción de la cola."})
        if request.action == "queue_move_title":
            title = request.payload.get("title")
            if not isinstance(title, str):
                raise ValueError("El título de la canción debe ser texto.")
            self.move_queue_track_to_front(title)
            return ModuleResponse(
                {"text": "Puse la canción al principio de la cola."}
            )
        if request.action == "queue_remove_title":
            title = request.payload.get("title")
            if not isinstance(title, str):
                raise ValueError("El título de la canción debe ser texto.")
            self.remove_queue_track(title)
            return ModuleResponse({"text": "Quité la canción de la cola."})
        if request.action == "queue_clear":
            confirmed = request.payload.get("confirmed", False)
            return self.request_queue_clear(confirmed)
        if request.action == "queue_clear_confirm":
            confirmed = request.payload.get("confirmed")
            return self.respond_to_queue_clear(confirmed)
        if request.action == "taste_adjust":
            return self.apply_taste_adjustment(request.payload)
        if request.action == "taste_confirmation":
            return self.respond_to_taste_confirmation(
                request.payload.get("response")
            )
        if request.action == "track_feedback":
            title = request.payload.get("title")
            artist = request.payload.get("artist", "")
            genre = request.payload.get("genre", "")
            feedback = request.payload.get("response")
            if not isinstance(title, str):
                raise ValueError("El título de la canción debe ser texto.")
            if not isinstance(artist, str) or not isinstance(genre, str):
                raise ValueError("El artista y el género deben ser texto.")
            if not isinstance(feedback, str):
                raise ValueError("Los datos del feedback deben ser texto.")
            self.record_feedback_for_track(title, artist, genre, feedback)
            message = (
                "Anoté que te gusta esta canción."
                if feedback == "like"
                else "Anoté que no te gusta esta canción."
            )
            return ModuleResponse({"text": message})
        if request.action == "player_state":
            return ModuleResponse(self.player_state())
        if request.action == "music_settings_state":
            library = self._require_music_library()
            active_profile = library.active_profile()
            playlist_name = request.payload.get("playlist_name")
            if playlist_name is not None and not isinstance(playlist_name, str):
                raise ValueError("El nombre de la playlist debe ser texto.")
            profiles = library.list_profiles()
            preferences = library.list_preferences()
            blocks = library.list_music_blocks()
            favorites = library.list_favorites()
            playlists = library.list_playlists()
            playlist_entries = (
                library.get_entries(playlist_name)
                if isinstance(playlist_name, str) and playlist_name.strip()
                else []
            )
            return ModuleResponse(
                {
                    "profiles": [
                        {
                            "name": profile.name,
                            "active": profile.id == active_profile.id,
                        }
                        for profile in profiles
                    ],
                    "preferences": [
                        {
                            "category": preference.category,
                            "value": preference.value,
                        }
                        for preference in preferences
                    ],
                    "blocks": [
                        {
                            "entity_type": block.entity_type,
                            "value": block.value,
                            "scope": block.scope,
                        }
                        for block in blocks
                    ],
                    "favorites": [
                        {
                            "title": favorite.title,
                            "artist": favorite.artist,
                            "genre": favorite.genre,
                            "source": favorite.source,
                        }
                        for favorite in favorites
                    ],
                    "playlists": [
                        {"name": name, "count": count}
                        for name, count in playlists
                    ],
                    "playlist_entries": [
                        {"title": entry.title, "source": entry.source}
                        for entry in playlist_entries
                    ],
                }
            )
        if request.action == "profile_list":
            profiles = self._require_music_library().list_profiles()
            active = self._require_music_library().active_profile()
            lines = [
                f"- {profile.name}{' (activo)' if profile.id == active.id else ''}"
                for profile in profiles
            ]
            return ModuleResponse({"text": "Perfiles musicales:\n" + "\n".join(lines)})
        if request.action == "profile_favorites":
            name = request.payload.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Indica el nombre del perfil musical.")
            library = self._require_music_library()
            profile = _find_music_profile(library.list_profiles(), name)
            if profile is None:
                raise LookupError(f"No existe el perfil «{name.strip()}».")
            favorites = library.list_favorites(profile_id=profile.id)
            if not favorites:
                return ModuleResponse(
                    {
                        "text": (
                            f"El perfil «{profile.name}» no tiene canciones "
                            "guardadas."
                        )
                    }
                )
            lines = [
                f"- {item.title}" + (f" — {item.artist}" if item.artist else "")
                for item in favorites
            ]
            return ModuleResponse(
                {
                    "text": (
                        f"Canciones guardadas en el perfil «{profile.name}»:\n"
                        + "\n".join(lines)
                    )
                }
            )
        if request.action == "profile_create":
            name = request.payload.get("name")
            if not isinstance(name, str):
                raise ValueError("El nombre del perfil debe ser texto.")
            profile = self._require_music_library().create_profile(name)
            return ModuleResponse(
                {
                    "text": (
                        f"Perfil «{profile.name}» creado. "
                        f"Para usarlo, escribe /music profile use {profile.name}."
                    )
                }
            )
        if request.action == "profile_delete":
            name = request.payload.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Indica el nombre del perfil que quieres eliminar.")
            library = self._require_music_library()
            with self._state_lock:
                target_profile = _find_music_profile(
                    library.list_profiles(),
                    name,
                )
                if target_profile is None:
                    raise LookupError(f"No existe el perfil «{name.strip()}».")
                active_profile = library.active_profile()
                deleting_active = target_profile.id == active_profile.id
                if deleting_active and (
                    self._pending_sources
                    or self._search_active
                    or self._playlist_import_jobs
                    or self._session_manager.has_session()
                ):
                    raise ValueError(
                        "Detén la reproducción y cualquier sesión; espera a que "
                        "se vacíe la cola antes de eliminar el perfil activo."
                    )
                if deleting_active:
                    playback = self._playback
                    if playback is not None and playback.is_busy:
                        raise ValueError(
                            "Detén la reproducción y espera a que se vacíe la "
                            "cola antes de eliminar el perfil activo."
                        )
                    if playback is not None:
                        playback.reset_navigation()
                elif any(
                    job[1] == target_profile.id
                    for job in self._playlist_import_jobs.values()
                ):
                    raise ValueError(
                        "Espera a que termine la importación de ese perfil "
                        "antes de eliminarlo."
                    )

                deleted_profile = library.delete_profile(target_profile.name)
                if deleting_active:
                    self._profile_generation += 1
                    self._saved_playback_session = None
                    self._mix_seen_generation = -1
                    self._mix_seen_track_signatures.clear()
                    self._mix_artist_history.clear()
                    next_profile = library.active_profile()
                    return ModuleResponse(
                        {
                            "text": (
                                f"Perfil «{deleted_profile.name}» y todos sus "
                                f"datos eliminados. Ahora está activo el perfil "
                                f"«{next_profile.name}»."
                            )
                        }
                    )
            return ModuleResponse(
                {
                    "text": (
                        f"Perfil «{deleted_profile.name}» y todos sus datos "
                        "eliminados."
                    )
                }
            )
        if request.action == "profile_current":
            profile = self._require_music_library().active_profile()
            return ModuleResponse({"text": f"Perfil musical activo: {profile.name}."})
        if request.action == "profile_use":
            name = request.payload.get("name")
            if not isinstance(name, str):
                raise ValueError("El nombre del perfil debe ser texto.")
            library = self._require_music_library()
            with self._state_lock:
                target_profile = _find_music_profile(
                    library.list_profiles(),
                    name,
                )
                if target_profile is None:
                    raise LookupError(f"No existe el perfil «{name.strip()}».")
                if (
                    self._pending_sources
                    or self._search_active
                    or self._playlist_import_jobs
                    or self._session_manager.has_session()
                ):
                    raise ValueError(
                        "Detén la reproducción y cualquier sesión; espera a que "
                        "se vacíe la cola "
                        "antes de cambiar de perfil."
                    )
                playback = self._playback
                if playback is not None and playback.is_busy:
                    raise ValueError(
                        "Detén la reproducción y espera a que se vacíe la cola "
                        "antes de cambiar de perfil."
                    )
                if playback is not None:
                    playback.reset_navigation()
                profile = library.select_profile(target_profile.name)
                self._profile_generation += 1
                self._mix_seen_generation = -1
                self._mix_seen_track_signatures.clear()
                self._mix_artist_history.clear()
            return ModuleResponse(
                {"text": f"Perfil musical cambiado a «{profile.name}»."}
            )
        if request.action == "preferences_list":
            self._import_legacy_preferences()
            library = self._require_music_library()
            preferences = library.list_preferences()
            text = _format_music_preferences(preferences)
            if not library.recommendations_enabled():
                text += "\nRecomendaciones automáticas: desactivadas en este perfil."
            return ModuleResponse(
                {"text": text}
            )
        if request.action == "music_blocks_list":
            entity_type = request.payload.get("entity_type", "")
            if entity_type not in ("", "artist", "song", "genre"):
                raise ValueError("El tipo de bloqueo musical no es válido.")
            blocks = self._require_music_library().list_music_blocks()
            if entity_type:
                blocks = [
                    block
                    for block in blocks
                    if block.entity_type == entity_type
                ]
            category_names = {
                "artist": "Artista",
                "song": "Canción",
                "genre": "Género",
            }
            category_plural = {
                "artist": "artistas bloqueados",
                "song": "canciones bloqueadas",
                "genre": "géneros bloqueados",
            }
            category_titles = {
                "artist": "Artistas bloqueados",
                "song": "Canciones bloqueadas",
                "genre": "Géneros bloqueados",
            }
            if not blocks:
                if entity_type:
                    return ModuleResponse(
                        {
                            "text": f"No tienes {category_plural[entity_type]}."
                        }
                    )
                return ModuleResponse(
                    {"text": "No tienes artistas, canciones ni géneros bloqueados."}
                )
            lines = []
            for block in blocks:
                scope = {
                    "session": " (solo esta sesión)",
                    "temporary": " (temporal)",
                    "permanent": " (permanente)",
                }.get(block.scope, "")
                lines.append(
                    f"- {category_names[block.entity_type]}: "
                    f"{block.value}{scope}"
                )
            title = (
                category_titles[entity_type]
                if entity_type
                else "Bloqueos musicales"
            )
            return ModuleResponse({"text": f"{title}:\n" + "\n".join(lines)})
        if request.action == "preference_set":
            category = request.payload.get("category", "style")
            value = request.payload.get("value")
            if not isinstance(category, str) or not isinstance(value, str):
                raise ValueError("La categoría y preferencia deben ser texto.")
            self._import_legacy_preferences()
            added = self._require_music_library().set_preference(category, value)
            text = (
                "Preferencia musical guardada."
                if added
                else "Esa preferencia ya estaba guardada."
            )
            return ModuleResponse({"text": text})
        if request.action == "preference_remove":
            category = request.payload.get("category")
            value = request.payload.get("value")
            if not isinstance(category, str) or not isinstance(value, str):
                raise ValueError("La categoría y preferencia deben ser texto.")
            removed = self._require_music_library().remove_preference(category, value)
            return ModuleResponse(
                {
                    "text": (
                        "Preferencia eliminada."
                        if removed
                        else "No encontré esa preferencia."
                    )
                }
            )
        if request.action == "music_recommendations_set":
            enabled = request.payload.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("enabled debe ser booleano.")
            with self._state_lock:
                self._require_music_library().set_recommendations_enabled(enabled)
                if not enabled:
                    timer = self._queue_refill_timer
                    self._queue_refill_timer = None
                    if timer is not None:
                        timer.cancel()
                    rerank_timer = self._queue_rerank_timer
                    self._queue_rerank_timer = None
                    if rerank_timer is not None:
                        rerank_timer.cancel()
            return ModuleResponse(
                {
                    "text": (
                        "Volveré a recomendar música para este perfil."
                        if enabled
                        else "Entendido. No recomendaré música en este perfil "
                        "hasta que me lo pidas."
                    )
                }
            )
        if request.action == "favorite_toggle":
            state = self.player_state()
            track_key = state.get("track_key")
            title = state.get("title")
            if not state.get("active") or not isinstance(track_key, str) or not track_key:
                raise ValueError("No hay una canción activa para marcar como favorita.")
            if not isinstance(title, str) or not title:
                raise RuntimeError("El reproductor no devolvió el título actual.")
            is_favorite = self._require_music_library().toggle_favorite(
                track_key=track_key,
                title=title,
                artist=str(state.get("artist", "")),
                genre=str(state.get("genre", "")),
                source=title,
            )
            self._schedule_queue_rerank()
            return ModuleResponse(
                {
                    "text": (
                        f"«{title}» añadida a favoritos."
                        if is_favorite
                        else f"«{title}» quitada de favoritos."
                    )
                }
            )
        if request.action == "favorite_list":
            favorites = self._require_music_library().list_favorites()
            if not favorites:
                return ModuleResponse({"text": "Todavía no tienes canciones favoritas."})
            lines = [
                f"- {item.title}" + (f" — {item.artist}" if item.artist else "")
                for item in favorites
            ]
            return ModuleResponse({"text": "Tus canciones favoritas:\n" + "\n".join(lines)})
        if request.action == "favorite_remove":
            query = request.payload.get("query")
            if not isinstance(query, str):
                raise ValueError("El título de la canción debe ser texto.")
            title = self._require_music_library().remove_favorite(query)
            return ModuleResponse({"text": f"«{title}» quitada de favoritos."})
        if request.action == "history_list":
            limit = request.payload.get("limit", 20)
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise ValueError("El límite del historial debe ser un entero.")
            if not 1 <= limit <= 100:
                raise ValueError("La vista del historial admite entre 1 y 100 canciones.")
            history = self._require_music_library().list_history(limit)
            if not history:
                return ModuleResponse({"text": "El historial musical está vacío."})
            return ModuleResponse(
                {"text": _format_history(history)}
            )
        if request.action == "history_clear":
            confirmed = request.payload.get("confirmed", False)
            if not isinstance(confirmed, bool):
                raise ValueError("La confirmación debe ser booleana.")
            if not confirmed:
                return ModuleResponse(
                    {
                        "confirmation_required": True,
                        "text": (
                            "Esto borrará el historial y los análisis de audio "
                            "de este perfil, pero conservará favoritos y feedback. "
                            "Para confirmar, escribe `/music history clear confirm`."
                        ),
                    }
                )
            deleted = self.clear_history()
            return ModuleResponse(
                {
                    "text": (
                        f"Borré {deleted} reproducciones del historial del perfil "
                        "activo. Conservé favoritos y feedback."
                    )
                }
            )
        if request.action == "listening_metrics":
            return ModuleResponse({"text": self._format_listening_metrics()})
        if request.action == "recommendations_list":
            self._import_legacy_preferences()
            library = self._require_music_library()
            if not library.recommendations_enabled():
                return ModuleResponse(
                    {
                        "text": (
                            "Las recomendaciones están desactivadas en este "
                            "perfil. Puedes pedir una canción o artista concreto, "
                            "o decir «vuelve a recomendar música»."
                        )
                    }
                )
            recommendations = build_recommendations(
                library.list_preferences(),
                library.list_favorites(),
                library.list_history(
                    self._behavior_settings.history_context_limit
                ),
                limit=self._behavior_settings.mix_length,
                feedback=library.list_feedback(100),
                blocks=library.list_music_blocks(),
                half_life_days=self._behavior_settings.affinity_half_life_days,
                session_history_limit=self._behavior_settings.session_affinity_limit,
                session_weight=self._behavior_settings.session_affinity_weight,
                audio_features=library.list_audio_features(),
            )
            if not recommendations:
                return ModuleResponse(
                    {
                        "text": (
                            "Aún no tengo suficientes señales para recomendarte "
                            "música. Guarda un artista o género con `/music prefer`, "
                            "marca una canción como favorita o escucha algunas pistas."
                        )
                    }
                )
            lines = [
                f"{index}. {item.label} ({item.score:.0f}/100) — {item.reason}\n"
                "   Señales: "
                + ", ".join(
                    f"{name.replace('_', ' ')} {value:.0f}"
                    for name, value in item.score_breakdown.items()
                    if name != "final"
                )
                + "\n"
                f"   Escribe: {item.command}"
                for index, item in enumerate(recommendations, start=1)
            ]
            return ModuleResponse(
                {
                    "text": (
                        "Sugerencias basadas en tus preferencias, favoritos e "
                        "historial:\n"
                        + "\n".join(lines)
                    )
                }
            )
        if request.action == "skip":
            has_next = self.skip_playback()
            text = (
                "Saltando a la siguiente canción."
                if has_next
                else "Canción saltada; la cola está vacía."
            )
            return ModuleResponse({"text": text})
        if request.action == "previous":
            self.previous_playback()
            return ModuleResponse({"text": "Volviendo a la canción anterior."})
        if request.action == "replay":
            self.replay_last()
            return ModuleResponse({"text": "Repitiendo la última canción."})
        if request.action in ("repeat", "repeat_mode"):
            if self._session_manager.has_session():
                return ModuleResponse(
                    {
                        "text": (
                            "La repetición está desactivada durante una sesión "
                            "musical."
                        )
                    }
                )
        if request.action == "repeat":
            enabled = request.payload.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("El estado de repetición debe ser booleano.")
            self.set_repeat_current(enabled)
            text = (
                "Repetición de la canción activada."
                if enabled
                else "Repetición de la canción desactivada."
            )
            return ModuleResponse({"text": text})
        if request.action == "repeat_mode":
            mode = request.payload.get("mode")
            if not isinstance(mode, str):
                raise ValueError("El modo de repetición debe ser texto.")
            self.set_repeat_mode(mode)
            descriptions = {
                "off": "desactivada",
                "track": "de la canción activada",
                "playlist": "de la playlist activada",
            }
            return ModuleResponse(
                {"text": f"Repetición {descriptions[mode]}."}
            )
        if request.action == "shuffle":
            enabled = request.payload.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("El estado aleatorio debe ser booleano.")
            self.set_shuffle(enabled)
            text = (
                "Reproducción aleatoria activada."
                if enabled
                else "Reproducción aleatoria desactivada."
            )
            return ModuleResponse({"text": text})
        if request.action == "seek":
            position = request.payload.get("position")
            self.seek(position)
            return ModuleResponse(
                {"text": "Posición de reproducción actualizada."}
            )
        if request.action == "pause":
            self.pause()
            return ModuleResponse({"text": "Pausando la música."})
        if request.action == "resume":
            self.resume()
            return ModuleResponse({"text": "Continuando la música."})
        if request.action == "stop":
            self.stop_playback()
            return ModuleResponse(
                {"text": "Música detenida; conservé la canción y la cola."}
            )
        if request.action == "volume":
            level = request.payload.get("level")
            if not isinstance(level, int) or isinstance(level, bool):
                raise ValueError("El volumen debe ser un entero.")
            self.set_volume(level)
            return ModuleResponse({"text": f"Volumen ajustado a {level} %."})
        raise ValueError(f"Acción de música no soportada: {request.action}")

    def clear_history(self) -> int:
        """Borra solo el historial del perfil activo, aunque haya una pista sonando."""
        library = self._require_music_library()
        with self._state_lock:
            playback = self._playback
        current = playback.snapshot().get("current_track") if playback else None
        snapshot_key = ""
        if isinstance(current, Mapping):
            title = current.get("title")
            artist = current.get("artist")
            source_id = current.get("source_id")
            if isinstance(title, str) and isinstance(artist, str):
                snapshot_key = music_track_key(
                    source_id if isinstance(source_id, str) else None,
                    title,
                    artist,
                )
        with self._history_lock:
            with self._state_lock:
                current_key = self._active_history_track_key or snapshot_key
            deleted = library.clear_history()
            if current_key:
                self._suppressed_history_track_keys.add(current_key)
            return deleted

    def _format_listening_metrics(self) -> str:
        library = self._require_music_library()
        now = datetime.now(timezone.utc)
        current_start = now - timedelta(days=30)
        previous_start = current_start - timedelta(days=30)
        history = library.list_history(MUSIC_HISTORY_LIMIT)
        current = calculate_listening_metrics(
            history,
            [],
            start=current_start,
            end=now,
        )
        previous = calculate_listening_metrics(
            history,
            [],
            start=previous_start,
            end=current_start,
        )
        current = replace(
            current,
            favorites_added=library.count_favorites_added(
                current_start.isoformat(),
                now.isoformat(),
            ),
        )
        previous = replace(
            previous,
            favorites_added=library.count_favorites_added(
                previous_start.isoformat(),
                current_start.isoformat(),
            ),
        )

        def summarize(label: str, metrics: ListeningMetrics) -> str:
            completed = metrics.completed
            skipped = metrics.skipped
            favorites = metrics.favorites_added
            artists = metrics.unique_artists
            plays = metrics.plays
            rate = metrics.completion_rate * 100
            diversity = metrics.artist_diversity * 100
            return (
                f"{label}: {completed}/{plays} escuchas completas "
                f"({rate:.0f}%), {skipped} saltos, {favorites} favoritos nuevos, "
                f"{artists} artistas distintos (diversidad {diversity:.0f}%)."
            )

        current_rate = current.completion_rate * 100
        previous_rate = previous.completion_rate * 100
        rate_change = current_rate - previous_rate
        change_label = f"{rate_change:+.0f} puntos porcentuales"
        origin_labels = {
            "manual": "manual",
            "playlist": "playlist",
            "autoplay": "autoplay",
            "unknown": "desconocido",
        }
        source_lines = [
            f"- {origin_labels.get(origin, origin)}: {completed} completas, "
            f"{skipped} saltos"
            for origin, (completed, skipped) in sorted(
                current.outcomes_by_origin.items()
            )
        ]
        result = [
            "Métricas locales de escucha (ventanas consecutivas de 30 días):",
            summarize("Últimos 30 días", current),
            summarize("30 días anteriores", previous),
            f"Cambio en la tasa de escucha completa: {change_label}.",
        ]
        if source_lines:
            result.append("Por origen en los últimos 30 días:\n" + "\n".join(source_lines))
        return "\n".join(result)

    def stop(self) -> None:
        """Cierra los trabajadores y libera el reproductor de audio."""
        with self._state_lock:
            if self._closed:
                return
            self._session_manager.cancel()
            self._closed = True
            self._started = False
            self._queue_generation += 1
            pending_searches = [
                source for _, source in self._pending_sources
            ]
            self._pending_sources.clear()
            self._stream_refresh_attempted.clear()
            self._stream_refresh_requests.clear()
            self._session_search_jobs.clear()
            self._playlist_import_jobs.clear()
            pending_feedback = self._feedback_pending
            self._feedback_pending = None
            if pending_feedback is not None:
                pending_feedback[2].cancel()
            queue_refill_timer = self._queue_refill_timer
            self._queue_refill_timer = None
            if queue_refill_timer is not None:
                queue_refill_timer.cancel()
            queue_rerank_timer = self._queue_rerank_timer
            self._queue_rerank_timer = None
            if queue_rerank_timer is not None:
                queue_rerank_timer.cancel()
            pending_queue_clear = self._queue_clear_confirmation
            self._queue_clear_confirmation = None
            if pending_queue_clear is not None:
                pending_queue_clear.cancel()
            self._clear_taste_confirmation_locked()
            playback = self._playback
            self._playback = None
            self._active_history_track_key = ""
            self._suppressed_history_track_keys.clear()
            search_thread = self._search_thread
            self._search_thread = None
            self._search_jobs.put(None)
        with self._history_lock:
            while True:
                try:
                    self._audio_analysis_jobs.get_nowait()
                except queue.Empty:
                    break
            self._audio_analysis_jobs.put(None)
        if search_thread is not None:
            search_thread.join(timeout=5)
        if self._music_library is not None:
            if self._behavior_settings.resume_session:
                try:
                    state = playback.snapshot() if playback is not None else {}
                    current_track = state.get("current_track")
                    queued_tracks = state.get("queued_tracks", [])
                    history_tracks = state.get("history_tracks", [])
                    if (
                        current_track is not None
                        or queued_tracks
                        or pending_searches
                    ):
                        self._music_library.save_playback_session(
                            {
                                "saved_at": datetime.now(
                                    timezone.utc
                                ).isoformat(),
                                "current_track": current_track,
                                "position_seconds": state.get("elapsed", 0.0),
                                "queued_tracks": queued_tracks,
                                "history_tracks": history_tracks,
                                "pending_searches": pending_searches,
                                "repeat_mode": state.get("repeat_mode", "off"),
                                "shuffle": state.get("shuffle", False),
                                "volume": state.get("volume", 70),
                            }
                        )
                    else:
                        self._music_library.clear_playback_session()
                except Exception as error:
                    log_process(
                        "music",
                        f"No se pudo guardar la sesión de reproducción: {error}",
                        status="ERROR",
                    )
                    self._notify(
                        "No pude guardar la sesión musical antes de cerrar: "
                        f"{error}"
                    )
            else:
                self._music_library.clear_playback_session()
        if playback is not None:
            playback.close()
        if self._music_library is not None:
            if pending_feedback is not None:
                track, context, _ = pending_feedback
                self._music_library.record_feedback(
                    track_key=music_track_key(
                        track.source_id,
                        track.title,
                        track.artist,
                    ),
                    title=track.title,
                    artist=track.artist,
                    genre=track.genre,
                    response="no_response",
                    context=context,
                )
            with self._history_lock:
                self._music_library.close()
        log_process("music", "Reproductor de escritorio cerrado", status="OK")

    def _send_control(self, action: str, value: int | None = None) -> None:
        with self._state_lock:
            self._ensure_started()
            playback = self._playback
        if playback is None:
            raise RuntimeError("El reproductor de música no está disponible.")
        playback.send(action, value)

    def _audio_analysis_worker(
        self,
        jobs: queue.Queue[tuple[int, str, str, str] | None],
    ) -> None:
        while True:
            job = jobs.get()
            if job is None:
                return
            profile_id, track_key, title, source_url = job
            with self._state_lock:
                if self._closed:
                    continue
            try:
                tempo, energy = analyze_track_audio(source_url)
            except Exception as error:
                log_process(
                    "music",
                    f"No se pudo analizar el audio de «{title}»: "
                    f"{type(error).__name__}: {error}",
                    status="WARN",
                )
                with self._state_lock:
                    closed = self._closed
                if not closed:
                    self._notify(
                        f"No pude analizar el audio de «{title}»; "
                        "la reproducción no se vio afectada."
                    )
                continue
            with self._history_lock:
                with self._state_lock:
                    if self._closed:
                        continue
                library = self._music_library
                if library is None:
                    continue
                try:
                    saved = library.record_audio_features(
                        profile_id=profile_id,
                        track_key=track_key,
                        tempo_bpm=tempo,
                        energy=energy,
                    )
                except Exception as error:
                    log_process(
                        "music",
                        "No se pudieron guardar las características de audio "
                        f"de «{title}»: {type(error).__name__}: {error}",
                        status="ERROR",
                    )
                    self._notify(
                        f"No pude guardar el análisis de audio de «{title}»."
                    )
                    continue
                if saved:
                    log_process(
                        "music",
                        f"Análisis de audio local guardado para «{title}».",
                        status="OK",
                    )
                    self._schedule_queue_rerank()

    def _search_worker(self) -> None:
        while True:
            job = self._search_jobs.get()
            if job is None:
                return
            (
                request_id,
                generation,
                source,
                use_preferences,
                search_limit,
            ) = job[:5]
            play_next = bool(job[5]) if len(job) > 5 else False
            avoid_negative = bool(job[6]) if len(job) > 6 else False
            allow_longform = bool(job[7]) if len(job) > 7 else False
            interrupt_current = bool(job[8]) if len(job) > 8 else False
            single_track = bool(job[9]) if len(job) > 9 else False
            playback_origin = (
                str(job[10])
                if len(job) > 10 and job[10] in PLAYBACK_ORIGINS
                else "unknown"
            )
            with self._state_lock:
                import_job = self._playlist_import_jobs.get(request_id)
            is_current = (
                self._is_current_playlist_import(request_id, import_job)
                if import_job is not None
                else self._is_current_request(generation)
            )
            if not is_current:
                self._remove_pending_source(request_id)
                self._remove_session_search(request_id)
                with self._state_lock:
                    self._single_track_requests.discard(request_id)
                    refresh_key = self._stream_refresh_requests.pop(
                        request_id,
                        None,
                    )
                    if refresh_key is not None:
                        self._stream_refresh_attempted.discard(refresh_key)
                if import_job is not None:
                    with self._state_lock:
                        self._playlist_import_jobs.pop(request_id, None)
                    self._notify("La importación de la playlist se canceló.")
                continue
            with self._state_lock:
                self._search_active += 1
                session_id = self._session_search_jobs.get(request_id)
                if self._queue_seen_generation != generation:
                    self._queue_seen_generation = generation
                    self._queue_seen_track_signatures.clear()
            tracks_added = 0
            try:
                if avoid_negative and self._music_library is not None:
                    recent_signatures = (
                        self._music_library.recent_track_signatures(
                            self._behavior_settings.history_context_limit
                        )
                    )
                    with self._state_lock:
                        if self._mix_seen_generation != generation:
                            self._mix_seen_generation = generation
                            self._mix_seen_track_signatures = (
                                recent_signatures
                            )
                        else:
                            self._mix_seen_track_signatures.update(
                                recent_signatures
                            )
                search_query = self._with_preferences(
                    source,
                    use_preferences,
                )
                if (
                    avoid_negative
                    and self._music_library is not None
                    and self._music_library.matching_music_query(search_query)
                    is not None
                ):
                    log_process(
                        "music",
                        "Se omitió una búsqueda automática por contener "
                        f"una preferencia bloqueada: {source}",
                        status="WARN",
                    )
                    self._remove_pending_source(request_id)
                    continue
                if import_job is not None:
                    tracks = iter_playlist_tracks(search_query)
                else:
                    result_limit = max(search_limit, 5) if single_track else search_limit
                    tracks = (
                        iter_tracks(search_query)
                        if result_limit == 1
                        else iter_tracks(
                            search_query,
                            result_limit=result_limit,
                        )
                    )
                    if single_track and not _is_explicit_media_url(search_query):
                        tracks = (
                            track
                            for track in _rank_single_track_candidates(
                                source,
                                tracks,
                            )
                        )
                if not callable(getattr(tracks, "close", None)):
                    tracks = (track for track in tracks)
                long_compilations_skipped = 0
                if import_job is not None:
                    tracks_to_import = []
                    with closing(tracks):
                        for track in tracks:
                            if not self._is_current_playlist_import(
                                request_id,
                                import_job,
                            ):
                                break
                            tracks_to_import.append(track)
                    if not tracks_to_import:
                        raise LookupError(
                            "La playlist no contiene canciones importables."
                        )
                    save_as_favorites = import_job[2]
                    entries = [
                        (
                            track.title,
                            (
                                f"https://www.youtube.com/watch?v={track.source_id}"
                                if track.source_id
                                else " ".join(
                                    part
                                    for part in (track.title, track.artist)
                                    if part
                                )
                            ),
                        )
                        for track in tracks_to_import
                    ]
                    favorite_entries = [
                        (
                            music_track_key(
                                track.source_id,
                                track.title,
                                track.artist,
                            ),
                            track.title,
                            track.artist,
                            track.genre,
                            (
                                f"https://www.youtube.com/watch?v={track.source_id}"
                                if track.source_id
                                else " ".join(
                                    part
                                    for part in (track.title, track.artist)
                                    if part
                                )
                            ),
                        )
                        for track in tracks_to_import
                    ]
                    playlist_name = ""
                    if not save_as_favorites:
                        playlist_name = (
                            tracks_to_import[0].playlist_title.strip()
                        )
                        if not playlist_name:
                            raise LookupError(
                                "No pude leer el título de la playlist de YouTube."
                            )
                    with self._state_lock:
                        profile_generation, profile_id, save_as_favorites, _ = (
                            import_job
                        )
                        library = self._require_music_library()
                        if (
                            not self._is_current_playlist_import(
                                request_id,
                                import_job,
                            )
                            or profile_generation != self._profile_generation
                            or (
                                not save_as_favorites
                                and profile_id != library.active_profile().id
                            )
                        ):
                            raise RuntimeError(
                                "El perfil cambió o la importación se canceló."
                            )
                        if save_as_favorites:
                            imported_count = library.add_favorites(
                                favorite_entries,
                                profile_id=profile_id,
                            )
                        else:
                            imported_count = library.import_playlist(
                                playlist_name,
                                entries,
                            )
                    if save_as_favorites:
                        log_message = (
                            f"Favoritos musicales importados "
                            f"({imported_count} canciones)"
                        )
                        response_message = (
                            f"Guardé {imported_count} canciones de la playlist "
                            f"como favoritas del perfil «{import_job[3]}»."
                        )
                    else:
                        log_message = (
                            f"Playlist local importada: {playlist_name} "
                            f"({imported_count} canciones)"
                        )
                        response_message = (
                            f"Playlist «{playlist_name}» guardada con "
                            f"{imported_count} canciones."
                        )
                    log_process("music", log_message, status="OK")
                    self._notify(response_message)
                else:
                    with closing(tracks):
                        for track in tracks:
                            with self._state_lock:
                                is_current = (
                                    not self._closed
                                    and generation == self._queue_generation
                                )
                                playback = self._playback
                            if (
                                not is_current
                                or playback is None
                                or (
                                    session_id is not None
                                    and not self._session_manager.is_active(session_id)
                                )
                            ):
                                break
                            if is_long_compilation(track):
                                if not allow_longform:
                                    long_compilations_skipped += 1
                                    log_process(
                                        "music",
                                        f"Se omitió una recopilación extensa: "
                                        f"{track.title}",
                                        status="WARN",
                                    )
                                    continue
                                track = replace(track, longform_allowed=True)
                            track = replace(
                                track,
                                playback_origin=playback_origin,
                            )
                            track = self._enrich_track_genre(track)
                            track_key = music_track_key(
                                track.source_id,
                                track.title,
                                track.artist,
                            )
                            track_signature = music_track_signature(
                                track.title,
                                track.artist,
                            )
                            with self._state_lock:
                                if (
                                    track_signature
                                    in self._queue_seen_track_signatures
                                ):
                                    continue
                            if (
                                self._music_library is not None
                                and self._music_library.matching_music_block(
                                    title=track.title,
                                    artist=track.artist,
                                    genre=track.genre,
                                )
                                is not None
                            ):
                                continue
                            if avoid_negative and self._music_library is not None:
                                settings = self._behavior_settings
                                feedback_entries = (
                                    self._music_library.list_feedback(100)
                                )
                                if (
                                    settings.avoid_disliked_tracks
                                    and (
                                        track_key
                                        in self._music_library.disliked_track_keys()
                                        or any(
                                            entry.response == "dislike"
                                            and entry.title.casefold().strip()
                                            == track.title.casefold().strip()
                                            and entry.artist.casefold().strip()
                                            == track.artist.casefold().strip()
                                            for entry in feedback_entries
                                        )
                                    )
                                ):
                                    continue
                                if (
                                    settings.avoid_recent_tracks
                                    and (
                                        track_key
                                        in self._music_library.recent_track_keys(
                                            settings.history_context_limit
                                        )
                                        or track_signature
                                        in self._mix_seen_track_signatures
                                    )
                                ):
                                    continue
                                artist_key = _artist_history_key(track.artist)
                                if artist_key:
                                    artist_dislikes = sum(
                                        entry.response == "dislike"
                                        and entry.artist.casefold().strip()
                                        == artist_key
                                        for entry in feedback_entries
                                    )
                                    if (
                                        settings.avoid_disliked_tracks
                                        and artist_dislikes >= 3
                                    ):
                                        continue
                                    with self._state_lock:
                                        recent_artists = list(
                                            self._mix_artist_history
                                        )
                                        if (
                                            recent_artists.count(artist_key)
                                            >= settings.artist_repeat_limit
                                            or (
                                                settings.artist_cooldown
                                                and artist_key
                                                in recent_artists[
                                                    -settings.artist_cooldown :
                                                ]
                                            )
                                        ):
                                            continue
                                        self._mix_artist_history.append(
                                            artist_key
                                        )
                            with self._state_lock:
                                self._track_contexts[track_key] = source
                            if (
                                session_id is not None
                                and not self._session_manager.reserve_track(
                                    session_id,
                                    track_key,
                                )
                            ):
                                continue
                            try:
                                if session_id is None:
                                    if single_track and tracks_added == 0:
                                        with self._state_lock:
                                            self._single_track_pending_keys.add(
                                                track_key
                                            )
                                            self._single_track_keys.add(track_key)
                                        try:
                                            playback.replace_current_track(track)
                                        except Exception:
                                            with self._state_lock:
                                                self._single_track_keys.discard(
                                                    track_key
                                                )
                                            raise
                                        finally:
                                            with self._state_lock:
                                                self._single_track_pending_keys.discard(
                                                    track_key
                                                )
                                    elif interrupt_current and tracks_added == 0:
                                        playback.interrupt_track(track)
                                    elif play_next and tracks_added == 0:
                                        playback.add_tracks(
                                            [track],
                                            play_next=True,
                                        )
                                    else:
                                        playback.add_tracks([track])
                                else:
                                    playback.add_tracks(
                                        [track],
                                        session_id=session_id,
                                    )
                            except TimeoutError as error:
                                if single_track:
                                    with self._state_lock:
                                        self._single_track_keys.discard(track_key)
                                if session_id is not None:
                                    self._session_manager.release_track(
                                        session_id,
                                        track_key,
                                    )
                                log_process(
                                    "music",
                                    "El reproductor no aceptó el resultado de "
                                    f"«{source}»: {error}",
                                    status="ERROR",
                                )
                                self._notify(
                                    f"No pude añadir la música al reproductor: "
                                    f"{error}"
                                )
                                break
                            if session_id is not None:
                                self._session_manager.mark_seen(
                                    session_id,
                                    track_key,
                                )
                            with self._state_lock:
                                self._queue_seen_track_signatures.add(
                                    track_signature
                                )
                            if avoid_negative:
                                with self._state_lock:
                                    self._mix_seen_track_signatures.add(
                                        track_signature
                                    )
                            tracks_added += 1
                            if (
                                single_track
                                or avoid_negative
                                or use_preferences is True
                            ):
                                break
            except Exception as error:
                self._remove_pending_source(request_id)
                should_report = (
                    self._is_current_playlist_import(request_id, import_job)
                    if import_job is not None
                    else self._is_current_request(generation)
                )
                if should_report:
                    log_process(
                        "music",
                        (
                            f"No se pudo importar «{source}»: "
                            if import_job is not None
                            else f"No se pudo resolver «{source}»: "
                        )
                        + f"{type(error).__name__}: {error}",
                        status="ERROR",
                    )
                    if import_job is not None:
                        self._notify(
                            "No pude importar la playlist: "
                            f"{_format_playlist_import_error(error)}"
                        )
                    else:
                        self._notify(f"No pude encontrar «{source}»: {error}")
            else:
                if tracks_added:
                    log_process(
                        "music",
                        f"Canciones añadidas al reproductor: {tracks_added}",
                        status="OK",
                    )
                elif long_compilations_skipped and not avoid_negative:
                    self._notify(
                        "Omití un resultado tipo mix o recopilación; añadiré "
                        "canciones individuales."
                    )
                self._remove_pending_source(request_id)
            finally:
                with self._state_lock:
                    self._search_active -= 1
                    self._single_track_requests.discard(request_id)
                    refresh_key = self._stream_refresh_requests.pop(
                        request_id,
                        None,
                    )
                    if refresh_key is not None and not tracks_added:
                        self._stream_refresh_attempted.discard(refresh_key)
                self._remove_session_search(request_id)
                with self._state_lock:
                    self._playlist_import_jobs.pop(request_id, None)

    def _enqueue_session_search_locked(
        self,
        session_id: int,
        source: str,
    ) -> None:
        request_id = self._next_request_id
        self._next_request_id += 1
        self._pending_sources.append((request_id, source))
        self._session_search_jobs[request_id] = session_id
        self._search_jobs.put(
            (
                request_id,
                self._queue_generation,
                source,
                False,
                ARTIST_SEARCH_LIMIT,
                False,
                False,
                False,
                False,
                False,
                "autoplay",
            )
        )

    def _remove_session_search(self, request_id: int) -> None:
        with self._state_lock:
            self._session_search_jobs.pop(request_id, None)

    def _cancel_active_session_locked(self) -> None:
        session_id = self._session_manager.cancel()
        if session_id is None:
            return
        self._auto_stop_session_id = None
        self._queue_generation += 1
        self._pending_sources.clear()
        playback = self._playback
        if playback is not None:
            playback.end_session(session_id)

    def _recommendation_sources(self) -> list[str]:
        if self._music_library is None:
            return []
        self._import_legacy_preferences()
        library = self._music_library
        if not library.recommendations_enabled():
            return []
        recommendations = build_recommendations(
            library.list_preferences(),
            library.list_favorites(),
            library.list_history(
                self._behavior_settings.history_context_limit
            ),
            limit=self._behavior_settings.mix_length,
            feedback=library.list_feedback(100),
            blocks=library.list_music_blocks(),
            half_life_days=self._behavior_settings.affinity_half_life_days,
            session_history_limit=self._behavior_settings.session_affinity_limit,
            session_weight=self._behavior_settings.session_affinity_weight,
            audio_features=library.list_audio_features(),
        )
        sources = []
        for recommendation in recommendations:
            command, separator, source = recommendation.command.partition(" ")
            if separator and command in ("/artist", "/play") and source.strip():
                sources.append(source.strip())
        return sources

    def _on_session_limit_reached(self, session_id: int) -> None:
        with self._state_lock:
            status, current_id, _ = self._session_manager.status()
            if (
                self._closed
                or status != "awaiting_confirmation"
                or current_id != session_id
            ):
                return
            if self._auto_stop_session_id == session_id:
                self._auto_stop_session_id = None
                self._session_manager.cancel()
                self._queue_generation += 1
                self._pending_sources.clear()
                playback = self._playback
                if playback is not None:
                    playback.end_session(session_id)
                self._notify(
                    "Terminó el temporizador; pausé la música y conservé la cola."
                )
                return
            self._queue_generation += 1
            self._pending_sources.clear()
            playback = self._playback
            if playback is not None:
                playback.end_session(session_id)
        self._notify(
            "La sesión musical llegó a "
            f"{self._session_duration_minutes} minutos "
            "y se pausó. Conservé la canción y la cola. "
            "Escribe /music session continue para continuar o "
            "/music session stop para finalizar."
        )

    def _with_preferences(
        self,
        source: str,
        use_preferences: bool | None,
    ) -> str:
        if (
            source.startswith(("https://", "http://", "www."))
            or _is_media_url(source)
        ):
            return source
        apply_preferences = (
            _is_broad_music_query(source)
            if use_preferences is None
            else use_preferences
        )
        if not self._behavior_settings.respect_requested_context:
            apply_preferences = False
        if not apply_preferences:
            return source
        if self._music_library is None:
            with self._state_lock:
                provider = self._music_preferences_provider
            preferences = provider() if provider is not None else []
        else:
            self._import_legacy_preferences()
            preferences = []
            for item in self._music_library.list_preferences():
                blocked = self._music_library.matching_music_block(
                    title="",
                    artist=(
                        item.value
                        if item.category == "artist"
                        else ""
                    ),
                    genre=(
                        item.value
                        if item.category in ("genre", "style")
                        else ""
                    ),
                )
                if blocked is None:
                    preferences.append(item.value)
            if self._music_library.recommendations_enabled():
                recommendations = build_recommendations(
                    self._music_library.list_preferences(),
                    self._music_library.list_favorites(),
                    self._music_library.list_history(
                        self._behavior_settings.history_context_limit
                    ),
                    limit=self._behavior_settings.mix_length,
                    feedback=self._music_library.list_feedback(100),
                    blocks=self._music_library.list_music_blocks(),
                    half_life_days=self._behavior_settings.affinity_half_life_days,
                    session_history_limit=self._behavior_settings.session_affinity_limit,
                    session_weight=self._behavior_settings.session_affinity_weight,
                    audio_features=self._music_library.list_audio_features(),
                )
                for recommendation in recommendations:
                    command, separator, value = (
                        recommendation.command.partition(" ")
                    )
                    if (
                        separator
                        and command in ("/artist", "/play")
                        and value.strip()
                        and all(
                            value.casefold() != existing.casefold()
                            for existing in preferences
                        )
                    ):
                        preferences.append(value.strip())
                    if len(preferences) >= 3:
                        break
        return (
            f"{source} {' '.join(preferences[:3])}"
            if preferences
            else source
        )

    def _remove_pending_source(self, request_id: int) -> None:
        with self._state_lock:
            self._pending_sources = deque(
                entry
                for entry in self._pending_sources
                if entry[0] != request_id
            )

    def _is_current_request(self, generation: int) -> bool:
        with self._state_lock:
            return not self._closed and generation == self._queue_generation

    def _is_current_playlist_import(
        self,
        request_id: int,
        import_job: tuple[int, int, bool, str],
    ) -> bool:
        with self._state_lock:
            return (
                not self._closed
                and self._playlist_import_jobs.get(request_id) == import_job
                and import_job[0] == self._profile_generation
            )

    def _load_saved_playback_session(self) -> dict[str, object] | None:
        library = self._music_library
        if library is None:
            return None
        if not self._behavior_settings.resume_session:
            library.clear_playback_session()
            return None
        snapshot = library.load_playback_session()
        if snapshot is None:
            return None
        saved_at = snapshot.get("saved_at")
        if not isinstance(saved_at, str):
            raise ValueError("La sesión guardada no incluye su fecha de guardado.")
        try:
            saved_time = datetime.fromisoformat(saved_at)
        except ValueError as error:
            raise ValueError(
                "La fecha de la sesión musical guardada no es válida."
            ) from error
        if saved_time.tzinfo is None:
            saved_time = saved_time.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - saved_time.astimezone(timezone.utc)
        if age > timedelta(
            hours=self._behavior_settings.session_expiration_hours
        ):
            library.clear_playback_session()
            log_process(
                "music",
                "Se descartó una sesión musical vencida",
                status="INFO",
            )
            return None
        if age < timedelta(minutes=-5):
            raise ValueError(
                "La fecha de la sesión musical guardada está en el futuro."
            )
        current_track = snapshot.get("current_track")
        queued_tracks = snapshot.get("queued_tracks", [])
        history_tracks = snapshot.get("history_tracks", [])
        if current_track is not None and not isinstance(current_track, Mapping):
            raise ValueError("La canción actual guardada no es válida.")
        if not isinstance(queued_tracks, list) or not isinstance(
            history_tracks, list
        ):
            raise ValueError("La cola o el historial guardados no son válidos.")
        return snapshot

    def _restore_saved_playback_session(
        self,
        snapshot: Mapping[str, object],
        playback: PlaybackController,
    ) -> None:
        current_data = snapshot.get("current_track")
        queued_data = snapshot.get("queued_tracks", [])
        history_data = snapshot.get("history_tracks", [])
        if not isinstance(queued_data, list) or not isinstance(
            history_data, list
        ):
            raise ValueError("La cola o el historial guardados no son válidos.")
        pending_searches = snapshot.get("pending_searches", [])
        if not isinstance(pending_searches, list) or any(
            not isinstance(query, str) or not query.strip()
            for query in pending_searches
        ):
            raise ValueError("Las búsquedas guardadas no son válidas.")
        queued_queries = [
            self._saved_track_search(track)
            for track in queued_data
            if isinstance(track, Mapping)
        ]
        if not isinstance(current_data, Mapping) and queued_queries:
            current_query = queued_queries.pop(0)
            current_data = {
                "title": current_query[0],
                "source_url": current_query[0],
                "longform_allowed": current_query[1],
                "playback_origin": current_query[2],
            }
        current_track = (
            self._resolve_saved_track(current_data)
            if isinstance(current_data, Mapping)
            else None
        )
        if current_track is None:
            if not queued_queries and not pending_searches:
                raise ValueError("No hay contenido guardado para reanudar.")
            for query, allow_longform, playback_origin in queued_queries:
                if not self._restore_is_active(playback):
                    return
                self.enqueue(
                    query,
                    use_preferences=False,
                    allow_longform=allow_longform,
                    playback_origin=playback_origin,
                )
            for query in pending_searches:
                if not self._restore_is_active(playback):
                    return
                self.enqueue(query, playback_origin="unknown")
            self._restore_saved_history(history_data, playback)
            self._clear_restored_playback_session(playback)
            return
        position = snapshot.get("position_seconds", 0.0)
        if (
            not isinstance(position, (int, float))
            or isinstance(position, bool)
            or not math.isfinite(position)
            or position < 0
        ):
            raise ValueError("La posición guardada de reproducción no es válida.")
        repeat_mode = snapshot.get("repeat_mode", "off")
        if repeat_mode not in ("off", "track", "playlist"):
            raise ValueError("El modo de repetición guardado no es válido.")
        shuffle = snapshot.get("shuffle", False)
        if not isinstance(shuffle, bool):
            raise ValueError("El modo aleatorio guardado no es válido.")
        volume = snapshot.get("volume", 70)
        if (
            not isinstance(volume, int)
            or isinstance(volume, bool)
            or not 0 <= volume <= 100
        ):
            raise ValueError("El volumen guardado no es válido.")
        if not self._restore_is_active(playback):
            return
        playback.restore_session(
            current_track,
            [],
            [],
            float(position),
            repeat_mode,
            shuffle,
            volume,
        )
        for query, allow_longform, playback_origin in queued_queries:
            if not self._restore_is_active(playback):
                return
            self.enqueue(
                query,
                use_preferences=False,
                allow_longform=allow_longform,
                playback_origin=playback_origin,
            )
        for query in pending_searches:
            if not self._restore_is_active(playback):
                return
            self.enqueue(query, playback_origin="unknown")
        self._restore_saved_history(history_data, playback)
        self._clear_restored_playback_session(playback)

    def _restore_saved_playback_session_in_background(
        self,
        snapshot: Mapping[str, object],
        playback: PlaybackController,
    ) -> None:
        try:
            self._restore_saved_playback_session(snapshot, playback)
        except Exception as error:
            if self._restore_is_active(playback):
                log_process(
                    "music",
                    f"No se pudo reanudar la sesión guardada: "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                self._notify(
                    f"No pude reanudar la sesión musical guardada: {error}"
                )
        finally:
            with self._state_lock:
                if (
                    self._saved_session_restore_thread
                    is threading.current_thread()
                ):
                    self._restoring_saved_playback_session = False

    def _restore_is_active(self, playback: PlaybackController) -> bool:
        with self._state_lock:
            return not self._closed and self._playback is playback

    def _clear_restored_playback_session(
        self,
        playback: PlaybackController,
    ) -> None:
        with self._state_lock:
            if self._closed or self._playback is not playback:
                return
            if self._music_library is not None:
                self._music_library.clear_playback_session()
            self._saved_playback_session = None

    def _restore_saved_history(
        self,
        history_data: list[object],
        playback: PlaybackController,
    ) -> None:
        try:
            import yt_dlp
        except ImportError as error:
            log_process(
                "music",
                f"No pude restaurar el historial guardado: {error}",
                status="WARN",
            )
            return

        errors = (
            yt_dlp.utils.DownloadError,
            LookupError,
            OSError,
            RuntimeError,
            ValueError,
        )
        restored_history = []
        for track_data in history_data[-4:]:
            if not isinstance(track_data, Mapping):
                continue
            if not self._restore_is_active(playback):
                return
            try:
                restored_history.append(
                    self._resolve_saved_track(track_data)
                )
            except errors as error:
                log_process(
                    "music",
                    f"No pude restaurar una pista anterior: {error}",
                    status="WARN",
                )
        if restored_history and self._restore_is_active(playback):
            playback.restore_history(restored_history)

    @staticmethod
    def _saved_track_search(
        track_data: Mapping[str, object],
    ) -> tuple[str, bool, str]:
        title = track_data.get("title")
        artist = track_data.get("artist", "")
        source_url = track_data.get("source_url")
        longform_allowed = track_data.get("longform_allowed", False)
        playback_origin = track_data.get("playback_origin", "unknown")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Una canción guardada no tiene un título válido.")
        if not isinstance(artist, str):
            artist = ""
        if not isinstance(source_url, str) or not source_url.strip():
            source_url = None
        if not isinstance(longform_allowed, bool):
            raise ValueError("El permiso de formato largo guardado no es válido.")
        if playback_origin not in PLAYBACK_ORIGINS:
            raise ValueError("El origen de reproducción guardado no es válido.")
        query = source_url or " ".join(
            part for part in (title.strip(), artist.strip()) if part
        )
        return query, longform_allowed, str(playback_origin)

    def _resolve_saved_track(
        self,
        track_data: Mapping[str, object],
    ) -> Track:
        title = track_data.get("title")
        artist = track_data.get("artist", "")
        source_url = track_data.get("source_url")
        longform_allowed = track_data.get("longform_allowed", False)
        playback_origin = track_data.get("playback_origin", "unknown")
        view_count = track_data.get("view_count")
        saved_duration = track_data.get("duration")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Una canción guardada no tiene un título válido.")
        if not isinstance(artist, str):
            artist = ""
        if not isinstance(source_url, str) or not source_url.strip():
            source_url = None
        if not isinstance(longform_allowed, bool):
            raise ValueError(
                "El permiso de formato largo guardado no es válido."
            )
        if view_count is not None and (
            isinstance(view_count, bool)
            or not isinstance(view_count, int)
            or view_count < 0
        ):
            raise ValueError("La popularidad guardada de la canción no es válida.")
        if playback_origin not in PLAYBACK_ORIGINS:
            raise ValueError("El origen de reproducción guardado no es válido.")
        if saved_duration is not None and (
            not isinstance(saved_duration, (int, float))
            or isinstance(saved_duration, bool)
            or not math.isfinite(saved_duration)
            or saved_duration < 0
        ):
            raise ValueError("La duración guardada de la canción no es válida.")
        query = source_url or " ".join(
            part for part in (title.strip(), artist.strip()) if part
        )
        track = next(iter_tracks(query, result_limit=1), None)
        if track is None:
            raise LookupError(f"No se pudo resolver la canción guardada «{title}».")
        saved_genre = track_data.get("genre")
        genre = track.genre
        if not genre and isinstance(saved_genre, str):
            genre = saved_genre
        if saved_duration is not None:
            track = replace(
                track,
                duration=max(track.duration, float(saved_duration)),
            )
        return replace(
            track,
            genre=genre,
            longform_allowed=longform_allowed,
            playback_origin=str(playback_origin),
            view_count=view_count,
        )

    def _enrich_track_genre(self, track: Track) -> Track:
        resolver = self._genre_resolver
        if track.genre.strip() or resolver is None or not track.artist.strip():
            return track
        genre = resolver(track.artist).strip()
        return replace(track, genre=genre) if genre else track

    def _ensure_started(self) -> None:
        if not self._started or self._closed:
            raise RuntimeError("El controlador de música no está iniciado.")

    def _require_music_library(self) -> MusicLibrary:
        if self._music_library is None:
            raise RuntimeError("La biblioteca musical no está disponible.")
        return self._music_library

    def _import_legacy_preferences(self) -> None:
        library = self._music_library
        if library is None or library.legacy_preferences_imported():
            return
        with self._state_lock:
            provider = self._music_preferences_provider
        if provider is None:
            return
        try:
            imported = library.import_legacy_preferences(provider())
        except Exception as error:
            log_process(
                "music",
                f"No se pudieron importar las preferencias antiguas: {error}",
                status="ERROR",
            )
            self._notify(
                f"No pude copiar las preferencias musicales antiguas: {error}"
            )
            return
        if imported:
            log_process(
                "music",
                "Preferencias musicales antiguas copiadas al perfil activo",
                status="OK",
            )

    def _schedule_stream_refresh(self, track: Track) -> bool:
        if not track.source_url:
            return False
        track_key = music_track_key(
            track.source_id,
            track.title,
            track.artist,
        )
        with self._state_lock:
            if self._closed:
                return False
            if track_key in self._stream_refresh_attempted:
                self._stream_refresh_attempted.discard(track_key)
                return False
            self._stream_refresh_attempted.add(track_key)
            request_id = self._next_request_id
            self._next_request_id += 1
            self._stream_refresh_requests[request_id] = track_key
            self._pending_sources.append((request_id, track.source_url))
            self._search_jobs.put(
                (
                    request_id,
                    self._queue_generation,
                    track.source_url,
                    False,
                    1,
                    True,
                    False,
                    track.longform_allowed,
                    False,
                    False,
                    track.playback_origin,
                )
            )
        return True

    def _record_track_event(
        self,
        track: Track,
        event: str,
        played_seconds: float,
    ) -> None:
        with self._history_lock:
            self._record_track_event_locked(track, event, played_seconds)

    def _record_track_event_locked(
        self,
        track: Track,
        event: str,
        played_seconds: float,
    ) -> None:
        track_key = music_track_key(
            track.source_id,
            track.title,
            track.artist,
        )
        with self._state_lock:
            if event == "started":
                self._suppressed_history_track_keys.discard(track_key)
                self._active_history_track_key = track_key
            suppress_history = track_key in self._suppressed_history_track_keys
            if suppress_history and event in (
                "completed",
                "error",
                "skipped",
                "stopped",
            ):
                self._suppressed_history_track_keys.discard(track_key)
            if (
                self._active_history_track_key == track_key
                and event in ("completed", "error", "skipped", "stopped")
            ):
                self._active_history_track_key = ""
            is_single_track = track_key in self._single_track_keys
            replacing_same_track = (
                event == "stopped"
                and track_key in self._single_track_pending_keys
            )
            if (
                event in ("completed", "error", "skipped", "stopped")
                and not replacing_same_track
            ):
                self._single_track_keys.discard(track_key)
            if event in ("completed", "skipped", "stopped"):
                self._stream_refresh_attempted.discard(track_key)
            recent_skip = self._recent_short_skip
            if event == "skipped" and played_seconds < 3:
                self._recent_short_skip = (track_key, time.monotonic())
            elif event == "started" and recent_skip is not None:
                self._recent_short_skip = None
        if event == "completed" and not is_single_track:
            self._schedule_queue_refill()
        library = self._music_library
        if event == "error":
            refresh_scheduled = (
                self._schedule_stream_refresh(track)
                if not suppress_history
                else False
            )
            if refresh_scheduled:
                self._notify(
                    f"El stream de «{track.title}» falló o venció. "
                    "Intentaré renovar el enlace una vez; la cola se conserva."
                )
            else:
                self._notify(
                    f"El stream de «{track.title}» falló o venció. "
                    "No pude renovarlo automáticamente; la cola se conserva."
                )
        if library is None or suppress_history:
            return
        if event == "started":
            with self._state_lock:
                self._current_track_context = self._track_contexts.get(
                    track_key,
                    "",
                )
        library.record_playback_event(
            event=event,
            track_key=track_key,
            title=track.title,
            playback_origin=track.playback_origin,
            artist=track.artist,
            genre=track.genre,
            source=track.title,
            duration=track.duration,
            played_seconds=played_seconds,
        )
        if event in ("completed", "skipped"):
            self._schedule_queue_rerank()
        if event == "started" and recent_skip is not None:
            recent_key, skipped_at = recent_skip
            if recent_key == track_key and time.monotonic() - skipped_at <= 5:
                library.mark_latest_skip_accidental(track_key)
        if event in ("completed", "skipped"):
            self._queue_track_audio_analysis(
                library,
                track,
                track_key,
            )
        with self._state_lock:
            settings = self._behavior_settings
            context = self._current_track_context
        if event == "completed" and settings.feedback_enabled:
            self._maybe_prompt_for_feedback(track, track_key, context)

    def _record_seek_event(
        self,
        track: Track,
        from_seconds: float,
        to_seconds: float,
    ) -> None:
        with self._history_lock:
            self._record_seek_event_locked(track, from_seconds, to_seconds)

    def _record_seek_event_locked(
        self,
        track: Track,
        from_seconds: float,
        to_seconds: float,
    ) -> None:
        track_key = music_track_key(
            track.source_id,
            track.title,
            track.artist,
        )
        with self._state_lock:
            if track_key in self._suppressed_history_track_keys:
                return
        if self._music_library is None:
            return
        self._music_library.record_seek_event(
            track_key=track_key,
            from_seconds=from_seconds,
            to_seconds=to_seconds,
        )

    def _queue_track_audio_analysis(
        self,
        library: MusicLibrary,
        track: Track,
        track_key: str,
    ) -> None:
        if track_key in library.list_audio_features():
            return
        if (
            not math.isfinite(track.duration)
            or not 10 <= track.duration <= MAX_AUDIO_ANALYSIS_DURATION_SECONDS
        ):
            log_process(
                "music",
                f"Se omitió el análisis de «{track.title}»: duración desconocida "
                "o superior a diez minutos.",
                status="WARN",
            )
            return
        source_url = track.source_url
        if not source_url and track.source_id:
            source_url = f"https://www.youtube.com/watch?v={track.source_id}"
        if not source_url:
            return
        profile_id = library.active_profile().id
        try:
            self._audio_analysis_jobs.put_nowait(
                (profile_id, track_key, track.title, source_url)
            )
        except queue.Full:
            log_process(
                "music",
                f"Se omitió el análisis de audio de «{track.title}»: "
                "la cola de análisis está llena.",
                status="WARN",
            )
            self._notify(
                "La cola de análisis está ocupada; continuaré reproduciendo música."
            )

    def _schedule_queue_rerank(self) -> None:
        with self._state_lock:
            if self._closed or not self._started:
                return
            if self._queue_rerank_timer is not None:
                self._queue_rerank_timer.cancel()
            timer = threading.Timer(0.1, self._rerank_pending_queue)
            timer.daemon = True
            self._queue_rerank_timer = timer
            timer.start()

    def _rerank_pending_queue(self) -> None:
        library = self._music_library
        with self._state_lock:
            playback = self._playback
            settings = self._behavior_settings
            if self._closed or playback is None or library is None:
                return
        if not library.recommendations_enabled():
            return
        state = self.player_state()
        queued = state.get("queued_tracks", [])
        if not isinstance(queued, list) or len(queued) < 3:
            return
        tracks = [item for item in queued if isinstance(item, Mapping)]
        if len(tracks) != len(queued):
            return
        history = library.list_history(settings.history_context_limit)
        feedback = library.list_feedback(100)
        favorites = library.list_favorites()
        preferences = library.list_preferences()
        audio_features = library.list_audio_features()
        ranked: list[tuple[int, float]] = []
        reorderable: list[bool] = []
        for index, item in enumerate(tracks):
            title = str(item.get("title", ""))
            artist = str(item.get("artist", ""))
            genre = str(item.get("genre", ""))
            source_id = item.get("source_id")
            score, _ = score_track_candidate(
                title=title,
                artist=artist,
                genre=genre,
                track_key=music_track_key(
                    source_id if isinstance(source_id, str) else None,
                    title,
                    artist,
                ),
                history=history,
                feedback=feedback,
                favorites=favorites,
                preferences=preferences,
                half_life_days=settings.affinity_half_life_days,
                session_history_limit=settings.session_affinity_limit,
                session_weight=settings.session_affinity_weight,
                view_count=(
                    item.get("view_count")
                    if isinstance(item.get("view_count"), int)
                    and not isinstance(item.get("view_count"), bool)
                    else None
                ),
                audio_features=audio_features,
            )
            ranked.append((index, score))
            reorderable.append(item.get("playback_origin") == "autoplay")
        ordered_tail = ranked[1:]
        segment_start = 0
        while segment_start < len(ordered_tail):
            if not reorderable[ordered_tail[segment_start][0]]:
                segment_start += 1
                continue
            segment_end = segment_start + 1
            while (
                segment_end < len(ordered_tail)
                and reorderable[ordered_tail[segment_end][0]]
            ):
                segment_end += 1
            ordered_tail[segment_start:segment_end] = sorted(
                ordered_tail[segment_start:segment_end],
                key=lambda item: (-item[1], item[0]),
            )
            segment_start = segment_end
        ordered_tail = [ranked[0]] + ordered_tail
        positions = [item[0] for item in ranked]
        try:
            for target, (original_index, _) in enumerate(
                ordered_tail,
                start=0,
            ):
                source = positions.index(original_index)
                if source != target:
                    playback.move_queue_item(source, target)
                    positions.insert(target, positions.pop(source))
        except (RuntimeError, TimeoutError, ValueError) as error:
            log_process(
                "music",
                f"No se pudo reordenar la cola según las preferencias: {error}",
                status="ERROR",
            )
            self._notify(f"No pude actualizar el orden de la cola: {error}")

    def _maybe_prompt_for_feedback(
        self,
        track: Track,
        track_key: str,
        context: str,
    ) -> None:
        with self._state_lock:
            if self._closed or self._feedback_pending is not None:
                return
            self._feedback_tracks_since_prompt += 1
            if self._feedback_tracks_since_prompt < self._feedback_next_prompt:
                return
            self._feedback_tracks_since_prompt = 0
            settings = self._behavior_settings
            self._feedback_next_prompt = random.randint(
                settings.feedback_interval_min,
                settings.feedback_interval_max,
            )
            timer = threading.Timer(
                settings.feedback_timeout_seconds,
                self._expire_feedback,
                args=(track_key,),
            )
            timer.daemon = True
            self._feedback_pending = (track, context, timer)
            timer.start()
        self._notify(f"¿Te gustó «{track.title}»?")

    def _expire_feedback(self, track_key: str) -> None:
        with self._state_lock:
            pending = self._feedback_pending
            if pending is None:
                return
            track, context, _ = pending
            if music_track_key(
                track.source_id,
                track.title,
                track.artist,
            ) != track_key:
                return
            self._feedback_pending = None
            library = self._music_library
            if library is not None:
                library.record_feedback(
                    track_key=track_key,
                    title=track.title,
                    artist=track.artist,
                    genre=track.genre,
                    response="no_response",
                    context=context,
                )

    def _expire_queue_clear_confirmation(self) -> None:
        with self._state_lock:
            self._queue_clear_confirmation = None

    def _respond_to_feedback(self, response: object) -> ModuleResponse:
        response_map = {
            "like_strong": ("like_strong", "Listo, anotado."),
            "like": ("like", "Qué bueno, lo tendré en cuenta."),
            "dislike": ("dislike", "Entendido, no la pongo más."),
            "neutral": ("neutral", "Anotado."),
        }
        if not isinstance(response, str) or response not in response_map:
            raise ValueError("La respuesta de feedback no es válida.")
        with self._state_lock:
            pending = self._feedback_pending
            if pending is None or not self._behavior_settings.feedback_enabled:
                return ModuleResponse({"handled": False})
            self._feedback_pending = None
            track, context, timer = pending
            timer.cancel()
            library = self._music_library
            if library is None:
                raise RuntimeError(
                    "La biblioteca de feedback no está disponible."
                )
            saved_response, message = response_map[response]
            library.record_feedback(
                track_key=music_track_key(
                    track.source_id,
                    track.title,
                    track.artist,
                ),
                title=track.title,
                artist=track.artist,
                genre=track.genre,
                response=saved_response,
                context=context,
            )
        return ModuleResponse({"handled": True, "text": message})

    def _notify(self, message: str) -> None:
        with self._state_lock:
            if self._closed:
                return
        with self._status_lock:
            now = time.monotonic()
            if (
                "sign in" in message.casefold()
                or "requested format" in message.casefold()
                or "cookies" in message.casefold()
                or "no está disponible" in message.casefold()
                or "no se pudo obtener un formato" in message.casefold()
            ):
                friendly = (
                    "YouTube no pudo reproducir ese contenido: puede estar "
                    "eliminado, privado o bloqueado temporalmente. Prueba otra "
                    "canción o búsqueda."
                )
                if (
                    self._last_status_message is not None
                    and self._last_status_message[0] == friendly
                    and now - self._last_status_message[1] < 15
                ):
                    return
                self._last_status_message = (friendly, now)
                callback = self._status_callback
                if callback is not None:
                    callback(friendly)
                return
            if (
                self._last_status_message is not None
                and self._last_status_message[0] == message
                and now - self._last_status_message[1] < 8
            ):
                return
            self._last_status_message = (message, now)
            callback = self._status_callback
        if callback is not None:
            callback(message)
