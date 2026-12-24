"""Almacenamiento cifrado de perfiles biométricos locales."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


def default_biometric_paths() -> tuple[Path, Path]:
    appdata = os.environ.get("APPDATA")
    base = (
        Path(appdata) / "THANIA"
        if appdata
        else Path.home() / ".thania"
    )
    return (
        base / "voice_biometrics.sqlite3",
        base / "voice_biometrics.key",
    )


def default_speaker_model_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = (
        Path(appdata) / "THANIA"
        if appdata
        else Path.home() / ".thania"
    )
    return base / "speaker_model"


@dataclass(frozen=True)
class BiometricProfile:
    profile_id: str
    name: str
    role: str
    embedding: tuple[float, ...]
    permissions: dict[str, bool]
    quality: dict[str, object]
    suspended: bool = False
    consent: bool = False
    pin_hash: str | None = None
    created_at: str = ""
    updated_at: str = ""
    last_verified_at: str | None = None

    def public(self) -> dict[str, object]:
        return {
            "profile_id": self.profile_id,
            "name": self.name,
            "role": self.role,
            "permissions": dict(self.permissions),
            "quality": dict(self.quality),
            "suspended": self.suspended,
            "consent": self.consent,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_verified_at": self.last_verified_at,
        }


class BiometricStore:
    def __init__(
        self,
        *,
        database_path: Path,
        key_path: Path,
    ) -> None:
        self._database_path = database_path
        self._key_path = key_path
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None
        self._fernet = None

    def open(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            try:
                from cryptography.fernet import Fernet
            except ImportError as error:
                raise RuntimeError(
                    "Instala cryptography para cifrar perfiles biométricos."
                ) from error
            self._database_path.parent.mkdir(parents=True, exist_ok=True)
            self._key_path.parent.mkdir(parents=True, exist_ok=True)
            if self._key_path.exists():
                key = self._key_path.read_bytes().strip()
            else:
                key = Fernet.generate_key()
                temporary = self._key_path.with_suffix(".tmp")
                temporary.write_bytes(key)
                temporary.replace(self._key_path)
            self._fernet = Fernet(key)
            connection = sqlite3.connect(
                self._database_path,
                check_same_thread=False,
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS voice_profiles (
                    profile_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    permissions_json TEXT NOT NULL,
                    quality_json TEXT NOT NULL,
                    suspended INTEGER NOT NULL DEFAULT 0,
                    consent INTEGER NOT NULL DEFAULT 0,
                    pin_hash TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_verified_at TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS voice_security_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id TEXT,
                    event TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.commit()
            self._connection = connection

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("El almacenamiento biométrico no está abierto.")
        return self._connection

    def _require_fernet(self) -> object:
        if self._fernet is None:
            raise RuntimeError("El cifrado biométrico no está listo.")
        return self._fernet

    def save_profile(self, profile: BiometricProfile) -> None:
        with self._lock:
            connection = self._require_connection()
            fernet = self._require_fernet()
            embedding = json.dumps(
                list(profile.embedding),
                separators=(",", ":"),
            ).encode("utf-8")
            connection.execute(
                """
                INSERT INTO voice_profiles (
                    profile_id, name, role, embedding, permissions_json,
                    quality_json, suspended, consent, pin_hash, created_at,
                    updated_at, last_verified_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET
                    name = excluded.name,
                    role = excluded.role,
                    embedding = excluded.embedding,
                    permissions_json = excluded.permissions_json,
                    quality_json = excluded.quality_json,
                    suspended = excluded.suspended,
                    consent = excluded.consent,
                    pin_hash = excluded.pin_hash,
                    updated_at = excluded.updated_at,
                    last_verified_at = excluded.last_verified_at
                """,
                (
                    profile.profile_id,
                    profile.name,
                    profile.role,
                    fernet.encrypt(embedding),
                    json.dumps(profile.permissions, ensure_ascii=False),
                    json.dumps(profile.quality, ensure_ascii=False),
                    int(profile.suspended),
                    int(profile.consent),
                    profile.pin_hash,
                    profile.created_at,
                    profile.updated_at,
                    profile.last_verified_at,
                ),
            )
            connection.commit()

    def list_profiles(self) -> list[dict[str, object]]:
        with self._lock:
            connection = self._require_connection()
            rows = connection.execute(
                """
                SELECT profile_id, name, role, permissions_json, quality_json,
                       suspended, consent, created_at, updated_at,
                       last_verified_at
                FROM voice_profiles
                ORDER BY created_at, name
                """
            ).fetchall()
            return [
                {
                    "profile_id": row[0],
                    "name": row[1],
                    "role": row[2],
                    "permissions": json.loads(row[3]),
                    "quality": json.loads(row[4]),
                    "suspended": bool(row[5]),
                    "consent": bool(row[6]),
                    "created_at": row[7],
                    "updated_at": row[8],
                    "last_verified_at": row[9],
                }
                for row in rows
            ]

    def get_profile(self, profile_id: str) -> BiometricProfile | None:
        with self._lock:
            connection = self._require_connection()
            fernet = self._require_fernet()
            row = connection.execute(
                """
                SELECT profile_id, name, role, embedding, permissions_json,
                       quality_json, suspended, consent, pin_hash, created_at,
                       updated_at, last_verified_at
                FROM voice_profiles
                WHERE profile_id = ?
                """,
                (profile_id,),
            ).fetchone()
            if row is None:
                return None
            embedding = tuple(
                float(value)
                for value in json.loads(fernet.decrypt(row[3]).decode("utf-8"))
            )
            return BiometricProfile(
                profile_id=row[0],
                name=row[1],
                role=row[2],
                embedding=embedding,
                permissions=json.loads(row[4]),
                quality=json.loads(row[5]),
                suspended=bool(row[6]),
                consent=bool(row[7]),
                pin_hash=row[8],
                created_at=row[9],
                updated_at=row[10],
                last_verified_at=row[11],
            )

    def delete_profile(self, profile_id: str) -> bool:
        with self._lock:
            connection = self._require_connection()
            cursor = connection.execute(
                "DELETE FROM voice_profiles WHERE profile_id = ?",
                (profile_id,),
            )
            connection.commit()
            return cursor.rowcount > 0

    def record_event(
        self,
        *,
        profile_id: str | None,
        event: str,
        reason: str,
    ) -> None:
        with self._lock:
            connection = self._require_connection()
            connection.execute(
                """
                INSERT INTO voice_security_events
                    (profile_id, event, reason, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    profile_id,
                    event,
                    reason,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            connection.commit()
