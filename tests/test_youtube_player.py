"""Pruebas de búsqueda y controles del reproductor oficial de YouTube."""

import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from modules.interface.theme import PALETTES
from modules.music_module.youtube_player import (
    YouTubePlayer,
    YouTubeQueueTrack,
)
from modules.music_module.youtube_player._webview import (
    _enable_webview_autoplay,
    _release_player_topmost,
    _show_player,
)


class YouTubePlayerTests(unittest.TestCase):
    def test_closing_the_window_signals_the_player_process(self) -> None:
        closed_callbacks = []

        class ClosedEvent:
            def __iadd__(self, callback):
                closed_callbacks.append(callback)
                return self

        window = Mock()
        window.events.closing = ClosedEvent()
        window.events.shown = ClosedEvent()
        webview = Mock()
        webview.create_window.return_value = window
        webview.start.side_effect = lambda **_kwargs: closed_callbacks[0]()
        close_event = Mock()

        with patch.dict("sys.modules", {"webview": webview}):
            with patch.dict(
                os.environ,
                {"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": ""},
            ):
                _show_player(
                    "http://127.0.0.1/player",
                    Mock(),
                    close_event,
                )

        close_event.set.assert_called_once_with()

    def test_autoplay_flag_preserves_existing_webview_arguments(self) -> None:
        variable = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
        with patch.dict(os.environ, {variable: "--existing-flag"}):
            _enable_webview_autoplay()
            _enable_webview_autoplay()

            self.assertEqual(
                os.environ[variable],
                "--existing-flag --autoplay-policy=no-user-gesture-required",
            )

    def test_player_window_is_raised_then_releases_topmost(self) -> None:
        shown_callbacks = []

        class ShownEvent:
            def __iadd__(self, callback):
                shown_callbacks.append(callback)
                return self

        class ClosingEvent:
            def __init__(self):
                self.callbacks = []

            def __iadd__(self, callback):
                self.callbacks.append(callback)
                return self

        window = Mock()
        window.events.shown = ShownEvent()
        window.events.closing = ClosingEvent()
        webview = Mock()
        webview.create_window.return_value = window

        def start_player(**kwargs):
            self.assertEqual(kwargs, {"gui": "edgechromium"})
            shown_callbacks[0]()

        webview.start.side_effect = start_player
        close_event = Mock()
        close_event.is_set.return_value = False

        with (
            patch.dict("sys.modules", {"webview": webview}),
            patch.dict(
                os.environ,
                {"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": ""},
            ),
            patch(
                "modules.music_module.youtube_player._webview.threading.Timer"
            ) as timer_class,
        ):
            _show_player("http://127.0.0.1/player", Mock(), close_event)

        webview.create_window.assert_called_once_with(
            "THANIA | Música",
            "http://127.0.0.1/player",
            width=520,
            height=390,
            min_size=(400, 300),
            resizable=True,
            focus=True,
            on_top=True,
        )
        window.restore.assert_called_once_with()
        timer_class.assert_called_once_with(
            1.0,
            _release_player_topmost,
            args=(window, close_event),
        )
        timer_class.return_value.start.assert_called_once_with()

        callback = timer_class.call_args.args[1]
        callback(*timer_class.call_args.kwargs["args"])

        self.assertFalse(window.on_top)

    def test_music_request_reopens_a_window_that_is_closing(self) -> None:
        player = YouTubePlayer(api_key="test-key")
        previous_process = Mock()
        previous_process.is_alive.side_effect = (True, False)
        player._window_process = previous_process
        player._window_close_event = Mock()
        player._window_close_event.is_set.return_value = True
        player._server = Mock()
        player._server.server_address = ("127.0.0.1", 12345)
        next_event = Mock()
        next_process = Mock()

        with (
            patch.object(player._context, "Event", return_value=next_event),
            patch.object(
                player._context,
                "Process",
                return_value=next_process,
            ),
            patch(
                "modules.music_module.youtube_player.player.threading.Thread"
            ) as thread_class,
        ):
            player._ensure_window()

        previous_process.join.assert_called_once_with(timeout=3)
        next_process.start.assert_called_once_with()
        self.assertIs(player._window_process, next_process)
        self.assertIs(player._window_close_event, next_event)
        thread_class.assert_called_once()

    def test_closed_window_is_not_reported_as_active_playback(self) -> None:
        player = YouTubePlayer(api_key="test-key")
        player._active_video = True
        player._window_process = Mock()
        player._window_process.is_alive.return_value = True
        player._window_close_event = Mock()
        player._window_close_event.is_set.return_value = True

        self.assertFalse(player.is_active)
        self.assertFalse(player._active_video)

    def test_player_window_uses_and_updates_the_current_theme(self) -> None:
        ocean_colors = PALETTES["Oceano"]
        forest_colors = PALETTES["Bosque"]
        player = YouTubePlayer(
            api_key="test-key",
            theme_colors=ocean_colors,
        )
        player._ensure_server()
        address = player._server.server_address
        base_url = f"http://{address[0]}:{address[1]}"
        try:
            page = requests.get(f"{base_url}/player", timeout=2)
            initial = requests.get(f"{base_url}/initial", timeout=2).json()
            player.set_theme_colors(forest_colors)
            updated = requests.get(f"{base_url}/state", timeout=2).json()
        finally:
            player.close()

        self.assertIn(
            f"--background-color: {ocean_colors['background']};",
            page.text,
        )
        self.assertEqual(
            initial["theme"]["primary"],
            ocean_colors["primary"],
        )
        self.assertEqual(
            updated["theme"]["background"],
            forest_colors["background"],
        )
        self.assertIn("applyTheme(state.theme || {})", page.text)

    def test_watch_route_navigates_in_window_for_age_verification(self) -> None:
        messages = []
        player = YouTubePlayer(
            api_key="test-key",
            on_status=messages.append,
        )
        player._state.set_video("age-video", "Age-restricted song")
        player._ensure_server()
        address = player._server.server_address
        url = f"http://{address[0]}:{address[1]}/watch?video_id=age-video"
        try:
            response = requests.get(url, timeout=2)
        finally:
            player.close()

        self.assertEqual(
            response.json(),
            {"url": "https://www.youtube.com/watch?v=age-video&autoplay=1"},
        )
        self.assertTrue(player._window_showing_youtube)
        self.assertIn("restricción de edad", messages[0])

    def test_play_searches_for_one_embeddable_video_and_updates_player_state(
        self,
    ) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "video-123"},
                    "snippet": {"title": "Staring - Tipling Rock"},
                }
            ]
        }
        player = YouTubePlayer(api_key="test-key")
        with (
            patch(
                "modules.music_module.youtube_player.requests.get",
                return_value=response,
            ) as get,
            patch.object(player, "_ensure_server") as ensure_server,
            patch.object(player, "_ensure_window") as ensure_window,
        ):
            title = player.play("Staring Tipling Rock")

        self.assertEqual(title, "Staring - Tipling Rock")
        get.assert_called_once_with(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": "Staring Tipling Rock",
                "type": "video",
                "maxResults": 5,
                "videoEmbeddable": "true",
                "key": "test-key",
            },
            timeout=(5, 15),
        )
        self.assertEqual(
            player._state.snapshot(consume_commands=False)["video_id"],
            "video-123",
        )
        ensure_server.assert_called_once_with()
        ensure_window.assert_called_once_with()

    def test_unavailable_video_searches_for_a_relevant_lyric_version(self) -> None:
        original_search = Mock()
        original_search.status_code = 200
        original_search.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "blocked-video"},
                    "snippet": {
                        "title": (
                            "Insane Clown Posse - Chop Chop Slide "
                            "(Official Video)"
                        )
                    },
                },
                {
                    "id": {"videoId": "lettuce-video"},
                    "snippet": {
                        "title": (
                            "Best way to chop romaine lettuce #chef "
                            "#lettuce #chopping #salad"
                        )
                    },
                },
            ]
        }
        lyric_search = Mock()
        lyric_search.status_code = 200
        lyric_search.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "another-lettuce-video"},
                    "snippet": {
                        "title": (
                            "Best way to chop romaine lettuce "
                            "(Lyrics for cooking)"
                        )
                    },
                },
                {
                    "id": {"videoId": "lyric-video"},
                    "snippet": {
                        "title": (
                            "Insane Clown Posse - Chop Chop Slide (Lyrics)"
                        )
                    },
                },
            ]
        }
        messages = []
        player = YouTubePlayer(api_key="test-key", on_status=messages.append)
        with (
            patch(
                "modules.music_module.youtube_player.requests.get",
                side_effect=(original_search, lyric_search),
            ) as get,
            patch.object(player, "_ensure_server"),
            patch.object(player, "_ensure_window"),
        ):
            player.play("Insane Clown Posse Chop Chop Slide")
            reported = player._state.report_embed_error("blocked-video", 101)

        self.assertTrue(reported)
        state = player._state.snapshot(consume_commands=False)
        self.assertEqual(state["video_id"], "lyric-video")
        self.assertIn("(Lyrics)", state["title"])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            get.call_args_list[1].kwargs["params"]["q"],
            "Insane Clown Posse Chop Chop Slide lyrics",
        )
        self.assertIn("versión con letra", messages[0])

        player._state.report_embed_error("lyric-video", 101)

        self.assertEqual(
            player._state.snapshot(consume_commands=False)["watch_url"],
            "https://www.youtube.com/watch?v=lyric-video&autoplay=1",
        )
        self.assertIn("restricción de edad", messages[-1])

    def test_search_requires_an_api_key(self) -> None:
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("modules.music_module.youtube_config.load_dotenv"),
        ):
            player = YouTubePlayer()

        with self.assertRaisesRegex(RuntimeError, "YOUTUBE_API_KEY"):
            player.play("Staring Tipling Rock")

    def test_loads_project_env_before_reading_the_api_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with patch(
                "modules.music_module.youtube_config.load_dotenv",
                side_effect=lambda _path, override: os.environ.update(
                    {"YOUTUBE_API_KEY": "from-env-file"}
                ),
            ) as load_dotenv:
                player = YouTubePlayer()

        load_dotenv.assert_called_once_with(
            Path(__file__).resolve().parents[1] / ".env",
            override=False,
        )
        self.assertEqual(player._api_key, "from-env-file")

    def test_api_key_can_be_updated_after_player_creation(self) -> None:
        player = YouTubePlayer(api_key="old-key")

        player.set_api_key(" new-key ")

        self.assertEqual(player._api_key, "new-key")
        player.set_api_key(None)
        self.assertIsNone(player._api_key)

    def test_open_search_displays_results_without_starting_playback(self) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "video-123"},
                    "snippet": {"title": "Staring - Tipling Rock"},
                }
            ]
        }
        player = YouTubePlayer(api_key="test-key")
        with (
            patch(
                "modules.music_module.youtube_player.requests.get",
                return_value=response,
            ),
            patch.object(player, "_ensure_server") as ensure_server,
            patch.object(player, "_ensure_window") as ensure_window,
        ):
            player.open_search("Staring Tipling Rock")

        state = player._state.snapshot(consume_commands=False)
        self.assertEqual(state["mode"], "search")
        self.assertEqual(state["query"], "Staring Tipling Rock")
        self.assertEqual(
            state["results"],
            [{"video_id": "video-123", "title": "Staring - Tipling Rock"}],
        )
        self.assertFalse(player._active_video)
        ensure_server.assert_called_once_with()
        ensure_window.assert_called_once_with()

    def test_open_search_reuses_recent_play_search_results(self) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "video-123"},
                    "snippet": {"title": "Staring - Tipling Rock"},
                }
            ]
        }
        player = YouTubePlayer(api_key="test-key")
        with (
            patch(
                "modules.music_module.youtube_player.requests.get",
                return_value=response,
            ) as get,
            patch.object(player, "_ensure_server"),
            patch.object(player, "_ensure_window"),
        ):
            player.play("Staring Tipling Rock")
            player.open_search("Staring Tipling Rock")

        get.assert_called_once()
        self.assertEqual(
            player._state.snapshot(consume_commands=False)["results"],
            [{"video_id": "video-123", "title": "Staring - Tipling Rock"}],
        )

    def test_changing_api_key_invalidates_cached_search_results(self) -> None:
        old_response = Mock()
        old_response.status_code = 200
        old_response.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "old-video"},
                    "snippet": {"title": "Old result"},
                }
            ]
        }
        new_response = Mock()
        new_response.status_code = 200
        new_response.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "new-video"},
                    "snippet": {"title": "New result"},
                }
            ]
        }
        player = YouTubePlayer(api_key="old-key")
        with (
            patch(
                "modules.music_module.youtube_player.requests.get",
                side_effect=(old_response, new_response),
            ) as get,
            patch.object(player, "_ensure_server"),
            patch.object(player, "_ensure_window"),
        ):
            player.play("Staring Tipling Rock")
            player.set_api_key("new-key")
            player.open_search("Staring Tipling Rock")

        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            get.call_args_list[1].kwargs["params"]["key"],
            "new-key",
        )
        self.assertEqual(
            player._state.snapshot(consume_commands=False)["results"],
            [{"video_id": "new-video", "title": "New result"}],
        )

    def test_embedded_search_routes_select_a_result_for_playback(self) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "items": [
                {
                    "id": {"videoId": "video-123"},
                    "snippet": {"title": "Staring - Tipling Rock"},
                }
            ]
        }
        player = YouTubePlayer(api_key="test-key")
        try:
            with (
                patch(
                    "modules.music_module.youtube_player.requests.get",
                    return_value=response,
                ),
                patch.object(player, "_ensure_window"),
            ):
                player.open_search("Staring Tipling Rock")
            address = player._server.server_address
            base_url = f"http://{address[0]}:{address[1]}"

            page = requests.get(f"{base_url}/player", timeout=2)
            view = requests.get(
                f"{base_url}/view?mode=player",
                timeout=2,
            ).json()
            search_view = requests.get(
                f"{base_url}/view?mode=search",
                timeout=2,
            ).json()
            selection = requests.get(
                f"{base_url}/select?video_id=video-123",
                timeout=2,
            ).json()
            state = player._state.snapshot(consume_commands=False)
            active_video = player._active_video
        finally:
            player.close()

        self.assertIn('id="searchView"', page.text)
        self.assertIn('id="results"', page.text)
        self.assertTrue(view["changed"])
        self.assertTrue(search_view["changed"])
        self.assertTrue(selection["selected"])
        self.assertEqual(state["mode"], "player")
        self.assertEqual(state["video_id"], "video-123")
        self.assertTrue(active_video)

    def test_network_and_empty_search_results_return_clear_errors(self) -> None:
        player = YouTubePlayer(api_key="test-key")
        with patch(
            "modules.music_module.youtube_player.requests.get",
            side_effect=requests.ConnectionError("offline"),
        ):
            with self.assertRaisesRegex(RuntimeError, "No hay conexión"):
                player._search("Staring Tipling Rock")

        response = Mock()
        response.status_code = 200
        response.json.return_value = {"items": []}
        with patch(
            "modules.music_module.youtube_player.requests.get",
            return_value=response,
        ):
            with self.assertRaisesRegex(RuntimeError, "No encontré resultados"):
                player._search("Unknown Artist Song")

    def test_controls_queue_youtube_player_commands_and_validate_volume(self) -> None:
        player = YouTubePlayer(api_key="test-key")
        player._state.set_video("video-123", "Staring - Tipling Rock")
        player._active_video = True

        player.pause()
        player.resume()
        player.set_volume(40)
        player.duck_audio(True)
        player.duck_audio(False)
        player.stop()

        self.assertEqual(
            player._state.snapshot(consume_commands=True)["commands"],
            ["pause", "resume", "volume:40", "volume:8", "volume:40", "stop"],
        )
        with self.assertRaises(RuntimeError):
            player.pause()
        with self.assertRaises(ValueError):
            player.set_volume(101)

    def test_compact_player_serves_official_youtube_embed(self) -> None:
        player = YouTubePlayer(api_key="test-key")
        player._state.set_video("video-123", "Staring - Tipling Rock")
        player._ensure_server()
        address = player._server.server_address
        base_url = f"http://{address[0]}:{address[1]}"
        try:
            page = requests.get(f"{base_url}/player", timeout=2)
            initial = requests.get(f"{base_url}/initial", timeout=2).json()
        finally:
            player.close()

        self.assertIn("https://www.youtube.com/iframe_api", page.text)
        self.assertIn('id="watchButton"', page.text)
        self.assertIn('id="playerStatus"', page.text)
        self.assertIn(
            "const initialStatePromise = loadInitialState();",
            page.text,
        )
        self.assertIn("tag.onerror = function()", page.text)
        self.assertLess(
            page.text.index("const initialStatePromise = loadInitialState();"),
            page.text.index("document.head.appendChild(tag);"),
        )
        self.assertIn("rel: 1", page.text)
        self.assertIn(
            'autoplay: currentMode === "player" ? 1 : 0',
            page.text,
        )
        self.assertIn(
            'if (currentMode === "player") player.playVideo();',
            page.text,
        )
        self.assertEqual(initial["video_id"], "video-123")
        self.assertEqual(initial["title"], "Staring - Tipling Rock")

    def test_video_url_resolves_and_preserves_timestamp(self) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "items": [{"snippet": {"title": "Staring - Tipling Rock"}}]
        }
        player = YouTubePlayer(api_key="test-key")
        with patch(
            "modules.music_module.youtube_player.requests.get",
            return_value=response,
        ) as get:
            tracks = player.resolve_queue_input(
                "https://music.youtube.com/watch?v=dQw4w9WgXcQ&t=1m5s"
            )

        self.assertEqual(
            tracks,
            [
                YouTubeQueueTrack(
                    video_id="dQw4w9WgXcQ",
                    title="Staring - Tipling Rock",
                    start_seconds=65,
                )
            ],
        )
        self.assertEqual(
            get.call_args.args[0],
            "https://www.googleapis.com/youtube/v3/videos",
        )

    def test_playlist_resolution_uses_api_pagination_in_order(self) -> None:
        first_page = Mock()
        first_page.status_code = 200
        first_page.json.return_value = {
            "items": [
                {
                    "snippet": {
                        "resourceId": {"videoId": f"v{index:010d}"},
                        "title": f"Song {index}",
                    }
                }
                for index in range(50)
            ],
            "nextPageToken": "next-page",
        }
        second_page = Mock()
        second_page.status_code = 200
        second_page.json.return_value = {
            "items": [
                {
                    "snippet": {
                        "resourceId": {"videoId": "v0000000050"},
                        "title": "Song 50",
                    }
                }
            ]
        }
        player = YouTubePlayer(api_key="test-key")
        with patch(
            "modules.music_module.youtube_player.requests.get",
            side_effect=(first_page, second_page),
        ) as get:
            tracks = player.resolve_queue_input(
                "https://youtube.com/playlist?list=PL-example"
            )

        self.assertEqual(len(tracks), 51)
        self.assertEqual(tracks[0].title, "Song 0")
        self.assertEqual(tracks[-1].title, "Song 50")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            get.call_args_list[1].kwargs["params"]["pageToken"],
            "next-page",
        )

    def test_non_youtube_url_is_rejected(self) -> None:
        player = YouTubePlayer(api_key="test-key")

        with self.assertRaisesRegex(ValueError, "Solo se admiten"):
            player.resolve_queue_input(
                "https://example.com/watch?v=dQw4w9WgXcQ"
            )

    def test_ended_route_notifies_queue_callback_for_current_video(self) -> None:
        on_track_ended = Mock()
        player = YouTubePlayer(
            api_key="test-key",
            on_track_ended=on_track_ended,
        )
        player._state.set_video("dQw4w9WgXcQ", "Staring")
        player._ensure_server()
        address = player._server.server_address
        try:
            response = requests.get(
                f"http://{address[0]}:{address[1]}"
                "/ended?video_id=dQw4w9WgXcQ",
                timeout=2,
            )
        finally:
            player.close()

        self.assertEqual(response.json(), {"reported": True})
        on_track_ended.assert_called_once_with("dQw4w9WgXcQ")

    def test_stop_closes_age_verification_page(self) -> None:
        process = Mock()
        process.is_alive.side_effect = (True, False)
        player = YouTubePlayer(api_key="test-key")
        player._window_process = process
        player._window_showing_youtube = True

        player.stop()

        process.terminate.assert_called_once_with()
        process.join.assert_called_once_with(timeout=3)
        self.assertFalse(player.is_showing_youtube)

    def test_play_track_applies_start_time_to_iframe_state(self) -> None:
        player = YouTubePlayer(api_key="test-key")
        with (
            patch.object(player, "_ensure_server"),
            patch.object(player, "_ensure_window"),
        ):
            player.play_track(
                YouTubeQueueTrack(
                    video_id="dQw4w9WgXcQ",
                    title="Staring",
                    start_seconds=65,
                )
            )

        state = player._state.snapshot(consume_commands=False)
        self.assertEqual(state["start_seconds"], 65)
        self.assertEqual(state["video_id"], "dQw4w9WgXcQ")
        with self.assertRaisesRegex(ValueError, "entero no negativo"):
            player.play_track(
                YouTubeQueueTrack(
                    video_id="dQw4w9WgXcQ",
                    title="Staring",
                    start_seconds=-1,
                )
            )


if __name__ == "__main__":
    unittest.main()
