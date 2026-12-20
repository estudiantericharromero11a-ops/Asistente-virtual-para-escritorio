"""Almacenamiento local de conversaciones de THANIA."""

import re
import sqlite3
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MAX_CONVERSATION_TITLE = 80
_TITULOS_GENERICOS = {
    "nueva conversacion",
    "conversacion casual",
    "conociendo thania",
}
_SALUDO_INICIAL = re.compile(
    r"^(?:(?:hola|buenas(?:\s+(?:dias|tardes|noches))?|oye|dime)"
    r"\b[\s,.:;!?-]*)+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ConversationSummary:
    id: str
    title: str
    updated_at: str


@dataclass(frozen=True)
class ConversationRecord(ConversationSummary):
    messages: tuple[dict[str, str], ...]


class ConversationStore:
    """Persiste conversaciones localmente y permite recuperarlas o borrarlas."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path)
            if path is not None
            else Path.home() / ".thania" / "conversations.sqlite3"
        )
        self._connection: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def create(self) -> ConversationSummary:
        conversation_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            connection = self._require_connection()
            connection.execute(
                """
                INSERT INTO conversations (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (conversation_id, "Nueva conversación", now, now),
            )
            connection.commit()
        return ConversationSummary(conversation_id, "Nueva conversación", now)

    def append_turn(
        self,
        conversation_id: str,
        user_text: str,
        assistant_text: str,
    ) -> None:
        if not user_text.strip() or not assistant_text.strip():
            return
        now = datetime.now(timezone.utc).isoformat()
        title = _conversation_title(user_text, assistant_text)
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute("BEGIN")
                row = connection.execute(
                    "SELECT title FROM conversations WHERE id = ?",
                    (conversation_id,),
                ).fetchone()
                if row is None:
                    raise ValueError("La conversación ya no existe")
                connection.executemany(
                    """
                    INSERT INTO conversation_messages
                        (conversation_id, role, content, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        (conversation_id, "user", user_text, now),
                        (conversation_id, "assistant", assistant_text, now),
                    ),
                )
                if _is_generic_conversation_title(row["title"]):
                    connection.execute(
                        """
                        UPDATE conversations
                        SET title = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (title, now, conversation_id),
                    )
                else:
                    connection.execute(
                        """
                        UPDATE conversations
                        SET updated_at = ?
                        WHERE id = ?
                        """,
                        (now, conversation_id),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def list_conversations(self) -> list[ConversationSummary]:
        with self._lock:
            connection = self._require_connection()
            rows = connection.execute(
                """
                SELECT id, title, updated_at
                FROM conversations
                ORDER BY updated_at DESC, rowid DESC
                """,
            ).fetchall()
            summaries = []
            changed = False
            for row in rows:
                title = row["title"]
                if _is_generic_conversation_title(title):
                    summary = _summarize_saved_conversation(
                        connection,
                        row["id"],
                    )
                    if title != summary:
                        connection.execute(
                            "UPDATE conversations SET title = ? WHERE id = ?",
                            (summary, row["id"]),
                        )
                        title = summary
                        changed = True
                summaries.append(
                    ConversationSummary(row["id"], title, row["updated_at"])
                )
            if changed:
                connection.commit()
        return summaries

    def load(self, conversation_id: str) -> ConversationRecord | None:
        if not isinstance(conversation_id, str) or not conversation_id.strip():
            raise ValueError("El ID de la conversación debe ser texto")
        with self._lock:
            connection = self._require_connection()
            row = connection.execute(
                """
                SELECT id, title, updated_at
                FROM conversations
                WHERE id = ?
                """,
                (conversation_id,),
            ).fetchone()
            if row is None:
                return None
            messages = connection.execute(
                """
                SELECT role, content
                FROM conversation_messages
                WHERE conversation_id = ?
                ORDER BY id
                """,
                (conversation_id,),
            ).fetchall()
        return ConversationRecord(
            id=row["id"],
            title=row["title"],
            updated_at=row["updated_at"],
            messages=tuple(
                {"role": message["role"], "content": message["content"]}
                for message in messages
            ),
        )

    def latest(self) -> ConversationRecord | None:
        with self._lock:
            row = self._require_connection().execute(
                """
                SELECT id
                FROM conversations
                ORDER BY updated_at DESC, rowid DESC
                LIMIT 1
                """
            ).fetchone()
        return self.load(row["id"]) if row is not None else None

    def delete(self, conversation_id: str) -> bool:
        if not isinstance(conversation_id, str) or not conversation_id.strip():
            raise ValueError("El ID de la conversación debe ser texto")
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute("BEGIN")
                connection.execute(
                    "DELETE FROM conversation_messages WHERE conversation_id = ?",
                    (conversation_id,),
                )
                cursor = connection.execute(
                    "DELETE FROM conversations WHERE id = ?",
                    (conversation_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount > 0

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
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
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS conversations (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS conversation_messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        conversation_id TEXT NOT NULL
                            REFERENCES conversations(id) ON DELETE CASCADE,
                        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS
                        conversation_messages_by_conversation
                    ON conversation_messages (conversation_id, id)
                    """
                )
                connection.commit()
            except Exception:
                connection.close()
                raise
            self._connection = connection
        return self._connection


def _conversation_title(user_text: str, assistant_text: str = "") -> str:
    title = " ".join(user_text.split())
    title = _SALUDO_INICIAL.sub("", title, count=1)
    title = re.sub(
        r"^(?:thania\b[\s,.:;!?-]*)+",
        "",
        title,
        count=1,
        flags=re.IGNORECASE,
    )
    title = re.sub(r"[\s,;:!?…-]+$", "", title).strip()
    normalized = _normalize_title_text(title)

    if normalized in {"", "como estas", "que tal", "todo bien", "como va"}:
        assistant = _normalize_title_text(assistant_text)
        if any(
            cue in assistant
            for cue in (
                "asistente personal",
                "asistente de inteligencia artificial",
                "soy thania",
                "puedo ayudarte",
            )
        ):
            return "Conociendo THANIA"
        return "Conversación casual"

    if any(cue in normalized for cue in ("musica", "cancion", "playlist", "album")):
        if "como funciona" in normalized and "musica" in normalized:
            return "Cómo funciona la música"
        if "playlist" in normalized:
            return "Playlists y música"
        return _limit_title(f"Música: {title}")

    if any(
        cue in normalized
        for cue in (
            "como funcionas",
            "como funciona thania",
            "que funciones tienes",
            "que puedes hacer",
            "funciones de thania",
        )
    ):
        return "Funciones de THANIA"

    if any(
        cue in normalized
        for cue in ("quien eres", "que eres", "quien es thania", "que es thania")
    ):
        return "Sobre THANIA"

    if any(cue in normalized for cue in ("memoria", "recuerdo", "recordar")):
        return "Memoria y recuerdos"

    if not title:
        title = "Conversación casual"
    return _limit_title(title[0].upper() + title[1:])


def _is_generic_conversation_title(title: str) -> bool:
    normalized = _normalize_title_text(title)
    return (
        normalized in _TITULOS_GENERICOS
        or _SALUDO_INICIAL.match(title) is not None
        or normalized.startswith("thania ")
        or _normalize_title_text(_conversation_title(title))
        in _TITULOS_GENERICOS
    )


def _summarize_saved_conversation(
    connection: sqlite3.Connection,
    conversation_id: str,
) -> str:
    messages = connection.execute(
        """
        SELECT role, content
        FROM conversation_messages
        WHERE conversation_id = ?
        ORDER BY id
        """,
        (conversation_id,),
    ).fetchall()
    pending_user: str | None = None
    fallback = "Nueva conversación"
    for message in messages:
        if message["role"] == "user":
            pending_user = message["content"]
        elif pending_user is not None:
            candidate = _conversation_title(pending_user, message["content"])
            pending_user = None
            if not _is_generic_conversation_title(candidate):
                return candidate
            fallback = candidate
    if pending_user is not None:
        fallback = _conversation_title(pending_user)
    return fallback


def _normalize_title_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    unaccented = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return " ".join(unaccented.split())


def _limit_title(title: str) -> str:
    if len(title) > MAX_CONVERSATION_TITLE:
        title = title[: MAX_CONVERSATION_TITLE - 1].rstrip() + "…"
    return title or "Nueva conversación"
