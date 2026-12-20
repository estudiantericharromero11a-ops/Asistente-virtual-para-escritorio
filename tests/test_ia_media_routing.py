"""Pruebas de clasificación de intenciones y enrutamiento de música."""

from collections.abc import Callable
import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from modules.IA_module.adapter import IAModule
from modules.IA_module.intent_classifier import (
    MediaIntent,
    clasificar_solicitudes_compuestas,
    detectar_intencion_media,
    separar_solicitudes_compuestas,
)
from modules.model_settings import LocalModel, ModelPreferences


class ChatRoutingTests(unittest.TestCase):
    def test_story_and_music_request_are_split_in_requested_order(self) -> None:
        request = "cuéntame un cuento y luego reproduce una canción"

        self.assertEqual(
            separar_solicitudes_compuestas(request),
            ("cuéntame un cuento", "reproduce una canción"),
        )
        self.assertEqual(
            separar_solicitudes_compuestas(
                "reproduce coqueta de bochi de rock "
                "y agrega a la cola to sweet"
            ),
            (
                "reproduce coqueta de bochi de rock",
                "agrega a la cola to sweet",
            ),
        )

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        side_effect=[
            {
                "message": {
                    "content": (
                        '{"intent":"play_music","query":"Coqueta de Bochi Rock",'
                        '"track":"Coqueta","artist":"Bochi Rock"}'
                    )
                }
            },
            {
                "message": {
                    "content": (
                        '{"intent":"play_music","query":"Too Sweet",'
                        '"track":"Too Sweet","artist":""}'
                    )
                }
            },
        ],
    )
    def test_play_and_enqueue_requests_keep_separate_track_queries(
        self,
        _chat_ollama: Mock,
    ) -> None:
        self.assertEqual(
            clasificar_solicitudes_compuestas(
                "reproduce coqueta de bochi de rock "
                "y agrega a la cola to sweet",
                model="classifier-model",
            ),
            (
                (
                    "reproduce coqueta de bochi de rock",
                    MediaIntent(
                        "play_music",
                        "Coqueta Bochi Rock",
                        track="Coqueta",
                        artist="Bochi Rock",
                        single_track=True,
                    ),
                ),
                (
                    "agrega a la cola to sweet",
                    MediaIntent(
                        "play_music",
                        "to sweet",
                        track="Too Sweet",
                        single_track=True,
                    ),
                ),
            ),
        )

    def test_explicit_single_song_request_keeps_its_title_and_one_track_mode(
        self,
    ) -> None:
        for request in (
            "colócame la canción Too Sweet",
            "colocame la cancion Too Sweet",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    detectar_intencion_media(request),
                    MediaIntent(
                        "play_music",
                        "Too Sweet",
                        track="Too Sweet",
                        single_track=True,
                    ),
                )

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"música",'
                    '"track":"","artist":""}'
                )
            }
        },
    )
    def test_generic_singular_song_request_is_not_a_personalized_mix(
        self,
        _chat_ollama: Mock,
    ) -> None:
        self.assertEqual(
            detectar_intencion_media(
                "reproduce una canción",
                model="classifier-model",
            ),
            MediaIntent(
                "play_music",
                "música",
                single_track=True,
            ),
        )

    @patch(
        "modules.IA_module.adapter.clasificar_solicitudes_compuestas",
        return_value=(
            ("cuéntame un cuento", None),
            (
                "reproduce una canción",
                MediaIntent(
                    "play_music",
                    "música",
                    single_track=True,
                ),
            ),
        ),
    )
    def test_compound_story_and_music_tasks_run_in_order(
        self,
        _classify: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        module._contexto.responder.side_effect = (
            lambda _text, emit: emit("Érase una vez...")
        )
        events = []

        response = module.handle(
            ModuleRequest(
                "chat",
                {
                    "text": (
                        "cuéntame un cuento y luego reproduce una canción"
                    )
                },
            ),
            emit=events.append,
        )

        self.assertEqual(
            [event.name for event in events],
            ["chat.chunk", "music.enqueue"],
        )
        self.assertEqual(events[0].payload["text"], "Érase una vez...")
        self.assertTrue(events[1].payload["single_track"])
        self.assertEqual(response.payload["text"], "Érase una vez...")

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(),
    )
    def test_question_about_thania_is_sent_to_the_model(
        self,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()

        def responder(texto: str, emitir: Callable[[str], None]) -> None:
            self.assertEqual(texto, "para que sirves thania")
            emitir("Puedo ayudarte con preguntas.")

        module._contexto.responder.side_effect = responder
        events = []

        response = module.handle(
            ModuleRequest("chat", {"text": "para que sirves thania"}),
            emit=events.append,
        )

        self.assertEqual(
            response.payload["text"],
            "Puedo ayudarte con preguntas.",
        )
        self.assertEqual(events[0].payload["text"], "Puedo ayudarte con preguntas.")
        _detect_media.assert_called_once()

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(MediaIntent(action="pause_music", query=""),),
    )
    def test_music_control_emits_a_payload_free_event(
        self,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest("chat", {"text": "Thania pausa la música"}),
            emit=events.append,
        )

        self.assertEqual(response.payload["intent"], "pause_music")
        self.assertEqual(events[0].name, "music.pause")
        self.assertEqual(dict(events[0].payload), {})
        _detect_media.assert_called_once()

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": '{"intent":"pause_music","query":""}',
            }
        },
    )
    def test_media_classifier_accepts_payload_free_controls(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "Thania, pausa la música",
            model="classifier-model",
        )

        self.assertEqual(intent, MediaIntent("pause_music", ""))
        chat_ollama.assert_called_once()
        self.assertFalse(chat_ollama.call_args.kwargs["think"])

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"resume_music","query":"fuera de la cola",'
                    '"track":"","artist":""}'
                ),
            }
        },
    )
    def test_media_classifier_ignores_query_text_on_resume_controls(
        self,
        _chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "sigue reproduciendo música fuera de la cola",
            model="classifier-model",
        )

        self.assertEqual(intent, MediaIntent("resume_music", ""))

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"resume_music","query":"","track":"","artist":""}'
                )
            }
        },
    )
    def test_music_opinions_do_not_become_playback_controls(
        self,
        chat_ollama: Mock,
    ) -> None:
        for request in (
            "Me gusta mucho la canción",
            "Me gustó la canción Venezia",
            "No me gusta esta música",
        ):
            with self.subTest(request=request):
                chat_ollama.reset_mock()
                self.assertIsNone(detectar_intencion_media(request))
                chat_ollama.assert_not_called()

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music",'
                    '"query":"buenos noches thania, reproduce música",'
                    '"track":"","artist":""}'
                ),
            }
        },
    )
    def test_media_classifier_removes_greeting_but_keeps_music_command(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "buenos noches thania, reproduce música",
            model="classifier-model",
        )

        self.assertEqual(intent, MediaIntent("play_music", "música"))
        user_message = chat_ollama.call_args.kwargs["messages"][1]["content"]
        self.assertEqual(user_message, "reproduce música")

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"reprodúceme To Sweet",'
                    '"track":"","artist":""}'
                )
            }
        },
    )
    def test_media_classifier_routes_reproduceme_requests_to_music(
        self,
        chat_ollama: Mock,
    ) -> None:
        for request in ("reprodúceme To Sweet", "reproduceme To Sweet"):
            with self.subTest(request=request):
                chat_ollama.reset_mock()
                intent = detectar_intencion_media(
                    request,
                    model="classifier-model",
                )

                self.assertEqual(intent, MediaIntent("play_music", "To Sweet"))
                chat_ollama.assert_called_once()

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"música",'
                    '"track":"","artist":""}'
                ),
            }
        },
    )
    def test_classifier_sends_unregistered_listening_phrase_to_ai(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "quiero escuchar algo que me guste",
            model="classifier-model",
        )

        self.assertEqual(intent, MediaIntent("play_music", "música"))
        chat_ollama.assert_called_once()

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": '{"intent":"set_volume","query":"","level":30}',
            }
        },
    )
    def test_media_classifier_validates_requested_volume(
        self,
        _chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "Thania, pon el volumen al 30 por ciento",
            model="classifier-model",
        )

        self.assertEqual(intent, MediaIntent("set_volume", "", 30))
        _chat_ollama.assert_called_once()

    def test_missing_model_preferences_fall_back_to_installed_capable_models(
        self,
    ) -> None:
        preferences = ModelPreferences(
            chat_model="removed-chat",
            classification_model="removed-classifier",
            embedding_model="saved-embedding",
        )
        module = IAModule(model_preferences=preferences)
        installed = (
            LocalModel("small-chat", ("completion",)),
            LocalModel("installed-embedding", ("embedding",)),
        )
        with patch(
            "modules.IA_module.adapter.list_local_models",
            return_value=installed,
        ):
            module._resolve_installed_models()

        self.assertEqual(preferences.chat_model, "small-chat")
        self.assertEqual(preferences.classification_model, "small-chat")
        self.assertEqual(preferences.embedding_model, "saved-embedding")

    def test_embedding_model_without_latest_tag_resolves_to_installed_model(
        self,
    ) -> None:
        preferences = ModelPreferences(
            chat_model="gemma3:270m",
            classification_model="gemma3:270m",
            embedding_model="embeddinggemma",
        )
        module = IAModule(model_preferences=preferences)
        installed = (
            LocalModel("gemma3:270m", ("completion",)),
            LocalModel("embeddinggemma:latest", ("embedding",)),
        )

        with patch(
            "modules.IA_module.adapter.list_local_models",
            return_value=installed,
        ):
            module._resolve_installed_models()

        self.assertEqual(preferences.embedding_model, "embeddinggemma")


if __name__ == "__main__":
    unittest.main()
