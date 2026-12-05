"""Pruebas del enrutamiento de búsquedas laborales desde el chat."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from modules.IA_module.adapter import IAModule
from modules.IA_module.intent_classifier import MediaIntent
from modules.model_settings import LocalModel, ModelPreferences


class JobRoutingTests(unittest.TestCase):
    @patch(
        "modules.IA_module.adapter.detectar_intencion_media",
        return_value=None,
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
        "modules.IA_module.adapter.detectar_intencion_media",
        return_value=MediaIntent(action="youtube_search", query="ingenieros"),
    )
    @patch(
        "modules.IA_module.adapter.detectar_busqueda_empleo",
        return_value="ingenieros de sistemas",
    )
    def test_job_search_takes_priority_over_media_search(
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
