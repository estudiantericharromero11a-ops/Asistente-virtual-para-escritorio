"""Pruebas del controlador Core de música."""

import threading
import time
import unittest
from collections.abc import Callable, Iterator
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from modules.music_module.desktop_player import (
    PlaybackController,
    Track,
    format_duration,
    is_long_compilation,
    iter_tracks,
    resolve_track,
    resolve_tracks,
)
from modules.music_module.library import MusicLibrary, music_track_key
from modules.music_module.music_controller import (
    ThaniaMusicController,
    _rank_single_track_candidates,
)
from modules.music_module.music_settings import MusicBehaviorSettings


class MusicControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.controller = ThaniaMusicController()
        self.controller._started = True
        self.controller._playback = Mock()
        self.controller._playback.snapshot.return_value = {
            "queued": [],
            "active": False,
        }

    def tearDown(self) -> None:
        self.controller.stop()

    def test_saved_audio_analysis_schedules_queue_reranking(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        track_key = "youtube:analyzed"
        library.record_playback_event(
            event="started",
            track_key=track_key,
            title="Analizada",
            artist="Artista",
            duration=180,
        )
        library.record_playback_event(
            event="completed",
            track_key=track_key,
            title="Analizada",
            artist="Artista",
            duration=180,
            played_seconds=180,
        )
        self.controller._music_library = library
        jobs = Mock()
        jobs.get.side_effect = [
            (
                library.active_profile().id,
                track_key,
                "Analizada",
                "https://youtube.com/watch?v=analyzed",
            ),
            None,
        ]
        try:
            with patch(
                "modules.music_module.music_controller.analyze_track_audio",
                return_value=(120.0, 0.5),
            ), patch.object(
                self.controller,
                "_schedule_queue_rerank",
            ) as schedule_rerank:
                self.controller._audio_analysis_worker(jobs)

            self.assertIn(track_key, library.list_audio_features())
            schedule_rerank.assert_called_once_with()
        finally:
            self.controller._music_library = None
            library.close()

    def test_audio_features_affect_recommendations_list_response(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        profile_id = library.active_profile().id
        library.set_preference("artist", "Artista A")
        library.set_preference("artist", "Artista B")
        entries = (
            ("Referencia", "Referencia", "pop", "reference", 120, 0.5),
            ("Similar", "Artista A", "pop", "similar", 124, 0.52),
            ("Distinta", "Artista B", "rock", "different", 220, 0.95),
        )
        for title, artist, genre, source_id, tempo, energy in entries:
            track_key = f"youtube:{source_id}"
            library.record_playback_event(
                event="started",
                track_key=track_key,
                title=title,
                artist=artist,
                genre=genre,
                duration=180,
            )
            library.record_playback_event(
                event="completed",
                track_key=track_key,
                title=title,
                artist=artist,
                genre=genre,
                duration=180,
                played_seconds=180,
            )
            library.record_audio_features(
                profile_id=profile_id,
                track_key=track_key,
                tempo_bpm=tempo,
                energy=energy,
            )
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest("recommendations_list"),
                emit=None,
            )

            text = response.payload["text"]
            recommendation_lines = [
                line for line in text.splitlines() if line[:1].isdigit()
            ]
            similar_position = next(
                index
                for index, line in enumerate(recommendation_lines)
                if "Más de Artista A" in line
            )
            different_position = next(
                index
                for index, line in enumerate(recommendation_lines)
                if "Más de Artista B" in line
            )
            self.assertIn("audio similarity", text)
            self.assertLess(similar_position, different_position)
        finally:
            self.controller._music_library = None
            library.close()

    def test_single_track_search_rejects_weak_and_unrequested_versions(self) -> None:
        exact = Track(
            "Bohemian Rhapsody",
            350,
            "https://stream.test/exact",
            artist="Queen",
            source_id="exact",
        )
        live_cover = Track(
            "Bohemian Rhapsody Live Cover",
            350,
            "https://stream.test/cover",
            artist="Queen",
            source_id="cover",
        )
        selected = _rank_single_track_candidates(
            "Bohemian Rhapsody by Queen",
            [live_cover, exact],
        )
        self.assertEqual(selected, [exact])
        too_sweet = Track(
            "Too Sweet",
            180,
            "https://stream.test/too-sweet",
            artist="Hozier",
            source_id="too-sweet",
        )
        self.assertEqual(
            _rank_single_track_candidates("to sweet", [too_sweet]),
            [too_sweet],
        )
        ophelia = Track(
            "The Fate of Ophelia",
            300,
            "https://stream.test/ophelia",
            artist="Taylor Swift",
            source_id="ophelia",
        )
        self.assertEqual(
            _rank_single_track_candidates(
                "ofelia de taylor sweet",
                [ophelia],
            ),
            [ophelia],
        )
        with self.assertRaisesRegex(LookupError, "no coinciden"):
            _rank_single_track_candidates(
                "Bohemian Rhapsody by Queen",
                [
                    Track(
                        "Unrelated Song",
                        180,
                        "https://stream.test/unrelated",
                        artist="Other Artist",
                        source_id="unrelated",
                    )
                ],
            )

    def test_enqueue_schedules_search_and_reports_request(self) -> None:
        with patch.object(self.controller, "_search_jobs") as jobs:
            response = self.controller.handle(
                ModuleRequest(
                    "enqueue",
                    {"source": "Staring Tipling Rock"},
                ),
                emit=None,
            )

        self.assertIn("Staring Tipling Rock", response.payload["text"])
        jobs.put.assert_called_once()
        self.assertEqual(self.controller.queue_snapshot(), ["Staring Tipling Rock"])

    def test_stream_error_schedules_one_exact_source_refresh_ahead_of_queue(self) -> None:
        track = Track(
            "Canción",
            180,
            "https://stream.test/expired",
            artist="Artista",
            source_id="track-id",
            source_url="https://youtube.com/watch?v=track-id",
            playback_origin="playlist",
        )

        self.assertTrue(self.controller._schedule_stream_refresh(track))
        job = self.controller._search_jobs.get_nowait()

        self.assertEqual(job[2], track.source_url)
        self.assertEqual(
            job[4:11],
            (1, True, False, False, False, False, "playlist"),
        )
        self.assertFalse(self.controller._schedule_stream_refresh(track))
        self.assertTrue(self.controller._search_jobs.empty())

    def test_enqueue_marks_youtube_playlist_links_as_playlist_origin(self) -> None:
        self.controller.enqueue(
            "https://www.youtube.com/playlist?list=PLexample",
            announce=False,
        )

        job = self.controller._search_jobs.get_nowait()
        self.assertEqual(job[-1], "playlist")

    def test_automatic_enqueue_skips_a_blocked_artist_query(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.add_music_block(
            entity_type="artist",
            value="Quarks",
            scope="permanent",
            duration_hours=None,
            phrase="no me recomiendes Quarks",
            intensity="strong",
        )
        self.controller._music_library = library
        try:
            self.controller.enqueue(
                "Quarks",
                avoid_negative=True,
                announce=False,
                playback_origin="autoplay",
            )

            self.assertTrue(self.controller._search_jobs.empty())
            self.assertEqual(self.controller.queue_snapshot(), [])
        finally:
            library.close()
            self.controller._music_library = None

    def test_automatic_enqueue_skips_legacy_genre_block_with_preposition(
        self,
    ) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.add_music_block(
            entity_type="genre",
            value="de trap",
            scope="permanent",
            duration_hours=None,
            phrase="no me gusta la música de trap",
            intensity="strong",
        )
        self.controller._music_library = library
        try:
            self.controller.enqueue(
                "nuevos artistas de trap",
                avoid_negative=True,
                announce=False,
                playback_origin="autoplay",
            )

            self.assertTrue(self.controller._search_jobs.empty())
            self.assertEqual(self.controller.queue_snapshot(), [])
        finally:
            library.close()
            self.controller._music_library = None

    def test_single_track_replaces_current_without_autoplay_refill(self) -> None:
        track = Track(
            "Solicitada",
            180,
            "https://stream.test/requested",
            source_id="requested-id",
        )
        self.controller.handle(
            ModuleRequest(
                "enqueue",
                {"source": "Solicitada", "single_track": True},
            ),
            emit=None,
        )
        job = self.controller._search_jobs.get_nowait()

        def tracks():
            yield track

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=tracks(),
        ), patch.object(
            self.controller._playback,
            "replace_current_track",
        ) as replace_current:
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        replace_current.assert_called_once_with(track)
        with (
            patch.object(self.controller, "_recommendation_sources") as sources,
            patch.object(self.controller, "_schedule_queue_refill") as schedule,
        ):
            self.controller._refill_queue_if_needed()
            self.controller._record_track_event(track, "completed", 180)

        sources.assert_not_called()
        schedule.assert_not_called()
        self.assertNotIn(
            music_track_key(track.source_id, track.title, track.artist),
            self.controller._single_track_keys,
        )

    def test_single_track_search_handles_list_results_without_close_error(
        self,
    ) -> None:
        track = Track(
            "Too Sweet",
            180,
            "https://stream.test/too-sweet",
            artist="Hozier",
            source_id="too-sweet",
        )
        self.controller.handle(
            ModuleRequest(
                "enqueue",
                {
                    "source": "Hozier Too Sweet",
                    "single_track": True,
                },
            ),
            emit=None,
        )
        job = self.controller._search_jobs.get_nowait()

        with (
            patch(
                "modules.music_module.music_controller.iter_tracks",
                return_value=[track],
            ),
            patch.object(
                self.controller._playback,
                "replace_current_track",
            ) as replace_current,
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        replace_current.assert_called_once_with(track)

    def test_single_track_request_does_not_discard_pending_searches(self) -> None:
        self.controller._pending_sources.append((99, "Playlist pendiente"))

        self.controller.enqueue("Canción solicitada", single_track=True)

        self.assertIn(
            (99, "Playlist pendiente"),
            self.controller._pending_sources,
        )

    def test_interrupt_request_reaches_the_player_without_queueing_track(self) -> None:
        track = Track(
            "Solicitada",
            180,
            "https://stream.test/requested",
        )
        with patch.object(
            self.controller._session_manager,
            "cancel",
        ) as cancel_session:
            self.controller.handle(
                ModuleRequest(
                    "enqueue",
                    {
                        "source": "Solicitada",
                        "interrupt_current": True,
                    },
                ),
                emit=None,
            )
        cancel_session.assert_not_called()
        job = self.controller._search_jobs.get_nowait()

        def tracks():
            yield track

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=tracks(),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.interrupt_track.assert_called_once_with(track)
        self.controller._playback.add_tracks.assert_not_called()

    def test_tracks_over_ten_minutes_are_filtered_unless_requested(self) -> None:
        long_mix = Track(
            "Mix Colombiano | Los Éxitos Más Grandes de Colombia",
            44 * 60 + 43,
            "https://stream.test/mix",
        )
        screenshot_compilation = Track(
            "Ricardo Arjona ~ Las Mas Romanticas Del Ricardo Arjona "
            "Canciones Mas Escuchadas",
            45 * 60 + 33,
            "https://stream.test/compilation",
        )
        two_hour_video = Track(
            "HOMBRES G 40 AÑOS Y SEGUIMOS EMPEZANDO",
            2 * 60 * 60 + 2 * 60 + 26,
            "https://stream.test/concert",
        )
        self.assertTrue(is_long_compilation(long_mix))
        self.assertTrue(is_long_compilation(screenshot_compilation))
        self.assertTrue(is_long_compilation(two_hour_video))
        self.assertFalse(
            is_long_compilation(
                Track("Canción individual", 10 * 60, long_mix.stream_url)
            )
        )
        self.assertTrue(
            is_long_compilation(
                Track(
                    "Canción individual",
                    10 * 60 + 1,
                    long_mix.stream_url,
                )
            )
        )
        self.assertTrue(
            is_long_compilation(
                Track(long_mix.title, 5 * 60, long_mix.stream_url)
            )
        )
        self.assertTrue(
            is_long_compilation(
                Track(
                    "Una canción individual",
                    44 * 60,
                    long_mix.stream_url,
                )
            )
        )

        messages: list[str] = []
        self.controller.set_status_callback(messages.append)
        self.controller.enqueue("música de salsa", use_preferences=False)
        job = self.controller._search_jobs.get_nowait()

        def tracks():
            yield two_hour_video

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=tracks(),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_not_called()
        self.assertTrue(
            any("Omití un resultado tipo mix" in message for message in messages)
        )

    def test_saved_longform_permission_defaults_to_denied(self) -> None:
        long_track = Track(
            "Concierto completo",
            120,
            "https://stream.test/concert",
        )
        with patch(
            "modules.music_module.music_controller.iter_tracks",
            side_effect=lambda *_args, **_kwargs: iter([long_track]),
        ):
            legacy_track = self.controller._resolve_saved_track(
                {
                    "title": long_track.title,
                    "duration": 2 * 60 * 60,
                    "source_url": "https://www.youtube.com/watch?v=concert",
                }
            )
            allowed_track = self.controller._resolve_saved_track(
                {
                    "title": long_track.title,
                    "duration": 2 * 60 * 60,
                    "source_url": "https://www.youtube.com/watch?v=concert",
                    "longform_allowed": True,
                }
            )

        self.assertFalse(legacy_track.longform_allowed)
        self.assertEqual(legacy_track.duration, 2 * 60 * 60)
        self.assertTrue(allowed_track.longform_allowed)

    def test_personalized_search_skips_mix_and_uses_next_song_candidate(
        self,
    ) -> None:
        mix = Track(
            "SALSA COLOMBIANA VOL 1 #colombia #salsa #dj #musica #exitos",
            21 * 60 + 22,
            "https://stream.test/mix",
        )
        song = Track(
            "La Rebelión",
            5 * 60,
            "https://stream.test/song",
            artist="Joe Arroyo",
        )
        self.controller.enqueue(
            "canciones populares de salsa",
            use_preferences=False,
            avoid_negative=True,
        )
        job = self.controller._search_jobs.get_nowait()
        self.assertEqual(job[4], 5)

        def candidates():
            yield mix
            yield song

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            side_effect=lambda _query, result_limit=1: candidates(),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_called_once_with([song])

    def test_automatic_search_skips_recent_song_from_another_source(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        previous_key = music_track_key(
            "previous-source",
            "Played Song",
            "Singer",
        )
        library.record_playback_event(
            event="started",
            track_key=previous_key,
            title="Played Song",
            artist="Singer",
        )
        library.record_playback_event(
            event="completed",
            track_key=previous_key,
            title="Played Song",
            artist="Singer",
            played_seconds=180,
        )
        self.controller.enqueue(
            "canciones populares",
            use_preferences=False,
            avoid_negative=True,
            announce=False,
            playback_origin="autoplay",
        )
        job = self.controller._search_jobs.get_nowait()
        repeated = Track(
            "Played Song",
            180,
            "https://stream.test/alternate",
            artist="Singer",
            source_id="alternate-source",
        )
        distinct = Track(
            "Another Song",
            180,
            "https://stream.test/distinct",
            artist="Other Singer",
            source_id="distinct-source",
        )

        try:
            with patch(
                "modules.music_module.music_controller.iter_tracks",
                return_value=iter([repeated, distinct]),
            ):
                self.controller._search_jobs.put(job)
                self.controller._search_jobs.put(None)
                self.controller._search_worker()

            self.controller._playback.add_tracks.assert_called_once_with(
                [distinct]
            )
        finally:
            library.close()
            self.controller._music_library = None

    def test_search_worker_skips_duplicate_track_versions_across_queries(self) -> None:
        first = Track(
            "Devuélveme a mi chica",
            180,
            "https://stream.test/original",
            artist="Hombres G",
            source_id="original",
        )
        duplicate_version = Track(
            "Devuélveme a mi chica (Tocata) 1985",
            180,
            "https://stream.test/live-version",
            artist="Hombres G",
            source_id="live-version",
        )
        self.controller.enqueue(
            "consulta uno",
            use_preferences=False,
            announce=False,
        )
        self.controller.enqueue(
            "consulta dos",
            use_preferences=False,
            announce=False,
        )
        first_job = self.controller._search_jobs.get_nowait()
        second_job = self.controller._search_jobs.get_nowait()

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            side_effect=lambda query, result_limit=1: iter(
                [first if query == "consulta uno" else duplicate_version]
            ),
        ):
            self.controller._search_jobs.put(first_job)
            self.controller._search_jobs.put(second_job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_called_once_with([first])

    def test_automatic_mix_skips_same_artist_with_metadata_variants(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        first = Track(
            "First Song",
            180,
            "https://stream.test/first",
            artist="Artista Á - Topic",
            source_id="first",
        )
        second = Track(
            "Second Song",
            180,
            "https://stream.test/second",
            artist="artista a",
            source_id="second",
        )
        try:
            self.controller.enqueue(
                "consulta uno",
                use_preferences=False,
                avoid_negative=True,
                announce=False,
                playback_origin="autoplay",
            )
            self.controller.enqueue(
                "consulta dos",
                use_preferences=False,
                avoid_negative=True,
                announce=False,
                playback_origin="autoplay",
            )
            first_job = self.controller._search_jobs.get_nowait()
            second_job = self.controller._search_jobs.get_nowait()

            with patch(
                "modules.music_module.music_controller.iter_tracks",
                side_effect=lambda query, result_limit=1: iter(
                    [first if query == "consulta uno" else second]
                ),
            ):
                self.controller._search_jobs.put(first_job)
                self.controller._search_jobs.put(second_job)
                self.controller._search_jobs.put(None)
                self.controller._search_worker()

            self.controller._playback.add_tracks.assert_called_once_with(
                [first]
            )
        finally:
            library.close()
            self.controller._music_library = None

    def test_automatic_search_skips_a_blocked_artist_result(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.add_music_block(
            entity_type="artist",
            value="Bad Bunny",
            scope="permanent",
            duration_hours=None,
            phrase="no me recomiendes Bad Bunny",
            intensity="strong",
        )
        self.controller._music_library = library
        self.controller.enqueue(
            "canciones populares",
            use_preferences=False,
            avoid_negative=True,
            announce=False,
        )
        job = self.controller._search_jobs.get_nowait()
        blocked = Track(
            "Becky G, Bad Bunny - Mayores (Official Video)",
            180,
            "https://stream.test/blocked",
            artist="Becky G",
        )
        allowed = Track(
            "Canción permitida",
            180,
            "https://stream.test/allowed",
            artist="Otro artista",
        )

        def candidates():
            yield blocked
            yield allowed

        try:
            with patch(
                "modules.music_module.music_controller.iter_tracks",
                side_effect=lambda _query, result_limit=1: candidates(),
            ):
                self.controller._search_jobs.put(job)
                self.controller._search_jobs.put(None)
                self.controller._search_worker()

            self.controller._playback.add_tracks.assert_called_once_with([allowed])
        finally:
            library.close()
            self.controller._music_library = None

    def test_taste_search_skips_mix_and_uses_next_song_candidate(self) -> None:
        mix = Track(
            "Salsa Mix Vol. 1",
            21 * 60,
            "https://stream.test/mix",
        )
        song = Track(
            "La Rebelión",
            5 * 60,
            "https://stream.test/song",
            artist="Joe Arroyo",
        )
        self.controller.enqueue("salsa", use_preferences=True)
        job = self.controller._search_jobs.get_nowait()
        self.assertEqual(job[4], 5)

        def candidates():
            yield mix
            yield song

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            side_effect=lambda _query, result_limit=1: candidates(),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_called_once_with([song])

    def test_explicit_mix_request_allows_long_compilation(self) -> None:
        long_mix = Track(
            "Mix Colombiano | Los Éxitos Más Grandes de Colombia",
            44 * 60 + 43,
            "https://stream.test/mix",
        )
        self.controller.handle(
            ModuleRequest(
                "enqueue",
                {"source": "Mix Colombiano", "allow_longform": True},
            ),
            emit=None,
        )
        job = self.controller._search_jobs.get_nowait()
        self.assertTrue(job[7])

        def tracks():
            yield long_mix

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=tracks(),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_called_once_with([long_mix])

    def test_explicitly_requested_long_song_is_allowed(self) -> None:
        long_song = Track(
            "Canción solicitada",
            12 * 60,
            "https://stream.test/long-song",
        )
        self.controller.enqueue(
            "Canción solicitada",
            use_preferences=False,
            allow_longform=True,
        )
        job = self.controller._search_jobs.get_nowait()

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=(track for track in [long_song]),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_called_once_with([long_song])

    def test_artist_search_uses_configured_focus_range(self) -> None:
        self.controller._behavior_settings = MusicBehaviorSettings(
            artist_focus_min=2,
            artist_focus_max=5,
        )
        with patch(
            "modules.music_module.music_controller.random.randint",
            return_value=3,
        ) as choose_focus:
            self.controller.enqueue(
                "Coldplay",
                use_preferences=False,
                artist=True,
            )

        job = self.controller._search_jobs.get_nowait()

        self.assertEqual(job[2], "Coldplay")
        self.assertEqual(job[4], 3)
        choose_focus.assert_called_once_with(2, 5)

    def test_search_worker_resolves_track_and_sends_it_to_playback(self) -> None:
        playback = self.controller._playback
        self.assertIsNotNone(playback)
        with (
            patch(
                "modules.music_module.music_controller.iter_tracks",
                return_value=(
                    track
                    for track in [
                        Track("Staring", 185, "https://stream.test/audio")
                    ]
                ),
            ) as resolve,
            patch.object(playback, "add_tracks") as add_tracks,
        ):
            self.controller._search_jobs.put(
                (0, self.controller._queue_generation, "Staring", None, 1)
            )
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        resolve.assert_called_once_with("Staring")
        add_tracks.assert_called_once_with(
            [Track("Staring", 185, "https://stream.test/audio")]
        )

    def test_youtube_playlist_import_saves_tracks_without_playing_them(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        playlist_url = "https://www.youtube.com/playlist?list=PL123"

        response = self.controller.handle(
            ModuleRequest("playlist_import", {"source": playlist_url}),
            emit=None,
        )
        job = self.controller._search_jobs.get_nowait()

        def tracks() -> Iterator[Track]:
            yield Track(
                "Primera",
                120,
                "https://stream.test/first",
                source_id="first",
                playlist_title="Mi playlist",
            )
            yield Track(
                "Segunda",
                90,
                "https://stream.test/second",
                source_id="second",
                playlist_title="Mi playlist",
            )

        self.assertIn("No se reproducirá", response.payload["text"])
        self.assertEqual(job[2], playlist_url)
        with (
            patch(
                "modules.music_module.music_controller.iter_playlist_tracks",
                return_value=tracks(),
            ),
            patch.object(self.controller._playback, "add_tracks") as add_tracks,
        ):
            self.controller.stop_playback()
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.assertEqual(
            library.list_playlists(),
            [("Mi playlist", 2)],
        )
        self.assertEqual(
            [entry.source for entry in library.get_entries("Mi playlist")],
            [
                "https://www.youtube.com/watch?v=first",
                "https://www.youtube.com/watch?v=second",
            ],
        )
        add_tracks.assert_not_called()

    def test_youtube_playlist_can_be_imported_as_profile_favorites(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        library.create_profile("Ana")
        playlist_url = "https://www.youtube.com/playlist?list=PL123"

        response = self.controller.handle(
            ModuleRequest(
                "playlist_import",
                {
                    "source": playlist_url,
                    "save_as_favorites": True,
                    "profile_name": "Ana",
                },
            ),
            emit=None,
        )
        job = self.controller._search_jobs.get_nowait()

        def tracks() -> Iterator[Track]:
            yield Track(
                "Canción uno",
                120,
                "https://stream.test/first",
                artist="Artista",
                genre="Pop",
                source_id="first",
            )
            yield Track(
                "Canción dos",
                90,
                "https://stream.test/second",
                artist="Artista",
                genre="Pop",
                source_id="second",
            )

        self.assertIn("Ana", response.payload["text"])
        with (
            patch(
                "modules.music_module.music_controller.iter_playlist_tracks",
                return_value=tracks(),
            ),
            patch.object(self.controller._playback, "add_tracks") as add_tracks,
        ):
            self.controller.stop_playback()
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()
        add_tracks.assert_not_called()

        self.assertEqual(library.active_profile().name, "Predeterminado")
        library.select_profile("Ana")
        self.assertEqual(
            [favorite.title for favorite in library.list_favorites()],
            ["Canción dos", "Canción uno"],
        )
        library.select_profile("Predeterminado")
        self.assertEqual(library.list_favorites(), [])

    def test_missing_youtube_playlist_reports_actionable_import_error(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        profile = library.create_profile("Richar")
        messages: list[str] = []
        self.controller.set_status_callback(messages.append)
        playlist_url = "https://youtube.com/playlist?list=PLWIF9UBJr918"
        self.controller.import_youtube_playlist(
            playlist_url,
            save_as_favorites=True,
            profile_name="Richar",
        )
        job = self.controller._search_jobs.get_nowait()

        with patch(
            "modules.music_module.music_controller.iter_playlist_tracks",
            side_effect=LookupError(
                "ERROR: [youtube:tab] PLWIF9UBJr918: "
                "YouTube said: The playlist does not exist."
            ),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.assertTrue(
            any(
                "YouTube no encuentra esa playlist" in message
                for message in messages
            )
        )
        self.assertEqual(
            library.list_favorites(profile_id=profile.id),
            [],
        )
        library.close()

    def test_playlist_import_reads_flat_metadata_without_audio_streams(self) -> None:
        from modules.music_module.desktop_player import iter_playlist_tracks

        class FakeDownloader:
            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool,
            ) -> dict[str, object]:
                self.source = source
                self.download = download
                self.process = process
                return {
                    "title": "Playlist de prueba",
                    "entries": [
                        {
                            "id": "track-1",
                            "title": "Canción uno",
                            "uploader": "Artista",
                            "duration": 120,
                            "url": "https://www.youtube.com/watch?v=track-1",
                        }
                    ],
                }

        downloader = FakeDownloader()
        with patch("yt_dlp.YoutubeDL", return_value=downloader) as create_downloader:
            tracks = list(
                iter_playlist_tracks(
                    "https://www.youtube.com/playlist?list=PL123"
                )
            )

        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].title, "Canción uno")
        self.assertEqual(tracks[0].stream_url, "")
        self.assertEqual(tracks[0].source_id, "track-1")
        self.assertEqual(downloader.download, False)
        self.assertEqual(downloader.process, False)
        self.assertEqual(
            create_downloader.call_args.args[0]["extract_flat"],
            "in_playlist",
        )

    def test_playlist_import_rejects_non_playlist_urls(self) -> None:
        with self.assertRaisesRegex(ValueError, "playlist de YouTube"):
            self.controller.import_youtube_playlist(
                "https://www.youtube.com/watch?v=video123"
            )

    def test_profile_cannot_change_while_playlist_import_is_pending(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.create_profile("Ana")
        self.controller._music_library = library
        self.controller.import_youtube_playlist(
            "https://www.youtube.com/playlist?list=PL123"
        )

        with self.assertRaisesRegex(ValueError, "antes de cambiar de perfil"):
            self.controller.handle(
                ModuleRequest("profile_use", {"name": "Ana"}),
                emit=None,
            )

    def test_search_worker_queues_playlist_tracks_incrementally(self) -> None:
        playback = self.controller._playback
        tracks = [
            Track("Primera", 120, "https://stream.test/first"),
            Track("Segunda", 140, "https://stream.test/second"),
        ]
        events: list[str] = []

        def resolved_tracks():
            for track in tracks:
                events.append(f"resolved:{track.title}")
                yield track

        with (
            patch(
                "modules.music_module.music_controller.iter_tracks",
                return_value=resolved_tracks(),
            ) as resolve,
            patch.object(
                playback,
                "add_tracks",
                side_effect=lambda batch: events.append(
                    f"queued:{batch[0].title}"
                ),
            ) as add_tracks,
        ):
            self.controller._search_jobs.put(
                (
                    0,
                    self.controller._queue_generation,
                    "https://www.youtube.com/playlist?list=PL123",
                    None,
                    1,
                )
            )
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        resolve.assert_called_once_with(
            "https://www.youtube.com/playlist?list=PL123"
        )
        self.assertEqual(
            events,
            [
                "resolved:Primera",
                "queued:Primera",
                "resolved:Segunda",
                "queued:Segunda",
            ],
        )
        self.assertEqual(
            add_tracks.call_args_list,
            [
                unittest.mock.call([tracks[0]]),
                unittest.mock.call([tracks[1]]),
            ],
        )

    def test_stop_pauses_without_discarding_pending_searches(self) -> None:
        playback = self.controller._playback
        with patch.object(playback, "send") as send:
            self.controller.enqueue("Canción pendiente")
            self.controller.stop_playback()

        send.assert_called_once_with("pause")
        self.assertEqual(
            self.controller.queue_snapshot(),
            ["Canción pendiente"],
        )

    def test_resume_restores_saved_track_position_and_queue(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        snapshot = {
            "saved_at": "2026-01-01T12:00:00+00:00",
            "current_track": {
                "title": "Canción actual",
                "artist": "Artista",
                "source_url": "https://music.test/current",
            },
            "position_seconds": 37.5,
            "queued_tracks": [
                {
                    "title": "Siguiente",
                    "artist": "Otra artista",
                    "source_url": "https://music.test/next",
                }
            ],
            "history_tracks": [
                {
                    "title": "Canción anterior",
                    "artist": "Artista anterior",
                    "source_url": "https://music.test/previous",
                }
            ],
            "repeat_mode": "playlist",
            "shuffle": True,
            "volume": 45,
        }
        library.save_playback_session(snapshot)
        self.controller._saved_playback_session = snapshot
        resolved = {
            "https://music.test/current": Track(
                "Canción actual",
                200,
                "stream:current",
            ),
            "https://music.test/previous": Track(
                "Canción anterior",
                180,
                "stream:previous",
            ),
        }

        def resolve_saved_track(
            query: str,
            result_limit: int = 1,
        ) -> Iterator[Track]:
            return iter([resolved[query]])

        try:
            with (
                patch(
                    "modules.music_module.music_controller.iter_tracks",
                    side_effect=resolve_saved_track,
                ),
                patch.object(
                    self.controller._playback,
                    "restore_session",
                ) as restore,
                patch.object(
                    self.controller._playback,
                    "restore_history",
                ) as restore_history,
            ):
                self.controller.resume()
                restore_thread = self.controller._saved_session_restore_thread
                self.assertIsNotNone(restore_thread)
                restore_thread.join(timeout=2)

            restore.assert_called_once()
            args = restore.call_args.args
            self.assertEqual(args[0].title, "Canción actual")
            self.assertEqual(args[1:3], ([], []))
            self.assertEqual(args[3:], (37.5, "playlist", True, 45))
            restore_history.assert_called_once()
            self.assertEqual(
                restore_history.call_args.args[0][0].title,
                "Canción anterior",
            )
            self.assertIsNone(library.load_playback_session())
            self.assertEqual(
                self.controller._search_jobs.get_nowait()[2],
                "https://music.test/next",
            )
        finally:
            self.controller._music_library = None
            library.close()

    def test_concurrent_resume_restores_saved_session_only_once(self) -> None:
        saved_session = {"current_track": {}}
        self.controller._saved_playback_session = saved_session
        restore_started = threading.Event()
        finish_restore = threading.Event()

        def block_restore(*_args: object) -> None:
            restore_started.set()
            finish_restore.wait(timeout=2)

        with patch.object(
            self.controller,
            "_restore_saved_playback_session",
            side_effect=block_restore,
        ) as restore:
            first = threading.Thread(target=self.controller.resume)
            second = threading.Thread(target=self.controller.resume)
            first.start()
            first.join(timeout=1)
            self.assertTrue(restore_started.wait(timeout=1))
            second.start()
            second.join(timeout=1)
            try:
                self.assertFalse(first.is_alive())
                self.assertFalse(second.is_alive())
                restore.assert_called_once_with(
                    saved_session,
                    self.controller._playback,
                )
            finally:
                finish_restore.set()
                restore_thread = self.controller._saved_session_restore_thread
                if restore_thread is not None:
                    restore_thread.join(timeout=1)

    def test_queue_clear_requires_confirmation_and_preserves_on_decline(self) -> None:
        response = self.controller.request_queue_clear()
        self.assertTrue(response.payload["confirmation_required"])
        self.controller.respond_to_queue_clear(False)
        self.controller._playback.clear_queue.assert_not_called()

        with patch.object(
            self.controller,
            "clear_queue",
        ) as clear_queue:
            response = self.controller.request_queue_clear()
            self.assertTrue(response.payload["confirmation_required"])
            result = self.controller.respond_to_queue_clear(True)

        clear_queue.assert_called_once_with()
        self.assertTrue(result.payload["handled"])

    def test_mix_search_skips_tracks_rejected_in_saved_feedback(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.record_feedback(
            track_key=music_track_key(None, "No me gusta", "Artista"),
            title="No me gusta",
            artist="Artista",
            response="dislike",
        )
        self.controller._music_library = library
        playback = self.controller._playback

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=iter(
                [Track("No me gusta", 120, "stream", artist="Artista")]
            ),
        ):
            self.controller._search_jobs.put(
                (
                    0,
                    self.controller._queue_generation,
                    "Artista",
                    False,
                    1,
                    False,
                    True,
                )
            )
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        playback.add_tracks.assert_not_called()
        library.close()

    def test_queue_list_formats_pending_sources(self) -> None:
        self.controller.enqueue("Primera canción")

        response = self.controller.handle(ModuleRequest("queue_list"), emit=None)

        self.assertEqual(
            response.payload["text"],
            "Próximas canciones:\n1. Primera canción",
        )

    def test_player_state_includes_playback_and_unresolved_searches(self) -> None:
        self.controller._playback.snapshot.return_value = {
            "title": "Canción actual",
            "duration": 180.0,
            "elapsed": 24.0,
            "paused": False,
            "queued": ["Siguiente canción"],
            "active": True,
            "volume": 45,
        }
        self.controller._pending_sources.append((1, "Búsqueda pendiente"))

        response = self.controller.handle(
            ModuleRequest("player_state"),
            emit=None,
        )

        self.assertEqual(
            response.payload["queued"],
            ["Siguiente canción", "Búsqueda pendiente"],
        )
        self.assertEqual(response.payload["title"], "Canción actual")
        self.assertEqual(response.payload["volume"], 45)

    def test_controls_validate_volume_and_route_to_playback(self) -> None:
        playback = self.controller._playback
        playback.snapshot.return_value["active"] = True
        with patch.object(playback, "send") as send:
            self.controller.set_volume(35)
            self.controller.pause()
            self.controller.resume()
            self.controller.set_repeat_current(True)

        self.assertEqual(
            send.call_args_list,
            [
                unittest.mock.call("volume", 35),
                unittest.mock.call("pause", None),
                unittest.mock.call("resume", None),
                unittest.mock.call("repeat", True),
            ],
        )
        with self.assertRaises(ValueError):
            self.controller.set_volume(101)
        with self.assertRaises(TypeError):
            self.controller.set_volume(True)
        with self.assertRaises(TypeError):
            self.controller.set_repeat_current(1)

    def test_resume_without_a_track_starts_a_personalized_mix(self) -> None:
        with patch.object(self.controller, "play_personalized") as play:
            self.controller.resume()

        play.assert_called_once_with()
        self.controller._playback.send.assert_not_called()

    def test_resume_does_not_restore_over_a_pending_queue(self) -> None:
        self.controller._saved_playback_session = {"current_track": {}}
        self.controller._playback.snapshot.return_value = {
            "queued": ["Pendiente"],
            "active": False,
        }
        with patch.object(
            self.controller,
            "_restore_saved_playback_session",
        ) as restore:
            self.controller.resume()

        restore.assert_not_called()

    def test_personalized_play_refills_queue_when_resuming_a_saved_track(self) -> None:
        self.controller._playback.snapshot.return_value = {
            "queued": [],
            "active": True,
            "paused": True,
        }
        with (
            patch.object(self.controller, "resume") as resume,
            patch.object(self.controller, "_refill_queue_if_needed") as refill,
        ):
            self.controller.play_personalized()

        resume.assert_called_once_with()
        refill.assert_called_once_with()

    def test_resume_waits_for_pending_recommendation_searches(self) -> None:
        self.controller._pending_sources.append((1, "artista recomendado"))

        with patch.object(self.controller, "play_personalized") as play:
            self.controller.resume()

        play.assert_not_called()
        self.controller._playback.send.assert_not_called()

    def test_completed_track_schedules_queue_refill(self) -> None:
        with patch.object(self.controller, "_schedule_queue_refill") as schedule:
            self.controller._record_track_event(
                Track("Canción terminada", 180, "stream:finished"),
                "completed",
                180,
            )

        schedule.assert_called_once_with()

    def test_track_event_persists_playback_origin(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        track = Track(
            "Canción de playlist",
            180,
            "stream:playlist",
            source_id="playlist-song",
            playback_origin="playlist",
        )
        try:
            self.controller._record_track_event(track, "started", 0)
            history = library.list_history()
            self.assertEqual(history[0].playback_origin, "playlist")
        finally:
            library.close()

    def test_completed_track_refills_queue_from_profile_history(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        track = Track(
            "Mi Primer Día Sin Ti",
            180,
            "stream:finished",
            artist="Hombres G",
            source_id="finished",
        )
        try:
            with (
                patch(
                    "modules.music_module.music_controller.threading.Timer"
                ) as timer_factory,
                patch.object(self.controller, "_maybe_prompt_for_feedback"),
            ):
                self.controller._record_track_event(track, "started", 0)
                self.controller._record_track_event(track, "completed", 180)
                refill = timer_factory.call_args_list[0].args[1]
                refill()

            queued_jobs = []
            while not self.controller._search_jobs.empty():
                queued_jobs.append(self.controller._search_jobs.get_nowait())
            self.assertTrue(
                any("Hombres G" in job[2] for job in queued_jobs)
            )
        finally:
            library.close()

    def test_seek_validates_track_position_and_routes_milliseconds(self) -> None:
        playback = self.controller._playback
        with patch.object(playback, "send") as send:
            self.controller.seek(42.5)

        send.assert_called_once_with("seek", 42_500)
        with self.assertRaisesRegex(ValueError, "tiempo válido"):
            self.controller.seek(-1)
        with self.assertRaisesRegex(ValueError, "tiempo válido"):
            self.controller.seek(float("nan"))

    def test_queue_reranking_preserves_the_next_track(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        library.record_playback_event(
            event="started",
            track_key="youtube:liked-artist",
            title="Favorita",
            artist="Artista preferido",
            genre="pop",
            duration=100,
        )
        library.record_playback_event(
            event="completed",
            track_key="youtube:liked-artist",
            title="Favorita",
            artist="Artista preferido",
            genre="pop",
            duration=100,
            played_seconds=95,
        )
        queued_tracks = [
            {
                "title": "Siguiente estable",
                "artist": "X",
                "genre": "jazz",
                "playback_origin": "autoplay",
            },
            {
                "title": "Otra pista",
                "artist": "Y",
                "genre": "rock",
                "playback_origin": "autoplay",
            },
            {
                "title": "Nueva pista",
                "artist": "Artista preferido",
                "genre": "pop",
                "playback_origin": "autoplay",
            },
        ]
        try:
            with patch.object(
                self.controller,
                "player_state",
                return_value={"queued_tracks": queued_tracks},
            ):
                self.controller._rerank_pending_queue()

            self.controller._playback.move_queue_item.assert_called_once_with(2, 1)
        finally:
            library.close()

    def test_queue_reranking_keeps_manual_and_playlist_tracks_in_place(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        queued_tracks = [
            {"title": "Siguiente", "playback_origin": "autoplay"},
            {"title": "Automática baja 1", "playback_origin": "autoplay"},
            {"title": "Automática alta 1", "playback_origin": "autoplay"},
            {"title": "Manual", "playback_origin": "manual"},
            {"title": "Playlist", "playback_origin": "playlist"},
            {"title": "Automática baja 2", "playback_origin": "autoplay"},
            {"title": "Automática alta 2", "playback_origin": "autoplay"},
        ]
        scores = {
            "Siguiente": 50,
            "Automática baja 1": 10,
            "Automática alta 1": 90,
            "Manual": 0,
            "Playlist": 0,
            "Automática baja 2": 20,
            "Automática alta 2": 80,
        }
        try:
            def move_queue_item(source: int, target: int) -> None:
                queued_tracks.insert(target, queued_tracks.pop(source))

            self.controller._playback.move_queue_item.side_effect = (
                move_queue_item
            )
            with (
                patch.object(
                    self.controller,
                    "player_state",
                    return_value={"queued_tracks": queued_tracks.copy()},
                ),
                patch(
                    "modules.music_module.music_controller.score_track_candidate",
                    side_effect=lambda *, title, **_kwargs: (scores[title], {}),
                ),
            ):
                self.controller._rerank_pending_queue()

            self.assertEqual(
                [item["title"] for item in queued_tracks],
                [
                    "Siguiente",
                    "Automática alta 1",
                    "Automática baja 1",
                    "Manual",
                    "Playlist",
                    "Automática alta 2",
                    "Automática baja 2",
                ],
            )
        finally:
            library.close()

    def test_previous_and_replay_require_available_tracks(self) -> None:
        playback = self.controller._playback
        playback.snapshot.return_value = {
            "can_previous": True,
            "can_replay": True,
        }

        with patch.object(playback, "send") as send:
            self.controller.previous_playback()
            self.controller.replay_last()

        self.assertEqual(
            send.call_args_list,
            [
                unittest.mock.call("previous"),
                unittest.mock.call("replay"),
            ],
        )

        playback.snapshot.return_value = {
            "can_previous": False,
            "can_replay": False,
        }
        with self.assertRaisesRegex(ValueError, "anterior"):
            self.controller.previous_playback()
        with self.assertRaisesRegex(ValueError, "terminada"):
            self.controller.replay_last()

    def test_invalid_queue_preference_flag_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "booleano"):
            self.controller.handle(
                ModuleRequest(
                    "enqueue",
                    {"source": "música para estudiar", "use_preferences": 1},
                ),
                emit=None,
            )

    def test_music_preferences_are_added_only_to_general_searches(self) -> None:
        self.controller.set_music_preferences_provider(
            lambda: ["lo-fi instrumental"]
        )

        self.assertEqual(
            self.controller._with_preferences("música para estudiar", None),
            "música para estudiar lo-fi instrumental",
        )
        self.assertEqual(
            self.controller._with_preferences("música", None),
            "música lo-fi instrumental",
        )
        self.assertEqual(
            self.controller._with_preferences(
                "y si te quedas esta noche canción",
                None,
            ),
            "y si te quedas esta noche canción",
        )
        self.assertEqual(
            self.controller._with_preferences("Staring Tipling Rock", True),
            "Staring Tipling Rock lo-fi instrumental",
        )
        self.assertEqual(
            self.controller._with_preferences(
                "https://media.example/audio",
                True,
            ),
            "https://media.example/audio",
        )

    def test_blocked_artist_preference_is_not_added_to_search(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.set_preference("artist", "Quarks")
        library.set_preference("genre", "jazz")
        library.add_music_block(
            entity_type="artist",
            value="Quarks",
            scope="permanent",
            duration_hours=None,
            phrase="no me recomiendes Quarks",
            intensity="strong",
        )
        self.controller._music_library = library
        try:
            query = self.controller._with_preferences("música", True)

            self.assertEqual(query, "música jazz")
            self.assertNotIn("quarks", query.casefold())
        finally:
            library.close()
            self.controller._music_library = None

    def test_local_playlist_actions_persist_and_enqueue_saved_searches(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        self.controller.handle(
            ModuleRequest("playlist_create", {"name": "Favoritos"}),
            emit=None,
        )
        self.controller.handle(
            ModuleRequest(
                "playlist_add",
                {"name": "Favoritos", "query": "Coldplay - Yellow"},
            ),
            emit=None,
        )
        self.controller.handle(
            ModuleRequest(
                "playlist_add",
                {"name": "Favoritos", "query": "Radiohead - Creep"},
            ),
            emit=None,
        )

        listing = self.controller.handle(
            ModuleRequest("playlist_list"),
            emit=None,
        )
        contents = self.controller.handle(
            ModuleRequest("playlist_show"),
            emit=None,
        )
        library.create_playlist("Otra")
        ambiguous_contents = self.controller.handle(
            ModuleRequest("playlist_show"),
            emit=None,
        )
        playback = self.controller.handle(
            ModuleRequest(
                "playlist_play",
                {"name": "Favoritos", "shuffle": True},
            ),
            emit=None,
        )

        self.assertIn("Favoritos (2 canciones)", listing.payload["text"])
        self.assertIn("1. Coldplay - Yellow", contents.payload["text"])
        self.assertIn("2. Radiohead - Creep", contents.payload["text"])
        self.assertTrue(ambiguous_contents.payload["requires_user_input"])
        self.assertIn("Favoritos", ambiguous_contents.payload["text"])
        self.assertIn("Otra", ambiguous_contents.payload["text"])
        self.assertIn("2 canciones", playback.payload["text"])
        self.assertEqual(
            self.controller._playback.send.call_args_list,
            [unittest.mock.call("shuffle", True)],
        )
        self.assertEqual(
            [self.controller._search_jobs.get_nowait()[4] for _ in range(2)],
            [1, 1],
        )

    def test_playing_exact_saved_playlist_name_queues_its_entries(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            library.create_playlist("Playrich")
            library.add_entry("Playrich", "Artista - Canción")

            response = self.controller.handle(
                ModuleRequest(
                    "enqueue",
                    {"source": "playrich", "single_track": True},
                ),
                emit=None,
            )

            self.assertIn(
                "1 canción de la playlist local",
                response.payload["text"],
            )
            self.assertEqual(
                self.controller._search_jobs.get_nowait()[2],
                "Artista - Canción",
            )
            self.assertTrue(self.controller._search_jobs.empty())
        finally:
            library.close()
            self.controller._music_library = None

    def test_playlist_delete_removes_the_local_playlist_and_tracks(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            library.create_playlist("Música")
            library.add_entry("Música", "Canción A")
            library.add_entry("Música", "Canción B")

            response = self.controller.handle(
                ModuleRequest("playlist_delete", {"name": "Música"}),
                emit=None,
            )

            self.assertEqual(
                response.payload["text"],
                "Eliminé la playlist local «Música» y sus 2 canciones guardadas.",
            )
            self.assertEqual(library.list_playlists(), [])
        finally:
            library.close()
            self.controller._music_library = None

    def test_playlist_rename_preserves_saved_tracks(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            library.create_playlist("Música")
            library.add_entry("Música", "Canción A")

            response = self.controller.handle(
                ModuleRequest(
                    "playlist_rename",
                    {"name": "Música", "new_name": "Favoritas"},
                ),
                emit=None,
            )

            self.assertIn("«Favoritas»", response.payload["text"])
            self.assertEqual(
                [entry.title for entry in library.get_entries("Favoritas")],
                ["Canción A"],
            )
        finally:
            library.close()
            self.controller._music_library = None

    def test_music_settings_state_returns_selectable_library_entries(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            library.create_profile("Rock")
            library.set_preference("artist", "Daft Punk")
            library.add_music_block(
                entity_type="song",
                value="One More Time",
                scope="permanent",
                duration_hours=None,
                phrase="ajustes",
                intensity="strong",
            )
            library.toggle_favorite(
                track_key="youtube:one-more-time",
                title="One More Time",
                artist="Daft Punk",
                genre="Electronic",
                source="https://music.test/one-more-time",
            )
            library.create_playlist("Electrónica")
            library.add_entry(
                "Electrónica",
                "Daft Punk - One More Time",
                "One More Time",
            )

            state = self.controller.handle(
                ModuleRequest("music_settings_state"),
                emit=None,
            )
            playlist_state = self.controller.handle(
                ModuleRequest(
                    "music_settings_state",
                    {"playlist_name": "Electrónica"},
                ),
                emit=None,
            )

            self.assertTrue(
                any(item["name"] == "Rock" for item in state.payload["profiles"])
            )
            self.assertEqual(
                state.payload["preferences"][0],
                {"category": "artist", "value": "Daft Punk"},
            )
            self.assertEqual(
                state.payload["blocks"][0]["value"],
                "One More Time",
            )
            self.assertEqual(
                state.payload["favorites"][0]["artist"],
                "Daft Punk",
            )
            self.assertEqual(
                playlist_state.payload["playlist_entries"],
                [
                    {
                        "title": "One More Time",
                        "source": "Daft Punk - One More Time",
                    }
                ],
            )
        finally:
            library.close()
            self.controller._music_library = None

    def test_song_block_can_be_added_by_title_without_history(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            with patch.object(
                self.controller,
                "_refill_queue_if_needed",
            ) as refill:
                response = self.controller.handle(
                    ModuleRequest(
                        "taste_adjust",
                        {
                            "action": "block",
                            "entity_type": "song",
                            "reference": "name",
                            "value": "A song not played yet",
                            "scope": "permanent",
                            "intensity": "strong",
                            "ask_scope": False,
                            "phrase": "Ajustes de música",
                        },
                    ),
                    emit=None,
                )

            refill.assert_not_called()
            self.assertIn("A song not played yet", response.payload["text"])
            self.assertEqual(
                [
                    block.value
                    for block in library.list_music_blocks()
                    if block.entity_type == "song"
                ],
                ["A song not played yet"],
            )
        finally:
            library.close()
            self.controller._music_library = None

    def test_multiple_music_blocks_do_not_start_automatic_playback(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            with patch.object(
                self.controller,
                "_refill_queue_if_needed",
            ) as refill:
                self.controller.handle(
                    ModuleRequest(
                        "taste_adjust",
                        {
                            "action": "block_many",
                            "targets": [
                                {"entity_type": "artist", "value": "Maluma"},
                                {"entity_type": "genre", "value": "reggaeton"},
                            ],
                            "phrase": "bloquea Maluma y reggaeton",
                        },
                    ),
                    emit=None,
                )

            refill.assert_not_called()
            self.assertEqual(
                {
                    (block.entity_type, block.value)
                    for block in library.list_music_blocks()
                },
                {("artist", "Maluma"), ("genre", "reggaeton")},
            )
        finally:
            library.close()
            self.controller._music_library = None

    def test_profile_use_matches_names_with_a_profile_prefix(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        self.controller._playback.is_busy = False
        library.create_profile("perfil richar")
        try:
            response = self.controller.handle(
                ModuleRequest("profile_use", {"name": "richar"}),
                emit=None,
            )

            self.assertEqual(library.active_profile().name, "perfil richar")
            self.assertIn("perfil richar", response.payload["text"])
        finally:
            library.close()

    def test_profile_preference_favorite_and_history_actions(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        self.controller._playback.is_busy = False
        self.controller._playback.snapshot.return_value = {
            "title": "Yellow",
            "artist": "Coldplay",
            "genre": "",
            "track_key": "youtube:yellow",
            "duration": 240,
            "active": True,
            "queued": [],
        }
        try:
            self.controller.handle(
                ModuleRequest(
                    "preference_set",
                    {"category": "genre", "value": "rock"},
                ),
                emit=None,
            )
            preferences = self.controller.handle(
                ModuleRequest("preferences_list"),
                emit=None,
            )
            self.assertIn("géneros como rock", preferences.payload["text"])

            favorite = self.controller.handle(
                ModuleRequest("favorite_toggle"),
                emit=None,
            )
            self.assertIn("añadida a favoritos", favorite.payload["text"])
            favorites = self.controller.handle(
                ModuleRequest("favorite_list"),
                emit=None,
            )
            self.assertIn("Yellow — Coldplay", favorites.payload["text"])

            track = Track(
                "Yellow",
                240,
                "https://stream.test/yellow",
                artist="Coldplay",
                source_id="yellow",
                playback_origin="manual",
            )
            with patch.object(self.controller, "_schedule_queue_refill"):
                with patch.object(
                    self.controller,
                    "_queue_track_audio_analysis",
                ):
                    self.controller._record_track_event(track, "started", 0)
                    self.controller._record_track_event(track, "completed", 240)
            history = self.controller.handle(
                ModuleRequest("history_list"),
                emit=None,
            )
            self.assertIn("Yellow", history.payload["text"])
            self.assertIn("completada", history.payload["text"])
            metrics = self.controller.handle(
                ModuleRequest("listening_metrics"),
                emit=None,
            )
            self.assertIn(
                "1/1 escuchas completas",
                metrics.payload["text"],
                repr(library.list_history()),
            )
            self.assertIn("manual: 1 completas", metrics.payload["text"])

            confirmation = self.controller.handle(
                ModuleRequest("history_clear"),
                emit=None,
            )
            self.assertTrue(confirmation.payload["confirmation_required"])
            cleared = self.controller.handle(
                ModuleRequest("history_clear", {"confirmed": True}),
                emit=None,
            )
            self.assertIn("Borré 1 reproducciones", cleared.payload["text"])
            self.assertEqual(library.list_history(), [])
            with patch.object(
                self.controller,
                "_queue_track_audio_analysis",
            ):
                self.controller._record_track_event(track, "started", 0)
                self.controller.clear_history()
                self.controller._record_track_event(track, "completed", 240)
            self.assertEqual(library.list_history(), [])
            self.assertEqual(len(library.list_favorites()), 1)

            self.controller.handle(
                ModuleRequest("profile_create", {"name": "Ana"}),
                emit=None,
            )
            self.controller.handle(
                ModuleRequest("profile_use", {"name": "Ana"}),
                emit=None,
            )
            self.assertEqual(library.active_profile().name, "Ana")
            self.assertEqual(library.list_favorites(), [])
        finally:
            library.close()

    def test_preferences_list_summarizes_taste_in_natural_language(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            for category, value in (
                ("artist", "Ricardo Arjona"),
                ("artist", "Vocations"),
                ("genre", "balada"),
            ):
                self.controller.handle(
                    ModuleRequest(
                        "preference_set",
                        {"category": category, "value": value},
                    ),
                    emit=None,
                )

            response = self.controller.handle(
                ModuleRequest("preferences_list"),
                emit=None,
            )

            self.assertEqual(
                response.payload["text"],
                "¡Claro! Por lo que tengo guardado, te gustan artistas como "
                "Ricardo Arjona y Vocations. También disfrutas de géneros "
                "como balada. Todavía no tengo datos sobre estilos, así que "
                "no me los invento. ¿Qué te atrae más de esos artistas: sus "
                "letras, su voz o su estilo?",
            )
        finally:
            library.close()

    def test_preferences_list_invites_user_when_profile_has_no_taste_data(
        self,
    ) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest("preferences_list"),
                emit=None,
            )

            self.assertEqual(
                response.payload["text"],
                "¡Todavía estoy conociendo tus gustos! No hay preferencias "
                "musicales guardadas en el perfil activo. ¿Qué artista o "
                "género disfrutas más? Así puedo afinar mis recomendaciones.",
            )
        finally:
            library.close()

    def test_profile_favorites_can_be_listed_without_switching_active_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            profile = library.create_profile("perfil richar")
            library.add_favorites(
                [
                    (
                        "youtube:favorite-track",
                        "Mi canción",
                        "Mi artista",
                        "Pop",
                        "https://music.test/favorite-track",
                    )
                ],
                profile_id=profile.id,
            )

            response = self.controller.handle(
                ModuleRequest("profile_favorites", {"name": "richar"}),
                emit=None,
            )

            self.assertIn("perfil «perfil richar»", response.payload["text"])
            self.assertIn("Mi canción — Mi artista", response.payload["text"])
            self.assertEqual(library.active_profile().name, "Predeterminado")
        finally:
            library.close()

    def test_removing_an_artist_from_this_list_persists_session_exclusion(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        track = {
            "title": "La bicicleta",
            "artist": "Shakira feat. Carlos Vives",
            "genre": "Pop",
            "source_url": "https://music.test/la-bicicleta",
        }
        try:
            with (
                patch.object(
                    self.controller,
                    "player_state",
                    return_value={
                        "current_track": None,
                        "queued_tracks": [track],
                        "history_tracks": [],
                    },
                ),
                patch.object(
                    self.controller,
                    "_remove_taste_matches",
                    return_value=(1, [track]),
                ),
                patch.object(self.controller, "_refill_queue_if_needed"),
            ):
                response = self.controller.apply_taste_adjustment(
                    {
                        "action": "remove",
                        "entity_type": "artist",
                        "reference": "name",
                        "value": "Carlos Vives",
                        "scope": "session",
                        "phrase": "quita a Carlos Vives de esta lista",
                    }
                )

            blocks = library.list_music_blocks()
            self.assertEqual(len(blocks), 1)
            self.assertEqual(blocks[0].scope, "session")
            self.assertIsNotNone(
                library.matching_music_block(
                    title="La bicicleta",
                    artist="Shakira feat. Carlos Vives",
                    genre="Pop",
                )
            )
            self.assertEqual(library.list_feedback(5), [])
            self.assertIn("queda fuera de esta lista", response.payload["text"])
        finally:
            library.close()

    def test_profile_change_is_blocked_while_player_is_busy(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        self.controller._playback.is_busy = True
        try:
            library.create_profile("Ana")
            with self.assertRaisesRegex(ValueError, "Detén la reproducción"):
                self.controller.handle(
                    ModuleRequest("profile_use", {"name": "Ana"}),
                    emit=None,
                )
            self.assertEqual(library.active_profile().name, "Predeterminado")
        finally:
            library.close()

    def test_deleting_active_profile_switches_to_another_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        self.controller._playback.is_busy = False
        library.create_profile("Ana")
        library.select_profile("Ana")
        self.controller._saved_playback_session = {"current_track": "Ana"}
        try:
            response = self.controller.handle(
                ModuleRequest("profile_delete", {"name": "Ana"}),
                emit=None,
            )

            self.assertEqual(library.active_profile().name, "Predeterminado")
            self.assertIn("todos sus datos eliminados", response.payload["text"])
            self.assertIn("Predeterminado", response.payload["text"])
            self.assertIsNone(self.controller._saved_playback_session)
            self.controller._playback.reset_navigation.assert_called_once_with()
        finally:
            library.close()

    def test_legacy_preferences_are_copied_without_requiring_memory_deletion(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        self.controller.set_music_preferences_provider(
            lambda: ["Preferencia antigua"]
        )
        try:
            self.controller._import_legacy_preferences()
            self.controller._import_legacy_preferences()
            self.assertEqual(
                [item.value for item in library.list_preferences()],
                ["Preferencia antigua"],
            )
            self.assertTrue(library.legacy_preferences_imported())
        finally:
            library.close()

    def test_recommendations_list_uses_active_profile_and_does_not_enqueue(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.set_preference("artist", "Björk")
        library.create_profile("Ana")
        library.select_profile("Ana")
        library.set_preference("genre", "jazz")
        library.select_profile("Predeterminado")
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest("recommendations_list"),
                emit=None,
            )

            self.assertIn("/artist Björk", response.payload["text"])
            self.assertIn("artista preferido", response.payload["text"])
            self.controller._playback.add_tracks.assert_not_called()

            library.select_profile("Ana")
            other_profile_response = self.controller.handle(
                ModuleRequest("recommendations_list"),
                emit=None,
            )
            self.assertIn("/play jazz", other_profile_response.payload["text"])
            self.assertNotIn("/artist Björk", other_profile_response.payload["text"])
        finally:
            library.close()

    def test_recommendations_explain_cold_start_without_inventing_results(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest("recommendations_list"),
                emit=None,
            )

            self.assertIn("suficientes señales", response.payload["text"])
            self.controller._playback.add_tracks.assert_not_called()
        finally:
            library.close()

    def test_recommendations_opt_out_is_saved_and_respected_per_profile(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.set_preference("artist", "Björk")
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest(
                    "music_recommendations_set",
                    {"enabled": False},
                ),
                emit=None,
            )
            self.assertIn("No recomendaré música", response.payload["text"])
            self.assertFalse(library.recommendations_enabled())
            self.assertEqual(self.controller._recommendation_sources(), [])

            with (
                patch.object(
                    self.controller,
                    "player_state",
                    return_value={"queued_tracks": []},
                ),
                patch.object(
                    self.controller,
                    "_recommendation_sources",
                    return_value=[],
                ),
                patch.object(
                    self.controller,
                    "_personalized_mix_sources",
                    return_value=["/artist Alan Walker"],
                ) as fallback_sources,
                patch.object(self.controller, "enqueue") as enqueue,
            ):
                self.controller._refill_queue_if_needed()

            fallback_sources.assert_not_called()
            enqueue.assert_not_called()

            recommendations = self.controller.handle(
                ModuleRequest("recommendations_list"),
                emit=None,
            )
            self.assertIn("desactivadas", recommendations.payload["text"])
            self.assertNotIn("/artist Björk", recommendations.payload["text"])

            personalized = self.controller.handle(
                ModuleRequest("play_personalized"),
                emit=None,
            )
            self.assertIn("desactivadas", personalized.payload["text"])
            self.assertIsNone(self.controller.start_session())
            with patch.object(self.controller, "enqueue") as enqueue:
                self.controller.resume()
            enqueue.assert_not_called()

            profile = library.create_profile("Ana")
            library.select_profile(profile.name)
            library.set_preference("genre", "jazz")
            self.assertTrue(library.recommendations_enabled())
            self.assertTrue(self.controller._recommendation_sources())
        finally:
            library.close()

    def test_personalized_play_uses_the_active_profiles_listening_history(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.record_playback_event(
            event="started",
            track_key="youtube:history-song",
            title="Canción escuchada",
            artist="Artista favorito",
            duration=180,
        )
        library.record_playback_event(
            event="completed",
            track_key="youtube:history-song",
            title="Canción escuchada",
            artist="Artista favorito",
            duration=180,
            played_seconds=180,
        )
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest("play_personalized"),
                emit=None,
            )
            jobs = []
            while not self.controller._search_jobs.empty():
                jobs.append(self.controller._search_jobs.get_nowait())
            self.assertIn("mezcla personalizada", response.payload["text"])
            self.assertTrue(
                any("Artista favorito" in job[2] for job in jobs)
            )
            self.assertEqual(len(jobs), 10)
            self.assertTrue(all(job[6] for job in jobs))
        finally:
            library.close()

    def test_personalized_play_uses_saved_genre_preferences(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.set_preference("genre", "jazz")
        self.controller._music_library = library
        self.controller._behavior_settings = MusicBehaviorSettings(
            profile_percent=100,
            discovery_percent=0,
            surprise_percent=0,
        )
        try:
            response = self.controller.handle(
                ModuleRequest("play_personalized"),
                emit=None,
            )
            jobs = []
            while not self.controller._search_jobs.empty():
                jobs.append(self.controller._search_jobs.get_nowait())

            self.assertIn("mezcla personalizada", response.payload["text"])
            self.assertIn("jazz", [job[2] for job in jobs])
        finally:
            self.controller._music_library = None
            library.close()

    def test_personalized_play_without_taste_asks_before_playing(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest("play_personalized"),
                emit=None,
            )

            self.assertTrue(response.payload["requires_user_input"])
            self.assertIn(
                "qué canción o género",
                response.payload["text"].casefold(),
            )
            self.assertTrue(self.controller._search_jobs.empty())
        finally:
            self.controller._music_library = None
            library.close()

    def test_personalized_play_can_use_fallback_when_prompting_is_disabled(
        self,
    ) -> None:
        self.controller._behavior_settings = MusicBehaviorSettings(
            ask_new_user_preferences=False
        )
        response = self.controller.handle(
            ModuleRequest("play_personalized"),
            emit=None,
        )
        jobs = []
        while not self.controller._search_jobs.empty():
            jobs.append(self.controller._search_jobs.get_nowait())

        self.assertEqual(
            len(jobs),
            self.controller._behavior_settings.mix_length,
        )
        self.assertGreater(len({job[2] for job in jobs}), 1)
        self.assertIn("mezcla personalizada", response.payload["text"])
        for job in jobs:
            self.controller._search_jobs.put(job)
        self.controller._search_jobs.put(None)

        def find_fallback_track(
            source: str,
            *,
            result_limit: int = 1,
        ):
            _ = result_limit
            yield Track(
                f"Resultado {source}",
                180,
                "https://stream.test/result",
            )

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            side_effect=find_fallback_track,
        ):
            self.controller._search_worker()
        self.assertEqual(
            self.controller._playback.add_tracks.call_count,
            self.controller._behavior_settings.mix_length,
        )

    def test_music_blocks_list_filters_by_entity_type(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.add_music_block(
            entity_type="artist",
            value="Bad Bunny",
            scope="permanent",
            duration_hours=None,
            phrase="no lo recomiendes",
            intensity="strong",
        )
        library.add_music_block(
            entity_type="genre",
            value="trap",
            scope="permanent",
            duration_hours=None,
            phrase="no quiero trap",
            intensity="strong",
        )
        self.controller._music_library = library
        try:
            response = self.controller.handle(
                ModuleRequest(
                    "music_blocks_list",
                    {"entity_type": "artist"},
                ),
                emit=None,
            )
            text = response.payload["text"]
            self.assertIn("Bad Bunny", text)
            self.assertNotIn("trap", text)
        finally:
            self.controller._music_library = None
            library.close()

    def test_context_search_uses_completed_artist_history_as_music_taste(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.record_playback_event(
            event="started",
            track_key="youtube:study-song",
            title="Una canción",
            artist="Artista escuchado",
            duration=120,
        )
        library.record_playback_event(
            event="completed",
            track_key="youtube:study-song",
            title="Una canción",
            artist="Artista escuchado",
            duration=120,
            played_seconds=120,
        )
        self.controller._music_library = library
        try:
            query = self.controller._with_preferences("para estudiar", True)

            self.assertEqual(query, "para estudiar Artista escuchado")
        finally:
            library.close()

    def test_media_duration_formats_long_tracks(self) -> None:
        self.assertEqual(format_duration(83), "1:23")
        self.assertEqual(format_duration(3661), "1:01:01")

    def test_spotify_track_resolves_through_oembed_and_youtube_search(
        self,
    ) -> None:
        class FakeResponse:
            text = ""

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, str]:
                return {"title": "Never Gonna Give You Up"}

        class FakeDownloader:
            def __init__(self, _options: dict[str, object]) -> None:
                pass

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                self.source = source
                return {
                    "entries": [
                        {
                            "title": "Never Gonna Give You Up",
                            "duration": 213,
                            "url": "https://stream.example/spotify-track",
                        }
                    ]
                }

            def process_ie_result(
                self,
                info: dict[str, object],
                *,
                download: bool,
            ) -> dict[str, object]:
                return info

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with (
            patch.dict("sys.modules", {"yt_dlp": fake_module}),
            patch(
                "modules.music_module.desktop_player.requests.get",
                return_value=FakeResponse(),
            ) as get,
        ):
            track = resolve_track(
                "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC"
            )

        self.assertEqual(track.stream_url, "https://stream.example/spotify-track")
        get.assert_called_once()

    def test_spotify_playlist_resolves_each_track_as_a_search(
        self,
    ) -> None:
        class FakeResponse:
            text = """
            <li data-testid="tracklist-row-0">
              <h3>Primera</h3><h4>Artista Uno</h4>
            </li>
            <li data-testid="tracklist-row-1">
              <h3>Segunda</h3><h4>Artista Dos</h4>
            </li>
            """

            def raise_for_status(self) -> None:
                return None

        resolved_sources: list[str] = []

        class FakeDownloader:
            def __init__(self, _options: dict[str, object]) -> None:
                pass

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                resolved_sources.append(source)
                title = (
                    "Primera"
                    if source.endswith("Primera Artista Uno")
                    else "Segunda"
                )
                return {
                    "entries": [
                        {
                            "title": title,
                            "duration": 120,
                            "url": f"https://stream.example/{title.lower()}",
                        }
                    ]
                }

            def process_ie_result(
                self,
                info: dict[str, object],
                *,
                download: bool,
            ) -> dict[str, object]:
                return info

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with (
            patch.dict("sys.modules", {"yt_dlp": fake_module}),
            patch(
                "modules.music_module.desktop_player.requests.get",
                return_value=FakeResponse(),
            ),
        ):
            tracks = resolve_tracks(
                "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
            )

        self.assertEqual(
            resolved_sources,
            [
                "ytsearch1:Primera Artista Uno",
                "ytsearch1:Segunda Artista Dos",
            ],
        )
        self.assertEqual([track.title for track in tracks], ["Primera", "Segunda"])

    def test_track_search_uses_yt_dlp_without_downloading(self) -> None:
        class FakeDownloader:
            def __init__(self, options: dict[str, object]) -> None:
                self.options = options

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                self.source = source
                self.download = download
                self.process = process
                return {
                    "entries": [
                        None,
                        {
                            "title": "Canción",
                            "duration": 120,
                            "url": "https://stream.example/audio",
                            "thumbnail": "https://img.example/cover.jpg",
                        },
                    ]
                }

            def process_ie_result(
                self,
                info: dict[str, object],
                *,
                download: bool,
            ) -> dict[str, object]:
                return info

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with patch.dict("sys.modules", {"yt_dlp": fake_module}):
            track = resolve_track("Canción")

        self.assertEqual(
            track,
            Track(
                "Canción",
                120.0,
                "https://stream.example/audio",
                "https://img.example/cover.jpg",
            ),
        )

    def test_artist_search_asks_yt_dlp_for_the_configured_result_limit(self) -> None:
        sources: list[str] = []
        received_options: list[dict[str, object]] = []

        class FakeDownloader:
            def __init__(self, options: dict[str, object]) -> None:
                received_options.append(options)

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                sources.append(source)
                return {
                    "entries": [
                        {
                            "title": "Canción del artista",
                            "duration": 120,
                            "url": "https://stream.example/audio",
                        }
                    ]
                }

            def process_ie_result(
                self,
                info: dict[str, object],
                *,
                download: bool,
            ) -> dict[str, object]:
                return info

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with patch.dict("sys.modules", {"yt_dlp": fake_module}):
            tracks = resolve_tracks("Coldplay", result_limit=10)

        self.assertEqual(sources, ["ytsearch10:Coldplay"])
        self.assertTrue(received_options[0]["noplaylist"])
        self.assertEqual([track.title for track in tracks], ["Canción del artista"])

    def test_to_sweet_search_resolves_stream_without_download(self) -> None:
        calls: list[tuple[str, bool, bool]] = []

        class FakeDownloader:
            def __init__(self, _options: dict[str, object]) -> None:
                return None

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                calls.append((source, download, process))
                if source.startswith("ytsearch"):
                    return {
                        "entries": [
                            {
                                "_type": "url",
                                "url": "https://www.youtube.com/watch?v=too-sweet",
                            }
                        ]
                    }
                return {
                    "title": "Hozier - Too Sweet",
                    "duration": 248,
                    "url": "https://stream.example/too-sweet",
                }

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with patch.dict("sys.modules", {"yt_dlp": fake_module}):
            tracks = list(iter_tracks("to sweet", result_limit=1))

        self.assertEqual(
            calls,
            [
                ("ytsearch1:to sweet", False, False),
                ("https://www.youtube.com/watch?v=too-sweet", False, True),
            ],
        )
        self.assertEqual(
            tracks,
            [
                Track(
                    "Hozier - Too Sweet",
                    248.0,
                    "https://stream.example/too-sweet",
                )
            ],
        )

    def test_youtube_playlist_resolves_all_reproducible_entries(self) -> None:
        received_options: list[dict[str, object]] = []
        resolved_sources: list[str] = []

        class FakeDownloader:
            def __init__(self, options: dict[str, object]) -> None:
                received_options.append(options)

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                resolved_sources.append(source)
                if source.startswith(
                    "https://www.youtube.com/watch?v="
                ):
                    video_id = source.rsplit("=", 1)[-1]
                    return {
                        "title": "Primera" if video_id == "first" else "Segunda",
                        "duration": 120 if video_id == "first" else 140,
                        "url": (
                            "https://stream.example/first"
                            if video_id == "first"
                            else "https://stream.example/second"
                        ),
                    }
                return {
                    "_type": "playlist",
                    "entries": [
                        {
                            "_type": "url",
                            "title": "Primera",
                            "id": "first",
                            "ie_key": "Youtube",
                            "url": "first",
                        },
                        None,
                        {
                            "_type": "url",
                            "id": "second",
                            "ie_key": "Youtube",
                            "url": "second",
                        },
                    ],
                }

            def process_ie_result(
                self,
                info: dict[str, object],
                *,
                download: bool,
            ) -> dict[str, object]:
                return info

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with patch.dict("sys.modules", {"yt_dlp": fake_module}):
            tracks = resolve_tracks(
                "https://www.youtube.com/playlist?list=PL123"
            )

        self.assertEqual(
            tracks,
            [
                Track("Primera", 120, "https://stream.example/first"),
                Track("Segunda", 140, "https://stream.example/second"),
            ],
        )
        self.assertFalse(received_options[0]["noplaylist"])
        self.assertEqual(
            resolved_sources,
            [
                "https://www.youtube.com/playlist?list=PL123",
                "https://www.youtube.com/watch?v=first",
                "https://www.youtube.com/watch?v=second",
            ],
        )

    def test_playlist_yields_first_track_before_reading_remaining_entries(
        self,
    ) -> None:
        events: list[str] = []
        process_flags: list[bool] = []

        class FakeDownloader:
            def __init__(self, _options: dict[str, object]) -> None:
                pass

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                events.append("closed")

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                process_flags.append(process)
                if source == "https://www.youtube.com/playlist?list=PL123":
                    def entries():
                        events.append("read:first")
                        yield {
                            "_type": "url",
                            "id": "first",
                            "ie_key": "Youtube",
                            "url": "first",
                        }
                        events.append("read:second")
                        yield {
                            "_type": "url",
                            "id": "second",
                            "ie_key": "Youtube",
                            "url": "second",
                        }

                    return {
                        "title": "Playlist de prueba",
                        "entries": entries(),
                    }
                events.append("resolve:first")
                return {
                    "title": "Primera",
                    "duration": 120,
                    "url": "https://stream.example/first",
                }

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with patch.dict("sys.modules", {"yt_dlp": fake_module}):
            tracks = iter_tracks(
                "https://www.youtube.com/playlist?list=PL123"
            )
            first = next(tracks)
            self.assertEqual(first.title, "Primera")
            self.assertEqual(first.playlist_title, "Playlist de prueba")
            self.assertEqual(
                events,
                ["read:first", "resolve:first"],
            )
            tracks.close()

        self.assertEqual(events, ["read:first", "resolve:first", "closed"])
        self.assertEqual(process_flags, [False, True])

    def test_title_with_colon_is_searched_instead_of_treated_as_url_scheme(
        self,
    ) -> None:
        sources: list[str] = []

        class FakeDownloader:
            def __init__(self, _options: dict[str, object]) -> None:
                pass

            def __enter__(self) -> "FakeDownloader":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(
                self,
                source: str,
                *,
                download: bool,
                process: bool = True,
            ) -> dict[str, object]:
                sources.append(source)
                return {
                    "entries": [
                        {
                            "id": "madness",
                            "title": "MADNESS: Project Nexus",
                            "duration": 120,
                            "url": "https://stream.example/madness",
                        }
                    ]
                }

            def process_ie_result(
                self,
                info: dict[str, object],
                *,
                download: bool,
            ) -> dict[str, object]:
                return info

        fake_module = ModuleType("yt_dlp")
        fake_module.YoutubeDL = FakeDownloader
        with patch.dict("sys.modules", {"yt_dlp": fake_module}):
            tracks = list(iter_tracks("MADNESS: Project Nexus"))

        self.assertEqual(sources, ["ytsearch1:MADNESS: Project Nexus"])
        self.assertEqual(tracks[0].title, "MADNESS: Project Nexus")

    def test_playback_actor_routes_controls_to_vlc(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 24_000
        manager = Mock()
        player.event_manager.return_value = manager
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )
        messages: list[str] = []
        track_events: list[tuple[str, str, float]] = []
        seek_events: list[tuple[str, float, float]] = []

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(
                on_status=messages.append,
                on_track_event=lambda track, event, seconds: track_events.append(
                    (track.title, event, seconds)
                ),
                on_seek_event=lambda track, start, end: seek_events.append(
                    (track.title, start, end)
                ),
            )
            playback.add_tracks(
                [
                    Track(
                        "Canción",
                        120,
                        "https://stream.example/audio",
                        "https://img.example/cover.jpg",
                        artist="Artista",
                        source_id="track-id",
                    ),
                    Track(
                        "Siguiente",
                        90,
                        "https://stream.example/next",
                    ),
                ]
            )
            state = playback.snapshot()
            self.assertTrue(state["active"])
            self.assertEqual(state["title"], "Canción")
            self.assertEqual(state["elapsed"], 24.0)
            self.assertEqual(state["queued"], ["Siguiente"])
            self.assertEqual(
                state["thumbnail_url"],
                "https://img.example/cover.jpg",
            )

            time.sleep(0.05)
            playback.send("pause")
            paused = playback.snapshot()
            self.assertTrue(paused["paused"])
            self.assertEqual(paused["queued"], ["Siguiente"])
            playback.send("seek", 30_000)
            playback.snapshot()
            playback.close()

        fake_vlc.Instance.assert_called_once_with("--no-video", "--quiet")
        player.set_media.assert_called_once()
        player.play.assert_called_once_with()
        player.pause.assert_called_once_with()
        player.set_time.assert_called_once_with(30_000)
        self.assertTrue(any("Reproduciendo ahora" in message for message in messages))
        self.assertEqual(
            [(title, event) for title, event, _seconds in track_events],
            [("Canción", "started"), ("Canción", "stopped")],
        )
        self.assertGreater(track_events[-1][2], 0)
        self.assertLess(track_events[-1][2], 1)
        self.assertEqual(seek_events, [("Canción", 24.0, 30.0)])

    def test_playback_solo_track_replaces_current_and_pending_tracks(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=Mock())
            playback.add_tracks(
                [
                    Track("Actual", 120, "https://stream.test/current"),
                    Track("En cola", 120, "https://stream.test/queued"),
                ]
            )
            playback.play_solo_track(
                Track("Solicitada", 120, "https://stream.test/solo")
            )

            state = playback.snapshot()
            self.assertEqual(state["title"], "Solicitada")
            self.assertEqual(state["queued"], [])
            playback.close()

    def test_restored_track_resumes_when_requested(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.set_time.return_value = 0
        player.get_time.return_value = 10_000
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )
        messages: list[str] = []

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=messages.append)
            try:
                playback.restore_session(
                    Track("Recuperada", 180, "https://stream.test/saved"),
                    [Track("En cola", 120, "https://stream.test/queued")],
                    [],
                    10,
                    "off",
                    False,
                    70,
                )
                state = playback.snapshot()
            finally:
                playback.close()

        self.assertTrue(state["active"])
        self.assertFalse(state["paused"])
        self.assertEqual(state["queued"], ["En cola"])
        self.assertTrue(
            any(
                "Reproduciendo ahora: Recuperada" in message
                for message in messages
            )
        )
        self.assertFalse(
            any(
                "Restauré «Recuperada» en pausa" in message
                for message in messages
            )
        )

    def test_restoring_session_skips_unapproved_long_tracks(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )
        messages: list[str] = []

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=messages.append)
            try:
                playback.restore_session(
                    Track(
                        "HOMBRES G 40 AÑOS Y SEGUIMOS EMPEZANDO",
                        2 * 60 * 60,
                        "https://stream.test/concert",
                    ),
                    [
                        Track(
                            "Recopilación de éxitos",
                            45 * 60,
                            "https://stream.test/compilation",
                        ),
                        Track(
                            "Canción siguiente",
                            180,
                            "https://stream.test/song",
                        ),
                    ],
                    [],
                    120,
                    "off",
                    False,
                    70,
                )
                state = playback.snapshot()
            finally:
                playback.close()

        self.assertTrue(state["active"])
        self.assertEqual(state["title"], "Canción siguiente")
        self.assertEqual(state["queued"], [])
        self.assertEqual(player.play.call_count, 1)
        self.assertEqual(
            sum("Omití «" in message for message in messages),
            2,
        )

    def test_saved_longform_track_with_explicit_permission_is_restored(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )
        long_track = Track(
            "Concierto solicitado",
            2 * 60 * 60,
            "https://stream.test/concert",
            longform_allowed=True,
        )

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.restore_session(
                    long_track,
                    [],
                    [],
                    0,
                    "off",
                    False,
                    70,
                )
                state = playback.snapshot()
            finally:
                playback.close()

        self.assertTrue(state["active"])
        self.assertEqual(state["title"], "Concierto solicitado")
        self.assertTrue(state["current_track"]["longform_allowed"])

    def test_playback_interrupt_resumes_current_and_preserves_queue(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 24_000
        manager = Mock()
        callbacks: dict[int, Callable[..., None]] = {}
        manager.event_attach.side_effect = (
            lambda event_type, callback: callbacks.__setitem__(
                event_type,
                callback,
            )
        )
        player.event_manager.return_value = manager
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        def wait_for_state(playback, predicate):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = playback.snapshot()
                if predicate(state):
                    return state
                time.sleep(0.01)
            self.fail("El reproductor no alcanzó el estado esperado.")

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_tracks(
                    [
                        Track("Actual", 180, "https://stream.test/current"),
                        Track("En cola", 200, "https://stream.test/queued"),
                    ]
                )
                playback.interrupt_track(
                    Track("Solicitada", 120, "https://stream.test/requested")
                )
                interrupted = playback.snapshot()
                self.assertEqual(interrupted["title"], "Solicitada")
                self.assertEqual(interrupted["queued"], ["En cola"])
                media_set_positions = [
                    index
                    for index, call in enumerate(player.method_calls)
                    if call[0] == "set_media"
                ]
                self.assertEqual(len(media_set_positions), 2)
                self.assertTrue(
                    any(
                        call[0] == "stop"
                        for call in player.method_calls[
                            media_set_positions[0] + 1 :
                            media_set_positions[1]
                        ]
                    )
                )

                callbacks[1](None)
                resumed = wait_for_state(
                    playback,
                    lambda state: (
                        state["active"]
                        and state["title"] == "Actual"
                        and state["queued"] == ["En cola"]
                    ),
                )
                self.assertEqual(resumed["elapsed"], 24.0)
                self.assertFalse(resumed["paused"])
            finally:
                playback.close()

        player.pause.assert_called_once_with()
        player.set_time.assert_called_once_with(24_000)

    def test_playback_session_does_not_allow_repeat_modes(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )
        messages: list[str] = []

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=messages.append)
            try:
                playback.begin_session(1)
                playback.add_tracks(
                    [Track("Canción", 120, "https://stream.test/audio")],
                    session_id=1,
                )
                playback.send("repeat_mode", "playlist")
                state = playback.snapshot()

                self.assertEqual(state["repeat_mode"], "off")
                self.assertTrue(
                    any(
                        "desactivada durante una sesión" in message
                        for message in messages
                    )
                )
            finally:
                playback.close()

    def test_playback_start_error_reports_failure_and_advances_queue(self) -> None:
        player = Mock()
        player.play.side_effect = [-1, 0]
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )
        events: list[tuple[str, str]] = []

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(
                on_status=lambda _message: None,
                on_track_event=lambda track, event, _seconds: events.append(
                    (track.title, event)
                ),
            )
            try:
                playback.add_tracks(
                    [
                        Track("Fallida", 120, "https://stream.test/expired"),
                        Track("Siguiente", 90, "https://stream.test/next"),
                    ]
                )
                deadline = time.monotonic() + 2
                state = playback.snapshot()
                while (
                    state["title"] != "Siguiente"
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.01)
                    state = playback.snapshot()

                self.assertEqual(state["title"], "Siguiente")
                self.assertEqual(state["queued"], [])
                self.assertIn(("Fallida", "error"), events)
            finally:
                playback.close()

    def test_play_next_keeps_current_and_existing_queue_order(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_tracks(
                    [
                        Track("Actual", 120, "https://stream.test/current"),
                        Track(
                            "Primera pendiente",
                            90,
                            "https://stream.test/first",
                        ),
                        Track(
                            "Segunda pendiente",
                            80,
                            "https://stream.test/second",
                        ),
                    ]
                )
                playback.add_tracks(
                    [
                        Track(
                            "Solicitada",
                            100,
                            "https://stream.test/requested",
                        )
                    ],
                    play_next=True,
                )

                state = playback.snapshot()
                self.assertEqual(state["title"], "Actual")
                self.assertEqual(
                    state["queued"],
                    [
                        "Solicitada",
                        "Primera pendiente",
                        "Segunda pendiente",
                    ],
                )
            finally:
                playback.close()

    def test_replace_current_keeps_queue_and_then_continues_it(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        manager = Mock()
        callbacks: dict[int, Callable[..., None]] = {}
        manager.event_attach.side_effect = (
            lambda event_type, callback: callbacks.__setitem__(
                event_type,
                callback,
            )
        )
        player.event_manager.return_value = manager
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        library = MusicLibrary(":memory:")
        library.open()
        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_tracks(
                    [
                        Track("Actual", 120, "https://stream.test/current"),
                        Track(
                            "Primera pendiente",
                            90,
                            "https://stream.test/first",
                        ),
                        Track(
                            "Segunda pendiente",
                            80,
                            "https://stream.test/second",
                        ),
                    ]
                )
                playback.replace_current_track(
                    Track(
                        "Solicitada",
                        100,
                        "https://stream.test/requested",
                    )
                )

                state = playback.snapshot()
                self.assertEqual(state["title"], "Solicitada")
                self.assertEqual(
                    state["queued"],
                    ["Primera pendiente", "Segunda pendiente"],
                )
                library.save_playback_session(state)
                saved = library.load_playback_session()
                self.assertEqual(
                    [
                        item["title"]
                        for item in saved["queued_tracks"]
                    ],
                    ["Primera pendiente", "Segunda pendiente"],
                )
                self.assertEqual(
                    saved["current_track"]["title"],
                    "Solicitada",
                )

                callbacks[1](None)
                deadline = time.monotonic() + 2
                state = playback.snapshot()
                while (
                    state["title"] != "Primera pendiente"
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.01)
                    state = playback.snapshot()
                self.assertEqual(state["title"], "Primera pendiente")
                self.assertEqual(state["queued"], ["Segunda pendiente"])
            finally:
                playback.close()
                library.close()

    def test_replace_current_moves_existing_queue_track_without_duplicate(
        self,
    ) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        player.event_manager.return_value = Mock()
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_tracks(
                    [
                        Track("Actual", 120, "https://stream.test/current"),
                        Track("B", 90, "https://stream.test/b"),
                        Track("C", 80, "https://stream.test/c"),
                        Track(
                            "D",
                            100,
                            "https://stream.test/d",
                            source_id="d",
                        ),
                    ]
                )
                playback.replace_current_track(
                    Track(
                        "D",
                        100,
                        "https://stream.test/d-resolved",
                        source_id="d",
                    )
                )

                state = playback.snapshot()
                self.assertEqual(state["title"], "D")
                self.assertEqual(state["queued"], ["B", "C"])
            finally:
                playback.close()

    def test_restoring_saved_history_keeps_playback_worker_alive(self) -> None:
        playback = PlaybackController(on_status=lambda _message: None)
        try:
            playback.restore_history(
                [Track("Anterior", 120, "https://stream.test/previous")]
            )
            state = playback.snapshot()
            self.assertTrue(state["can_previous"])
            self.assertTrue(playback._thread.is_alive())
        finally:
            playback.close()

    def test_playback_supports_previous_track_and_repeat_current(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        manager = Mock()
        callbacks: dict[int, Callable[..., None]] = {}
        manager.event_attach.side_effect = (
            lambda event_type, callback: callbacks.__setitem__(
                event_type,
                callback,
            )
        )
        player.event_manager.return_value = manager
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        def wait_for_state(playback, predicate):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = playback.snapshot()
                if predicate(state):
                    return state
                time.sleep(0.01)
            self.fail("El reproductor no alcanzó el estado esperado.")

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_tracks(
                    [
                        Track("Primera", 120, "https://stream.test/first"),
                        Track("Segunda", 90, "https://stream.test/second"),
                    ]
                )
                wait_for_state(
                    playback,
                    lambda state: state["active"] and state["title"] == "Primera",
                )
                callbacks[1](None)
                second = wait_for_state(
                    playback,
                    lambda state: state["active"] and state["title"] == "Segunda",
                )
                self.assertTrue(second["can_previous"])

                playback.send("previous")
                previous = wait_for_state(
                    playback,
                    lambda state: (
                        state["active"]
                        and state["title"] == "Primera"
                        and state["queued"] == ["Segunda"]
                    ),
                )
                self.assertFalse(previous["can_previous"])

                playback.send("repeat", True)
                wait_for_state(playback, lambda state: state["repeat_current"])
                play_count = player.play.call_count
                callbacks[1](None)
                deadline = time.monotonic() + 2
                while (
                    player.play.call_count <= play_count
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.01)
                self.assertGreater(player.play.call_count, play_count)
                repeated = wait_for_state(
                    playback,
                    lambda state: (
                        state["active"]
                        and state["title"] == "Primera"
                        and state["repeat_current"]
                        and state["queued"] == ["Segunda"]
                    ),
                )
                self.assertTrue(repeated["active"])
            finally:
                playback.close()

    def test_playback_can_replay_a_finished_last_track(self) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        manager = Mock()
        callbacks: dict[int, Callable[..., None]] = {}
        manager.event_attach.side_effect = (
            lambda event_type, callback: callbacks.__setitem__(
                event_type,
                callback,
            )
        )
        player.event_manager.return_value = manager
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        def wait_for_state(playback, predicate):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = playback.snapshot()
                if predicate(state):
                    return state
                time.sleep(0.01)
            self.fail("El reproductor no alcanzó el estado esperado.")

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_track(
                    Track(
                        "Final",
                        120,
                        "https://stream.test/final",
                        "https://img.test/final.jpg",
                    )
                )
                callbacks[1](None)
                finished = wait_for_state(
                    playback,
                    lambda state: state["can_replay"] and not state["active"],
                )
                self.assertEqual(finished["title"], "Final")
                self.assertEqual(
                    finished["thumbnail_url"],
                    "https://img.test/final.jpg",
                )

                playback.send("replay")
                replayed = wait_for_state(
                    playback,
                    lambda state: state["active"] and state["title"] == "Final",
                )
                self.assertFalse(replayed["can_replay"])
                callbacks[1](None)
                wait_for_state(
                    playback,
                    lambda state: state["can_replay"] and not state["active"],
                )
                playback.reset_navigation()
                reset = playback.snapshot()
                self.assertFalse(reset["can_replay"])
                self.assertEqual(reset["title"], "")
            finally:
                playback.close()

    def test_playback_shuffles_queue_and_repeats_playlist_without_skipping_tracks(
        self,
    ) -> None:
        player = Mock()
        player.play.return_value = 0
        player.get_time.return_value = 0
        manager = Mock()
        callbacks: dict[int, Callable[..., None]] = {}
        manager.event_attach.side_effect = (
            lambda event_type, callback: callbacks.__setitem__(
                event_type,
                callback,
            )
        )
        player.event_manager.return_value = manager
        instance = Mock()
        instance.media_player_new.return_value = player
        fake_vlc = SimpleNamespace(
            Instance=Mock(return_value=instance),
            EventType=SimpleNamespace(
                MediaPlayerEndReached=1,
                MediaPlayerEncounteredError=2,
            ),
        )

        def wait_for_state(playback, predicate):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = playback.snapshot()
                if predicate(state):
                    return state
                time.sleep(0.01)
            self.fail("El reproductor no alcanzó el estado esperado.")

        with (
            patch.dict("sys.modules", {"vlc": fake_vlc}),
            patch(
                "modules.music_module.desktop_player.random.shuffle",
                side_effect=lambda tracks: tracks.reverse(),
            ),
        ):
            playback = PlaybackController(on_status=lambda _message: None)
            try:
                playback.add_tracks(
                    [
                        Track("Primera", 120, "https://stream.test/first"),
                        Track("Segunda", 90, "https://stream.test/second"),
                        Track("Tercera", 95, "https://stream.test/third"),
                    ]
                )
                playback.send("shuffle", True)
                playback.send("repeat_mode", "playlist")
                shuffled = wait_for_state(
                    playback,
                    lambda state: (
                        state["shuffle"]
                        and state["repeat_mode"] == "playlist"
                    ),
                )
                self.assertEqual(shuffled["queued"], ["Tercera", "Segunda"])

                callbacks[1](None)
                self.assertEqual(
                    wait_for_state(
                        playback,
                        lambda state: state["title"] == "Tercera",
                    )["queued"],
                    ["Segunda", "Primera"],
                )
                callbacks[1](None)
                self.assertEqual(
                    wait_for_state(
                        playback,
                        lambda state: state["title"] == "Segunda",
                    )["queued"],
                    ["Primera", "Tercera"],
                )
                callbacks[1](None)
                next_cycle = wait_for_state(
                    playback,
                    lambda state: state["title"] == "Primera",
                )
                self.assertEqual(next_cycle["queued"], ["Tercera", "Segunda"])
            finally:
                playback.close()


if __name__ == "__main__":
    unittest.main()
