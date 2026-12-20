"""Compatibility imports for audio analysis."""

from modules.music_module.analysis.audio_features import (
    _convert_audio_to_wav,
    _extract_audio_features,
    analyze_track_audio,
)

__all__ = [
    "_convert_audio_to_wav",
    "_extract_audio_features",
    "analyze_track_audio",
]
