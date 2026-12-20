"""Ciclo de vida de sesiones musicales con duración y confirmación limitadas."""

from __future__ import annotations

import math
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

SESSION_DURATION_SECONDS = 30 * 60
SessionLimitCallback = Callable[[int], None]


@dataclass
class _Session:
    id: int
    sources: tuple[str, ...]
    status: str
    duration_seconds: float
    seen_track_keys: set[str] = field(default_factory=set)
    queued_track_keys: set[str] = field(default_factory=set)
    timer: threading.Timer | None = None


class MusicSessionManager:
    """Controla temporizadores y evita repetir pistas dentro de una sesión."""

    def __init__(
        self,
        on_limit_reached: SessionLimitCallback,
        *,
        duration_seconds: float = SESSION_DURATION_SECONDS,
    ) -> None:
        if (
            isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, (int, float))
            or not math.isfinite(duration_seconds)
            or duration_seconds <= 0
        ):
            raise ValueError("La duración de la sesión debe ser positiva.")
        self._on_limit_reached = on_limit_reached
        self._duration_seconds = duration_seconds
        self._lock = threading.RLock()
        self._next_session_id = 0
        self._session: _Session | None = None

    def start(
        self,
        sources: list[str],
        *,
        seen_track_keys: set[str] | None = None,
        duration_seconds: float | None = None,
    ) -> int:
        normalized_sources = _unique_sources(sources)
        if not normalized_sources:
            raise ValueError("La sesión requiere al menos una búsqueda musical.")
        duration = (
            self._duration_seconds
            if duration_seconds is None
            else duration_seconds
        )
        if (
            isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or not math.isfinite(duration)
            or duration <= 0
        ):
            raise ValueError("La duración de la sesión debe ser positiva.")
        with self._lock:
            self._cancel_timer_locked()
            self._next_session_id += 1
            session = _Session(
                id=self._next_session_id,
                sources=normalized_sources,
                status="active",
                duration_seconds=float(duration),
                seen_track_keys=set(seen_track_keys or ()),
            )
            self._session = session
            self._schedule_timer_locked(session)
            return session.id

    def set_duration(self, duration_seconds: float) -> None:
        """Cambia el límite que se aplicará a las sesiones siguientes."""
        if (
            isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, (int, float))
            or not math.isfinite(duration_seconds)
            or duration_seconds <= 0
        ):
            raise ValueError("La duración de la sesión debe ser positiva.")
        with self._lock:
            self._duration_seconds = duration_seconds

    def continue_session(self) -> tuple[int, list[str]]:
        with self._lock:
            session = self._session
            if session is None or session.status != "awaiting_confirmation":
                raise ValueError(
                    "No hay una sesión esperando confirmación para continuar."
                )
            session.status = "active"
            session.queued_track_keys.clear()
            self._schedule_timer_locked(session)
            return session.id, list(session.sources)

    def cancel(self) -> int | None:
        with self._lock:
            session = self._session
            if session is None:
                return None
            self._cancel_timer_locked()
            self._session = None
            return session.id

    def status(self) -> tuple[str, int | None, list[str]]:
        with self._lock:
            session = self._session
            if session is None:
                return "idle", None, []
            return session.status, session.id, list(session.sources)

    def has_session(self) -> bool:
        with self._lock:
            return self._session is not None

    def is_active(self, session_id: int) -> bool:
        with self._lock:
            return (
                self._session is not None
                and self._session.id == session_id
                and self._session.status == "active"
            )

    def reserve_track(self, session_id: int, track_key: str) -> bool:
        with self._lock:
            session = self._session
            if (
                session is None
                or session.id != session_id
                or session.status != "active"
                or track_key in session.seen_track_keys
                or track_key in session.queued_track_keys
            ):
                return False
            session.queued_track_keys.add(track_key)
            return True

    def release_track(self, session_id: int, track_key: str) -> None:
        with self._lock:
            session = self._session
            if session is not None and session.id == session_id:
                session.queued_track_keys.discard(track_key)

    def mark_seen(self, session_id: int, track_key: str) -> None:
        with self._lock:
            session = self._session
            if (
                session is None
                or session.id != session_id
                or session.status not in ("active", "awaiting_confirmation")
            ):
                return
            session.queued_track_keys.discard(track_key)
            session.seen_track_keys.add(track_key)

    def _schedule_timer_locked(self, session: _Session) -> None:
        timer = threading.Timer(
            session.duration_seconds,
            self._expire,
            args=(session.id,),
        )
        timer.daemon = True
        session.timer = timer
        timer.start()

    def _cancel_timer_locked(self) -> None:
        if self._session is not None and self._session.timer is not None:
            self._session.timer.cancel()
            self._session.timer = None

    def _expire(self, session_id: int) -> None:
        with self._lock:
            session = self._session
            if session is None or session.id != session_id:
                return
            if session.status != "active":
                return
            if session.timer is not None:
                session.timer.cancel()
            session.status = "awaiting_confirmation"
            session.timer = None
        self._on_limit_reached(session_id)


def _unique_sources(sources: list[str]) -> tuple[str, ...]:
    if not isinstance(sources, list) or not all(
        isinstance(source, str) for source in sources
    ):
        raise TypeError("Las búsquedas de la sesión deben ser texto.")
    unique: list[str] = []
    seen: set[str] = set()
    for source in sources:
        normalized = " ".join(
            unicodedata.normalize("NFKC", source).split()
        ).strip()
        key = normalized.casefold()
        if normalized and key not in seen:
            unique.append(normalized)
            seen.add(key)
    return tuple(unique)
