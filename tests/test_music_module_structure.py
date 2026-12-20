"""Pruebas de compatibilidad para la estructura del módulo musical."""

import unittest

from modules.music_module import (
    audio_features as legacy_audio_features,
    music_helpers as legacy_music_helpers,
    music_metrics as legacy_music_metrics,
    recommendations as legacy_recommendations,
    session_manager as legacy_session_manager,
)
from modules.music_module.analysis import (
    audio_features,
    music_metrics,
    recommendations,
)
from modules.music_module.controller_support import helpers
from modules.music_module.sessions import manager


class MusicModuleStructureTests(unittest.TestCase):
    def test_legacy_modules_reexport_organized_implementations(self) -> None:
        compatibility_pairs = (
            (legacy_audio_features.analyze_track_audio, audio_features.analyze_track_audio),
            (
                legacy_audio_features._convert_audio_to_wav,
                audio_features._convert_audio_to_wav,
            ),
            (
                legacy_audio_features._extract_audio_features,
                audio_features._extract_audio_features,
            ),
            (legacy_music_metrics.ListeningMetrics, music_metrics.ListeningMetrics),
            (
                legacy_music_metrics.calculate_listening_metrics,
                music_metrics.calculate_listening_metrics,
            ),
            (
                legacy_recommendations.MusicRecommendation,
                recommendations.MusicRecommendation,
            ),
            (
                legacy_recommendations.build_recommendations,
                recommendations.build_recommendations,
            ),
            (
                legacy_recommendations.classify_playback_event,
                recommendations.classify_playback_event,
            ),
            (
                legacy_recommendations.score_track_candidate,
                recommendations.score_track_candidate,
            ),
            (legacy_session_manager.MusicSessionManager, manager.MusicSessionManager),
            (legacy_music_helpers._normalize_music_text, helpers._normalize_music_text),
        )

        for legacy, organized in compatibility_pairs:
            with self.subTest(legacy=legacy):
                self.assertIs(legacy, organized)


if __name__ == "__main__":
    unittest.main()
