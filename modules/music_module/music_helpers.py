"""Compatibility imports for music controller helpers."""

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

__all__ = [
    "_artist_history_key",
    "_find_music_profile",
    "_format_history",
    "_format_music_preferences",
    "_format_playlist_import_error",
    "_is_broad_music_query",
    "_is_explicit_media_url",
    "_is_media_url",
    "_is_playlist_playback_source",
    "_music_track_matches",
    "_normalize_music_text",
    "_rank_single_track_candidates",
    "_validate_youtube_playlist_url",
]
