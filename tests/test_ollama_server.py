"""Pruebas del control de disponibilidad y recuperación de Ollama."""

import unittest
from unittest.mock import Mock, patch

import ollama

from modules.IA_module import ollama_server


class OllamaServerTests(unittest.TestCase):
    @patch.object(ollama_server.requests, "get")
    def test_health_probe_rejects_non_ollama_http_responses(self, get: Mock) -> None:
        get.return_value = Mock(status_code=200, text="A different service")
        self.assertFalse(ollama_server.servidor_activo())

        get.return_value = Mock(status_code=200, text="Ollama is running")
        self.assertTrue(ollama_server.servidor_activo())

    @patch.object(ollama_server, "iniciar_ollama")
    @patch.object(
        ollama_server,
        "servidor_activo",
        side_effect=[False, False],
    )
    @patch.object(ollama, "chat")
    def test_chat_starts_server_when_unavailable(
        self,
        chat: Mock,
        _server_active: Mock,
        start_server: Mock,
    ) -> None:
        chat.return_value = {"message": {"content": "OK"}}
        response = ollama_server.chat_ollama(
            model="gemma3:4b",
            messages=[{"role": "user", "content": "test"}],
        )
        self.assertEqual(response["message"]["content"], "OK")
        start_server.assert_called_once_with()
        chat.assert_called_once()

    @patch.object(ollama_server, "iniciar_ollama")
    @patch.object(
        ollama_server,
        "servidor_activo",
        side_effect=[True, False, False, False],
    )
    @patch.object(
        ollama,
        "chat",
        side_effect=[
            ConnectionError("connection refused"),
            {"message": {"content": "Recovered"}},
        ],
    )
    def test_chat_restarts_and_retries_after_connection_loss(
        self,
        chat: Mock,
        _server_active: Mock,
        start_server: Mock,
    ) -> None:
        response = ollama_server.chat_ollama(
            model="gemma3:4b",
            messages=[{"role": "user", "content": "test"}],
        )
        self.assertEqual(response["message"]["content"], "Recovered")
        start_server.assert_called_once_with()
        self.assertEqual(chat.call_count, 2)

    @patch.object(ollama_server, "servidor_activo", return_value=False)
    @patch.object(ollama_server, "_detener_servidor_windows")
    @patch.object(ollama_server, "_terminar_proceso")
    def test_stop_prefers_recovered_owned_process(
        self,
        terminate: Mock,
        stop_server: Mock,
        _server_active: Mock,
    ) -> None:
        recovered_process = Mock()
        recovered_process.poll.return_value = None
        original_process = Mock()
        original_process.poll.return_value = 0
        previous_process = ollama_server._PROCESO_OLLAMA
        self.addCleanup(
            setattr,
            ollama_server,
            "_PROCESO_OLLAMA",
            previous_process,
        )
        ollama_server._PROCESO_OLLAMA = recovered_process

        ollama_server.detener_ollama(original_process)

        terminate.assert_called_once_with(recovered_process)
        stop_server.assert_called_once_with()
        self.assertIsNone(ollama_server._PROCESO_OLLAMA)

    @patch.object(ollama_server, "servidor_activo", return_value=False)
    @patch.object(ollama_server, "_detener_servidor_windows")
    def test_stop_closes_a_preexisting_server(
        self,
        stop_server: Mock,
        _server_active: Mock,
    ) -> None:
        ollama_server.detener_ollama()
        stop_server.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
