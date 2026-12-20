"""Pruebas de enriquecimiento y caché de géneros musicales."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.music_module.desktop_player import Track, _track_genre
from modules.music_module.genre_metadata import MusicBrainzGenreResolver
from modules.music_module.library import MusicLibrary
from modules.music_module.music_controller import ThaniaMusicController


class MusicGenreTests(unittest.TestCase):
    def test_track_reads_provider_genre_field_variants(self) -> None:
        self.assertEqual(_track_genre({"genre": "Pop"}), "Pop")
        self.assertEqual(
            _track_genre({"genres": ["Rock", "Alternative rock"]}),
            "Rock, Alternative rock",
        )

    def test_musicbrainz_genres_are_cached_and_reused(self) -> None:
        class FakeResponse:
            def __init__(self, value: dict[str, object]) -> None:
                self._value = value

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, object]:
                return self._value

        with tempfile.TemporaryDirectory() as directory:
            library = MusicLibrary(Path(directory) / "music.sqlite3")
            library.open()
            try:
                resolver = MusicBrainzGenreResolver(library)
                search = FakeResponse(
                    {
                        "artists": [
                            {"id": "queen-id", "name": "Queen", "score": 100}
                        ]
                    }
                )
                details = FakeResponse(
                    {
                        "genres": [
                            {"name": "rock", "count": 45},
                            {"name": "glam rock", "count": 26},
                            {"name": "hard rock", "count": 23},
                            {"name": "pop", "count": 2},
                        ]
                    }
                )
                with (
                    patch(
                        "modules.music_module.genre_metadata.requests.get",
                        side_effect=[search, details],
                    ) as get,
                    patch("modules.music_module.genre_metadata.time.sleep"),
                    patch(
                        "modules.music_module.genre_metadata._LAST_REQUEST_AT",
                        0.0,
                    ),
                ):
                    self.assertEqual(
                        resolver("Queen"),
                        "rock, glam rock, hard rock",
                    )
                    self.assertEqual(
                        resolver("QUEEN"),
                        "rock, glam rock, hard rock",
                    )
                    self.assertEqual(get.call_count, 2)
                self.assertEqual(
                    library.cached_artist_genres("Queen"),
                    "rock, glam rock, hard rock",
                )
            finally:
                library.close()

    def test_musicbrainz_artist_must_match_exactly(self) -> None:
        class FakeResponse:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, object]:
                return {
                    "artists": [
                        {"id": "queen-id", "name": "Queen", "score": 100}
                    ]
                }

        library = MusicLibrary(":memory:")
        library.open()
        try:
            resolver = MusicBrainzGenreResolver(library)
            with (
                patch(
                    "modules.music_module.genre_metadata.requests.get",
                    return_value=FakeResponse(),
                ) as get,
                patch("modules.music_module.genre_metadata.time.sleep"),
                patch(
                    "modules.music_module.genre_metadata._LAST_REQUEST_AT",
                    0.0,
                ),
            ):
                self.assertEqual(resolver("Queen II"), "")
                self.assertEqual(resolver("Queen II"), "")
                get.assert_called_once()
            self.assertEqual(library.cached_artist_genres("Queen II"), "")
        finally:
            library.close()

    def test_musicbrainz_does_not_retry_a_temporary_service_unavailable(self) -> None:
        class FakeResponse:
            def __init__(
                self,
                value: dict[str, object],
                status_code: int = 200,
            ) -> None:
                self._value = value
                self.status_code = status_code
                self.headers: dict[str, str] = {}

            def raise_for_status(self) -> None:
                if self.status_code >= 400:
                    raise RuntimeError("HTTP error")

            def json(self) -> dict[str, object]:
                return self._value

        library = MusicLibrary(":memory:")
        library.open()
        try:
            resolver = MusicBrainzGenreResolver(library)
            responses = [
                FakeResponse(
                    {"artists": [{"id": "queen-id", "name": "Queen"}]}
                ),
                FakeResponse({}, status_code=503),
            ]
            with (
                patch(
                    "modules.music_module.genre_metadata.requests.get",
                    side_effect=responses,
                ) as get,
                patch("modules.music_module.genre_metadata.time.sleep"),
                patch(
                    "modules.music_module.genre_metadata._LAST_REQUEST_AT",
                    0.0,
                ),
            ):
                self.assertEqual(resolver("Queen"), "")
                self.assertEqual(get.call_count, 2)
        finally:
            library.close()

    def test_controller_fills_only_missing_track_genres(self) -> None:
        controller = ThaniaMusicController(
            genre_resolver=lambda artist: f"genre for {artist}",
        )
        track = Track(
            "Song",
            180,
            "https://stream.test/song",
            artist="Artist",
        )
        enriched = controller._enrich_track_genre(track)
        existing = Track(
            "Known song",
            180,
            "https://stream.test/known",
            artist="Artist",
            genre="Known genre",
        )

        self.assertEqual(enriched.genre, "genre for Artist")
        self.assertIs(controller._enrich_track_genre(existing), existing)
