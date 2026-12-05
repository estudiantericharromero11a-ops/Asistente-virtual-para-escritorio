"""Persistencia SQLite local para ofertas y perfil del usuario."""

import json
import sqlite3
import threading
from pathlib import Path

from modules.job_module.models import Job, RedFlag, UserProfile


class JobDatabase:
    """Guarda ofertas clasificadas y preferencias en una base local."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else (
            Path.home() / ".thania" / "jobs.sqlite3"
        )
        self._connection: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def open(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                self.path,
                timeout=10,
                check_same_thread=False,
            )
            try:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA journal_mode=WAL")
                connection.executescript(
                    """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                source TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                location TEXT NOT NULL,
                modality TEXT NOT NULL,
                salary_raw TEXT NOT NULL,
                contract_raw TEXT NOT NULL,
                description TEXT NOT NULL,
                extracted_at TEXT NOT NULL,
                category TEXT NOT NULL,
                seniority TEXT NOT NULL,
                stack_json TEXT NOT NULL,
                salary_transparent INTEGER NOT NULL,
                contract_detected TEXT NOT NULL,
                risk_score INTEGER NOT NULL,
                risk_level TEXT NOT NULL,
                red_flags_json TEXT NOT NULL,
                explanation TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS user_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                skills_json TEXT NOT NULL,
                seniority TEXT NOT NULL,
                modality TEXT NOT NULL,
                location TEXT NOT NULL,
                minimum_salary INTEGER
            );
                    """
                )
                connection.execute(
                    """
            INSERT OR IGNORE INTO user_profile
                (id, skills_json, seniority, modality, location, minimum_salary)
            VALUES (1, '[]', 'No especificado', 'Cualquiera', 'Colombia', NULL)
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

    def save_job(self, job: Job) -> None:
        with self._lock:
            connection = self._require_connection()
            connection.execute(
                """
                INSERT INTO jobs VALUES (
                    :id, :title, :company, :source, :url, :location, :modality,
                    :salary_raw, :contract_raw, :description, :extracted_at,
                    :category, :seniority, :stack_json, :salary_transparent,
                    :contract_detected, :risk_score, :risk_level, :red_flags_json,
                    :explanation
                )
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    company=excluded.company,
                    location=excluded.location,
                    modality=excluded.modality,
                    salary_raw=excluded.salary_raw,
                    contract_raw=excluded.contract_raw,
                    description=excluded.description,
                    extracted_at=excluded.extracted_at,
                    category=excluded.category,
                    seniority=excluded.seniority,
                    stack_json=excluded.stack_json,
                    salary_transparent=excluded.salary_transparent,
                    contract_detected=excluded.contract_detected,
                    risk_score=excluded.risk_score,
                    risk_level=excluded.risk_level,
                    red_flags_json=excluded.red_flags_json,
                    explanation=excluded.explanation
                """,
                _job_to_row(job),
            )
            connection.commit()

    def get_jobs(self) -> list[Job]:
        with self._lock:
            rows = self._require_connection().execute(
                "SELECT * FROM jobs ORDER BY extracted_at DESC"
            ).fetchall()
        return [_row_to_job(row) for row in rows]

    def get_profile(self) -> UserProfile:
        with self._lock:
            row = self._require_connection().execute(
                "SELECT * FROM user_profile WHERE id = 1"
            ).fetchone()
        if row is None:
            raise RuntimeError("No se pudo leer el perfil de usuario")
        return UserProfile(
            skills=tuple(json.loads(row["skills_json"])),
            seniority=row["seniority"],
            modality=row["modality"],
            location=row["location"],
            minimum_salary=row["minimum_salary"],
        )

    def save_profile(self, profile: UserProfile) -> None:
        with self._lock:
            self._require_connection().execute(
                """
                UPDATE user_profile
                SET skills_json = ?, seniority = ?, modality = ?, location = ?,
                    minimum_salary = ?
                WHERE id = 1
                """,
                (
                    json.dumps(profile.skills, ensure_ascii=False),
                    profile.seniority,
                    profile.modality,
                    profile.location,
                    profile.minimum_salary,
                ),
            )
            self._require_connection().commit()

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("La base de ofertas no está abierta")
        return self._connection


def _job_to_row(job: Job) -> dict[str, object]:
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "source": job.source,
        "url": job.url,
        "location": job.location,
        "modality": job.modality,
        "salary_raw": job.salary_raw,
        "contract_raw": job.contract_raw,
        "description": job.description,
        "extracted_at": job.extracted_at,
        "category": job.category,
        "seniority": job.seniority,
        "stack_json": json.dumps(job.stack, ensure_ascii=False),
        "salary_transparent": int(job.salary_transparent),
        "contract_detected": job.contract_detected,
        "risk_score": job.risk_score,
        "risk_level": job.risk_level,
        "red_flags_json": json.dumps(
            [
                {"label": flag.label, "evidence": flag.evidence}
                for flag in job.red_flags
            ],
            ensure_ascii=False,
        ),
        "explanation": job.explanation,
    }


def _row_to_job(row: sqlite3.Row) -> Job:
    flags = json.loads(row["red_flags_json"])
    return Job(
        id=row["id"],
        title=row["title"],
        company=row["company"],
        source=row["source"],
        url=row["url"],
        location=row["location"],
        modality=row["modality"],
        salary_raw=row["salary_raw"],
        contract_raw=row["contract_raw"],
        description=row["description"],
        extracted_at=row["extracted_at"],
        category=row["category"],
        seniority=row["seniority"],
        stack=tuple(json.loads(row["stack_json"])),
        salary_transparent=bool(row["salary_transparent"]),
        contract_detected=row["contract_detected"],
        risk_score=row["risk_score"],
        risk_level=row["risk_level"],
        red_flags=tuple(
            RedFlag(label=flag["label"], evidence=flag["evidence"])
            for flag in flags
        ),
        explanation=row["explanation"],
    )
