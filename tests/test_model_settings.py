"""Pruebas de preferencias locales y catálogo de modelos Ollama."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from modules.model_settings import (
    LocalModel,
    ModelPreferences,
    list_local_models,
    load_model_preferences,
    models_for_role,
    save_model_preferences,
    validate_model_preferences,
)


class ModelSettingsTests(unittest.TestCase):
    def test_preferences_round_trip_in_a_separate_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "models.json"
            preferences = ModelPreferences(
                chat_model="gemma3:270m",
                classification_model="gemma3:4b",
                embedding_model="",
            )

            save_model_preferences(preferences, path)

            self.assertEqual(load_model_preferences(path), preferences)

    def test_preferences_require_chat_models_but_allow_disabling_embeddings(self) -> None:
        preferences = validate_model_preferences(
            {
                "chat_model": "  llama3.2:3b ",
                "classification_model": "gemma3:4b",
                "embedding_model": " ",
            }
        )

        self.assertEqual(preferences.chat_model, "llama3.2:3b")
        self.assertEqual(preferences.embedding_model, "")
        with self.assertRaises(ValueError):
            validate_model_preferences(
                {"chat_model": "", "classification_model": "gemma3:4b"}
            )

    def test_model_capabilities_filter_choices_by_role(self) -> None:
        models = (
            LocalModel("chat-model", ("completion",)),
            LocalModel("embed-model", ("embedding",)),
        )

        self.assertEqual(
            [model.name for model in models_for_role(models, "chat")],
            ["chat-model"],
        )
        self.assertEqual(
            [model.name for model in models_for_role(models, "embedding")],
            ["embed-model"],
        )

    @patch("modules.model_settings.requests.get")
    def test_catalog_reads_and_sorts_models_from_local_ollama(
        self,
        get: Mock,
    ) -> None:
        response = Mock()
        response.json.return_value = {
            "models": [
                {"name": "z-model", "capabilities": ["completion"]},
                {"model": "a-embed", "capabilities": ["embedding"]},
            ]
        }
        get.return_value = response

        models = list_local_models()

        self.assertEqual([model.name for model in models], ["a-embed", "z-model"])
        get.assert_called_once()
        response.raise_for_status.assert_called_once()

    @patch("modules.model_settings.requests.post")
    @patch("modules.model_settings.requests.get")
    def test_catalog_reads_capabilities_for_older_tag_responses(
        self,
        get: Mock,
        post: Mock,
    ) -> None:
        tags_response = Mock()
        tags_response.json.return_value = {"models": [{"name": "local-model"}]}
        show_response = Mock()
        show_response.json.return_value = {"capabilities": ["completion"]}
        get.return_value = tags_response
        post.return_value = show_response

        models = list_local_models()

        self.assertTrue(models[0].supports("chat"))
        self.assertFalse(models[0].supports("embedding"))
        post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
