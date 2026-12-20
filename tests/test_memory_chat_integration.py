"""Pruebas de integración entre memoria local y el módulo conversacional."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest, ModuleResponse
from core.core import Core
from modules.IA_module.adapter import IAModule
from modules.IA_module.chat_context import (
    ContextoChat,
    _ESTIMATED_CHARS_PER_TOKEN,
    _MAX_HISTORY_CHARS,
    _PROMPT_RESERVED_TOKENS,
)
from modules.IA_module.response_policy import graduar_respuesta
from modules.memory_module import Memory, MemoryModule
from modules.memory_module.database import MemoryDatabase
from modules.model_settings import LocalModel, ModelPreferences


class MemoryChatIntegrationTests(unittest.TestCase):
    def test_explicitly_extensive_requests_are_delivered_in_parts(self) -> None:
        for query in (
            "Dame el código completo de un programa",
            "Quiero una guía larga sobre SQL",
            "Escribe una novela de misterio",
        ):
            with self.subTest(query=query):
                policy = graduar_respuesta(query)

                self.assertEqual(policy.max_tokens, 500)
                self.assertIn("primera parte", policy.instrucciones)
                self.assertIn("pregunta si desea continuar", policy.instrucciones)

    def test_part_policy_is_included_in_the_model_prompt(self) -> None:
        context = ContextoChat()
        query = "Quiero una guía larga sobre SQL"
        policy = graduar_respuesta(query)

        messages = context._preparar_mensajes(
            {"role": "user", "content": query},
            policy,
        )

        self.assertIn("primera parte", messages[0]["content"])
        self.assertIn("pregunta si desea continuar", messages[0]["content"])

    def test_short_request_overrides_extensive_output_signals(self) -> None:
        policy = graduar_respuesta(
            "Dame el código completo, pero en pocas palabras"
        )

        self.assertEqual(policy.max_tokens, 64)

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_user_developer_claim_is_acknowledged_without_inventing_authors(
        self,
        chat_ollama: Mock,
    ) -> None:
        context = ContextoChat()
        fragments = []

        context.responder(
            "Soy la persona que te está programando y ninguna de esas soy yo",
            fragments.append,
        )

        self.assertIn("tú estás programando THANIA", "".join(fragments))
        self.assertIn("no debí inventarlos", "".join(fragments))
        chat_ollama.assert_not_called()

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_creator_question_uses_user_context_or_says_it_is_unknown(
        self,
        chat_ollama: Mock,
    ) -> None:
        context = ContextoChat()
        context.registrar_turno(
            "Soy la persona que te está programando",
            "Entendido.",
        )
        fragments = []

        context.responder("¿Sabes quién te creó?", fragments.append)

        self.assertIn("Me dijiste que tú estás programando THANIA", "".join(fragments))
        self.assertNotIn("Softbank", "".join(fragments))
        self.assertNotIn("Lineage", "".join(fragments))
        chat_ollama.assert_not_called()

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_unknown_creator_and_self_description_are_grounded(
        self,
        chat_ollama: Mock,
    ) -> None:
        context = ContextoChat()
        creator_response = []
        context.responder("¿Quién te creó?", creator_response.append)
        self.assertIn("No tengo un dato fiable", "".join(creator_response))

        identity_response = []
        context.responder("Dime, THANIA, ¿qué eres?", identity_response.append)
        self.assertIn("asistente personal local", "".join(identity_response))
        self.assertIn("recuerdos", "".join(identity_response))
        self.assertNotIn("principalmente", "".join(identity_response))
        chat_ollama.assert_not_called()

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
        self.assertIn("/queue [búsqueda]", system_prompt)
        self.assertIn("Ajustes de música", system_prompt)
        self.assertIn(
            "No afirmes conocer los valores actualmente guardados",
            system_prompt,
        )
        self.assertIn("<funciones_musicales>", system_prompt)
        self.assertIn("Cola y controles:", system_prompt)
        self.assertNotIn("/playlist rename", system_prompt)
        self.assertNotIn("/music metrics", system_prompt)
        self.assertIn("/memoria recordar <dato>", system_prompt)
        self.assertIn("/persona <estilo>", system_prompt)

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_music_settings_help_is_added_only_when_relevant(
        self,
        chat_ollama: Mock,
    ) -> None:
        chat_ollama.return_value = iter(
            [{"message": {"content": "Se configura en Ajustes de música."}}]
        )
        context = ContextoChat()

        context.responder(
            "¿Qué puedo cambiar en los ajustes de música?",
            lambda _text: None,
        )

        system_prompt = chat_ollama.call_args.kwargs["messages"][0]["content"]
        self.assertIn(
            "porcentajes de perfil, descubrimiento y sorpresa",
            system_prompt,
        )
        self.assertIn("no desde el chat", system_prompt)

    def test_prompt_budget_excludes_system_duplicate_and_old_history(self) -> None:
        context = ContextoChat()
        for index in range(8):
            context.historial.extend(
                (
                    {"role": "user", "content": f"Pregunta {index} " + "x" * 500},
                    {
                        "role": "assistant",
                        "content": f"Respuesta {index} " + "y" * 500,
                    },
                )
            )
        query = "explicame como funciona la musica"
        policy = graduar_respuesta(query)

        messages = context._preparar_mensajes(
            {"role": "user", "content": query},
            policy,
        )

        prompt_character_budget = int(
            (
                context.model_preferences.num_ctx
                - context._max_tokens_for(policy)
                - _PROMPT_RESERVED_TOKENS
            )
            * _ESTIMATED_CHARS_PER_TOKEN
        )
        self.assertEqual(
            sum(message["role"] == "system" for message in messages),
            1,
        )
        self.assertLessEqual(
            sum(len(message["content"]) for message in messages),
            prompt_character_budget,
        )
        self.assertLessEqual(
            sum(
                len(message["content"])
                for message in messages
                if message["role"] != "system"
            ),
            _MAX_HISTORY_CHARS + len(query),
        )

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_follow_up_receives_recent_conversation_context(
        self,
        chat_ollama: Mock,
    ) -> None:
        chat_ollama.return_value = iter(
            [{"message": {"content": "De acuerdo, lo tendré en cuenta."}}]
        )
        context = ContextoChat(
            model_preferences=ModelPreferences(num_ctx=4096)
        )
        previous_answer = (
            "La entrevista es para un puesto de diseño gráfico. "
            "El color elegido para la invitación es azul. "
            + "Quiero que el tono sea cercano. " * 45
        )
        context.historial.extend(
            (
                {
                    "role": "user",
                    "content": "Ayúdame a redactar una invitación azul.",
                },
                {"role": "assistant", "content": previous_answer},
            )
        )

        context.responder(
            "¿Qué color habíamos elegido?",
            lambda _fragment: None,
        )

        messages = chat_ollama.call_args.kwargs["messages"]
        self.assertIn(
            {"role": "assistant", "content": previous_answer},
            messages,
        )
        self.assertEqual(
            messages[-1]["content"],
            "¿Qué color habíamos elegido?",
        )
        self.assertIn(
            "sigue el hilo. No repitas preguntas contestadas",
            messages[0]["content"],
        )

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_music_catalog_is_not_added_to_unrelated_questions(
        self,
        chat_ollama: Mock,
    ) -> None:
        chat_ollama.return_value = iter(
            [{"message": {"content": "Puedes escribirlo así."}}]
        )
        context = ContextoChat()

        context.responder(
            "Ayúdame a redactar una felicitación de cumpleaños.",
            lambda _text: None,
        )

        system_prompt = chat_ollama.call_args.kwargs["messages"][0]["content"]
        self.assertNotIn("<funciones_musicales>", system_prompt)

    def test_recent_chat_history_takes_priority_over_optional_music_catalog(
        self,
    ) -> None:
        context = ContextoChat()
        earlier_user_message = "Estoy armando una lista para una fiesta."
        earlier_answer = "Me dijiste que prefieres música animada. " * 34
        context.historial.extend(
            (
                {"role": "user", "content": earlier_user_message},
                {"role": "assistant", "content": earlier_answer},
            )
        )

        messages = context._preparar_mensajes(
            {"role": "user", "content": "¿Cómo agrego música a la cola?"},
            graduar_respuesta("¿Cómo agrego música a la cola?"),
        )

        self.assertIn(
            {"role": "user", "content": earlier_user_message},
            messages,
        )
        self.assertIn(
            {"role": "assistant", "content": earlier_answer},
            messages,
        )
        self.assertNotIn("<funciones_musicales>", messages[0]["content"])

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_general_music_help_uses_verified_response_without_model(
        self,
        chat_ollama: Mock,
    ) -> None:
        context = ContextoChat()
        fragments = []

        context.responder("explicame como funciona la musica", fragments.append)

        response = "".join(fragments)
        chat_ollama.assert_not_called()
        self.assertIn("yt-dlp", response)
        self.assertIn("VLC", response)
        self.assertIn("no entrenan el modelo de IA", response)
        self.assertNotIn("otros usuarios", response)

    def test_general_music_context_is_grounded_and_fits_the_prompt_budget(self) -> None:
        context = ContextoChat()
        query = "explicame como funciona la musica"
        policy = graduar_respuesta(query)

        prompt = context._preparar_mensajes(
            {"role": "user", "content": query},
            policy,
        )
        system_prompt = prompt[0]["content"]
        prompt_character_budget = int(
            (
                context.model_preferences.num_ctx
                - context._max_tokens_for(policy)
                - _PROMPT_RESERVED_TOKENS
            )
            * _ESTIMATED_CHARS_PER_TOKEN
        )
        self.assertIn("yt-dlp", system_prompt)
        self.assertIn("VLC", system_prompt)
        self.assertIn(
            "recomendaciones locales usan el perfil activo",
            system_prompt,
        )
        self.assertIn("No inventes pantallas", system_prompt)
        self.assertIn("Resume en 4-6 puntos", system_prompt)
        self.assertLessEqual(
            sum(len(message["content"]) for message in prompt),
            prompt_character_budget,
        )

    @patch("modules.IA_module.chat_context.chat_ollama")
    def test_specific_music_explanation_uses_verified_catalog_section(
        self,
        chat_ollama: Mock,
    ) -> None:
        context = ContextoChat()
        fragments = []

        context.responder(
            "explicame como funciona la cola de musica",
            fragments.append,
        )

        chat_ollama.assert_not_called()
        self.assertIn("Cola y controles:", "".join(fragments))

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
        self.assertIn("Responde con originalidad", second_prompt[0]["content"])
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
