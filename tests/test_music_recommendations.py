"""Pruebas del generador local de recomendaciones musicales."""

import unittest

from modules.music_module.library import (
    MusicBlockEntry,
    MusicFavorite,
    MusicPreference,
    PlaybackHistoryEntry,
)
from modules.music_module.recommendations import build_recommendations


class MusicRecommendationTests(unittest.TestCase):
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
