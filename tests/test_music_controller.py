"""Pruebas del controlador Core de música."""

import unittest
import time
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
from modules.music_module.music_controller import ThaniaMusicController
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

    def test_long_compilations_are_filtered_unless_explicitly_requested(self) -> None:
        long_mix = Track(
            "Mix Colombiano | Los Éxitos Más Grandes de Colombia",
            44 * 60 + 43,
            "https://stream.test/mix",
        )
        self.assertTrue(is_long_compilation(long_mix))
        self.assertFalse(
            is_long_compilation(
                Track(long_mix.title, 5 * 60, long_mix.stream_url)
            )
        )
        self.assertFalse(
            is_long_compilation(
                Track("Una canción individual", 44 * 60, long_mix.stream_url)
            )
        )

        messages: list[str] = []
        self.controller.set_status_callback(messages.append)
        self.controller.enqueue("música de salsa", use_preferences=False)
        job = self.controller._search_jobs.get_nowait()

        def tracks():
            yield long_mix

        with patch(
            "modules.music_module.music_controller.iter_tracks",
            return_value=tracks(),
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.controller._playback.add_tracks.assert_not_called()
        self.assertTrue(
            any("Omití una recopilación larga" in message for message in messages)
        )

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
            "history_tracks": [],
            "repeat_mode": "playlist",
            "shuffle": True,
            "volume": 45,
        }
        library.save_playback_session(snapshot)
        self.controller._saved_playback_session = snapshot
        resolved = [
            Track("Canción actual", 200, "stream:current"),
            Track("Siguiente", 180, "stream:next"),
        ]

        with (
            patch(
                "modules.music_module.music_controller.iter_tracks",
                side_effect=lambda _query, result_limit=1: iter(
                    [resolved.pop(0)]
                ),
            ),
            patch.object(self.controller._playback, "restore_session") as restore,
        ):
            self.controller.resume()

        restore.assert_called_once()
        args = restore.call_args.args
        self.assertEqual(args[0].title, "Canción actual")
        self.assertEqual([track.title for track in args[1]], ["Siguiente"])
        self.assertEqual(args[3:], (37.5, "playlist", True, 45))
        self.assertIsNone(library.load_playback_session())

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

    def test_seek_validates_track_position_and_routes_milliseconds(self) -> None:
        playback = self.controller._playback
        with patch.object(playback, "send") as send:
            self.controller.seek(42.5)

        send.assert_called_once_with("seek", 42_500)
        with self.assertRaisesRegex(ValueError, "tiempo válido"):
            self.controller.seek(-1)
        with self.assertRaisesRegex(ValueError, "tiempo válido"):
            self.controller.seek(float("nan"))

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
        playback = self.controller.handle(
            ModuleRequest(
                "playlist_play",
                {"name": "Favoritos", "shuffle": True},
            ),
            emit=None,
        )

        self.assertIn("Favoritos (2 canciones)", listing.payload["text"])
        self.assertIn("2 canciones", playback.payload["text"])
        self.assertEqual(
            self.controller._playback.send.call_args_list,
            [unittest.mock.call("shuffle", True)],
        )
        self.assertEqual(
            [self.controller._search_jobs.get_nowait()[4] for _ in range(2)],
            [1, 1],
        )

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
            self.assertIn("género: rock", preferences.payload["text"])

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
            )
            self.controller._record_track_event(track, "started", 0)
            self.controller._record_track_event(track, "completed", 240)
            history = self.controller.handle(
                ModuleRequest("history_list"),
                emit=None,
            )
            self.assertIn("Yellow", history.payload["text"])
            self.assertIn("completada", history.payload["text"])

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

    def test_personalized_play_without_history_uses_a_real_fallback_query(self) -> None:
        response = self.controller.handle(
            ModuleRequest("play_personalized"),
            emit=None,
        )
        jobs = []
        while not self.controller._search_jobs.empty():
            jobs.append(self.controller._search_jobs.get_nowait())

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0][2], "canciones populares Colombia")
        self.assertIn("mezcla personalizada", response.payload["text"])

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
        self.assertEqual([track.title for track in tracks], ["Canción del artista"])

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

        with patch.dict("sys.modules", {"vlc": fake_vlc}):
            playback = PlaybackController(
                on_status=messages.append,
                on_track_event=lambda track, event, seconds: track_events.append(
                    (track.title, event, seconds)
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

            playback.send("pause")
            self.assertTrue(playback.snapshot()["paused"])
            playback.send("seek", 30_000)
            playback.snapshot()
            playback.close()

        player.set_media.assert_called_once()
        player.play.assert_called_once_with()
        player.pause.assert_called_once_with()
        player.set_time.assert_called_once_with(30_000)
        self.assertTrue(any("Reproduciendo ahora" in message for message in messages))
        self.assertEqual(
            [(title, event) for title, event, _seconds in track_events],
            [("Canción", "started"), ("Canción", "stopped")],
        )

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
