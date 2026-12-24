"""Tipos para los comandos rápidos de música."""

from dataclasses import dataclass
from typing import Literal

MusicCommandAction = Literal[
    "play",
    "play_personalized",
    "player_show",
    "player_hide",
    "queue_close",
    "queue_open",
    "unsupported",
    "settings_help",
    "play_artist",
    "queue",
    "queue_list",
    "queue_move",
    "queue_remove",
    "queue_move_title",
    "queue_remove_title",
    "queue_clear",
    "play_next",
    "track_feedback",
    "skip",
    "previous",
    "replay",
    "repeat",
    "shuffle",
    "pause",
    "resume",
    "stop",
    "volume_up",
    "volume_down",
    "volume",
    "playlist_create",
    "playlist_delete",
    "playlist_list",
    "playlist_rename",
    "playlist_show",
    "playlist_add",
    "playlist_remove",
    "playlist_play",
    "playlist_import",
    "remember_preference",
    "remove_preference",
    "list_preferences",
    "music_block",
    "music_unblock",
    "profile_list",
    "blocked_list",
    "profile_favorites",
    "profile_create",
    "profile_use",
    "profile_delete",
    "profile_current",
    "favorite_toggle",
    "favorite_list",
    "favorite_remove",
    "history_list",
    "history_clear",
    "listening_metrics",
    "recommendations_list",
    "recommendations_toggle",
    "feedback_reply",
    "confirmation_reply",
    "session_start",
    "session_continue",
    "session_stop",
    "session_status",
    "taste_adjust",
]


@dataclass(frozen=True)
class MusicTasteAdjustment:
    action: Literal[
        "remove",
        "block",
        "block_many",
        "remove_favorite",
        "unblock",
        "undo",
        "pause",
        "clarify",
        "confirm_scope",
        "restore",
    ]
    entity_type: Literal["song", "artist", "genre", ""]
    reference: Literal[
        "current",
        "next",
        "previous",
        "position",
        "name",
        "",
    ] = ""
    value: str = ""
    position: int | None = None
    scope: Literal["queue", "session", "temporary", "permanent", ""] = ""
    duration_hours: int | None = None
    intensity: Literal["soft", "medium", "strong", ""] = ""
    ask_scope: bool = False
    phrase: str = ""
    targets: list[dict[str, str]] | None = None


@dataclass(frozen=True)
class MusicCommand:
    action: MusicCommandAction
    argument: str = ""
    name: str = ""
    mode: str = ""
    taste: MusicTasteAdjustment | None = None
