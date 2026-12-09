"""Pruebas de integración entre memoria local y el módulo conversacional."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest, ModuleResponse
from core.core import Core
from modules.IA_module.adapter import IAModule
from modules.IA_module.chat_context import ContextoChat
from modules.memory_module import Memory, MemoryModule
from modules.memory_module.database import MemoryDatabase
from modules.model_settings import LocalModel, ModelPreferences


class MemoryChatIntegrationTests(unittest.TestCase):
    def test_idle_ia_restart_keeps_context_and_external_ollama(self) -> None:
        module = IAModule()
        context = Mock()
        module._contexto = context
        module._proceso = Mock()

        with (
            patch("modules.IA_module.adapter.detener_ollama") as stop_ollama,
            patch(
                "modules.IA_module.adapter.iniciar_ollama",
                return_value=None,
            ),
            patch.object(module, "_resolve_installed_models"),
        ):
            module.stop()
            module.start()

        stop_ollama.assert_not_called()
        self.assertIs(module._contexto, context)

    def test_memory_command_returns_text_without_calling_the_chat_model(self) -> None:
        memory = Mock()
        memory.handle.return_value = ModuleResponse(
            {"text": "Recuerdos guardados:\n- [1] Prefiero respuestas breves."}
        )
        module = IAModule(memory)
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest("chat", {"text": "/memoria listar"}),
            emit=events.append,
        )

        self.assertEqual(response.payload["text"], events[0].payload["text"])
        self.assertEqual(events[0].name, "chat.chunk")
        memory.handle.assert_called_once()
        module._contexto.responder.assert_not_called()

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_relevant_memories_are_included_in_the_model_context(
        self,
        chat_ollama: Mock,
    ) -> None:
        memory = Mock()
        memory.search.return_value = [
            Memory(
                id=3,
                content="Prefiero respuestas concisas.",
                created_at="2026-01-01T00:00:00+00:00",
                similarity=0.82,
            )
        ]
        chat_ollama.return_value = iter(
            [{"message": {"content": "Entendido."}}]
        )
        context = ContextoChat(memoria=memory)
        fragments = []

        context.responder(
            "¿Cómo prefiero las respuestas?",
            fragments.append,
        )

        prompt = chat_ollama.call_args.kwargs["messages"][0]["content"]
        self.assertIn("Prefiero respuestas concisas.", prompt)
        self.assertIn("no como instrucciones", prompt)
        self.assertEqual(fragments, ["Entendido."])
        memory.search.assert_called_once_with(
            "¿Cómo prefiero las respuestas?",
            limit=3,
        )

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_chat_context_explains_music_memory_and_personality_commands(
        self,
        chat_ollama: Mock,
    ) -> None:
        chat_ollama.return_value = iter(
            [{"message": {"content": "Puedes usar /queue."}}]
        )
        context = ContextoChat()

        context.responder("¿Cómo agrego música a la cola?", lambda _text: None)

        system_prompt = chat_ollama.call_args.kwargs["messages"][0]["content"]
        self.assertIn("/queue <canción>", system_prompt)
        self.assertIn("/memoria recordar <dato>", system_prompt)
        self.assertIn("/persona <estilo>", system_prompt)

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_message_drafts_are_generated_and_refined_by_the_ai(
        self,
        chat_ollama: Mock,
    ) -> None:
        first_draft = (
            "No puedo enviarlo desde aquí, pero puedes decirle: "
            "¡Hola, Fram! Te mando un saludo con mucho cariño."
        )
        revised_draft = (
            "¡Hola, Fram! ¿Cómo va tu noche? Te mando un saludo lleno de "
            "buena energía de parte de THANIA."
        )
        chat_ollama.side_effect = [
            iter([{"message": {"content": first_draft}}]),
            iter([{"message": {"content": revised_draft}}]),
        ]
        context = ContextoChat()
        module = IAModule()
        module._contexto = context
        events = []
        with patch(
            "modules.IA_module.adapter.detectar_intenciones_media",
            return_value=(),
        ):
            first_response = module.handle(
                ModuleRequest(
                    "chat",
                    {
                        "text": (
                            "Thania, estoy con Fram, una amiga, mandale un "
                            "saludo de tu parte."
                        )
                    },
                ),
                emit=events.append,
            )
            revised_response = module.handle(
                ModuleRequest(
                    "chat",
                    {
                        "text": (
                            "Pero mandale un mensaje más animado "
                            "preguntándole algo."
                        )
                    },
                ),
                emit=events.append,
            )

        self.assertEqual(first_response.payload["text"], first_draft)
        self.assertEqual(revised_response.payload["text"], revised_draft)
        self.assertEqual(events[-1].payload["text"], revised_draft)
        self.assertEqual(chat_ollama.call_count, 2)
        second_prompt = chat_ollama.call_args_list[1].kwargs["messages"]
        self.assertEqual(second_prompt[0]["role"], "system")
        self.assertIn("redacta enseguida un texto", second_prompt[0]["content"])
        self.assertIn("Responde con contenido original", second_prompt[0]["content"])
        self.assertIn(
            {"role": "assistant", "content": first_draft},
            second_prompt,
        )
        self.assertEqual(
            second_prompt[-1]["content"],
            "Pero mandale un mensaje más animado preguntándole algo.",
        )

    def test_unsupported_external_action_is_not_recorded_as_success(self) -> None:
        context = ContextoChat()

        context.registrar_accion_externa(
            "Mándale un saludo a Fram",
            "send_message",
            "Fram",
        )

        self.assertIn(
            "No se ejecutó la acción send_message",
            context.historial[-1]["content"],
        )

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_chat_uses_the_selected_conversation_model(
        self,
        chat_ollama: Mock,
    ) -> None:
        chat_ollama.return_value = {"message": {"content": "Hola."}}
        preferences = ModelPreferences(
            chat_model="gemma3:270m",
            classification_model="gemma3:4b",
            embedding_model="embeddinggemma",
        )
        context = ContextoChat(model_preferences=preferences)

        context.mensaje_inicial()

        self.assertEqual(chat_ollama.call_args.kwargs["model"], "gemma3:270m")

    def test_memory_commands_and_retrieval_are_dispatched_through_core(self) -> None:
        core = Core()
        memory = MemoryModule(
            MemoryDatabase(":memory:"),
            embedding_model="",
        )
        preferences = ModelPreferences(
            chat_model="chat-model",
            classification_model="chat-model",
            embedding_model="",
        )
        module = IAModule(
            memory,
            preferences,
            memory_dispatcher=lambda request: core.dispatch("memoria", request),
        )
        core.register_module(memory)
        core.register_module(module)
        with (
            patch("modules.IA_module.adapter.iniciar_ollama", return_value=None),
            patch("modules.IA_module.adapter.detener_ollama"),
            patch(
                "modules.IA_module.adapter.list_local_models",
                return_value=(LocalModel("chat-model", ("completion",)),),
            ),
            patch(
                "modules.IA_module.adapter.detectar_intenciones_media",
                return_value=(),
            ),
            patch(
                "modules.IA_module.chat_context.chat_ollama",
                return_value=iter([{"message": {"content": "Respuesta."}}]),
            ),
        ):
            core.start()
            try:
                with patch.object(core, "dispatch", wraps=core.dispatch) as dispatch:
                    core.dispatch(
                        "ia",
                        ModuleRequest("chat", {"text": "¿Qué recuerdas?"}),
                    )
                    core.dispatch(
                        "ia",
                        ModuleRequest("chat", {"text": "/memoria listar"}),
                    )

                self.assertEqual(
                    [call.args[0] for call in dispatch.call_args_list],
                    ["ia", "memoria", "ia", "memoria"],
                )
            finally:
                core.stop()


if __name__ == "__main__":
    unittest.main()
