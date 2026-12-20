"""Pruebas del generador local de recomendaciones musicales."""

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from modules.music_module.library import (
    MusicAudioFeatures,
    MusicBlockEntry,
    MusicFavorite,
    MusicPreference,
    PlaybackHistoryEntry,
)
from modules.music_module.recommendations import (
    build_recommendations,
    classify_playback_event,
    score_track_candidate,
)


class MusicRecommendationTests(unittest.TestCase):
    def test_playback_classifier_uses_listened_time_and_ignores_accidental_skip(self) -> None:
        self.assertEqual(
            classify_playback_event("skipped", 10, 100),
            ("early_skip", -1.0),
        )
        self.assertEqual(
            classify_playback_event("skipped", 25, 100),
            ("mid_skip", -0.4),
        )
        self.assertEqual(
            classify_playback_event("skipped", 80, 100),
            ("late_skip", -0.1),
        )
        self.assertEqual(
            classify_playback_event("completed", 89, 100),
            ("ended_after_seek", 0.0),
        )
        self.assertEqual(
            classify_playback_event(
                "completed",
                95,
                100,
                forward_seek_count=1,
            ),
            ("complete_after_forward_seek", -0.1),
        )
        self.assertEqual(
            classify_playback_event(
                "skipped",
                80,
                100,
                forward_seek_count=2,
            ),
            ("late_skip", -1.0),
        )
        self.assertEqual(
            classify_playback_event(
                "skipped",
                2,
                100,
                skip_accidental=True,
            ),
            ("accidental_skip", 0.0),
        )

    def test_affinity_decays_and_returns_an_explainable_normalized_score(self) -> None:
        now = datetime(2026, 1, 31, tzinfo=timezone.utc)
        recent_entry = PlaybackHistoryEntry(
            title="Otra canción",
            artist="Artista A",
            genre="pop",
            duration=100,
            played_seconds=95,
            outcome="completed",
            started_at="2026-01-30T00:00:00+00:00",
        )
        old_entry = PlaybackHistoryEntry(
            title="Otra canción",
            artist="Artista A",
            genre="pop",
            duration=100,
            played_seconds=95,
            outcome="completed",
            started_at="2025-12-01T00:00:00+00:00",
        )

        recent_score, breakdown = score_track_candidate(
            title="Nueva canción",
            artist="Artista A",
            genre="pop",
            history=[recent_entry],
            feedback=[],
            favorites=[],
            preferences=[],
            session_weight=0,
            now=now,
        )
        old_score, _ = score_track_candidate(
            title="Nueva canción",
            artist="Artista A",
            genre="pop",
            history=[old_entry],
            feedback=[],
            favorites=[],
            preferences=[],
            session_weight=0,
            now=now,
        )

        self.assertGreater(recent_score, old_score)
        self.assertEqual(breakdown["final"], recent_score)
        self.assertTrue(
            all(0 <= value <= 100 for value in breakdown.values())
        )

    def test_manual_history_has_more_weight_and_audio_features_affect_score(self) -> None:
        manual = PlaybackHistoryEntry(
            title="Canción preferida",
            artist="Artista A",
            genre="pop",
            duration=180,
            played_seconds=180,
            outcome="completed",
            started_at="2026-01-30T00:00:00+00:00",
            track_key="youtube:preferred",
            playback_origin="manual",
        )
        autoplay = replace(manual, playback_origin="autoplay")
        preferred_features = {
            "youtube:preferred": MusicAudioFeatures(
                "youtube:preferred",
                120,
                0.5,
            ),
            "youtube:similar": MusicAudioFeatures(
                "youtube:similar",
                124,
                0.52,
            ),
            "youtube:different": MusicAudioFeatures(
                "youtube:different",
                220,
                0.95,
            ),
        }
        common = {
            "title": "Candidata",
            "artist": "Artista A",
            "genre": "pop",
            "feedback": [],
            "favorites": [],
            "preferences": [],
            "audio_features": preferred_features,
            "session_weight": 0,
            "now": datetime(2026, 1, 31, tzinfo=timezone.utc),
        }
        manual_score, _ = score_track_candidate(
            **common,
            history=[manual],
        )
        autoplay_score, _ = score_track_candidate(
            **common,
            history=[autoplay],
        )
        similar_score, similar_breakdown = score_track_candidate(
            **common,
            history=[manual],
            track_key="youtube:similar",
            view_count=1_000_000,
        )
        different_score, _ = score_track_candidate(
            **common,
            history=[manual],
            track_key="youtube:different",
            view_count=1,
        )

        self.assertGreater(manual_score, autoplay_score)
        self.assertGreater(similar_score, different_score)
        self.assertGreater(
            similar_breakdown["popularity"],
            0,
        )

    def test_audio_features_rank_local_artist_recommendations(self) -> None:
        history = [
            PlaybackHistoryEntry(
                title="Preferida",
                artist="Referencia",
                genre="pop",
                duration=180,
                played_seconds=180,
                outcome="completed",
                started_at="2026-01-30T00:00:00+00:00",
                track_key="youtube:reference",
            ),
            PlaybackHistoryEntry(
                title="Candidata similar",
                artist="Artista A",
                genre="pop",
                duration=180,
                played_seconds=180,
                outcome="completed",
                started_at="2026-01-30T00:00:00+00:00",
                track_key="youtube:similar",
            ),
            PlaybackHistoryEntry(
                title="Candidata distinta",
                artist="Artista B",
                genre="rock",
                duration=180,
                played_seconds=180,
                outcome="completed",
                started_at="2026-01-30T00:00:00+00:00",
                track_key="youtube:different",
            ),
        ]
        audio_features = {
            "youtube:reference": MusicAudioFeatures(
                "youtube:reference",
                120,
                0.5,
            ),
            "youtube:similar": MusicAudioFeatures(
                "youtube:similar",
                124,
                0.52,
            ),
            "youtube:different": MusicAudioFeatures(
                "youtube:different",
                220,
                0.95,
            ),
        }

        recommendations = build_recommendations(
            [
                MusicPreference("artist", "Artista A"),
                MusicPreference("artist", "Artista B"),
            ],
            [],
            history,
            audio_features=audio_features,
            session_weight=0,
        )
        by_command = {
            item.command: item for item in recommendations
        }

        similar_breakdown = by_command["/artist Artista A"].score_breakdown
        different_breakdown = by_command["/artist Artista B"].score_breakdown
        self.assertIn("audio_similarity", similar_breakdown)
        self.assertGreater(
            similar_breakdown["audio_similarity"],
            different_breakdown["audio_similarity"],
        )
        self.assertGreater(
            by_command["/artist Artista A"].score,
            by_command["/artist Artista B"].score,
        )

    def test_explicit_preferences_and_favorites_rank_above_history(self) -> None:
        recommendations = build_recommendations(
            [
                MusicPreference("artist", "Björk"),
                MusicPreference("genre", "jazz"),
            ],
            [
                MusicFavorite(
                    title="Jóga",
                    artist="Björk",
                    genre="art pop",
                    source="Jóga",
                )
            ],
            [
                PlaybackHistoryEntry(
                    title="Creep",
                    artist="Radiohead",
                    genre="rock",
                    duration=230,
                    played_seconds=230,
                    outcome="completed",
                    started_at="2026-01-01",
                )
            ],
        )

        self.assertEqual(
            [item.command for item in recommendations[:3]],
            ["/artist Björk", "/play jazz", "/artist Radiohead"],
        )
        self.assertIn("artista preferido", recommendations[0].reason)
        self.assertIn("favoritos", recommendations[0].reason)
        self.assertTrue(0 <= recommendations[0].score <= 100)
        self.assertIn("artist_affinity", recommendations[0].score_breakdown)

    def test_skipped_tracks_reduce_artist_recommendation_rank(self) -> None:
        history = [
            PlaybackHistoryEntry(
                title=f"Canción de {artist}",
                artist=artist,
                genre="pop",
                duration=180,
                played_seconds=180 if outcome == "completed" else 10,
                outcome=outcome,
                started_at="2026-01-01",
            )
            for artist, outcome in (
                ("Artista A", "completed"),
                ("Artista A", "skipped"),
                ("Artista A", "skipped"),
                ("Artista B", "completed"),
            )
        ]

        recommendations = build_recommendations([], [], history)

        self.assertEqual(recommendations[0].command, "/artist Artista B")
        self.assertIn("/artist Artista A", [item.command for item in recommendations])

    def test_cold_start_returns_no_unsubstantiated_suggestions(self) -> None:
        self.assertEqual(build_recommendations([], [], []), [])

    def test_limit_is_bounded(self) -> None:
        with self.assertRaisesRegex(ValueError, "entre 1 y 10"):
            build_recommendations([], [], [], limit=0)

    def test_blocked_artist_is_removed_from_recommendations(self) -> None:
        recommendations = build_recommendations(
            [MusicPreference("artist", "Björk")],
            [],
            [],
            blocks=[
                MusicBlockEntry(
                    entity_type="artist",
                    value="Björk",
                    scope="permanent",
                    expires_at=None,
                    created_at="2026-01-01",
                    phrase="no pongas más a Björk",
                    intensity="strong",
                )
            ],
        )
        self.assertEqual(recommendations, [])


if __name__ == "__main__":
    unittest.main()
