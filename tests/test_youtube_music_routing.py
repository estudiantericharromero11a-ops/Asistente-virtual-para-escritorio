"""Pruebas del enrutamiento de solicitudes musicales a YouTube."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from core.core import Core
from modules.IA_module.adapter import IAModule
from modules.IA_module.intent_classifier import (
    MediaIntent,
    detectar_intencion_media,
    detectar_intenciones_media,
)
from modules.music_module.music_commands import MusicCommand, parse_music_command


class YouTubeMusicRoutingTests(unittest.TestCase):
    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"Staring Tipling Rock",'
                    '"track":"Staring","artist":"Tipling Rock"}'
                )
            }
        },
    )
    def test_classifier_extracts_track_and_artist_for_music_search(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "coloca staring de tipling rock",
            model="classifier-model",
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "Staring Tipling Rock",
                track="Staring",
                artist="Tipling Rock",
            ),
        )
        chat_ollama.assert_called_once()

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        side_effect=[
            {
                "message": {
                    "content": (
                        '{"intent":"play_music","query":"Ricardo Arjona",'
                        '"track":"",'
                        '"artist":"Ricardo Arjona"}'
                    )
                }
            },
            {
                "message": {
                    "content": (
                        '{"intent":"play_music","query":"Ricardo Arjona",'
                        '"track":"",'
                        '"artist":"Ricardo Arjona"}'
                    )
                }
            },
        ],
    )
    def test_classifier_extracts_each_song_from_two_explicit_orders(
        self,
        chat_ollama: Mock,
    ) -> None:
        intents = detectar_intenciones_media(
            "coloca no cambia nada de ricardo arjona y coloca en cola "
            "el amor que me tenia de ricardo arjona",
            model="classifier-model",
        )

        self.assertEqual(
            intents,
            (
                MediaIntent(
                    "play_music",
                    "no cambia nada de ricardo arjona",
                    artist="Ricardo Arjona",
                ),
                MediaIntent(
                    "play_music",
                    "el amor que me tenia de ricardo arjona",
                    artist="Ricardo Arjona",
                ),
            ),
        )
        self.assertEqual(
            [
                call.kwargs["messages"][1]["content"]
                for call in chat_ollama.call_args_list
            ],
            [
                "no cambia nada de ricardo arjona",
                "el amor que me tenia de ricardo arjona",
            ],
        )

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"Chop Chop Slide letra '
                    'tambien coloca en la cola Staring Tipling Rock",'
                    '"track":"Staring","artist":"Tipling Rock"}'
                )
            }
        },
    )
    def test_classifier_extracts_enqueued_song_from_mixed_request(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "Chop Chop Slide letra tambien coloca en la cola "
            "staring de tipiling rock",
            model="classifier-model",
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "Staring Tipling Rock",
                track="Staring",
                artist="Tipling Rock",
            ),
        )
        self.assertEqual(
            chat_ollama.call_args.kwargs["messages"][1]["content"],
            "staring de tipiling rock",
        )

    @patch("modules.IA_module.intent_classifier.chat_ollama")
    def test_music_how_to_question_is_left_for_chat(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "¿Cómo coloco música en la cola?",
            model="classifier-model",
        )

        self.assertIsNone(intent)
        chat_ollama.assert_not_called()

    @patch("modules.IA_module.intent_classifier.chat_ollama")
    def test_classifier_routes_a_youtube_link_without_calling_the_model(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "https://youtu.be/dQw4w9WgXcQ?t=60s",
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "https://youtu.be/dQw4w9WgXcQ?t=60s",
            ),
        )
        chat_ollama.assert_not_called()
        bare_link_intent = detectar_intencion_media(
            "youtu.be/dQw4w9WgXcQ?t=60s",
        )
        self.assertEqual(
            bare_link_intent,
            MediaIntent(
                "play_music",
                "youtu.be/dQw4w9WgXcQ?t=60s",
            ),
        )

    def test_music_slash_commands_are_parsed(self) -> None:
        self.assertEqual(
            parse_music_command("/play Staring de Tipling Rock"),
            MusicCommand(
                "play",
                "Staring de Tipling Rock",
            ),
        )
        self.assertEqual(
            parse_music_command("/queue"),
            MusicCommand("queue_list"),
        )
        self.assertEqual(
            parse_music_command("/skip"),
            MusicCommand("skip"),
        )
        self.assertEqual(
            parse_music_command("/music prefer me gusta el lo-fi"),
            MusicCommand(
                "remember_preference",
                "me gusta el lo-fi",
            ),
        )

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(
            MediaIntent(
                "play_music",
                "Staring Tipling Rock",
                track="Staring",
                artist="Tipling Rock",
            ),
        ),
    )
    @patch(
        "modules.IA_module.adapter.detectar_busqueda_empleo",
        return_value=None,
    )
    def test_ai_adapter_emits_youtube_search_with_track_and_artist(
        self,
        _detect_job: Mock,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest(
                "chat",
                {"text": "coloca staring de tipling rock"},
            ),
            emit=events.append,
        )

        self.assertEqual(response.payload["intent"], "play_music")
        self.assertEqual(events[0].name, "music.enqueue_youtube")
        self.assertEqual(
            dict(events[0].payload),
            {
                "query": "Staring Tipling Rock",
                "track": "Staring",
                "artist": "Tipling Rock",
            },
        )

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(
            MediaIntent(
                "play_music",
                "No cambia nada Ricardo Arjona",
                track="No cambia nada",
                artist="Ricardo Arjona",
            ),
            MediaIntent(
                "play_music",
                "El amor que me tenía Ricardo Arjona",
                track="El amor que me tenía",
                artist="Ricardo Arjona",
            ),
        ),
    )
    @patch(
        "modules.IA_module.adapter.detectar_busqueda_empleo",
        return_value=None,
    )
    def test_ai_adapter_emits_each_separate_music_order(
        self,
        _detect_job: Mock,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest(
                "chat",
                {
                    "text": (
                        "coloca no cambia nada de ricardo arjona y coloca en "
                        "cola el amor que me tenia de ricardo arjona"
                    )
                },
            ),
            emit=events.append,
        )

        self.assertEqual(response.payload["intent"], "play_music")
        self.assertEqual(
            [event.name for event in events],
            ["music.enqueue_youtube", "music.enqueue_youtube"],
        )
        self.assertEqual(
            [event.payload["query"] for event in events],
            [
                "No cambia nada Ricardo Arjona",
                "El amor que me tenía Ricardo Arjona",
            ],
        )

    def test_music_controller_accepts_youtube_request_asynchronously(self) -> None:
        from modules.music_module.music_controller import ThaniaMusicController

        controller = ThaniaMusicController()
        controller.start()
        with patch.object(controller, "play_youtube") as play_youtube:
            response = controller.handle(
                ModuleRequest(
                    "play_youtube",
                    {"query": "Staring Tipling Rock"},
                ),
                emit=None,
            )

        play_youtube.assert_called_once_with("Staring Tipling Rock")
        self.assertIn("YouTube", response.payload["text"])
        controller.stop()

    def test_music_adapter_registers_and_dispatches_through_core(self) -> None:
        from modules.music_module.adapter import MusicModule

        core = Core()
        music_module = MusicModule()
        with patch.object(music_module, "open_youtube_search") as open_search:
            core.register_module(music_module)
            core.start()
            try:
                response = core.dispatch(
                    "musica",
                    ModuleRequest(
                        "search_youtube",
                        {"query": "Staring Tipling Rock"},
                    ),
                )
            finally:
                core.stop()

        open_search.assert_called_once_with("Staring Tipling Rock")
        self.assertIn("YouTube", response.payload["text"])

    def test_controller_worker_connects_youtube_player_and_reports_result(
        self,
    ) -> None:
        from modules.music_module.music_controller import ThaniaMusicController

        controller = ThaniaMusicController()
        controller.start()
        messages = []
        controller.set_status_callback(messages.append)
        youtube_player = Mock()
        youtube_player.play.return_value = "Staring - Tipling Rock"
        with patch(
            "modules.music_module.youtube_player.player.YouTubePlayer",
            return_value=youtube_player,
        ):
            controller._play_youtube_worker("Staring Tipling Rock", generation=0)

        youtube_player.play.assert_called_once_with("Staring Tipling Rock")
        self.assertEqual(controller._current_youtube_query, "Staring Tipling Rock")
        self.assertIn("Staring - Tipling Rock", messages[0])
        controller.stop()
        youtube_player.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
