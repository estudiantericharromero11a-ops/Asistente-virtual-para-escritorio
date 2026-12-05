"""Pruebas del enrutamiento de búsquedas laborales desde el chat."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from modules.IA_module.adapter import IAModule
from modules.IA_module.intent_classifier import (
    MediaIntent,
    detectar_intencion_media,
)
from modules.model_settings import LocalModel, ModelPreferences


class JobRoutingTests(unittest.TestCase):
    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(),
    )
    @patch(
        "modules.IA_module.adapter.detectar_busqueda_empleo",
        return_value=None,
    )
    def test_question_about_thania_is_sent_to_the_model(
        self,
        _detect_job: Mock,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        module._contexto.responder.side_effect = (
            lambda _text, emitir: emitir("Puedo ayudarte con preguntas.")
        )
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

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(MediaIntent(action="pause_music", query=""),),
    )
    @patch(
        "modules.IA_module.adapter.detectar_busqueda_empleo",
        return_value="ingenieros de sistemas",
    )
    def test_job_search_takes_priority_over_media_controls(
        self,
        detect_job: Mock,
        detect_media: Mock,
    ) -> None:
        module = IAModule(
            model_preferences=ModelPreferences(
                chat_model="chat-model",
                classification_model="classifier-model",
                embedding_model="embed-model",
            )
        )
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest(
                "chat",
                {"text": "ayudame a buscar trabajos par ingenieros de sistemas"},
            ),
            emit=events.append,
        )

        detect_job.assert_called_once_with(
            "ayudame a buscar trabajos par ingenieros de sistemas",
            model="classifier-model",
        )
        detect_media.assert_not_called()
        self.assertEqual(response.payload["intent"], "job_search")
        self.assertEqual(events[0].name, "jobs.search")
        self.assertEqual(
            events[0].payload["query"],
            "ingenieros de sistemas",
        )

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(MediaIntent(action="pause_music", query=""),),
    )
    @patch(
        "modules.IA_module.adapter.detectar_busqueda_empleo",
        return_value=None,
    )
    def test_music_control_emits_a_payload_free_event(
        self,
        _detect_job: Mock,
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


if __name__ == "__main__":
    unittest.main()
