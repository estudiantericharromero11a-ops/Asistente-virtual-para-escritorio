"""Pruebas del almacenamiento y recuperación de recuerdos locales."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from unittest.mock import patch

from core.contracts import ModuleRequest
from core.core import Core
from modules.memory_module import MemoryEmbeddingError, MemoryModule
from modules.memory_module.database import MemoryDatabase
from modules.model_settings import ModelPreferences
from requests import HTTPError


class MemoryModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.path = Path(self.tempdir.name) / "memory.sqlite3"

        def embed(text: str, model: str) -> tuple[float, float, float]:
            if model != "test-embeddings":
                raise AssertionError(f"Modelo inesperado: {model}")
            normalized = text.casefold()
            if (
                "python" in normalized
                or "codigo" in normalized
                or "código" in normalized
            ):
                return (1.0, 0.0, 0.0)
            if "musica" in normalized:
                return (0.0, 1.0, 0.0)
            return (0.0, 0.0, 1.0)

        self.embedder = Mock(side_effect=embed)
        self.module = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings",
            embedder=self.embedder,
        )
        self.module.start()

    def tearDown(self) -> None:
        self.module.stop()
        self.tempdir.cleanup()

    def test_memories_persist_and_search_by_embedding_similarity(self) -> None:
        saved = self.module.remember("Estoy aprendiendo Python.")
        self.module.remember("Me gusta la música clásica.")

        matches = self.module.search("Quiero escribir código", limit=1)

        self.assertEqual(matches[0].id, saved.id)
        self.assertEqual(matches[0].content, "Estoy aprendiendo Python.")
        self.assertAlmostEqual(matches[0].similarity or 0, 1.0)
        self.assertEqual(
            self.embedder.call_args_list[0].args[0],
            "Estoy aprendiendo Python.",
        )
        self.assertEqual(
            self.embedder.call_args_list[2].args[0],
            "Quiero escribir código",
        )

        memories = self.module._database.list_memories()
        self.assertEqual(len(memories), 2)

    def test_search_skips_embedding_when_no_memories_exist(self) -> None:
        self.assertEqual(self.module.search("¿Qué recuerdas?"), [])
        self.embedder.assert_not_called()

    def test_long_search_query_is_trimmed_for_the_embedding_model(self) -> None:
        self.module.remember("Recuerdo de prueba.")
        long_query = "x" * 2500

        self.module.search(long_query)

        self.assertEqual(
            self.embedder.call_args_list[-1].args[0],
            "x" * 2000,
        )

    def test_module_can_be_started_and_dispatched_by_the_core(self) -> None:
        core = Core()
        core.register_module(self.module)
        core.start()
        try:
            response = core.dispatch("memoria", ModuleRequest("list"))
            self.assertEqual(response.payload["text"], "Todavía no hay recuerdos guardados.")
        finally:
            core.stop()

    def test_missing_ollama_embedding_model_has_install_guidance(self) -> None:
        memory = MemoryModule(MemoryDatabase(":memory:"))
        memory.start()
        response = Mock(status_code=404)
        response.raise_for_status.side_effect = HTTPError(response=response)
        try:
            with patch(
                "modules.memory_module.adapter.requests.post",
                return_value=response,
            ):
                with self.assertRaisesRegex(
                    MemoryEmbeddingError,
                    "ollama pull embeddinggemma",
                ):
                    memory.remember("Un dato que quiero recordar.")
        finally:
            memory.stop()

    def test_commands_save_list_search_and_delete_memories(self) -> None:
        saved = self.module.handle(
            ModuleRequest(
                "command",
                {"text": "/memoria recordar Prefiero respuestas breves."},
            ),
            emit=None,
        )
        self.assertIn("guardado localmente", saved.payload["text"])

        listed = self.module.handle(
            ModuleRequest("command", {"text": "/memoria listar"}),
            emit=None,
        )
        self.assertIn("Prefiero respuestas breves.", listed.payload["text"])

        search = self.module.handle(
            ModuleRequest(
                "command",
                {"text": "/memoria buscar respuestas"},
            ),
            emit=None,
        )
        self.assertIn("Prefiero respuestas breves.", search.payload["text"])

        deleted = self.module.handle(
            ModuleRequest(
                "command",
                {"text": f"/memoria borrar {saved.payload['id']}"},
            ),
            emit=None,
        )
        self.assertIn("eliminado", deleted.payload["text"])
        self.assertEqual(self.module._database.list_memories(), [])

    def test_memory_database_keeps_records_after_reopening(self) -> None:
        self.module.remember("Trabajo como desarrollador.")
        self.module.stop()

        reopened = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings",
            embedder=self.embedder,
        )
        reopened.start()
        try:
            self.assertEqual(
                [memory.content for memory in reopened._database.list_memories()],
                ["Trabajo como desarrollador."],
            )
        finally:
            reopened.stop()

    def test_reindex_migrates_saved_memories_to_a_new_embedding_model(self) -> None:
        saved = self.module.remember("Trabajo como desarrollador.")
        self.module.stop()
        new_embedder = Mock(return_value=(1.0, 0.0, 0.0))
        reindexed = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings-v2",
            embedder=new_embedder,
        )
        reindexed.start()
        try:
            response = reindexed.handle(
                ModuleRequest(
                    "command",
                    {"text": "/memoria reindexar"},
                ),
                emit=None,
            )
            self.assertEqual(response.payload["count"], 1)
            self.assertIn("reindexaron 1", response.payload["text"])

            matches = reindexed.search("desarrollador")

            self.assertEqual([memory.id for memory in matches], [saved.id])
            self.assertEqual(new_embedder.call_count, 2)
            self.assertEqual(
                reindexed._database.has_memories("test-embeddings-v2"),
                True,
            )
        finally:
            reindexed.stop()

    def test_switching_embedding_models_reuses_cached_vectors(self) -> None:
        saved = self.module.remember("Estoy aprendiendo Python.")
        self.module.stop()
        batch_embedder = Mock(return_value=[(1.0, 0.0, 0.0)])
        query_embedder = Mock(return_value=(1.0, 0.0, 0.0))
        newer = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings-v2",
            embedder=query_embedder,
            batch_embedder=batch_embedder,
        )
        newer.start()
        try:
            matches = newer.search("Quiero escribir código")
            self.assertEqual([memory.id for memory in matches], [saved.id])
            batch_embedder.assert_called_once_with(
                ["Estoy aprendiendo Python."],
                "test-embeddings-v2",
            )
        finally:
            newer.stop()

        self.embedder.reset_mock()
        original = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings",
            embedder=self.embedder,
        )
        original.start()
        try:
            matches = original.search("Quiero escribir código")
            self.assertEqual([memory.id for memory in matches], [saved.id])
            self.assertEqual(self.embedder.call_count, 1)
            self.assertIn(
                "Quiero escribir código",
                self.embedder.call_args.args[0],
            )
        finally:
            original.stop()

    def test_embeddinggemma_uses_its_recommended_task_prefixes(self) -> None:
        embedding = Mock(return_value=(1.0, 0.0, 0.0))
        module = MemoryModule(
            MemoryDatabase(":memory:"),
            embedding_model="embeddinggemma:latest",
            embedder=embedding,
        )
        module.start()
        try:
            module.remember("Dato importante")
            module.search("Consulta")
        finally:
            module.stop()

        self.assertEqual(
            [call.args[0] for call in embedding.call_args_list],
            [
                "title: none | text: Dato importante",
                "task: search result | query: Consulta",
            ],
        )

    def test_embedding_model_preference_changes_apply_without_restart(self) -> None:
        preferences = ModelPreferences(embedding_model="first-embedder")
        embedder = Mock(return_value=(1.0, 0.0, 0.0))
        module = MemoryModule(
            MemoryDatabase(":memory:"),
            model_preferences=preferences,
            embedder=embedder,
        )
        module.start()
        try:
            preferences.embedding_model = "second-embedder"
            module.remember("Dato nuevo")
            preferences.embedding_model = ""
            self.assertEqual(module.search("Consulta"), [])
            with self.assertRaises(MemoryEmbeddingError):
                module.remember("Otro dato")
        finally:
            module.stop()

        embedder.assert_called_once_with("Dato nuevo", "second-embedder")

    def test_reindex_sends_embeddings_in_batches_of_32(self) -> None:
        for index in range(33):
            self.module.remember(f"Recuerdo de prueba {index}.")
        self.module.stop()

        def batch_embed(contents: list[str], model: str) -> list[tuple[float, ...]]:
            if model != "test-embeddings-v2":
                raise AssertionError(f"Modelo inesperado: {model}")
            return [(0.0, 0.0, 1.0) for _ in contents]

        batch_embedder = Mock(side_effect=batch_embed)
        reindexed = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings-v2",
            embedder=Mock(return_value=(0.0, 0.0, 1.0)),
            batch_embedder=batch_embedder,
        )
        reindexed.start()
        try:
            self.assertEqual(reindexed.reindex(), 33)
            self.assertEqual(
                [len(call.args[0]) for call in batch_embedder.call_args_list],
                [32, 1],
            )
            self.assertTrue(
                reindexed._database.has_memories("test-embeddings-v2")
            )
        finally:
            reindexed.stop()

    def test_legacy_database_embeddings_are_migrated(self) -> None:
        legacy_path = Path(self.tempdir.name) / "legacy.sqlite3"
        connection = sqlite3.connect(legacy_path)
        try:
            connection.execute(
                """
                CREATE TABLE memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL UNIQUE,
                    embedding_model TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO memories
                    (content, embedding_model, embedding_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    "Recuerdo anterior.",
                    "legacy-embeddings",
                    "[1.0,0.0,0.0]",
                    "2026-01-01T00:00:00+00:00",
                ),
            )
            connection.commit()
        finally:
            connection.close()

        database = MemoryDatabase(legacy_path)
        database.open()
        try:
            self.assertTrue(database.has_memories("legacy-embeddings"))
            matches = database.search(
                "legacy-embeddings",
                (1.0, 0.0, 0.0),
                limit=1,
                minimum_similarity=0.5,
            )
            self.assertEqual(
                [memory.content for memory in matches],
                ["Recuerdo anterior."],
            )
        finally:
            database.close()

    def test_disabled_semantic_memory_skips_search_and_rejects_saving(self) -> None:
        memory = MemoryModule(
            MemoryDatabase(":memory:"),
            embedding_model="",
            embedder=self.embedder,
        )
        memory.start()
        try:
            self.assertEqual(memory.search("¿Qué recuerdas?"), [])
            with self.assertRaisesRegex(
                MemoryEmbeddingError,
                "está desactivada",
            ):
                memory.remember("Un recuerdo.")
            self.embedder.assert_not_called()
        finally:
            memory.stop()

    def test_failed_reindex_keeps_existing_vectors_unchanged(self) -> None:
        self.module.remember("Recuerdo uno.")
        self.module.remember("Recuerdo dos.")
        self.module.stop()
        embedder = Mock(
            side_effect=[
                (1.0, 0.0, 0.0),
                MemoryEmbeddingError("Fallo de prueba."),
            ]
        )
        reindexed = MemoryModule(
            MemoryDatabase(self.path),
            embedding_model="test-embeddings-v2",
            embedder=embedder,
        )
        reindexed.start()
        try:
            with self.assertRaisesRegex(MemoryEmbeddingError, "Fallo de prueba"):
                reindexed.reindex()

            self.assertTrue(
                reindexed._database.has_memories("test-embeddings")
            )
            self.assertFalse(
                reindexed._database.has_memories("test-embeddings-v2")
            )
        finally:
            reindexed.stop()


if __name__ == "__main__":
    unittest.main()
