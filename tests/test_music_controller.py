"""Pruebas del controlador Core de música de YouTube."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from modules.interface.theme import PALETTES
from modules.music_module.music_controller import ThaniaMusicController
from modules.music_module.youtube_player import YouTubeQueueTrack


class MusicControllerTests(unittest.TestCase):
    def test_theme_colors_are_passed_to_new_youtube_player(self) -> None:
        controller = ThaniaMusicController()
        colors = PALETTES["Oceano"]
        controller.set_theme_colors(colors)

        with patch(
            "modules.music_module.youtube_player.player.YouTubePlayer"
        ) as player_class:
            player = controller._get_or_create_youtube_player()

        self.assertIs(player, player_class.return_value)
        player_class.assert_called_once_with(
            on_status=controller._notify,
            on_result_selected=controller._on_youtube_result_selected,
            on_track_ended=controller._on_track_ended,
            theme_colors=colors,
        )

    def test_theme_changes_update_active_youtube_player(self) -> None:
        controller = ThaniaMusicController()
        player = Mock()
        controller._youtube_player = player

        controller.set_theme_colors(PALETTES["Bosque"])

        player.set_theme_colors.assert_called_once_with(PALETTES["Bosque"])

    def test_local_playback_action_is_not_supported(self) -> None:
        controller = ThaniaMusicController()
        with self.assertRaisesRegex(ValueError, "no soportada"):
            controller.handle(
                ModuleRequest("play_local", {"path": "C:\\Music\\song.mp3"}),
                emit=None,
            )

    def test_controls_use_the_active_youtube_player(self) -> None:
        controller = ThaniaMusicController()
        youtube_player = Mock()
        controller._youtube_player = youtube_player
        controller._current_youtube_query = "song"

        controller.pause()
        controller.resume()
        controller.set_volume(35)
        controller.duck_audio(True)
        controller.stop_playback()

        youtube_player.pause.assert_called_once_with()
        youtube_player.resume.assert_called_once_with()
        youtube_player.set_volume.assert_called_once_with(35)
        youtube_player.duck_audio.assert_called_once_with(True)
        youtube_player.stop.assert_called_once_with()
        self.assertIsNone(controller._current_youtube_query)

    def test_controls_validate_volume_and_require_active_audio(self) -> None:
        controller = ThaniaMusicController()
        with self.assertRaises(RuntimeError):
            controller.pause()
        with self.assertRaises(RuntimeError):
            controller.set_volume(50)
        with self.assertRaises(ValueError):
            controller.set_volume(101)
        with self.assertRaises(TypeError):
            controller.set_volume(True)
        with self.assertRaises(TypeError):
            controller.duck_audio(1)

    def test_stop_releases_the_youtube_player(self) -> None:
        controller = ThaniaMusicController()
        youtube_player = Mock()
        controller._youtube_player = youtube_player
        controller._current_youtube_query = "song"
        controller.start()

        controller.stop()

        youtube_player.close.assert_called_once_with()
        self.assertIsNone(controller._youtube_player)
        self.assertIsNone(controller._current_youtube_query)

    def test_youtube_key_updates_persistence_and_active_player(self) -> None:
        controller = ThaniaMusicController()
        youtube_player = Mock()
        controller._youtube_player = youtube_player

        with patch(
            "modules.music_module.music_controller.save_youtube_api_key"
        ) as save_key:
            controller.set_youtube_api_key(" test-key ")

        save_key.assert_called_once_with(" test-key ")
        youtube_player.set_api_key.assert_called_once_with("test-key")

    def test_youtube_key_status_does_not_expose_the_key(self) -> None:
        controller = ThaniaMusicController()
        with patch(
            "modules.music_module.music_controller.has_youtube_api_key",
            return_value=True,
        ):
            self.assertTrue(controller.youtube_api_key_is_configured())

    def test_youtube_search_request_uses_the_music_contract(self) -> None:
        controller = ThaniaMusicController()
        controller.start()
        with patch.object(controller, "open_youtube_search") as open_search:
            response = controller.handle(
                ModuleRequest(
                    "search_youtube",
                    {"query": "Staring Tipling Rock"},
                ),
                emit=None,
            )

        open_search.assert_called_once_with("Staring Tipling Rock")
        self.assertIn("YouTube", response.payload["text"])
        controller.stop()

    def test_queue_preferences_flag_must_be_boolean(self) -> None:
        controller = ThaniaMusicController()
        controller.start()

        with self.assertRaisesRegex(ValueError, "booleano"):
            controller.handle(
                ModuleRequest(
                    "enqueue_youtube",
                    {
                        "source": "música para estudiar",
                        "use_preferences": 1,
                    },
                ),
                emit=None,
            )

        controller.stop()

    def test_enqueue_restarts_after_the_music_window_was_closed(self) -> None:
        controller = ThaniaMusicController()
        controller.start()
        player = Mock()
        player.is_active = False
        controller._youtube_player = player
        controller._current_youtube_query = "Previous song"
        controller._current_video_id = "previous-video"

        with patch(
            "modules.music_module.music_controller.threading.Thread"
        ) as thread_class:
            controller.enqueue_youtube("Next song")

        self.assertIsNone(controller._current_youtube_query)
        self.assertIsNone(controller._current_video_id)
        self.assertEqual(controller.queue_snapshot(), ["Next song"])
        thread_class.assert_called_once()
        thread_class.return_value.start.assert_called_once_with()
        controller.stop()

    def test_youtube_search_worker_opens_results_and_notifies(self) -> None:
        controller = ThaniaMusicController()
        controller.start()
        messages: list[str] = []
        controller.set_status_callback(messages.append)
        youtube_player = Mock()
        controller._youtube_player = youtube_player

        controller._open_youtube_search_worker("Staring Tipling Rock")

        youtube_player.open_search.assert_called_once_with(
            "Staring Tipling Rock"
        )
        self.assertIn("Staring Tipling Rock", messages[0])
        controller.stop()

    def test_queue_worker_plays_in_order_and_advances_after_end(self) -> None:
        controller = ThaniaMusicController()
        controller.start()
        player = Mock()
        player.play_track.side_effect = ("First song", "Second song")
        player.current_video_id = "first-video"
        controller._youtube_player = player
        controller._queue_tracks.extend(
            (
                (YouTubeQueueTrack(query="First song"), 0),
                (
                    YouTubeQueueTrack(
                        video_id="second-video",
                        title="Second song",
                    ),
                    0,
                ),
            )
        )
        controller._queue_worker_running = True

        controller._queue_worker()

        player.play_track.assert_called_once_with(
            YouTubeQueueTrack(query="First song")
        )
        self.assertEqual(controller._current_youtube_query, "First song")
        self.assertEqual(controller.queue_snapshot(), ["Second song"])

        with patch(
            "modules.music_module.music_controller.threading.Thread"
        ) as thread_class:
            controller._on_track_ended("first-video")

        thread_class.assert_called_once()
        self.assertIsNone(controller._current_youtube_query)
        controller._queue_worker()

        self.assertEqual(player.play_track.call_count, 2)
        self.assertEqual(controller._current_youtube_query, "Second song")
        controller.stop()

    def test_queue_uses_saved_preferences_for_general_music_requests(self) -> None:
        controller = ThaniaMusicController()
        controller.start()
        player = Mock()
        player.resolve_queue_input.return_value = [
            YouTubeQueueTrack(query="música para estudiar")
        ]
        player.play_track.return_value = "Lo-fi Study Mix"
        player.current_video_id = "study-video"
        controller._youtube_player = player
        controller.set_music_preferences_provider(
            lambda: ["Le gusta el lo-fi instrumental"]
        )
        controller._queue_sources.append(
            ("música para estudiar", 0, None)
        )
        controller._queue_worker_running = True

        controller._queue_worker()

        player.resolve_queue_input.assert_called_once_with(
            "música para estudiar Le gusta el lo-fi instrumental"
        )
        self.assertEqual(controller._current_youtube_query, "música para estudiar")
        controller.stop()

    def test_play_youtube_expands_a_playlist_and_queues_remaining_tracks(
        self,
    ) -> None:
        controller = ThaniaMusicController()
        controller.start()
        player = Mock()
        player.resolve_queue_input.return_value = [
            YouTubeQueueTrack(
                video_id="dQw4w9WgXcQ",
                title="First song",
            ),
            YouTubeQueueTrack(
                video_id="M7lc1UVf-VE",
                title="Second song",
            ),
        ]
        player.play_track.return_value = "First song"
        player.current_video_id = "dQw4w9WgXcQ"
        controller._youtube_player = player

        controller._play_youtube_worker(
            "https://youtube.com/playlist?list=PL-example",
            generation=0,
            queue_generation=0,
        )

        player.play_track.assert_called_once_with(
            YouTubeQueueTrack(
                video_id="dQw4w9WgXcQ",
                title="First song",
            )
        )
        self.assertEqual(
            controller._current_youtube_query,
            "https://youtube.com/playlist?list=PL-example",
        )
        self.assertEqual(controller.queue_snapshot(), ["Second song"])
        controller.stop()

if __name__ == "__main__":
    unittest.main()
