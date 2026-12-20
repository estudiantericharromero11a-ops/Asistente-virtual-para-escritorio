"""Pruebas de persistencia local de playlists musicales."""

import tempfile
import unittest
from pathlib import Path
import sqlite3

from modules.music_module.library import (
    MUSIC_HISTORY_LIMIT,
    MusicLibrary,
    music_track_key,
    music_track_signature,
)
from modules.music_module.music_settings import MusicBehaviorSettings
from modules.music_module.storage.library import MusicLibrary as StoredMusicLibrary
from modules.music_module.storage.settings import (
    MusicBehaviorSettings as StoredMusicBehaviorSettings,
)


class MusicLibraryTests(unittest.TestCase):
    def test_legacy_storage_imports_reexport_the_organized_implementations(
        self,
    ) -> None:
        self.assertIs(MusicLibrary, StoredMusicLibrary)
        self.assertIs(MusicBehaviorSettings, StoredMusicBehaviorSettings)

    def test_behavior_settings_are_validated_and_persisted(self) -> None:
        settings = MusicBehaviorSettings.from_mapping(
            {
                **MusicBehaviorSettings().to_dict(),
                "mix_length": 12,
                "profile_percent": 60,
                "discovery_percent": 25,
                "surprise_percent": 15,
                "affinity_half_life_days": 14,
                "session_affinity_limit": 8,
                "session_affinity_weight": 40,
                "region": "  Colombia  ",
            }
        )
        self.assertEqual(settings.region, "Colombia")
        self.assertEqual(settings.mix_length, 12)
        self.assertEqual(settings.affinity_half_life_days, 14)
        self.assertEqual(settings.session_affinity_weight, 40)

        with self.assertRaisesRegex(ValueError, "sumar 100"):
            MusicBehaviorSettings.from_mapping(
                {
                    **settings.to_dict(),
                    "surprise_percent": 14,
                }
            )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.sqlite3"
            library = MusicLibrary(path)
            library.open()
            library.save_behavior_settings(settings)
            library.close()

            reopened = MusicLibrary(path)
            reopened.open()
            try:
                self.assertEqual(reopened.load_behavior_settings(), settings)
            finally:
                reopened.close()

    def test_persistent_history_retains_latest_5000_tracks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.sqlite3"
            library = MusicLibrary(path)
            library.open()
            connection = library._require_connection()
            profile_id = library.active_profile().id
            connection.executemany(
                """
                INSERT INTO music_history
                    (profile_id, track_key, title, artist, genre, source,
                     duration, played_seconds, outcome, started_at,
                     playback_origin)
                VALUES (?, ?, ?, '', '', '', 120, 120, 'completed', ?, 'manual')
                """,
                [
                    (
                        profile_id,
                        f"youtube:track-{index}",
                        f"Track {index}",
                        f"2026-01-01T00:{index // 60:02}:{index % 60:02}+00:00",
                    )
                    for index in range(MUSIC_HISTORY_LIMIT)
                ],
            )
            connection.commit()
            try:
                library.record_playback_event(
                    event="started",
                    track_key="youtube:new-track",
                    title="New track",
                    duration=120,
                )
                count = connection.execute(
                    "SELECT COUNT(*) FROM music_history"
                ).fetchone()[0]
                history = library.list_history(MUSIC_HISTORY_LIMIT)
                self.assertEqual(count, MUSIC_HISTORY_LIMIT)
                self.assertEqual(len(history), MUSIC_HISTORY_LIMIT)
                self.assertEqual(history[0].title, "New track")
                self.assertEqual(history[-1].title, "Track 1")
            finally:
                library.close()

    def test_clear_history_preserves_favorites_and_feedback(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            track_key = "youtube:clearable"
            library.toggle_favorite(
                track_key=track_key,
                title="Canción guardada",
                artist="Artista",
                genre="pop",
                source="Canción guardada",
            )
            library.record_feedback(
                track_key=track_key,
                title="Canción guardada",
                artist="Artista",
                genre="pop",
                response="like",
                context="",
            )
            library.record_playback_event(
                event="started",
                track_key=track_key,
                title="Canción guardada",
                duration=120,
            )
            library.record_seek_event(
                track_key=track_key,
                from_seconds=10,
                to_seconds=20,
            )
            profile_id = library.active_profile().id
            self.assertTrue(
                library.record_audio_features(
                    profile_id=profile_id,
                    track_key=track_key,
                    tempo_bpm=120,
                    energy=0.5,
                )
            )

            deleted = library.clear_history()

            self.assertEqual(deleted, 1)
            self.assertEqual(library.list_history(), [])
            self.assertEqual(len(library.list_audio_features()), 0)
            self.assertEqual(len(library.list_favorites()), 1)
            self.assertEqual(len(library.list_feedback()), 1)
            self.assertFalse(
                library.record_audio_features(
                    profile_id=profile_id,
                    track_key=track_key,
                    tempo_bpm=120,
                    energy=0.5,
                )
            )
        finally:
            library.close()

    def test_existing_database_migrates_playback_event_columns(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute(
                """
                CREATE TABLE music_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER NOT NULL,
                    track_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    genre TEXT NOT NULL,
                    source TEXT NOT NULL,
                    duration REAL NOT NULL,
                    played_seconds REAL NOT NULL,
                    outcome TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                )
                """
            )
            connection.commit()
            connection.close()

            library = MusicLibrary(path)
            library.open()
            try:
                history_columns = {
                    row[1]
                    for row in library._require_connection().execute(
                        "PRAGMA table_info(music_history)"
                    )
                }
                seek_columns = {
                    row[1]
                    for row in library._require_connection().execute(
                        "PRAGMA table_info(music_playback_seeks)"
                    )
                }
                self.assertIn("skip_accidental", history_columns)
                self.assertIn("playback_origin", history_columns)
                self.assertIn("playback_id", seek_columns)
            finally:
                library.close()

    def test_playback_origin_is_persisted_with_history(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.record_playback_event(
                event="started",
                track_key="youtube:playlist-song",
                title="Canción de playlist",
                playback_origin="playlist",
                duration=120,
            )
            library.record_playback_event(
                event="completed",
                track_key="youtube:playlist-song",
                title="Canción de playlist",
                duration=120,
                played_seconds=120,
            )

            history = library.list_history()
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0].playback_origin, "playlist")
        finally:
            library.close()

    def test_recent_track_keys_are_scoped_to_the_active_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            track_key = music_track_key("abc123", "Canción", "Artista")
            library.record_playback_event(
                event="started",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
            )
            library.record_playback_event(
                event="completed",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
                played_seconds=120,
            )

            self.assertEqual(library.recent_track_keys(), {track_key})
            self.assertEqual(
                library.recent_track_signatures(),
                {music_track_signature("Canción", "Artista")},
            )
            library.create_profile("Ana")
            library.select_profile("Ana")
            self.assertEqual(library.recent_track_keys(), set())
            self.assertEqual(library.recent_track_signatures(), set())
        finally:
            library.close()

    def test_track_signatures_ignore_recording_and_video_metadata(self) -> None:
        canonical = music_track_signature(
            "Devuélveme a mi chica",
            "Hombres G",
        )

        self.assertEqual(
            music_track_signature(
                "Devuélveme a mi chica (Tocata) 1985",
                "Hombres G",
            ),
            canonical,
        )
        self.assertEqual(
            music_track_signature(
                "Devuélveme a mi chica (Official Video)",
                "Hombres G",
            ),
            canonical,
        )
        self.assertNotEqual(
            music_track_signature("Devuélveme a mi chica", "Other Artist"),
            canonical,
        )

    def test_seek_events_and_accidental_skips_are_persisted(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            track_key = "youtube:accidental"
            library.record_playback_event(
                event="started",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
            )
            library.record_seek_event(
                track_key=track_key,
                from_seconds=12,
                to_seconds=56,
            )
            library.record_seek_event(
                track_key=track_key,
                from_seconds=56,
                to_seconds=20,
            )
            library.record_playback_event(
                event="skipped",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
                played_seconds=2,
            )
            library.record_feedback(
                track_key=track_key,
                title="Canción",
                artist="Artista",
                response="skip",
            )

            self.assertTrue(library.mark_latest_skip_accidental(track_key))
            history = library.list_history()
            self.assertTrue(history[0].skip_accidental)
            self.assertEqual(history[0].forward_seek_count, 1)
            self.assertEqual(history[0].backward_seek_count, 1)
            self.assertEqual(library.list_feedback(), [])
            library.record_playback_event(
                event="started",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
            )
            replayed_history = library.list_history()
            self.assertEqual(replayed_history[0].forward_seek_count, 0)
            self.assertEqual(replayed_history[1].forward_seek_count, 1)
            seek = library._require_connection().execute(
                """
                SELECT from_seconds, to_seconds
                FROM music_playback_seeks
                WHERE profile_id = ?
                """,
                (library.active_profile().id,),
            ).fetchone()
            self.assertEqual(seek, (12.0, 56.0))
        finally:
            library.close()

    def test_feedback_is_persisted_and_scoped_to_the_active_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.record_feedback(
                track_key="youtube:rejected",
                title="Canción rechazada",
                artist="Artista",
                genre="Salsa",
                response="dislike",
                context="para estudiar",
            )
            library.record_feedback(
                track_key="youtube:liked",
                title="Canción favorita",
                artist="Otra artista",
                response="like",
            )

            self.assertEqual(
                library.disliked_track_keys(),
                {"youtube:rejected"},
            )
            entries = library.list_feedback()
            self.assertEqual(entries[0].response, "like")
            self.assertEqual(entries[1].context, "para estudiar")

            library.create_profile("Ana")
            library.select_profile("Ana")
            self.assertEqual(library.list_feedback(), [])
            self.assertEqual(library.disliked_track_keys(), set())
        finally:
            library.close()

    def test_playback_session_is_persisted_and_scoped_to_the_active_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            original_profile = library.active_profile().name
            snapshot = {
                "saved_at": "2026-01-01T12:00:00+00:00",
                "current_track": {"title": "Canción"},
                "position_seconds": 42.5,
                "queued_tracks": [{"title": "Siguiente"}],
            }
            library.save_playback_session(snapshot)
            self.assertEqual(library.load_playback_session(), snapshot)

            profile = library.create_profile("Ana")
            library.select_profile(profile.name)
            self.assertIsNone(library.load_playback_session())

            library.save_playback_session({"saved_at": "now"})
            library.select_profile(original_profile)
            self.assertEqual(library.load_playback_session(), snapshot)
            library.clear_playback_session()
            self.assertIsNone(library.load_playback_session())
        finally:
            library.close()

    def test_playlists_and_entries_persist_between_connections(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.sqlite3"
            library = MusicLibrary(path)
            library.open()
            library.create_playlist("Favoritos")
            library.add_entry(
                "Favoritos",
                "Soda Stereo - De música ligera",
            )
            library.close()

            reopened = MusicLibrary(path)
            reopened.open()
            try:
                self.assertEqual(
                    reopened.list_playlists(),
                    [("Favoritos", 1)],
                )
                self.assertEqual(
                    reopened.get_entries("favoritos")[0].source,
                    "Soda Stereo - De música ligera",
                )
            finally:
                reopened.close()

    def test_import_playlist_is_atomic_and_scoped_to_active_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            profile = library.create_profile("Ana")
            library.select_profile(profile.name)

            imported = library.import_playlist(
                "Favoritas de YouTube",
                [
                    ("Primera", "https://www.youtube.com/watch?v=first"),
                    ("Segunda", "https://www.youtube.com/watch?v=second"),
                ],
            )

            self.assertEqual(imported, 2)
            self.assertEqual(
                library.list_playlists(),
                [("Favoritas de YouTube", 2)],
            )
            self.assertEqual(
                [entry.source for entry in library.get_entries("Favoritas de YouTube")],
                [
                    "https://www.youtube.com/watch?v=first",
                    "https://www.youtube.com/watch?v=second",
                ],
            )
            with self.assertRaisesRegex(ValueError, "Ya existe"):
                library.import_playlist("Favoritas de YouTube", [("Otra", "Otra")])
            self.assertEqual(
                [entry.title for entry in library.get_entries("Favoritas de YouTube")],
                ["Primera", "Segunda"],
            )

            library.select_profile("Predeterminado")
            self.assertEqual(library.list_playlists(), [])
        finally:
            library.close()

    def test_imported_favorites_are_profile_scoped_and_idempotent(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            profile = library.create_profile("Richar")
            library.select_profile(profile.name)
            entries = [
                (
                    "source:track-1",
                    "Canción uno",
                    "Artista",
                    "Pop",
                    "https://www.youtube.com/watch?v=track-1",
                ),
                (
                    "source:track-2",
                    "Canción dos",
                    "Artista",
                    "Pop",
                    "https://www.youtube.com/watch?v=track-2",
                ),
            ]

            self.assertEqual(library.add_favorites(entries), 2)
            self.assertEqual(library.add_favorites(entries), 0)
            self.assertEqual(
                [favorite.title for favorite in library.list_favorites()],
                ["Canción dos", "Canción uno"],
            )

            library.select_profile("Predeterminado")
            self.assertEqual(library.list_favorites(), [])
            self.assertEqual(
                [favorite.title for favorite in library.list_favorites(
                    profile_id=profile.id
                )],
                ["Canción dos", "Canción uno"],
            )
        finally:
            library.close()

    def test_taste_blocks_expire_by_scope_and_can_be_undone(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            profile = library.create_profile("Richar")
            library.select_profile(profile.name)

            artist_block = library.add_music_block(
                entity_type="artist",
                value="Carlos Vives",
                scope="permanent",
                duration_hours=None,
                phrase="no pongas más a Carlos Vives",
                intensity="strong",
            )
            feedback_id = library.record_feedback(
                track_key="youtube:la-bicicleta",
                title="La bicicleta",
                artist="Shakira feat. Carlos Vives",
                genre="Pop",
                response="dislike",
                context="odio esa canción",
            )
            self.assertIsNone(artist_block.expires_at)
            self.assertIsNotNone(
                library.matching_music_block(
                    title="La bicicleta",
                    artist="Shakira feat. Carlos Vives",
                    genre="Pop",
                )
            )
            library.attach_block_removed_tracks(
                entity_type="artist",
                value="Carlos Vives",
                tracks=[
                    {
                        "title": "La bicicleta",
                        "artist": "Shakira feat. Carlos Vives",
                        "source_url": "https://music.test/la-bicicleta",
                    }
                ],
                feedback_ids=[feedback_id],
            )
            undone = library.undo_last_taste_adjustment()
            self.assertIsNotNone(undone)
            self.assertEqual(undone["action"], "block")
            self.assertEqual(
                undone["details"]["removed_tracks"],
                [
                    {
                        "title": "La bicicleta",
                        "artist": "Shakira feat. Carlos Vives",
                        "source_url": "https://music.test/la-bicicleta",
                    }
                ],
            )
            self.assertIsNone(
                library.matching_music_block(
                    title="La bicicleta",
                    artist="Carlos Vives",
                    genre="Pop",
                )
            )
            self.assertEqual(library.list_feedback(5), [])

            temporary = library.add_music_block(
                entity_type="genre",
                value="Reguetón",
                scope="temporary",
                duration_hours=24,
                phrase="hoy no quiero reguetón",
                intensity="medium",
            )
            self.assertIsNotNone(temporary.expires_at)
            self.assertIsNotNone(
                library.matching_music_block(
                    title="Tusa",
                    artist="Karol G",
                    genre="Reguetón",
                )
            )
            library.clear_session_music_blocks()
            self.assertEqual(len(library.list_music_blocks()), 1)

            library.add_music_block(
                entity_type="song",
                value="Tusa",
                scope="session",
                duration_hours=None,
                phrase="quita esta canción",
                intensity="soft",
            )
            self.assertEqual(library.clear_session_music_blocks(), 1)
            self.assertEqual(len(library.list_music_blocks()), 1)
        finally:
            library.close()

    def test_artist_block_matches_title_prefix_without_metadata(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.add_music_block(
                entity_type="artist",
                value="Quarks",
                scope="permanent",
                duration_hours=None,
                phrase="no me recomiendes Quarks",
                intensity="strong",
            )

            self.assertIsNotNone(
                library.matching_music_block(
                    title="Quarks - Canción bloqueada",
                    artist="",
                    genre="",
                )
            )
            self.assertIsNone(
                library.matching_music_block(
                    title="Una canción que menciona Quarks",
                    artist="Otro artista",
                    genre="",
                )
            )
        finally:
            library.close()

    def test_blocks_match_featured_artist_and_genre_variants(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.add_music_block(
                entity_type="artist",
                value="Bad Bunny",
                scope="permanent",
                duration_hours=None,
                phrase="no me recomiendes Bad Bunny",
                intensity="strong",
            )
            library.add_music_block(
                entity_type="genre",
                value="de trap",
                scope="permanent",
                duration_hours=None,
                phrase="no me recomiendes trap",
                intensity="strong",
            )
            library.add_music_block(
                entity_type="genre",
                value="corridos de México",
                scope="permanent",
                duration_hours=None,
                phrase="no me gustan los corridos de México",
                intensity="strong",
            )

            self.assertIsNotNone(
                library.matching_music_block(
                    title="Becky G, Bad Bunny - Mayores (Official Video)",
                    artist="Becky G",
                    genre="",
                )
            )
            self.assertIsNotNone(
                library.matching_music_block(
                    title="Canción",
                    artist="",
                    genre="Latin Trap, Urbano",
                )
            )
            self.assertIsNotNone(
                library.matching_music_block(
                    title="Canción mexicana",
                    artist="",
                    genre="Corridos de México",
                )
            )
            self.assertIsNotNone(
                library.matching_music_query("trap canciones populares")
            )
            self.assertIsNotNone(
                library.matching_music_query(
                    "canciones populares de corridos de México"
                )
            )
            self.assertIsNotNone(
                library.matching_music_query(
                    "Becky G, Bad Bunny - Mayores"
                )
            )
        finally:
            library.close()

    def test_removed_favorite_can_be_restored_by_undo(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.toggle_favorite(
                track_key="youtube:tusa",
                title="Tusa",
                artist="Karol G",
                genre="Reguetón",
                source="https://youtube.com/watch?v=tusa",
            )
            self.assertEqual(library.remove_favorite("Tusa"), "Tusa")
            self.assertEqual(library.list_favorites(), [])

            adjustment = library.undo_last_taste_adjustment()

            self.assertEqual(adjustment["action"], "remove_favorite")
            self.assertEqual(
                [favorite.title for favorite in library.list_favorites()],
                ["Tusa"],
            )
        finally:
            library.close()

    def test_selected_favorite_can_be_removed_by_title_and_artist(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.toggle_favorite(
                track_key="youtube:shared-title-one",
                title="Shared title",
                artist="Artist One",
                genre="Pop",
                source="https://music.test/one",
            )
            library.toggle_favorite(
                track_key="youtube:shared-title-two",
                title="Shared title",
                artist="Artist Two",
                genre="Pop",
                source="https://music.test/two",
            )

            with self.assertRaisesRegex(ValueError, "varias canciones"):
                library.remove_favorite("Shared title")

            self.assertEqual(
                library.remove_favorite("Shared title — Artist One"),
                "Shared title",
            )
            self.assertEqual(
                [favorite.artist for favorite in library.list_favorites()],
                ["Artist Two"],
            )
        finally:
            library.close()

    def test_undoing_queue_removal_also_reverts_its_weak_feedback(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            feedback_id = library.record_feedback(
                track_key="youtube:soft-remove",
                title="Canción omitida",
                artist="Artista",
                response="skip",
                context="quita esta",
            )
            library.record_taste_adjustment(
                action="remove_queue",
                entity_type="song",
                value="Canción omitida",
                scope="queue",
                phrase="quita esta",
                details={
                    "tracks": [{"title": "Canción omitida"}],
                    "feedback_ids": [feedback_id],
                },
            )
            self.assertEqual(library.list_feedback(5)[0].response, "skip")

            undone = library.undo_last_taste_adjustment()

            self.assertEqual(undone["action"], "remove_queue")
            self.assertEqual(library.list_feedback(5), [])
            self.assertEqual(
                undone["details"]["tracks"],
                [{"title": "Canción omitida"}],
            )
        finally:
            library.close()

    def test_remove_requires_an_unambiguous_match(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.create_playlist("Favoritos")
            library.add_entry("Favoritos", "Yellow", title="Yellow")
            library.add_entry("Favoritos", "Yellow Submarine", title="Yellow Submarine")

            with self.assertRaisesRegex(ValueError, "varias coincidencias"):
                library.remove_entry("Favoritos", "Yell")

            self.assertEqual(
                library.remove_entry("Favoritos", "Yellow Submarine"),
                "Yellow Submarine",
            )
            self.assertEqual(
                [entry.title for entry in library.get_entries("Favoritos")],
                ["Yellow"],
            )
        finally:
            library.close()

    def test_delete_playlist_removes_only_the_active_profiles_playlist(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.create_playlist("Música")
            library.add_entry("Música", "Yellow")
            library.add_entry("Música", "Creep")
            profile = library.create_profile("Ana")
            library.select_profile(profile.name)
            library.create_playlist("Música")
            library.add_entry("Música", "Otra canción")

            self.assertEqual(library.delete_playlist("música"), 1)
            self.assertEqual(library.list_playlists(), [])

            library.select_profile("Predeterminado")
            self.assertEqual(library.list_playlists(), [("Música", 2)])
            with self.assertRaisesRegex(LookupError, "No existe"):
                library.delete_playlist("Desconocida")
        finally:
            library.close()

    def test_rename_playlist_preserves_songs_and_rejects_duplicate_names(
        self,
    ) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.create_playlist("Música")
            library.add_entry("Música", "Yellow")
            library.create_playlist("Favoritas")

            self.assertEqual(
                library.rename_playlist("Música", "Rock favorito"),
                1,
            )
            self.assertEqual(
                library.list_playlists(),
                [("Favoritas", 0), ("Rock favorito", 1)],
            )
            self.assertEqual(
                library.get_entries("Rock favorito")[0].title,
                "Yellow",
            )
            with self.assertRaisesRegex(ValueError, "Ya existe"):
                library.rename_playlist("Rock favorito", "Favoritas")
            with self.assertRaisesRegex(LookupError, "No existe"):
                library.rename_playlist("Desconocida", "Nueva")
        finally:
            library.close()

    def test_duplicate_playlist_and_missing_playlist_are_reported(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.create_playlist("Favoritos")
            with self.assertRaisesRegex(ValueError, "Ya existe"):
                library.create_playlist("favoritos")
            with self.assertRaisesRegex(LookupError, "No existe"):
                library.add_entry("Desconocida", "Yellow")
        finally:
            library.close()

    def test_existing_playlists_migrate_to_default_profile(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.sqlite3"
            connection = sqlite3.connect(path)
            connection.executescript(
                """
                CREATE TABLE music_playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE music_playlist_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    playlist_id INTEGER NOT NULL REFERENCES music_playlists(id),
                    title TEXT NOT NULL,
                    source TEXT NOT NULL,
                    added_at TEXT NOT NULL
                );
                INSERT INTO music_playlists (id, name, created_at)
                VALUES (1, 'Legadas', '2025-01-01T00:00:00+00:00');
                INSERT INTO music_playlist_entries
                    (id, playlist_id, title, source, added_at)
                VALUES (1, 1, 'Canción', 'búsqueda', '2025-01-01T00:00:00+00:00');
                """
            )
            connection.close()

            library = MusicLibrary(path)
            library.open()
            try:
                self.assertEqual(library.active_profile().name, "Predeterminado")
                self.assertEqual(library.list_playlists(), [("Legadas", 1)])
                self.assertEqual(library.get_entries("Legadas")[0].source, "búsqueda")
            finally:
                library.close()

    def test_profile_data_is_isolated_and_active_profile_persists(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.sqlite3"
            library = MusicLibrary(path)
            library.open()
            library.create_playlist("Favoritos")
            library.add_entry("Favoritos", "Yellow")
            library.set_preference("genre", "jazz")
            library.set_recommendations_enabled(False)
            profile = library.create_profile("Ana")
            library.select_profile(profile.name)

            self.assertEqual(library.list_playlists(), [])
            self.assertEqual(library.list_preferences(), [])
            self.assertTrue(library.recommendations_enabled())
            self.assertTrue(
                library.toggle_favorite(
                    track_key="youtube:abc",
                    title="Yellow",
                    artist="Coldplay",
                    source="Yellow Coldplay",
                )
            )
            library.close()

            reopened = MusicLibrary(path)
            reopened.open()
            try:
                self.assertEqual(reopened.active_profile().name, "Ana")
                self.assertTrue(reopened.recommendations_enabled())
                self.assertEqual(len(reopened.list_favorites()), 1)
                reopened.select_profile("Predeterminado")
                self.assertFalse(reopened.recommendations_enabled())
                self.assertEqual(reopened.list_playlists(), [("Favoritos", 1)])
                self.assertEqual(
                    [(item.category, item.value) for item in reopened.list_preferences()],
                    [("genre", "jazz")],
                )
                self.assertEqual(reopened.list_favorites(), [])
            finally:
                reopened.close()

    def test_deleting_profile_removes_all_profile_data_and_selects_fallback(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            profile = library.create_profile("Ana")
            library.select_profile(profile.name)
            library.set_preference("genre", "jazz")
            library.set_recommendations_enabled(False)
            library.toggle_favorite(
                track_key="youtube:abc",
                title="Yellow",
                artist="Coldplay",
            )
            library.create_playlist("Favoritas")
            library.add_entry("Favoritas", "Yellow Coldplay", "Yellow")
            library.add_music_block(
                entity_type="artist",
                value="Coldplay",
                scope="permanent",
                duration_hours=None,
                phrase="No recomiendes Coldplay",
                intensity="strong",
            )
            library.record_playback_event(
                event="started",
                track_key="youtube:abc",
                title="Yellow",
                artist="Coldplay",
            )
            library.record_feedback(
                track_key="youtube:abc",
                title="Yellow",
                artist="Coldplay",
                response="like",
            )
            library.save_playback_session({"current_track": {"title": "Yellow"}})

            deleted = library.delete_profile("Ana")

            self.assertEqual(deleted, profile)
            self.assertEqual(library.active_profile().name, "Predeterminado")
            self.assertEqual(
                [item.name for item in library.list_profiles()],
                ["Predeterminado"],
            )
            connection = library._require_connection()
            for table in (
                "music_preferences",
                "music_favorites",
                "music_history",
                "music_playback_seeks",
                "music_feedback",
                "music_blocks",
                "music_taste_adjustments",
                "music_playlists",
                "music_playback_sessions",
                "music_profile_settings",
            ):
                with self.subTest(table=table):
                    count = connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE profile_id = ?",
                        (profile.id,),
                    ).fetchone()[0]
                    self.assertEqual(count, 0)
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM music_playlist_entries"
                ).fetchone()[0],
                0,
            )
        finally:
            library.close()

    def test_cannot_delete_the_only_music_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            with self.assertRaisesRegex(ValueError, "único perfil"):
                library.delete_profile("Predeterminado")
            self.assertEqual(
                [profile.name for profile in library.list_profiles()],
                ["Predeterminado"],
            )
            self.assertEqual(library.active_profile().name, "Predeterminado")
        finally:
            library.close()

    def test_legacy_preferences_are_copied_once_and_track_events_are_recorded(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        try:
            library.create_profile("Ana")
            library.select_profile("Ana")
            self.assertTrue(library.import_legacy_preferences(["lo-fi", "jazz"]))
            self.assertFalse(library.import_legacy_preferences(["rock"]))
            self.assertTrue(library.legacy_preferences_imported())
            self.assertEqual(library.list_preferences(), [])
            library.select_profile("Predeterminado")
            self.assertEqual(
                [item.value for item in library.list_preferences()],
                ["jazz", "lo-fi"],
            )

            track_key = music_track_key("abc123", "Canción", "Artista")
            library.record_playback_event(
                event="started",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
            )
            library.record_playback_event(
                event="skipped",
                track_key=track_key,
                title="Canción",
                artist="Artista",
                duration=120,
                played_seconds=15,
            )
            history = library.list_history()
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0].outcome, "skipped")
            self.assertEqual(history[0].played_seconds, 15)
        finally:
            library.close()


if __name__ == "__main__":
    unittest.main()
