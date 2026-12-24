"""Pruebas del almacenamiento local de conversaciones."""

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from application.chat_router import ChatRouter
from core.contracts import ModuleRequest, ModuleResponse
from modules.IA_module.adapter import IAModule
from modules.IA_module.chat_context import ContextoChat
from modules.IA_module.conversation_store import ConversationStore


class ConversationStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.store = ConversationStore(
            Path(self.temporary_directory.name) / "conversations.sqlite3"
        )
        self.addCleanup(lambda: self.store.close())

    def test_saves_turns_updates_title_and_restores_conversation(self) -> None:
        conversation = self.store.create()

        self.store.append_turn(
            conversation.id,
            "  Ayúdame   a preparar una entrevista  ",
            "Claro. ¿Para qué puesto?",
        )

        restored = self.store.load(conversation.id)
        self.assertIsNotNone(restored)
        assert restored is not None
        self.assertEqual(restored.title, "Ayúdame a preparar una entrevista")
        self.assertEqual(
            restored.messages,
            (
                {
                    "role": "user",
                    "content": "  Ayúdame   a preparar una entrevista  ",
                },
                {"role": "assistant", "content": "Claro. ¿Para qué puesto?"},
            ),
        )

    def test_delete_can_run_from_a_worker_thread(self) -> None:
        conversation = self.store.create()
        result: list[bool] = []
        worker = threading.Thread(
            target=lambda: result.append(self.store.delete(conversation.id))
        )
        worker.start()
        worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [True])
        self.assertIsNone(self.store.load(conversation.id))

    def test_greeting_title_is_replaced_by_the_first_real_topic(self) -> None:
        conversation = self.store.create()
        self.store.append_turn(
            conversation.id,
            "Hola, Thania",
            "Hola, soy THANIA, tu asistente personal local.",
        )
        self.assertEqual(
            self.store.load(conversation.id).title,
            "Conociendo THANIA",
        )

        self.store.append_turn(
            conversation.id,
            "Hola Thania, ¿cómo funcionas y qué puedes hacer?",
            "Puedo conversar, ayudarte con recuerdos y buscar música.",
        )

        self.assertEqual(
            self.store.load(conversation.id).title,
            "Funciones de THANIA",
        )

    def test_list_repairs_legacy_greeting_titles_from_saved_messages(self) -> None:
        conversation = self.store.create()
        self.store.append_turn(
            conversation.id,
            "Hola, Thania",
            "Hola, soy THANIA, tu asistente personal local.",
        )
        self.store.append_turn(
            conversation.id,
            "Hola Thania, ¿cómo funcionas?",
            "Puedo ayudarte con recuerdos y música.",
        )
        connection = self.store._require_connection()
        connection.execute(
            "UPDATE conversations SET title = ? WHERE id = ?",
            ("hola thania", conversation.id),
        )
        connection.commit()

        summaries = self.store.list_conversations()

        self.assertEqual(summaries[0].title, "Funciones de THANIA")

    def test_lists_most_recent_chat_and_deletes_its_turns(self) -> None:
        old_conversation = self.store.create()
        self.store.append_turn(old_conversation.id, "Chat viejo", "Respuesta vieja")
        latest_conversation = self.store.create()
        self.store.append_turn(latest_conversation.id, "Chat nuevo", "Respuesta nueva")

        self.assertEqual(self.store.latest().id, latest_conversation.id)
        self.assertTrue(self.store.delete(latest_conversation.id))
        self.assertIsNone(self.store.load(latest_conversation.id))
        self.assertEqual(self.store.latest().id, old_conversation.id)
        self.assertFalse(self.store.delete(latest_conversation.id))

    def test_conversation_survives_reopening_the_database(self) -> None:
        conversation = self.store.create()
        self.store.append_turn(conversation.id, "Seguimos mañana", "Claro.")
        database_path = self.store.path
        self.store.close()
        self.store = ConversationStore(database_path)

        restored = self.store.latest()

        self.assertIsNotNone(restored)
        assert restored is not None
        self.assertEqual(restored.id, conversation.id)
        self.assertEqual(restored.messages[-1]["content"], "Claro.")

    def test_chat_context_restores_saved_turns_without_crossing_sessions(self) -> None:
        first_context = ContextoChat(conversation_store=self.store)
        first_context.registrar_turno(
            "Estoy preparando una entrevista.",
            "¿Para qué puesto?",
        )
        first_id = first_context.conversation_id
        second_context = ContextoChat(conversation_store=self.store)
        second_context.registrar_turno("Hablemos de música.", "Claro.")

        restored = ContextoChat(
            conversation_store=self.store,
            restore_latest=True,
        )
        first_reopened = ContextoChat(
            conversation_store=self.store,
            conversation_id=first_id,
        )

        self.assertEqual(restored.conversation_id, second_context.conversation_id)
        self.assertEqual(restored.conversation_messages[0]["content"], "Hablemos de música.")
        self.assertEqual(first_reopened.conversation_id, first_id)
        self.assertEqual(
            first_reopened.conversation_messages[0]["content"],
            "Estoy preparando una entrevista.",
        )

    def test_deleting_active_chat_restores_the_latest_remaining_chat(self) -> None:
        previous = self.store.create()
        self.store.append_turn(previous.id, "Chat anterior", "Respuesta anterior.")
        conversation = self.store.create()
        self.store.append_turn(conversation.id, "Mi tema", "Respuesta.")
        module = IAModule(conversation_store=self.store)
        module._contexto = ContextoChat(
            conversation_store=self.store,
            restore_latest=True,
        )

        opened = module.handle(
            ModuleRequest("open_chat", {"id": conversation.id}),
            emit=None,
        )
        deleted = module.handle(
            ModuleRequest("delete_chat", {"id": conversation.id}),
            emit=None,
        )

        self.assertEqual(opened.payload["id"], conversation.id)
        self.assertEqual(
            opened.payload["messages"][0]["content"],
            "Mi tema",
        )
        self.assertEqual(deleted.payload["id"], previous.id)
        self.assertEqual(
            deleted.payload["messages"][0]["content"],
            "Chat anterior",
        )
        self.assertIsNone(self.store.load(conversation.id))

    def test_router_persists_music_turn_without_starting_inactive_ia(self) -> None:
        conversation = self.store.create()
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"id": conversation.id, "title": conversation.title, "messages": []}
        )
        core.is_module_active.return_value = False
        router = ChatRouter(core, self.store)
        router.conversacion_actual()

        router._registrar_turno_musical(
            "Reproduce una canción.",
            ModuleResponse({"text": "La puse en la cola."}),
        )

        saved = self.store.load(conversation.id)
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(len(saved.messages), 2)
        self.assertEqual(saved.messages[-1]["content"], "La puse en la cola.")
        core.dispatch.assert_called_once_with("ia", ModuleRequest("current_chat"))


if __name__ == "__main__":
    unittest.main()
