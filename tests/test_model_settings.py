"""Pruebas de preferencias locales y catálogo de modelos Ollama."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from modules.interface.model_settings_dialog import ModelSettingsDialog
from modules.model_settings import (
    DEFAULT_MAX_RESPONSE_TOKENS,
    DEFAULT_NUM_CTX,
    DEFAULT_TEMPERATURE,
    LocalModel,
    ModelPreferences,
    install_local_model,
    list_local_models,
    load_model_preferences,
    models_for_role,
    resolve_installed_model_name,
    save_model_preferences,
    update_model_preferences,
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

    def test_generation_preferences_validate_and_keep_legacy_defaults(self) -> None:
        preferences = validate_model_preferences(
            {
                "chat_model": "llama3.2:3b",
                "classification_model": "llama3.2:3b",
            }
        )

        self.assertEqual(preferences.temperature, DEFAULT_TEMPERATURE)
        self.assertEqual(preferences.num_ctx, DEFAULT_NUM_CTX)
        self.assertEqual(
            preferences.max_response_tokens,
            DEFAULT_MAX_RESPONSE_TOKENS,
        )
        for invalid in (
            {"temperature": 2.1},
            {"temperature": float("nan")},
            {"num_ctx": True},
            {"num_ctx": 128},
            {"max_response_tokens": 0},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_model_preferences(invalid)

    def test_updating_preferences_preserves_shared_object_identity(self) -> None:
        shared = ModelPreferences()
        consumer_reference = shared
        selected = ModelPreferences(
            chat_model="new-chat",
            classification_model="new-classifier",
            embedding_model="new-embedding",
            temperature=0.3,
            num_ctx=4096,
            max_response_tokens=1024,
        )

        update_model_preferences(shared, selected)

        self.assertEqual(consumer_reference, selected)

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

    def test_model_name_resolves_implicit_latest_tag_for_its_role(self) -> None:
        models = (LocalModel("embeddinggemma:latest", ("embedding",)),)

        self.assertEqual(
            resolve_installed_model_name(
                "embeddinggemma",
                models,
                "embedding",
            ),
            "embeddinggemma:latest",
        )
        self.assertIsNone(
            resolve_installed_model_name(
                "embeddinggemma",
                models,
                "chat",
            )
        )

    def test_refresh_recognizes_embedding_model_with_implicit_latest_tag(self) -> None:
        dialog = object.__new__(ModelSettingsDialog)
        dialog.variables = {
            "chat": Mock(),
            "classification": Mock(),
            "embedding": Mock(),
        }
        dialog.variables["chat"].get.return_value = "gemma3:270m"
        dialog.variables["classification"].get.return_value = "gemma3:270m"
        dialog.variables["embedding"].get.return_value = "embeddinggemma"
        dialog.status = Mock()
        dialog._update_selectors = Mock()
        installed = (
            LocalModel("embeddinggemma:latest", ("embedding",)),
            LocalModel("gemma3:270m", ("completion",)),
        )

        with patch(
            "modules.interface.model_settings_dialog.list_local_models",
            return_value=installed,
        ):
            self.assertTrue(dialog.refresh_models())

        dialog.variables["embedding"].set.assert_called_once_with(
            "embeddinggemma:latest"
        )
        status_message = dialog.status.set.call_args.args[0]
        self.assertIn("embeddinggemma:latest", status_message)
        self.assertIn("sí está instalado", status_message)

    def test_saving_latest_alias_keeps_embedding_memory_key_unchanged(self) -> None:
        dialog = object.__new__(ModelSettingsDialog)
        dialog.variables = {
            "chat": Mock(),
            "classification": Mock(),
            "embedding": Mock(),
        }
        dialog.variables["chat"].get.return_value = "gemma3:270m"
        dialog.variables["classification"].get.return_value = "gemma3:270m"
        dialog.variables["embedding"].get.return_value = "embeddinggemma:latest"
        dialog.temperature = Mock()
        dialog.temperature.get.return_value = "0.7"
        dialog.context_size = Mock()
        dialog.context_size.get.return_value = "2048"
        dialog.response_tokens = Mock()
        dialog.response_tokens.get.return_value = "700"
        dialog.models = (
            LocalModel("embeddinggemma:latest", ("embedding",)),
            LocalModel("gemma3:270m", ("completion",)),
        )
        dialog.preferences = ModelPreferences(embedding_model="embeddinggemma")
        dialog.on_saved = Mock()
        dialog.close = Mock()
        dialog.window = Mock()

        with (
            patch("modules.interface.model_settings_dialog.save_model_preferences"),
            patch("modules.interface.model_settings_dialog.messagebox.showinfo"),
            patch(
                "modules.interface.model_settings_dialog.messagebox.showerror"
            ) as show_error,
        ):
            dialog.save()

        saved = dialog.on_saved.call_args.args[0]
        self.assertEqual(saved.embedding_model, "embeddinggemma")
        show_error.assert_not_called()
        dialog.close.assert_called_once_with()

    @patch("requests.get")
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

    @patch("requests.post")
    @patch("requests.get")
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

    @patch("modules.IA_module.ollama_server.asegurar_ollama")
    @patch("ollama.pull")
    def test_install_local_model_reports_download_progress(
        self,
        pull: Mock,
        ensure_server: Mock,
    ) -> None:
        pull.return_value = iter(
            (
                SimpleNamespace(status="downloading", completed=25, total=100),
                SimpleNamespace(status="success", completed=None, total=None),
            )
        )
        progress = Mock()

        install_local_model("llama3.2:3b", progress)

        ensure_server.assert_called_once_with()
        pull.assert_called_once_with("llama3.2:3b", stream=True)
        self.assertEqual(progress.call_args_list[0].args, ("downloading", 25, 100))
        self.assertEqual(progress.call_args_list[1].args, ("success", None, None))

    def test_install_rejects_names_with_whitespace(self) -> None:
        with self.assertRaisesRegex(ValueError, "no es válido"):
            install_local_model("not a model")


if __name__ == "__main__":
    unittest.main()
