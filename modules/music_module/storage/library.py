"""Repositorio persistente de la biblioteca musical y los perfiles."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .settings import MusicBehaviorSettings

MUSIC_HISTORY_LIMIT = 5000
PLAYBACK_ORIGINS = ("manual", "playlist", "autoplay", "unknown")


@dataclass(frozen=True)
class PlaylistEntry:
    title: str
    source: str


@dataclass(frozen=True)
class MusicProfile:
    id: int
    name: str


@dataclass(frozen=True)
class MusicPreference:
    category: str
    value: str


@dataclass(frozen=True)
class MusicFavorite:
    title: str
    artist: str
    genre: str
    source: str


@dataclass(frozen=True)
class PlaybackHistoryEntry:
    title: str
    artist: str
    genre: str
    duration: float
    played_seconds: float
    outcome: str
    started_at: str
    track_key: str = ""
    finished_at: str = ""
    skip_accidental: bool = False
    forward_seek_count: int = 0
    backward_seek_count: int = 0
    playback_origin: str = "unknown"


@dataclass(frozen=True)
class MusicAudioFeatures:
    track_key: str
    tempo_bpm: float
    energy: float


@dataclass(frozen=True)
class MusicFeedbackEntry:
    track_key: str
    title: str
    artist: str
    genre: str
    response: str
    context: str
    created_at: str


@dataclass(frozen=True)
class MusicBlockEntry:
    entity_type: str
    value: str
    scope: str
    expires_at: str | None
    created_at: str
    phrase: str
    intensity: str


class MusicLibrary:
    """Guarda perfiles y datos musicales sin modificar listas externas."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path)
            if path is not None
            else Path.home() / ".thania" / "music_library.sqlite3"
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
                connection.execute("PRAGMA foreign_keys = OFF")
                connection.execute("PRAGMA journal_mode = WAL")
                self._create_profile_tables(connection)
                default_profile = self._ensure_default_profile(connection)
                self._migrate_playlists(connection, default_profile.id)
                self._create_data_tables(connection)
                self._ensure_active_profile(connection, default_profile.id)
                connection.commit()
                connection.execute("PRAGMA foreign_keys = ON")
            except Exception:
                connection.rollback()
                connection.close()
                raise
            self._connection = connection

    def list_profiles(self) -> list[MusicProfile]:
        with self._lock:
            rows = self._require_connection().execute(
                "SELECT id, name FROM music_profiles ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [
            MusicProfile(id=int(profile_id), name=str(name))
            for profile_id, name in rows
        ]

    def active_profile(self) -> MusicProfile:
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            row = connection.execute(
                "SELECT id, name FROM music_profiles WHERE id = ?",
                (profile_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError("El perfil musical activo ya no existe.")
        return MusicProfile(id=int(row[0]), name=str(row[1]))

    def cached_artist_genres(self, artist: str) -> str | None:
        normalized_artist = _normalize_music_value(artist)
        if not normalized_artist:
                raise ValueError("El artista no puede estar vacío.")
        with self._lock:
                row = self._require_connection().execute(
                    """
                    SELECT genres, cached_at
                    FROM music_artist_genre_cache
                    WHERE normalized_artist = ?
                    """,
                    (normalized_artist,),
                ).fetchone()
        if row is None:
                return None
        try:
                cached_at = datetime.fromisoformat(str(row[1]))
        except ValueError:
                return None
        if cached_at.tzinfo is None:
                cached_at = cached_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - cached_at > timedelta(days=180):
                return None
        return str(row[0])

    def save_cached_artist_genres(self, artist: str, genres: str) -> None:
        artist_value = _validate_text(artist, "El artista", 240)
        if not isinstance(genres, str) or len(genres) > 500:
                raise ValueError("Los géneros guardados no son válidos.")
        normalized_artist = _normalize_music_value(artist_value)
        with self._lock:
                connection = self._require_connection()
                try:
                    connection.execute(
                        """
                        INSERT INTO music_artist_genre_cache
                            (normalized_artist, genres, cached_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(normalized_artist) DO UPDATE SET
                            genres = excluded.genres,
                            cached_at = excluded.cached_at
                        """,
                        (
                            normalized_artist,
                            genres.strip(),
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise

    def load_behavior_settings(self) -> MusicBehaviorSettings:
        """Lee reglas musicales globales guardadas en la biblioteca local."""
        with self._lock:
            row = self._require_connection().execute(
                "SELECT value FROM music_settings WHERE key = 'behavior_settings'"
            ).fetchone()
        if row is None:
            return MusicBehaviorSettings()
        try:
            value = json.loads(str(row[0]))
        except json.JSONDecodeError as error:
            raise ValueError(
                "Las opciones musicales guardadas no contienen JSON válido."
            ) from error
        if not isinstance(value, dict):
            raise ValueError(
                "Las opciones musicales guardadas deben ser un objeto."
            )
        return MusicBehaviorSettings.from_mapping(value)

    def save_behavior_settings(
        self,
        settings: MusicBehaviorSettings,
    ) -> None:
        """Guarda reglas musicales globales de forma atómica."""
        if not isinstance(settings, MusicBehaviorSettings):
            raise TypeError("Se requieren opciones musicales validadas.")
        serialized = json.dumps(
            settings.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
        )
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute(
                    """
                    INSERT INTO music_settings (key, value)
                    VALUES ('behavior_settings', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (serialized,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def recommendations_enabled(self) -> bool:
        """Indica si el perfil activo permite recomendaciones musicales."""
        with self._lock:
            connection = self._require_connection()
            row = connection.execute(
                """
                SELECT recommendations_enabled
                FROM music_profile_settings
                WHERE profile_id = ?
                """,
                (self._active_profile_id(connection),),
            ).fetchone()
        return row is None or bool(row[0])

    def set_recommendations_enabled(self, enabled: bool) -> None:
        """Guarda el permiso de recomendaciones del perfil activo."""
        if not isinstance(enabled, bool):
            raise TypeError("enabled debe ser booleano.")
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                connection.execute(
                    """
                    INSERT INTO music_profile_settings
                        (profile_id, recommendations_enabled)
                    VALUES (?, ?)
                    ON CONFLICT(profile_id) DO UPDATE SET
                        recommendations_enabled = excluded.recommendations_enabled
                    """,
                    (profile_id, int(enabled)),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def create_profile(self, name: str) -> MusicProfile:
        profile_name = _validate_text(name, "El nombre del perfil", 80)
        with self._lock:
            connection = self._require_connection()
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO music_profiles (name, created_at)
                    VALUES (?, ?)
                    """,
                    (profile_name, datetime.now(timezone.utc).isoformat()),
                )
                connection.commit()
            except sqlite3.IntegrityError as error:
                connection.rollback()
                raise ValueError(
                    f"Ya existe un perfil llamado «{profile_name}»."
                ) from error
            except Exception:
                connection.rollback()
                raise
            profile_id = int(cursor.lastrowid)
        return MusicProfile(id=profile_id, name=profile_name)

    def select_profile(self, name: str) -> MusicProfile:
        profile_name = _validate_text(name, "El nombre del perfil", 80)
        with self._lock:
            connection = self._require_connection()
            row = connection.execute(
                """
                SELECT id, name
                FROM music_profiles
                WHERE name = ? COLLATE NOCASE
                """,
                (profile_name,),
            ).fetchone()
            if row is None:
                raise LookupError(f"No existe el perfil «{profile_name}».")
            profile = MusicProfile(id=int(row[0]), name=str(row[1]))
            try:
                connection.execute(
                    """
                    INSERT INTO music_settings (key, value)
                    VALUES ('active_profile_id', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (str(profile.id),),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return profile

    def delete_profile(self, name: str) -> MusicProfile:
        profile_name = _validate_text(name, "El nombre del perfil", 80)
        with self._lock:
            connection = self._require_connection()
            try:
                row = connection.execute(
                    """
                    SELECT id, name
                    FROM music_profiles
                    WHERE name = ? COLLATE NOCASE
                    """,
                    (profile_name,),
                ).fetchone()
                if row is None:
                    raise LookupError(
                        f"No existe el perfil «{profile_name}»."
                    )

                profile = MusicProfile(id=int(row[0]), name=str(row[1]))
                profile_count = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM music_profiles"
                    ).fetchone()[0]
                )
                if profile_count <= 1:
                    raise ValueError(
                        "No puedes eliminar el único perfil musical. "
                        "Crea otro perfil antes."
                    )

                if self._active_profile_id(connection) == profile.id:
                    fallback = connection.execute(
                        """
                        SELECT id FROM music_profiles
                        WHERE id != ?
                        ORDER BY
                            CASE WHEN name = 'Predeterminado' COLLATE NOCASE
                                THEN 0 ELSE 1 END,
                            name COLLATE NOCASE
                        LIMIT 1
                        """,
                        (profile.id,),
                    ).fetchone()
                    if fallback is None:
                        raise RuntimeError(
                            "No se encontró otro perfil para activar."
                        )
                    connection.execute(
                        """
                        UPDATE music_settings
                        SET value = ?
                        WHERE key = 'active_profile_id'
                        """,
                        (str(fallback[0]),),
                    )

                cursor = connection.execute(
                    "DELETE FROM music_profiles WHERE id = ?",
                    (profile.id,),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError(
                        f"No se pudo eliminar el perfil «{profile.name}»."
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return profile

    def set_preference(self, category: str, value: str) -> bool:
        normalized_category = _validate_category(category)
        preference = _validate_text(value, "La preferencia musical", 240)
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO music_preferences
                        (profile_id, category, value, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        profile_id,
                        normalized_category,
                        preference,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount == 1

    def list_preferences(self) -> list[MusicPreference]:
        with self._lock:
            rows = self._require_connection().execute(
                """
                SELECT category, value
                FROM music_preferences
                WHERE profile_id = ?
                ORDER BY category, value COLLATE NOCASE
                """,
                (self._active_profile_id(self._require_connection()),),
            ).fetchall()
        return [
            MusicPreference(category=str(category), value=str(value))
            for category, value in rows
        ]

    def remove_preference(self, category: str, value: str) -> bool:
        normalized_category = _validate_category(category)
        preference = _validate_text(value, "La preferencia musical", 240)
        with self._lock:
            connection = self._require_connection()
            try:
                cursor = connection.execute(
                    """
                    DELETE FROM music_preferences
                    WHERE profile_id = ? AND category = ? AND value = ? COLLATE NOCASE
                    """,
                    (
                        self._active_profile_id(connection),
                        normalized_category,
                        preference,
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount > 0

    def legacy_preferences_imported(self) -> bool:
        with self._lock:
            row = self._require_connection().execute(
                "SELECT value FROM music_settings WHERE key = ?",
                ("legacy_preferences_imported",),
            ).fetchone()
        return row is not None and row[0] == "1"

    def import_legacy_preferences(self, preferences: list[str]) -> bool:
        if not isinstance(preferences, list) or not all(
            isinstance(item, str) for item in preferences
        ):
            raise TypeError("Las preferencias antiguas deben ser una lista de texto.")
        with self._lock:
            connection = self._require_connection()
            if connection.execute(
                "SELECT 1 FROM music_settings WHERE key = ?",
                ("legacy_preferences_imported",),
            ).fetchone():
                return False
            default_profile = connection.execute(
                """
                SELECT id FROM music_profiles
                WHERE name = 'Predeterminado' COLLATE NOCASE
                """
            ).fetchone()
            if default_profile is None:
                raise RuntimeError("No existe el perfil musical predeterminado.")
            profile_id = int(default_profile[0])
            created_at = datetime.now(timezone.utc).isoformat()
            try:
                for item in preferences:
                    if item.strip():
                        connection.execute(
                            """
                            INSERT OR IGNORE INTO music_preferences
                                (profile_id, category, value, created_at)
                            VALUES (?, 'style', ?, ?)
                            """,
                            (
                                profile_id,
                                _validate_text(item, "La preferencia musical", 240),
                                created_at,
                            ),
                        )
                connection.execute(
                    """
                    INSERT INTO music_settings (key, value)
                    VALUES ('legacy_preferences_imported', '1')
                    """
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return True

    def add_favorites(
        self,
        entries: list[tuple[str, str, str, str, str]],
        *,
        profile_id: int | None = None,
    ) -> int:
        """Añade canciones a favoritos de un perfil sin duplicarlas."""
        if not entries:
            raise ValueError("No hay canciones para guardar como favoritas.")
        if profile_id is not None and (
            isinstance(profile_id, bool)
            or not isinstance(profile_id, int)
            or profile_id < 1
        ):
            raise ValueError("El perfil de destino no es válido.")
        normalized_entries = []
        added_at = datetime.now(timezone.utc).isoformat()
        for track_key, title, artist, genre, source in entries:
            if not all(
                isinstance(value, str)
                for value in (artist, genre, source)
            ):
                raise TypeError("Los metadatos de las canciones deben ser texto.")
            normalized_entries.append(
                (
                    _validate_text(
                        track_key,
                        "El identificador de la canción",
                        500,
                    ),
                    _validate_text(title, "El título de la canción", 1000),
                    artist.strip()[:500],
                    genre.strip()[:240],
                    source.strip()[:1000],
                    added_at,
                )
            )
        with self._lock:
            connection = self._require_connection()
            try:
                target_profile_id = (
                    profile_id
                    if profile_id is not None
                    else self._active_profile_id(connection)
                )
                if connection.execute(
                    "SELECT 1 FROM music_profiles WHERE id = ?",
                    (target_profile_id,),
                ).fetchone() is None:
                    raise ValueError("El perfil musical de destino no existe.")
                cursor = connection.executemany(
                    """
                    INSERT OR IGNORE INTO music_favorites
                        (profile_id, track_key, title, artist, genre, source, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (target_profile_id, *entry)
                        for entry in normalized_entries
                    ],
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount

    def toggle_favorite(
        self,
        *,
        track_key: str,
        title: str,
        artist: str = "",
        genre: str = "",
        source: str = "",
    ) -> bool:
        key = _validate_text(track_key, "El identificador de la canción", 500)
        track_title = _validate_text(title, "El título de la canción", 1000)
        track_artist = artist.strip()[:500] if artist else ""
        track_genre = genre.strip()[:240] if genre else ""
        track_source = source.strip()[:1000] if source else ""
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            existing = connection.execute(
                """
                SELECT id FROM music_favorites
                WHERE profile_id = ? AND track_key = ?
                """,
                (profile_id, key),
            ).fetchone()
            try:
                if existing is not None:
                    connection.execute(
                        "DELETE FROM music_favorites WHERE id = ?",
                        (existing[0],),
                    )
                    is_favorite = False
                else:
                    connection.execute(
                        """
                        INSERT INTO music_favorites
                            (profile_id, track_key, title, artist, genre, source, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            profile_id,
                            key,
                            track_title,
                            track_artist,
                            track_genre,
                            track_source,
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    is_favorite = True
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return is_favorite

    def is_favorite(self, track_key: str) -> bool:
        key = _validate_text(track_key, "El identificador de la canción", 500)
        with self._lock:
            connection = self._require_connection()
            return connection.execute(
                """
                SELECT 1 FROM music_favorites
                WHERE profile_id = ? AND track_key = ?
                """,
                (self._active_profile_id(connection), key),
            ).fetchone() is not None

    def list_favorites(
        self,
        *,
        profile_id: int | None = None,
    ) -> list[MusicFavorite]:
        if profile_id is not None and (
            isinstance(profile_id, bool)
            or not isinstance(profile_id, int)
            or profile_id < 1
        ):
            raise ValueError("El perfil de destino no es válido.")
        with self._lock:
            connection = self._require_connection()
            target_profile_id = (
                profile_id
                if profile_id is not None
                else self._active_profile_id(connection)
            )
            rows = connection.execute(
                """
                SELECT title, artist, genre, source
                FROM music_favorites
                WHERE profile_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (target_profile_id,),
            ).fetchall()
        return [
            MusicFavorite(
                title=str(title),
                artist=str(artist),
                genre=str(genre),
                source=str(source),
            )
            for title, artist, genre, source in rows
        ]

    def count_favorites_added(self, start: str, end: str) -> int:
        if not isinstance(start, str) or not isinstance(end, str) or start >= end:
            raise ValueError("El intervalo de favoritos no es válido.")
        with self._lock:
            connection = self._require_connection()
            return int(
                connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM music_favorites
                    WHERE profile_id = ? AND created_at >= ? AND created_at < ?
                    """,
                    (self._active_profile_id(connection), start, end),
                ).fetchone()[0]
            )

    def clear_history(self) -> int:
        """Borra historial y señales de audio del perfil activo, sin tocar favoritos."""
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                cursor = connection.execute(
                    "DELETE FROM music_history WHERE profile_id = ?",
                    (profile_id,),
                )
                connection.execute(
                    "DELETE FROM music_playback_seeks WHERE profile_id = ?",
                    (profile_id,),
                )
                connection.execute(
                    "DELETE FROM music_audio_features WHERE profile_id = ?",
                    (profile_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount

    def record_audio_features(
        self,
        *,
        profile_id: int,
        track_key: str,
        tempo_bpm: float,
        energy: float,
    ) -> bool:
        if isinstance(profile_id, bool) or not isinstance(profile_id, int) or profile_id < 1:
            raise ValueError("El perfil de destino no es válido.")
        key = _validate_text(track_key, "El identificador de la canción", 500)
        tempo = _validate_nonnegative_number(tempo_bpm, "El tempo")
        level = _validate_nonnegative_number(energy, "La energía")
        if not 30 <= tempo <= 300 or level > 1:
            raise ValueError("El tempo o la energía están fuera de rango.")
        with self._lock:
            connection = self._require_connection()
            try:
                has_history = connection.execute(
                    """
                    SELECT 1 FROM music_history
                    WHERE profile_id = ? AND track_key = ?
                    LIMIT 1
                    """,
                    (profile_id, key),
                ).fetchone()
                if has_history is None:
                    return False
                connection.execute(
                    """
                    INSERT INTO music_audio_features
                        (profile_id, track_key, tempo_bpm, energy, analyzed_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(profile_id, track_key) DO UPDATE SET
                        tempo_bpm = excluded.tempo_bpm,
                        energy = excluded.energy,
                        analyzed_at = excluded.analyzed_at
                    """,
                    (
                        profile_id,
                        key,
                        tempo,
                        level,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return True

    def list_audio_features(self) -> dict[str, MusicAudioFeatures]:
        with self._lock:
            connection = self._require_connection()
            rows = connection.execute(
                """
                SELECT track_key, tempo_bpm, energy
                FROM music_audio_features
                WHERE profile_id = ?
                """,
                (self._active_profile_id(connection),),
            ).fetchall()
        return {
            str(track_key): MusicAudioFeatures(
                track_key=str(track_key),
                tempo_bpm=float(tempo_bpm),
                energy=float(energy),
            )
            for track_key, tempo_bpm, energy in rows
        }

    def remove_favorite(self, query: str) -> str:
        requested = _validate_text(query, "La canción", 1000).casefold()
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            favorites = connection.execute(
                """
                SELECT id, track_key, title, artist, genre, source, created_at
                FROM music_favorites
                WHERE profile_id = ?
                ORDER BY id
                """,
                (profile_id,),
            ).fetchall()
            exact = [
                row
                for row in favorites
                if requested
                in (
                    str(row[2]).casefold(),
                    str(row[5]).casefold(),
                    f"{row[2]} — {row[3]}".casefold(),
                )
            ]
            matches = exact or [
                row
                for row in favorites
                if requested in str(row[2]).casefold()
                or requested in str(row[5]).casefold()
                or requested in f"{row[2]} — {row[3]}".casefold()
            ]
            if not matches:
                raise LookupError(f"No encontré «{query.strip()}» entre favoritos.")
            if len(matches) > 1:
                choices = ", ".join(str(row[2]) for row in matches[:5])
                raise ValueError(
                    f"Hay varias canciones favoritas coincidentes: {choices}. "
                    "Indica un título más específico."
                )
            (
                favorite_id,
                track_key,
                title,
                artist,
                genre,
                source,
                created_at,
            ) = matches[0]
            try:
                now = datetime.now(timezone.utc).isoformat()
                connection.execute(
                    """
                    INSERT INTO music_taste_adjustments
                        (profile_id, action, entity_type, normalized_value,
                         value, scope, expires_at, phrase, details_json, created_at)
                    VALUES (?, 'remove_favorite', 'song', ?, ?, 'favorite',
                            NULL, ?, ?, ?)
                    """,
                    (
                        profile_id,
                        _normalize_music_value(str(title)),
                        str(title),
                        query.strip(),
                        json.dumps(
                            {
                                "track_key": str(track_key),
                                "title": str(title),
                                "artist": str(artist),
                                "genre": str(genre),
                                "source": str(source),
                                "created_at": str(created_at),
                            }
                        ),
                        now,
                    ),
                )
                connection.execute(
                    "DELETE FROM music_favorites WHERE id = ?",
                    (favorite_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return str(title)

    def record_playback_event(
        self,
        *,
        event: str,
        track_key: str,
        title: str,
        playback_origin: str = "unknown",
        artist: str = "",
        genre: str = "",
        source: str = "",
        duration: float = 0,
        played_seconds: float = 0,
    ) -> None:
        if event not in ("started", "completed", "skipped", "stopped", "error"):
            raise ValueError(f"Evento de reproducción no válido: {event}.")
        key = _validate_text(track_key, "El identificador de la canción", 500)
        track_title = _validate_text(title, "El título de la canción", 1000)
        if playback_origin not in PLAYBACK_ORIGINS:
            raise ValueError(f"Origen de reproducción no válido: {playback_origin}.")
        track_artist = artist.strip()[:500] if artist else ""
        track_genre = genre.strip()[:240] if genre else ""
        track_source = source.strip()[:1000] if source else ""
        safe_duration = _validate_nonnegative_number(duration, "La duración")
        safe_played_seconds = _validate_nonnegative_number(
            played_seconds,
            "El tiempo reproducido",
        )
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                if event == "started":
                    connection.execute(
                        """
                        INSERT INTO music_history
                            (profile_id, track_key, title, artist, genre, source,
                             duration, played_seconds, outcome, started_at,
                             playback_origin)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'playing', ?, ?)
                        """,
                        (
                            profile_id,
                            key,
                            track_title,
                            track_artist,
                            track_genre,
                            track_source,
                            safe_duration,
                            datetime.now(timezone.utc).isoformat(),
                            playback_origin,
                        ),
                    )
                else:
                    cursor = connection.execute(
                        """
                        UPDATE music_history
                        SET outcome = ?, played_seconds = ?, finished_at = ?
                        WHERE id = (
                            SELECT id FROM music_history
                            WHERE profile_id = ? AND track_key = ? AND outcome = 'playing'
                            ORDER BY id DESC LIMIT 1
                        )
                        """,
                        (
                            event,
                            safe_played_seconds,
                            datetime.now(timezone.utc).isoformat(),
                            profile_id,
                            key,
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise RuntimeError(
                            f"No hay una reproducción activa que registrar como {event}."
                        )
                connection.execute(
                    """
                    DELETE FROM music_history
                    WHERE profile_id = ?
                      AND id NOT IN (
                          SELECT id
                          FROM music_history
                          WHERE profile_id = ?
                          ORDER BY id DESC
                          LIMIT ?
                      )
                    """,
                    (profile_id, profile_id, MUSIC_HISTORY_LIMIT),
                )
                connection.execute(
                    """
                    DELETE FROM music_playback_seeks
                    WHERE profile_id = ?
                      AND NOT EXISTS (
                          SELECT 1
                          FROM music_history
                          WHERE profile_id = ?
                            AND id = music_playback_seeks.playback_id
                      )
                    """,
                    (profile_id, profile_id),
                )
                connection.execute(
                    """
                    DELETE FROM music_audio_features
                    WHERE profile_id = ?
                      AND NOT EXISTS (
                          SELECT 1
                          FROM music_history
                          WHERE profile_id = ?
                            AND track_key = music_audio_features.track_key
                      )
                    """,
                    (profile_id, profile_id),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def record_seek_event(
        self,
        *,
        track_key: str,
        from_seconds: float,
        to_seconds: float,
    ) -> None:
        key = _validate_text(track_key, "El identificador de la canción", 500)
        safe_from = _validate_nonnegative_number(from_seconds, "La posición inicial")
        safe_to = _validate_nonnegative_number(to_seconds, "La posición final")
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                active = connection.execute(
                    """
                    SELECT id
                    FROM music_history
                    WHERE profile_id = ? AND track_key = ? AND outcome = 'playing'
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (profile_id, key),
                ).fetchone()
                if active is None:
                    raise RuntimeError(
                        "No hay una reproducción activa para registrar el adelanto."
                    )
                connection.execute(
                    """
                    INSERT INTO music_playback_seeks
                        (profile_id, playback_id, track_key, from_seconds,
                         to_seconds, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        profile_id,
                        int(active[0]),
                        key,
                        safe_from,
                        safe_to,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def mark_latest_skip_accidental(self, track_key: str) -> bool:
        key = _validate_text(track_key, "El identificador de la canción", 500)
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                cursor = connection.execute(
                    """
                    UPDATE music_history
                    SET skip_accidental = 1
                    WHERE id = (
                        SELECT id
                        FROM music_history
                        WHERE profile_id = ?
                          AND track_key = ?
                          AND outcome = 'skipped'
                          AND skip_accidental = 0
                        ORDER BY id DESC
                        LIMIT 1
                    )
                    """,
                    (profile_id, key),
                )
                if cursor.rowcount == 1:
                    connection.execute(
                        """
                        DELETE FROM music_feedback
                        WHERE id = (
                            SELECT id
                            FROM music_feedback
                            WHERE profile_id = ?
                              AND track_key = ?
                              AND response = 'skip'
                            ORDER BY id DESC
                            LIMIT 1
                        )
                        """,
                        (profile_id, key),
                    )
                connection.commit()
                return cursor.rowcount == 1
            except Exception:
                connection.rollback()
                raise

    def list_history(self, limit: int = 20) -> list[PlaybackHistoryEntry]:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= MUSIC_HISTORY_LIMIT
        ):
            raise ValueError(
                f"El límite del historial debe estar entre 1 y {MUSIC_HISTORY_LIMIT}."
            )
        with self._lock:
            connection = self._require_connection()
            rows = connection.execute(
                """
                SELECT h.title, h.artist, h.genre, h.duration, h.played_seconds,
                       h.outcome, h.started_at, h.track_key, h.finished_at,
                       h.skip_accidental,
                       h.playback_origin,
                       (
                           SELECT COUNT(*)
                           FROM music_playback_seeks s
                           WHERE s.profile_id = h.profile_id
                             AND s.playback_id = h.id
                             AND s.to_seconds > s.from_seconds
                       ),
                       (
                           SELECT COUNT(*)
                           FROM music_playback_seeks s
                           WHERE s.profile_id = h.profile_id
                             AND s.playback_id = h.id
                             AND s.to_seconds < s.from_seconds
                       )
                FROM music_history h
                WHERE h.profile_id = ?
                ORDER BY h.id DESC
                LIMIT ?
                """,
                (self._active_profile_id(connection), limit),
            ).fetchall()
        return [
            PlaybackHistoryEntry(
                title=str(title),
                artist=str(artist),
                genre=str(genre),
                duration=float(duration),
                played_seconds=float(played_seconds),
                outcome=str(outcome),
                started_at=str(started_at),
                track_key=str(track_key),
                finished_at=str(finished_at or ""),
                skip_accidental=bool(skip_accidental),
                forward_seek_count=int(forward_seek_count),
                backward_seek_count=int(backward_seek_count),
                playback_origin=str(playback_origin),
            )
            for (
                title,
                artist,
                genre,
                duration,
                played_seconds,
                outcome,
                started_at,
                track_key,
                finished_at,
                skip_accidental,
                playback_origin,
                forward_seek_count,
                backward_seek_count,
            )
            in rows
        ]

    def recent_track_keys(self, limit: int = 200) -> set[str]:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= MUSIC_HISTORY_LIMIT
        ):
            raise ValueError(
                f"El límite de pistas recientes debe estar entre 1 y "
                f"{MUSIC_HISTORY_LIMIT}."
            )
        with self._lock:
            connection = self._require_connection()
            rows = connection.execute(
                """
                SELECT track_key
                FROM music_history
                WHERE profile_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (self._active_profile_id(connection), limit),
            ).fetchall()
        return {str(row[0]) for row in rows}

    def recent_track_signatures(self, limit: int = 200) -> set[str]:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= MUSIC_HISTORY_LIMIT
        ):
            raise ValueError(
                f"El límite de pistas recientes debe estar entre 1 y "
                f"{MUSIC_HISTORY_LIMIT}."
            )
        with self._lock:
            connection = self._require_connection()
            rows = connection.execute(
                """
                SELECT title, artist
                FROM music_history
                WHERE profile_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (self._active_profile_id(connection), limit),
            ).fetchall()
        return {
            music_track_signature(str(title), str(artist))
            for title, artist in rows
        }

    def record_feedback(
        self,
        *,
        track_key: str,
        title: str,
        artist: str = "",
        genre: str = "",
        response: str,
        context: str = "",
    ) -> int:
        """Guarda likes, dislikes, skips y silencios en el perfil activo."""
        valid_responses = {
            "like",
            "like_strong",
            "dislike",
            "neutral",
            "skip",
            "no_response",
        }
        if response not in valid_responses:
            raise ValueError("La respuesta de feedback musical no es válida.")
        if not all(
            isinstance(value, str)
            for value in (artist, genre, context)
        ):
            raise TypeError("Artista, género y contexto deben ser texto.")
        key = _validate_text(track_key, "El identificador de la canción", 500)
        track_title = _validate_text(title, "El título de la canción", 1000)
        track_artist = artist.strip()[:500] if artist else ""
        track_genre = genre.strip()[:240] if genre else ""
        feedback_context = context.strip()[:500] if context else ""
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._lock:
            connection = self._require_connection()
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO music_feedback
                        (profile_id, track_key, title, artist, genre,
                         response, context, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        self._active_profile_id(connection),
                        key,
                        track_title,
                        track_artist,
                        track_genre,
                        response,
                        feedback_context,
                        timestamp,
                    ),
                )
                connection.commit()
                return int(cursor.lastrowid)
            except Exception:
                connection.rollback()
                raise

    def list_feedback(self, limit: int = 100) -> list[MusicFeedbackEntry]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("El límite de feedback debe estar entre 1 y 1000.")
        with self._lock:
            rows = self._require_connection().execute(
                """
                SELECT track_key, title, artist, genre, response, context, created_at
                FROM music_feedback
                WHERE profile_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (self._active_profile_id(self._require_connection()), limit),
            ).fetchall()
        return [
            MusicFeedbackEntry(
                track_key=str(track_key),
                title=str(title),
                artist=str(artist),
                genre=str(genre),
                response=str(response),
                context=str(context),
                created_at=str(created_at),
            )
            for track_key, title, artist, genre, response, context, created_at in rows
        ]

    def add_music_block(
        self,
        *,
        entity_type: str,
        value: str,
        scope: str,
        duration_hours: int | None,
        phrase: str,
        intensity: str,
    ) -> MusicBlockEntry:
        if entity_type not in ("song", "artist", "genre"):
            raise ValueError("El tipo bloqueado debe ser canción, artista o género.")
        if scope not in ("session", "temporary", "permanent"):
            raise ValueError("El alcance del bloqueo no es válido.")
        if intensity not in ("soft", "medium", "strong"):
            raise ValueError("La intensidad del bloqueo no es válida.")
        if not isinstance(phrase, str):
            raise TypeError("La frase original debe ser texto.")
        normalized_value = _normalize_music_value(
            _validate_text(value, "El objetivo musical", 500)
        )
        now = datetime.now(timezone.utc)
        expires_at = None
        if scope == "temporary":
            if (
                isinstance(duration_hours, bool)
                or not isinstance(duration_hours, int)
                or duration_hours < 1
            ):
                raise ValueError("La duración temporal debe ser positiva.")
            expires_at = (
                now + timedelta(hours=duration_hours)
            ).isoformat()
        created_at = now.isoformat()
        connection = self._require_connection()
        with self._lock:
            profile_id = self._active_profile_id(connection)
            try:
                previous = connection.execute(
                    """
                    SELECT value, scope, expires_at, created_at, phrase, intensity
                    FROM music_blocks
                    WHERE profile_id = ? AND entity_type = ? AND normalized_value = ?
                    """,
                    (profile_id, entity_type, normalized_value),
                ).fetchone()
                previous_json = (
                    json.dumps(previous)
                    if previous is not None
                    else None
                )
                connection.execute(
                    """
                    INSERT INTO music_blocks
                        (profile_id, entity_type, normalized_value, value,
                         scope, expires_at, created_at, phrase, intensity)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(profile_id, entity_type, normalized_value)
                    DO UPDATE SET value = excluded.value, scope = excluded.scope,
                        expires_at = excluded.expires_at,
                        created_at = excluded.created_at,
                        phrase = excluded.phrase, intensity = excluded.intensity
                    """,
                    (
                        profile_id,
                        entity_type,
                        normalized_value,
                        value.strip(),
                        scope,
                        expires_at,
                        created_at,
                        phrase.strip(),
                        intensity,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO music_taste_adjustments
                        (profile_id, action, entity_type, normalized_value,
                         value, scope, expires_at, phrase, details_json, created_at)
                    VALUES (?, 'block', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        profile_id,
                        entity_type,
                        normalized_value,
                        value.strip(),
                        scope,
                        expires_at,
                        phrase.strip(),
                        previous_json,
                        created_at,
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return MusicBlockEntry(
            entity_type=entity_type,
            value=value.strip(),
            scope=scope,
            expires_at=expires_at,
            created_at=created_at,
            phrase=phrase.strip(),
            intensity=intensity,
        )

    def remove_music_block(
        self,
        *,
        entity_type: str,
        value: str,
        phrase: str,
    ) -> bool:
        if entity_type not in ("song", "artist", "genre"):
            raise ValueError("El tipo bloqueado debe ser canción, artista o género.")
        normalized_value = _normalize_music_value(
            _validate_text(value, "El objetivo musical", 500)
        )
        connection = self._require_connection()
        with self._lock:
            profile_id = self._active_profile_id(connection)
            try:
                row = connection.execute(
                    """
                    SELECT value, scope, expires_at, created_at, phrase, intensity
                    FROM music_blocks
                    WHERE profile_id = ? AND entity_type = ? AND normalized_value = ?
                    """,
                    (profile_id, entity_type, normalized_value),
                ).fetchone()
                if row is None:
                    return False
                now = datetime.now(timezone.utc).isoformat()
                connection.execute(
                    """
                    DELETE FROM music_blocks
                    WHERE profile_id = ? AND entity_type = ? AND normalized_value = ?
                    """,
                    (profile_id, entity_type, normalized_value),
                )
                connection.execute(
                    """
                    INSERT INTO music_taste_adjustments
                        (profile_id, action, entity_type, normalized_value,
                         value, scope, expires_at, phrase, details_json, created_at)
                    VALUES (?, 'unblock', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        profile_id,
                        entity_type,
                        normalized_value,
                        row[0],
                        row[1],
                        row[2],
                        phrase.strip(),
                        json.dumps(row),
                        now,
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return True

    def list_music_blocks(self) -> list[MusicBlockEntry]:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                connection.execute(
                    """
                    DELETE FROM music_blocks
                    WHERE profile_id = ? AND expires_at IS NOT NULL
                        AND expires_at <= ?
                    """,
                    (profile_id, now),
                )
                rows = connection.execute(
                    """
                    SELECT entity_type, value, scope, expires_at, created_at,
                           phrase, intensity
                    FROM music_blocks
                    WHERE profile_id = ?
                    ORDER BY created_at DESC
                    """,
                    (profile_id,),
                ).fetchall()
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return [
            MusicBlockEntry(
                entity_type=str(row[0]),
                value=str(row[1]),
                scope=str(row[2]),
                expires_at=str(row[3]) if row[3] is not None else None,
                created_at=str(row[4]),
                phrase=str(row[5]),
                intensity=str(row[6]),
            )
            for row in rows
        ]

    def matching_music_block(
        self,
        *,
        title: str,
        artist: str,
        genre: str,
    ) -> MusicBlockEntry | None:
        normalized_title = _normalize_music_value(title)
        normalized_artist = _normalize_music_value(artist)
        normalized_genre = _normalize_music_value(genre)
        for block in self.list_music_blocks():
            target = _normalize_music_block_target(
                block.entity_type,
                block.value,
            )
            if block.entity_type == "song" and target == normalized_title:
                return block
            if block.entity_type == "artist":
                artist_credit = next(
                    (
                        normalized_title.split(separator, 1)[0]
                        for separator in (" - ", " – ", " — ", ": ")
                        if separator in normalized_title
                    ),
                    "",
                )
                if (
                    _contains_music_phrase(normalized_artist, target)
                    or _contains_music_phrase(artist_credit, target)
                    or _contains_music_phrase(
                        normalized_title,
                        f"by {target}",
                    )
                ):
                    return block
            if block.entity_type == "genre" and _contains_music_phrase(
                normalized_genre,
                target,
            ):
                return block
        return None

    def matching_music_query(self, query: str) -> MusicBlockEntry | None:
        normalized_query = _normalize_music_value(query)
        if not normalized_query:
            return None
        for block in self.list_music_blocks():
            target = _normalize_music_block_target(
                block.entity_type,
                block.value,
            )
            if target and _contains_music_phrase(normalized_query, target):
                return block
        return None

    def clear_session_music_blocks(self) -> int:
        with self._lock:
            connection = self._require_connection()
            try:
                cursor = connection.execute(
                    """
                    DELETE FROM music_blocks
                    WHERE profile_id = ? AND scope = 'session'
                    """,
                    (self._active_profile_id(connection),),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount

    def record_taste_adjustment(
        self,
        *,
        action: str,
        entity_type: str,
        value: str,
        scope: str,
        phrase: str,
        details: object,
    ) -> None:
        if action not in ("remove_queue",):
            raise ValueError("El tipo de ajuste musical no es válido.")
        if entity_type not in ("song", "artist", "genre"):
            raise ValueError("El tipo de objetivo musical no es válido.")
        normalized_value = _normalize_music_value(
            _validate_text(value, "El objetivo musical", 500)
        )
        if not isinstance(phrase, str) or not phrase.strip():
            raise ValueError("La frase original no puede estar vacía.")
        details_json = json.dumps(details)
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute(
                    """
                    INSERT INTO music_taste_adjustments
                        (profile_id, action, entity_type, normalized_value,
                         value, scope, expires_at, phrase, details_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
                    """,
                    (
                        self._active_profile_id(connection),
                        action,
                        entity_type,
                        normalized_value,
                        value.strip(),
                        scope,
                        phrase.strip(),
                        details_json,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def attach_block_removed_tracks(
        self,
        *,
        entity_type: str,
        value: str,
        tracks: list[Mapping[str, object]],
        feedback_ids: list[int] | None = None,
    ) -> None:
        normalized_value = _normalize_music_value(value)
        with self._lock:
            connection = self._require_connection()
            try:
                row = connection.execute(
                    """
                    SELECT id, details_json
                    FROM music_taste_adjustments
                    WHERE profile_id = ? AND action = 'block'
                        AND entity_type = ? AND normalized_value = ?
                        AND undone_at IS NULL
                    ORDER BY id DESC LIMIT 1
                    """,
                    (
                        self._active_profile_id(connection),
                        entity_type,
                        normalized_value,
                    ),
                ).fetchone()
                if row is None:
                    raise RuntimeError("No encontré el bloqueo que se acaba de guardar.")
                previous = json.loads(row[1]) if row[1] is not None else None
                details = (
                    previous
                    if isinstance(previous, dict)
                    else {"previous": previous}
                )
                details["removed_tracks"] = [dict(track) for track in tracks]
                details["feedback_ids"] = list(feedback_ids or [])
                connection.execute(
                    """
                    UPDATE music_taste_adjustments
                    SET details_json = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(details, ensure_ascii=False),
                        row[0],
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def undo_last_taste_adjustment(self) -> dict[str, object] | None:
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            try:
                row = connection.execute(
                    """
                    SELECT id, action, entity_type, normalized_value, value,
                           details_json
                    FROM music_taste_adjustments
                    WHERE profile_id = ? AND undone_at IS NULL
                    ORDER BY id DESC LIMIT 1
                    """,
                    (profile_id,),
                ).fetchone()
                if row is None:
                    return None
                adjustment_id, action, entity_type, normalized_value, value, details = row
                adjustment_details = (
                    json.loads(details) if details is not None else None
                )
                if action == "block":
                    block_details = adjustment_details
                    if isinstance(block_details, dict):
                        previous = block_details.get("previous")
                        feedback_ids = block_details.get("feedback_ids", [])
                    else:
                        previous = block_details
                        feedback_ids = []
                    if isinstance(feedback_ids, list):
                        for feedback_id in feedback_ids:
                            if isinstance(feedback_id, int) and not isinstance(
                                feedback_id, bool
                            ):
                                connection.execute(
                                    "DELETE FROM music_feedback WHERE id = ? AND profile_id = ?",
                                    (feedback_id, profile_id),
                                )
                    connection.execute(
                        """
                        DELETE FROM music_blocks
                        WHERE profile_id = ? AND entity_type = ? AND normalized_value = ?
                        """,
                        (profile_id, entity_type, normalized_value),
                    )
                    if previous is not None:
                        connection.execute(
                            """
                            INSERT INTO music_blocks
                                (profile_id, entity_type, normalized_value, value,
                                 scope, expires_at, created_at, phrase, intensity)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (profile_id, entity_type, normalized_value, *previous),
                        )
                elif action == "unblock" and details is not None:
                    previous = json.loads(details)
                    connection.execute(
                        """
                        INSERT INTO music_blocks
                            (profile_id, entity_type, normalized_value, value,
                             scope, expires_at, created_at, phrase, intensity)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (profile_id, entity_type, normalized_value, *previous),
                    )
                elif action == "remove_favorite" and details is not None:
                    favorite = json.loads(details)
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO music_favorites
                            (profile_id, track_key, title, artist, genre,
                             source, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            profile_id,
                            favorite["track_key"],
                            favorite["title"],
                            favorite["artist"],
                            favorite["genre"],
                            favorite["source"],
                            favorite["created_at"],
                        ),
                    )
                elif action == "remove_queue":
                    if isinstance(adjustment_details, dict):
                        feedback_ids = adjustment_details.get("feedback_ids", [])
                        if isinstance(feedback_ids, list):
                            for feedback_id in feedback_ids:
                                if isinstance(feedback_id, int) and not isinstance(
                                    feedback_id, bool
                                ):
                                    connection.execute(
                                        "DELETE FROM music_feedback WHERE id = ? AND profile_id = ?",
                                        (feedback_id, profile_id),
                                    )
                else:
                    return None
                now = datetime.now(timezone.utc).isoformat()
                connection.execute(
                    "UPDATE music_taste_adjustments SET undone_at = ? WHERE id = ?",
                    (now, adjustment_id),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        result: dict[str, object] = {
            "action": str(action),
            "entity_type": str(entity_type),
            "value": str(value),
        }
        if details is not None:
            result["details"] = (
                block_details
                if action == "block"
                else adjustment_details
            )
        return result

    def disliked_track_keys(self, limit: int = 200) -> set[str]:
        """Devuelve canciones explícitamente rechazadas recientemente."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("El límite de rechazos debe estar entre 1 y 1000.")
        with self._lock:
            rows = self._require_connection().execute(
                """
                SELECT track_key
                FROM music_feedback
                WHERE profile_id = ? AND response = 'dislike'
                ORDER BY id DESC
                LIMIT ?
                """,
                (self._active_profile_id(self._require_connection()), limit),
            ).fetchall()
        return {str(row[0]) for row in rows}

    def save_playback_session(
        self,
        snapshot: Mapping[str, object],
    ) -> None:
        """Persiste el estado reproducible del perfil activo."""
        if not isinstance(snapshot, Mapping):
            raise TypeError("El estado de sesión musical debe ser un objeto.")
        serialized = json.dumps(
            dict(snapshot),
            ensure_ascii=False,
            sort_keys=True,
        )
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute(
                    """
                    INSERT INTO music_playback_sessions
                        (profile_id, payload, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(profile_id) DO UPDATE SET
                        payload = excluded.payload,
                        updated_at = excluded.updated_at
                    """,
                    (
                        self._active_profile_id(connection),
                        serialized,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def load_playback_session(self) -> dict[str, object] | None:
        """Carga la sesión persistida para el perfil musical activo."""
        with self._lock:
            connection = self._require_connection()
            row = connection.execute(
                """
                SELECT payload
                FROM music_playback_sessions
                WHERE profile_id = ?
                """,
                (self._active_profile_id(connection),),
            ).fetchone()
        if row is None:
            return None
        try:
            value = json.loads(str(row[0]))
        except json.JSONDecodeError as error:
            raise ValueError(
                "La sesión musical guardada no contiene JSON válido."
            ) from error
        if not isinstance(value, dict):
            raise ValueError("La sesión musical guardada debe ser un objeto.")
        return value

    def clear_playback_session(self) -> None:
        """Elimina la sesión persistida del perfil activo."""
        with self._lock:
            connection = self._require_connection()
            connection.execute(
                "DELETE FROM music_playback_sessions WHERE profile_id = ?",
                (self._active_profile_id(connection),),
            )
            connection.commit()

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def create_playlist(self, name: str) -> None:
        normalized = _validate_text(name, "El nombre de la playlist", 80)
        with self._lock:
            connection = self._require_connection()
            try:
                connection.execute(
                    """
                    INSERT INTO music_playlists (profile_id, name, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (
                        self._active_profile_id(connection),
                        normalized,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as error:
                raise ValueError(
                    f"Ya existe una playlist llamada «{normalized}»."
                ) from error
            except Exception:
                connection.rollback()
                raise

    def delete_playlist(self, name: str) -> int:
        """Elimina una playlist del perfil activo y devuelve sus canciones."""
        playlist_name = _validate_text(name, "El nombre de la playlist", 80)
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            playlist_row = self._find_playlist(
                connection,
                profile_id,
                playlist_name,
            )
            if playlist_row is None:
                raise LookupError(f"No existe la playlist «{playlist_name}».")
            try:
                track_count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM music_playlist_entries
                    WHERE playlist_id = ?
                    """,
                    (playlist_row[0],),
                ).fetchone()[0]
                connection.execute(
                    """
                    DELETE FROM music_playlists
                    WHERE id = ? AND profile_id = ?
                    """,
                    (playlist_row[0], profile_id),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return int(track_count)

    def rename_playlist(self, name: str, new_name: str) -> int:
        """Cambia el nombre de una playlist y conserva sus canciones."""
        playlist_name = _validate_text(name, "El nombre de la playlist", 80)
        normalized_new_name = _validate_text(
            new_name,
            "El nuevo nombre de la playlist",
            80,
        )
        with self._lock:
            connection = self._require_connection()
            profile_id = self._active_profile_id(connection)
            playlist_row = self._find_playlist(
                connection,
                profile_id,
                playlist_name,
            )
            if playlist_row is None:
                raise LookupError(f"No existe la playlist «{playlist_name}».")
            try:
                track_count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM music_playlist_entries
                    WHERE playlist_id = ?
                    """,
                    (playlist_row[0],),
                ).fetchone()[0]
                connection.execute(
                    """
                    UPDATE music_playlists
                    SET name = ?
                    WHERE id = ? AND profile_id = ?
                    """,
                    (normalized_new_name, playlist_row[0], profile_id),
                )
                connection.commit()
            except sqlite3.IntegrityError as error:
                connection.rollback()
                raise ValueError(
                    f"Ya existe una playlist llamada «{normalized_new_name}»."
                ) from error
            except Exception:
                connection.rollback()
                raise
        return int(track_count)

    def import_playlist(
        self,
        name: str,
        entries: list[tuple[str, str]],
    ) -> int:
        playlist_name = _validate_text(name, "El nombre de la playlist", 80)
        if not entries:
            raise ValueError("No hay canciones para importar.")
        normalized_entries = [
            (
                _validate_text(title, "La canción", 1000),
                _validate_text(source, "La búsqueda de música", 1000),
            )
            for title, source in entries
        ]
        with self._lock:
            connection = self._require_connection()
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO music_playlists (profile_id, name, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (
                        self._active_profile_id(connection),
                        playlist_name,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                playlist_id = cursor.lastrowid
                if playlist_id is None:
                    raise RuntimeError("No se pudo crear la playlist importada.")
                added_at = datetime.now(timezone.utc).isoformat()
                connection.executemany(
                    """
                    INSERT INTO music_playlist_entries
                        (playlist_id, title, source, added_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    [
                        (playlist_id, title, source, added_at)
                        for title, source in normalized_entries
                    ],
                )
                connection.commit()
            except sqlite3.IntegrityError as error:
                connection.rollback()
                raise ValueError(
                    f"Ya existe una playlist llamada «{playlist_name}»."
                ) from error
            except Exception:
                connection.rollback()
                raise
        return len(normalized_entries)

    def list_playlists(self) -> list[tuple[str, int]]:
        with self._lock:
            rows = self._require_connection().execute(
                """
                SELECT p.name, COUNT(e.id) AS track_count
                FROM music_playlists AS p
                LEFT JOIN music_playlist_entries AS e
                    ON e.playlist_id = p.id
                WHERE p.profile_id = ?
                GROUP BY p.id
                ORDER BY p.name COLLATE NOCASE
                """,
                (self._active_profile_id(self._require_connection()),),
            ).fetchall()
        return [(str(name), int(count)) for name, count in rows]

    def add_entry(self, playlist: str, source: str, title: str | None = None) -> None:
        playlist_name = _validate_text(playlist, "El nombre de la playlist", 80)
        track_source = _validate_text(source, "La búsqueda de música", 1000)
        track_title = _validate_text(title or track_source, "La canción", 1000)
        with self._lock:
            connection = self._require_connection()
            playlist_row = self._find_playlist(
                connection,
                self._active_profile_id(connection),
                playlist_name,
            )
            if playlist_row is None:
                raise LookupError(f"No existe la playlist «{playlist_name}».")
            try:
                connection.execute(
                    """
                    INSERT INTO music_playlist_entries
                        (playlist_id, title, source, added_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        playlist_row[0],
                        track_title,
                        track_source,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def remove_entry(self, playlist: str, query: str) -> str:
        playlist_name = _validate_text(playlist, "El nombre de la playlist", 80)
        requested = _validate_text(query, "La canción", 1000).casefold()
        with self._lock:
            connection = self._require_connection()
            playlist_row = self._find_playlist(
                connection,
                self._active_profile_id(connection),
                playlist_name,
            )
            if playlist_row is None:
                raise LookupError(f"No existe la playlist «{playlist_name}».")
            entries = connection.execute(
                """
                SELECT id, title, source
                FROM music_playlist_entries
                WHERE playlist_id = ?
                ORDER BY id
                """,
                (playlist_row[0],),
            ).fetchall()
            exact = [
                row
                for row in entries
                if requested in (str(row[1]).casefold(), str(row[2]).casefold())
            ]
            matches = exact or [
                row
                for row in entries
                if requested in str(row[1]).casefold()
                or requested in str(row[2]).casefold()
            ]
            if not matches:
                raise LookupError(
                    f"No encontré «{query.strip()}» en «{playlist_name}»."
                )
            if len(matches) > 1:
                choices = ", ".join(str(row[1]) for row in matches[:5])
                raise ValueError(
                    f"Hay varias coincidencias en «{playlist_name}»: {choices}. "
                    "Indica un título más específico."
                )
            entry_id, title = matches[0][0], matches[0][1]
            try:
                connection.execute(
                    "DELETE FROM music_playlist_entries WHERE id = ?",
                    (entry_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return str(title)

    def get_entries(self, playlist: str) -> list[PlaylistEntry]:
        playlist_name = _validate_text(playlist, "El nombre de la playlist", 80)
        with self._lock:
            connection = self._require_connection()
            playlist_row = self._find_playlist(
                connection,
                self._active_profile_id(connection),
                playlist_name,
            )
            if playlist_row is None:
                raise LookupError(f"No existe la playlist «{playlist_name}».")
            rows = connection.execute(
                """
                SELECT title, source
                FROM music_playlist_entries
                WHERE playlist_id = ?
                ORDER BY id
                """,
                (playlist_row[0],),
            ).fetchall()
        return [
            PlaylistEntry(title=str(title), source=str(source))
            for title, source in rows
        ]

    @staticmethod
    def _find_playlist(
        connection: sqlite3.Connection,
        profile_id: int,
        name: str,
    ) -> tuple[int] | None:
        row = connection.execute(
            """
            SELECT id FROM music_playlists
            WHERE profile_id = ? AND name = ? COLLATE NOCASE
            """,
            (profile_id, name),
        ).fetchone()
        return (int(row[0]),) if row is not None else None

    @staticmethod
    def _create_profile_tables(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

    @staticmethod
    def _ensure_default_profile(connection: sqlite3.Connection) -> MusicProfile:
        connection.execute(
            """
            INSERT OR IGNORE INTO music_profiles (name, created_at)
            VALUES ('Predeterminado', ?)
            """,
            (datetime.now(timezone.utc).isoformat(),),
        )
        row = connection.execute(
            """
            SELECT id, name FROM music_profiles
            WHERE name = 'Predeterminado' COLLATE NOCASE
            """
        ).fetchone()
        if row is None:
            raise RuntimeError("No se pudo crear el perfil musical predeterminado.")
        return MusicProfile(id=int(row[0]), name=str(row[1]))

    @staticmethod
    def _create_playlist_tables(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_playlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                name TEXT NOT NULL COLLATE NOCASE,
                created_at TEXT NOT NULL,
                UNIQUE(profile_id, name)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_playlist_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                playlist_id INTEGER NOT NULL
                    REFERENCES music_playlists(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                added_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_music_playlist_entries_playlist
            ON music_playlist_entries(playlist_id, id)
            """
        )

    @classmethod
    def _migrate_playlists(
        cls,
        connection: sqlite3.Connection,
        default_profile_id: int,
    ) -> None:
        table_exists = connection.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'music_playlists'
            """
        ).fetchone()
        if table_exists is None:
            cls._create_playlist_tables(connection)
            return

        columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(music_playlists)")
        }
        if "profile_id" in columns:
            cls._create_playlist_tables(connection)
            return

        connection.commit()
        entries_exist = connection.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'music_playlist_entries'
            """
        ).fetchone()
        try:
            connection.execute("BEGIN")
            if entries_exist is not None:
                connection.execute(
                    """
                    ALTER TABLE music_playlist_entries
                    RENAME TO music_playlist_entries_legacy
                    """
                )
            connection.execute(
                "ALTER TABLE music_playlists RENAME TO music_playlists_legacy"
            )
            cls._create_playlist_tables(connection)
            connection.execute(
                """
                INSERT INTO music_playlists (id, profile_id, name, created_at)
                SELECT id, ?, name, created_at FROM music_playlists_legacy
                """,
                (default_profile_id,),
            )
            if entries_exist is not None:
                connection.execute(
                    """
                    INSERT INTO music_playlist_entries
                        (id, playlist_id, title, source, added_at)
                    SELECT id, playlist_id, title, source, added_at
                    FROM music_playlist_entries_legacy
                    """
                )
                connection.execute("DROP TABLE music_playlist_entries_legacy")
            connection.execute("DROP TABLE music_playlists_legacy")
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_music_playlist_entries_playlist
                ON music_playlist_entries(playlist_id, id)
                """
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    @staticmethod
    def _create_data_tables(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_profile_settings (
                profile_id INTEGER PRIMARY KEY
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                recommendations_enabled INTEGER NOT NULL CHECK (
                    recommendations_enabled IN (0, 1)
                )
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                category TEXT NOT NULL,
                value TEXT NOT NULL COLLATE NOCASE,
                created_at TEXT NOT NULL,
                UNIQUE(profile_id, category, value)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                track_key TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                genre TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(profile_id, track_key)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                track_key TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                genre TEXT NOT NULL,
                source TEXT NOT NULL,
                duration REAL NOT NULL,
                played_seconds REAL NOT NULL,
                outcome TEXT NOT NULL CHECK (
                    outcome IN ('playing', 'completed', 'skipped', 'stopped', 'error')
                ),
                started_at TEXT NOT NULL,
                finished_at TEXT,
                playback_origin TEXT NOT NULL DEFAULT 'unknown' CHECK (
                    playback_origin IN ('manual', 'playlist', 'autoplay', 'unknown')
                ),
                skip_accidental INTEGER NOT NULL DEFAULT 0 CHECK (
                    skip_accidental IN (0, 1)
                )
            )
            """
        )
        history_columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(music_history)")
        }
        if "skip_accidental" not in history_columns:
            connection.execute(
                """
                ALTER TABLE music_history
                ADD COLUMN skip_accidental INTEGER NOT NULL DEFAULT 0
                """
            )
        if "playback_origin" not in history_columns:
            connection.execute(
                """
                ALTER TABLE music_history
                ADD COLUMN playback_origin TEXT NOT NULL DEFAULT 'unknown'
                """
            )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_playback_seeks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                playback_id INTEGER NOT NULL,
                track_key TEXT NOT NULL,
                from_seconds REAL NOT NULL,
                to_seconds REAL NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_audio_features (
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                track_key TEXT NOT NULL,
                tempo_bpm REAL NOT NULL,
                energy REAL NOT NULL,
                analyzed_at TEXT NOT NULL,
                PRIMARY KEY(profile_id, track_key)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_artist_genre_cache (
                normalized_artist TEXT PRIMARY KEY,
                genres TEXT NOT NULL,
                cached_at TEXT NOT NULL
            )
            """
        )
        seek_columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(music_playback_seeks)")
        }
        if "playback_id" not in seek_columns:
            connection.execute(
                """
                ALTER TABLE music_playback_seeks
                ADD COLUMN playback_id INTEGER NOT NULL DEFAULT 0
                """
            )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                track_key TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                genre TEXT NOT NULL,
                response TEXT NOT NULL CHECK (
                    response IN (
                        'like', 'like_strong', 'dislike', 'neutral',
                        'skip', 'no_response'
                    )
                ),
                context TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_blocks (
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                entity_type TEXT NOT NULL CHECK (
                    entity_type IN ('song', 'artist', 'genre')
                ),
                normalized_value TEXT NOT NULL,
                value TEXT NOT NULL,
                scope TEXT NOT NULL CHECK (
                    scope IN ('session', 'temporary', 'permanent')
                ),
                expires_at TEXT,
                created_at TEXT NOT NULL,
                phrase TEXT NOT NULL,
                intensity TEXT NOT NULL,
                PRIMARY KEY(profile_id, entity_type, normalized_value)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_taste_adjustments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                normalized_value TEXT NOT NULL,
                value TEXT NOT NULL,
                scope TEXT NOT NULL,
                expires_at TEXT,
                phrase TEXT NOT NULL,
                details_json TEXT,
                created_at TEXT NOT NULL,
                undone_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_music_feedback_profile
            ON music_feedback(profile_id, id DESC)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS music_playback_sessions (
                profile_id INTEGER PRIMARY KEY
                    REFERENCES music_profiles(id) ON DELETE CASCADE,
                payload TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_music_history_profile
            ON music_history(profile_id, id DESC)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_music_playback_seeks_track
            ON music_playback_seeks(profile_id, track_key, id DESC)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_music_playback_seeks_playback
            ON music_playback_seeks(profile_id, playback_id)
            """
        )

    @staticmethod
    def _ensure_active_profile(
        connection: sqlite3.Connection,
        default_profile_id: int,
    ) -> None:
        row = connection.execute(
            "SELECT value FROM music_settings WHERE key = 'active_profile_id'"
        ).fetchone()
        if row is not None:
            try:
                active_id = int(row[0])
            except (TypeError, ValueError):
                active_id = -1
            if connection.execute(
                "SELECT 1 FROM music_profiles WHERE id = ?",
                (active_id,),
            ).fetchone():
                return
        connection.execute(
            """
            INSERT INTO music_settings (key, value)
            VALUES ('active_profile_id', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (str(default_profile_id),),
        )

    @staticmethod
    def _active_profile_id(connection: sqlite3.Connection) -> int:
        row = connection.execute(
            "SELECT value FROM music_settings WHERE key = 'active_profile_id'"
        ).fetchone()
        if row is None:
            raise RuntimeError("No hay un perfil musical activo.")
        try:
            profile_id = int(row[0])
        except (TypeError, ValueError) as error:
            raise RuntimeError("El perfil musical activo no es válido.") from error
        if connection.execute(
            "SELECT 1 FROM music_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone() is None:
            raise RuntimeError("El perfil musical activo ya no existe.")
        return profile_id

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            self.open()
        if self._connection is None:
            raise RuntimeError("No se pudo abrir la biblioteca musical.")
        return self._connection


def _normalize_music_value(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(
        "".join(
            character
            for character in decomposed
            if not unicodedata.combining(character)
        ).split()
    )


_TRACK_VERSION_TERMS = (
    r"acoustic|acustic|cover|en vivo|instrumental|karaoke|live|"
    r"remaster(?:ed)?|remix|tocata|version|"
    r"official (?:music )?(?:audio|video)|video oficial|"
    r"lyrics?(?: video)?|letra(?: video)?|visuali[sz]er"
)
_TRACK_VERSION_BRACKET_SUFFIX = re.compile(
    rf"\s*(?:\([^)]*\b(?:{_TRACK_VERSION_TERMS})\b[^)]*\)|"
    rf"\[[^\]]*\b(?:{_TRACK_VERSION_TERMS})\b[^\]]*\])"
    r"(?:\s+(?:19|20)\d{2})?$"
)
_TRACK_VERSION_SUFFIX = re.compile(
    rf"\s*(?:[-–—]\s*)?\b(?:{_TRACK_VERSION_TERMS})\b"
    r"(?:\s+(?:19|20)\d{2})?$"
)


def _normalize_music_track_title(value: str) -> str:
    normalized = _normalize_music_value(value)
    while normalized:
        canonical = _TRACK_VERSION_BRACKET_SUFFIX.sub("", normalized).strip()
        if canonical == normalized:
            canonical = _TRACK_VERSION_SUFFIX.sub("", normalized).strip()
        if not canonical or canonical == normalized:
            break
        normalized = canonical.rstrip(" -–—")
    return normalized


def _normalize_music_block_target(entity_type: str, value: str) -> str:
    target = _normalize_music_value(value)
    if entity_type == "genre":
        for prefix in ("de la ", "de el ", "del ", "de ", "la ", "el "):
            if target.startswith(prefix):
                return target[len(prefix):].strip()
    return target


def _contains_music_phrase(text: str, phrase: str) -> bool:
    return bool(
        text
        and phrase
        and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text)
    )


def _validate_text(value: str | None, label: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} no puede estar vacío.")
    normalized = value.strip()
    if len(normalized) > limit:
        raise ValueError(f"{label} supera el límite de {limit} caracteres.")
    return normalized


def _validate_category(category: str) -> str:
    if category not in ("artist", "genre", "style"):
        raise ValueError("La categoría debe ser artist, genre o style.")
    return category


def _validate_nonnegative_number(value: float, label: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"{label} debe ser un número válido y no negativo.")
    return float(value)


def music_track_key(track_id: str | None, title: str, artist: str = "") -> str:
    if isinstance(track_id, str) and track_id.strip():
        normalized_id = track_id.strip()
        if len(normalized_id) <= 480:
            return f"source:{normalized_id}"
        digest = hashlib.sha256(normalized_id.encode()).hexdigest()
        return f"source-sha256:{digest}"
    normalized = unicodedata.normalize(
        "NFKC",
        f"{artist.strip()} {title.strip()}".casefold(),
    )
    normalized_key = " ".join(normalized.split())
    if len(normalized_key) <= 480:
        return f"title:{normalized_key}"
    digest = hashlib.sha256(normalized_key.encode()).hexdigest()
    return f"title-sha256:{digest}"


def music_track_signature(title: str, artist: str = "") -> str:
    normalized_artist = _normalize_music_value(artist)
    normalized_title = _normalize_music_track_title(title)
    return f"identity:{normalized_artist}\0{normalized_title}"
