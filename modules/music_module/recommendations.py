"""Compatibility imports for music recommendations."""

from modules.music_module.analysis.recommendations import (
    MusicRecommendation,
    build_recommendations,
    classify_playback_event,
    score_track_candidate,
)

__all__ = [
    "MusicRecommendation",
    "build_recommendations",
    "classify_playback_event",
    "score_track_candidate",
]
