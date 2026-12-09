import unittest
from unittest.mock import patch

from modules.IA_module.chat_context import ContextoChat
from modules.model_settings import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_CLASSIFICATION_MODEL,
    ModelPreferences,
    update_model_preferences,
)


class ContextSpeedTests(unittest.TestCase):
    def test_fast_greeting_does_not_call_ollama(self) -> None:
        context = ContextoChat()
        fragments = []

        with patch(
            "modules.IA_module.chat_context.chat_ollama"
        ) as chat_ollama:
            context.responder("Hola", fragments.append)

        chat_ollama.assert_not_called()
        self.assertEqual(fragments, ["Hola. ¿En qué puedo ayudarte?"])

    def test_default_models_are_lightweight(self) -> None:
        self.assertEqual(DEFAULT_CHAT_MODEL, "gemma3:270m")
        self.assertEqual(DEFAULT_CLASSIFICATION_MODEL, "gemma3:270m")

    def test_updated_preferences_apply_to_the_next_request(self) -> None:
        preferences = ModelPreferences()
        context = ContextoChat(model_preferences=preferences)
        first = iter([{"message": {"content": "Primera"}}])
        second = iter([{"message": {"content": "Segunda"}}])
        fragments = []

        with patch(
            "modules.IA_module.chat_context.chat_ollama",
            side_effect=(first, second),
        ) as chat_ollama:
            context.responder("What can you do?", fragments.append)
            update_model_preferences(
                preferences,
                ModelPreferences(
                    chat_model="new-chat-model",
                    classification_model="new-classifier",
                    embedding_model="new-embedding",
                    temperature=0.2,
                    num_ctx=4096,
                    max_response_tokens=1400,
                ),
            )
            context.responder("What else can you do?", fragments.append)

        self.assertIs(context.model_preferences, preferences)
        self.assertEqual(
            chat_ollama.call_args_list[0].kwargs["model"],
            DEFAULT_CHAT_MODEL,
        )
        self.assertEqual(
            chat_ollama.call_args_list[1].kwargs["model"],
            "new-chat-model",
        )
        self.assertEqual(
            chat_ollama.call_args_list[1].kwargs["options"],
            {
                "num_predict": 640,
                "num_ctx": 4096,
                "temperature": 0.2,
            },
        )
        self.assertFalse(chat_ollama.call_args_list[0].kwargs["think"])
        self.assertFalse(chat_ollama.call_args_list[1].kwargs["think"])

    def test_empty_model_text_is_reported_instead_of_succeeding_silently(self) -> None:
        context = ContextoChat()
        fragments = []

        with patch(
            "modules.IA_module.chat_context.chat_ollama",
            return_value=iter([{"message": {"content": ""}}]),
        ):
            with self.assertRaisesRegex(RuntimeError, "texto visible"):
                context.responder("Cuéntame un chiste", fragments.append)

        self.assertEqual(fragments, [])


if __name__ == "__main__":
    unittest.main()
