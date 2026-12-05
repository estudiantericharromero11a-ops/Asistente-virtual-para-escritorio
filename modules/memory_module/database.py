"""Persistencia SQLite para recuerdos y sus embeddings."""

import json
import math
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .models import Memory


class MemoryDatabase:
    """Guarda recuerdos en la carpeta local del usuario, sin servidor externo."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path)
            if path is not None
            else Path.home() / ".thania" / "memory.sqlite3"
        )
        self._connection: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def open(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            if str(self.path) != ":memory:":
                self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                str(self.path),
                timeout=10,
                check_same_thread=False,
            )
            try:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA foreign_keys = ON")
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS memories (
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
                    CREATE TABLE IF NOT EXISTS memory_embeddings (
                        memory_id INTEGER NOT NULL
                            REFERENCES memories(id) ON DELETE CASCADE,
                        embedding_model TEXT NOT NULL,
                        embedding_json TEXT NOT NULL,
                        PRIMARY KEY (memory_id, embedding_model)
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT OR IGNORE INTO memory_embeddings
                        (memory_id, embedding_model, embedding_json)
                    SELECT id, embedding_model, embedding_json
                    FROM memories
                    """
                )
                connection.commit()
            except Exception:
                connection.close()
                raise
            self._connection = connection

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def save(
        self,
        content: str,
        embedding_model: str,
        embedding: tuple[float, ...],
    ) -> Memory:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute(
                    """
                    INSERT INTO memories
                        (content, embedding_model, embedding_json, created_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(content) DO UPDATE SET
                        embedding_model = excluded.embedding_model,
                        embedding_json = excluded.embedding_json
                    """,
                    (
                        content,
                        embedding_model,
                        json.dumps(embedding, separators=(",", ":")),
                        created_at,
                    ),
                )
                row = connection.execute(
                    "SELECT id, content, created_at FROM memories WHERE content = ?",
                    (content,),
                ).fetchone()
                if row is None:
                    raise RuntimeError("No se pudo recuperar el recuerdo guardado")
                connection.execute(
                    """
                    INSERT INTO memory_embeddings
                        (memory_id, embedding_model, embedding_json)
                    VALUES (?, ?, ?)
                    ON CONFLICT(memory_id, embedding_model) DO UPDATE SET
                        embedding_json = excluded.embedding_json
                    """,
                    (
                        row["id"],
                        embedding_model,
                        json.dumps(embedding, separators=(",", ":")),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return _row_to_memory(row)

    def list_memories(self, limit: int = 100) -> list[Memory]:
        with self._lock:
            rows = self._require_connection().execute(
                "SELECT * FROM memories ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_row_to_memory(row) for row in rows]

    def all_memories(self) -> list[Memory]:
        with self._lock:
            rows = self._require_connection().execute(
                "SELECT * FROM memories ORDER BY id"
            ).fetchall()
        return [_row_to_memory(row) for row in rows]

    def memories_without_embedding(self, embedding_model: str) -> list[Memory]:
        with self._lock:
            rows = self._require_connection().execute(
                """
                SELECT m.*
                FROM memories AS m
                LEFT JOIN memory_embeddings AS e
                    ON e.memory_id = m.id
                    AND e.embedding_model = ?
                WHERE e.memory_id IS NULL
                ORDER BY m.id
                """,
                (embedding_model,),
            ).fetchall()
        return [_row_to_memory(row) for row in rows]

    def update_embeddings(
        self,
        embedding_model: str,
        embeddings: dict[int, tuple[float, ...]],
    ) -> int:
        """Actualiza vectores en una transacción para evitar reindexados parciales."""
        if not embeddings:
            return 0
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute("BEGIN")
                for memory_id, embedding in embeddings.items():
                    cursor = connection.execute(
                        """
                        UPDATE memories
                        SET embedding_model = ?, embedding_json = ?
                        WHERE id = ?
                        """,
                        (
                            embedding_model,
                            json.dumps(embedding, separators=(",", ":")),
                            memory_id,
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise RuntimeError(
                            f"No existe el recuerdo {memory_id} para reindexar"
                        )
                    connection.execute(
                        """
                        INSERT INTO memory_embeddings
                            (memory_id, embedding_model, embedding_json)
                        VALUES (?, ?, ?)
                        ON CONFLICT(memory_id, embedding_model) DO UPDATE SET
                            embedding_json = excluded.embedding_json
                        """,
                        (
                            memory_id,
                            embedding_model,
                            json.dumps(embedding, separators=(",", ":")),
                        ),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return len(embeddings)

    def delete(self, memory_id: int) -> bool:
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute("BEGIN")
                connection.execute(
                    "DELETE FROM memory_embeddings WHERE memory_id = ?",
                    (memory_id,),
                )
                cursor = connection.execute(
                    "DELETE FROM memories WHERE id = ?",
                    (memory_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount > 0

    def has_memories(self, embedding_model: str) -> bool:
        with self._lock:
            row = self._require_connection().execute(
                """
                SELECT 1 FROM memory_embeddings
                WHERE embedding_model = ?
                LIMIT 1
                """,
                (embedding_model,),
            ).fetchone()
        return row is not None

    def search(
        self,
        embedding_model: str,
        embedding: tuple[float, ...],
        limit: int,
        minimum_similarity: float,
    ) -> list[Memory]:
        with self._lock:
            rows = self._require_connection().execute(
                """
                SELECT m.id, m.content, m.created_at, e.embedding_json
                FROM memories AS m
                JOIN memory_embeddings AS e ON e.memory_id = m.id
                WHERE e.embedding_model = ?
                """,
                (embedding_model,),
            ).fetchall()

        matches: list[Memory] = []
        for row in rows:
            stored_embedding = tuple(json.loads(row["embedding_json"]))
            similarity = _cosine_similarity(embedding, stored_embedding)
            if similarity >= minimum_similarity:
                memory = _row_to_memory(row)
                matches.append(
                    Memory(
                        id=memory.id,
                        content=memory.content,
                        created_at=memory.created_at,
                        similarity=similarity,
                    )
                )
        matches.sort(key=lambda memory: memory.similarity or 0.0, reverse=True)
        return matches[:limit]

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("La base de memoria local no está abierta")
        return self._connection


def _row_to_memory(row: sqlite3.Row) -> Memory:
    return Memory(
        id=row["id"],
        content=row["content"],
        created_at=row["created_at"],
    )


def _cosine_similarity(
    left: tuple[float, ...],
    right: tuple[float, ...],
) -> float:
    if not left or len(left) != len(right):
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    dot_product = sum(a * b for a, b in zip(left, right))
    return dot_product / (left_norm * right_norm)
