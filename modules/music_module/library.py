"""Compatibilidad de imports para el repositorio musical."""

from modules.music_module.storage.library import (
    MUSIC_HISTORY_LIMIT,
    PLAYBACK_ORIGINS,
    MusicAudioFeatures,
    MusicBlockEntry,
    MusicFavorite,
    MusicFeedbackEntry,
    MusicLibrary,
    MusicPreference,
    MusicProfile,
    PlaybackHistoryEntry,
    PlaylistEntry,
    music_track_key,
    music_track_signature,
)

__all__ = [
    "MUSIC_HISTORY_LIMIT",
    "PLAYBACK_ORIGINS",
    "MusicAudioFeatures",
    "MusicBlockEntry",
    "MusicFavorite",
    "MusicFeedbackEntry",
    "MusicLibrary",
    "MusicPreference",
    "MusicProfile",
    "PlaybackHistoryEntry",
    "PlaylistEntry",
    "music_track_key",
    "music_track_signature",
]
