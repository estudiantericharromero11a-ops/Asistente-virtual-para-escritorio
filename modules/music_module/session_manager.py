"""Compatibility imports for music session management."""

from modules.music_module.sessions.manager import (
    SESSION_DURATION_SECONDS,
    MusicSessionManager,
    SessionLimitCallback,
)

__all__ = [
    "SESSION_DURATION_SECONDS",
    "MusicSessionManager",
    "SessionLimitCallback",
]
