"""Orquestación de fuentes, clasificación local y ajuste al perfil."""

import re
from dataclasses import replace
from threading import Event

from core.process_log import log_process
from modules.job_module.cancellation import (
    JobSearchCancelled,
    check_search_cancelled,
)
from modules.job_module.classifier import JobClassifier
from modules.job_module.database import JobDatabase
from modules.job_module.models import Job, UserProfile
from modules.job_module.scrapers.base import JobScraper
from modules.job_module.scrapers.computrabajo import ComputrabajoScraper
from modules.job_module.scrapers.getonboard import GetOnBoardScraper


class JobSearchService:
    """Busca ofertas, las clasifica y ordena por compatibilidad del perfil."""

    def __init__(
        self,
        database: JobDatabase,
        classifier: JobClassifier | None = None,
        scrapers: tuple[JobScraper, ...] | None = None,
    ) -> None:
        self.database = database
        self.classifier = classifier or JobClassifier()
        self.scrapers = scrapers or (
            GetOnBoardScraper(),
            ComputrabajoScraper(),
        )

    def search(
        self,
        query: str = "",
        *,
        limit: int = 10,
        cancel_event: Event | None = None,
    ) -> tuple[list[Job], list[str]]:
        if limit < 1:
            raise ValueError("limit debe ser mayor que cero")
        profile = self.database.get_profile()
        search_query = query.strip() or " ".join(profile.skills) or "desarrollador"
        errors: list[str] = []
        found: dict[str, Job] = {}

        for scraper in self.scrapers:
            try:
                check_search_cancelled(cancel_event)
                scraped = scraper.search(
                    search_query,
                    limit=limit,
                    cancel_event=cancel_event,
                )
            except JobSearchCancelled as error:
                errors.append(str(error))
                break
            except (RuntimeError, ValueError) as error:
                message = f"{scraper.source}: {error}"
                errors.append(message)
                log_process("jobs.service", message, status="ERROR")
                continue
            log_process(
                "jobs.service",
                f"{scraper.source}: {len(scraped)} ofertas obtenidas",
                status="OK",
            )
            for job in scraped:
                found[job.id] = job

        if cancel_event is not None and cancel_event.is_set():
            return [], errors or ["Búsqueda detenida por el usuario."]

        if not found and errors:
            raise RuntimeError(
                "No fue posible consultar ninguna fuente: " + " | ".join(errors)
            )

        cached = self.database.get_jobs()
        cached_by_id = {job.id: job for job in cached}
        classified = []
        for job in found.values():
            try:
                check_search_cancelled(cancel_event)
            except JobSearchCancelled as error:
                errors.append(str(error))
                break
            previous = cached_by_id.get(job.id)
            if previous is not None and _same_source_content(job, previous):
                job = replace(
                    job,
                    category=previous.category,
                    seniority=previous.seniority,
                    stack=previous.stack,
                    salary_transparent=previous.salary_transparent,
                    contract_detected=previous.contract_detected,
                    risk_score=previous.risk_score,
                    risk_level=previous.risk_level,
                    red_flags=previous.red_flags,
                    explanation=previous.explanation,
                )
            else:
                try:
                    job = self.classifier.classify(
                        job,
                        cancel_event=cancel_event,
                    )
                except JobSearchCancelled as error:
                    errors.append(str(error))
                    break
                except ValueError as error:
                    message = (
                        f"Clasificación IA fallida para {job.source} "
                        f"({job.title}); oferta omitida para no mostrarla como "
                        f"verificada: {error}"
                    )
                    errors.append(message)
                    log_process("jobs.service", message, status="WARN")
                    continue
                except RuntimeError as error:
                    message = (
                        f"Ollama no pudo clasificar {job.source} "
                        f"({job.title}); se detiene el análisis restante: {error}"
                    )
                    errors.append(message)
                    log_process("jobs.service", message, status="ERROR")
                    break
            job = replace(job, profile_match=_profile_match(job, profile))
            self.database.save_job(job)
            classified.append(job)

        ranked = sorted(
            classified,
            key=lambda job: (
                job.profile_match,
                not bool(job.red_flags),
                job.extracted_at,
            ),
            reverse=True,
        )
        return ranked[:limit], errors

    def update_profile(self, payload: dict[str, object]) -> UserProfile:
        current = self.database.get_profile()
        skills_value = payload.get("skills", current.skills)
        if isinstance(skills_value, str):
            skills = tuple(part.strip() for part in skills_value.split(",") if part.strip())
        elif isinstance(skills_value, (list, tuple)) and all(
            isinstance(item, str) for item in skills_value
        ):
            skills = tuple(item.strip() for item in skills_value if item.strip())
        else:
            raise ValueError("skills debe ser texto o una lista de textos")

        seniority = _string_value(payload, "seniority", current.seniority)
        modality = _string_value(payload, "modality", current.modality)
        location = _string_value(payload, "location", current.location)
        minimum_salary = payload.get("minimum_salary", current.minimum_salary)
        if minimum_salary is not None and (
            isinstance(minimum_salary, bool) or not isinstance(minimum_salary, int)
        ):
            raise ValueError("minimum_salary debe ser un entero o null")
        if minimum_salary is not None and minimum_salary < 0:
            raise ValueError("minimum_salary no puede ser negativo")
        profile = UserProfile(
            skills=skills,
            seniority=seniority,
            modality=modality,
            location=location,
            minimum_salary=minimum_salary,
        )
        self.database.save_profile(profile)
        return profile


def _profile_match(job: Job, profile: UserProfile) -> int:
    score = 0
    if profile.skills:
        job_text = " ".join((job.title, job.description, *job.stack)).casefold()
        matches = sum(skill.casefold() in job_text for skill in profile.skills)
        score += round(50 * matches / len(profile.skills))
    if (
        profile.seniority != "No especificado"
        and job.seniority.casefold() == profile.seniority.casefold()
    ):
        score += 20
    if profile.modality != "Cualquiera":
        if profile.modality.casefold() in job.modality.casefold():
            score += 10
    else:
        score += 10
    if profile.location.casefold() in job.location.casefold():
        score += 10
    if profile.minimum_salary is not None:
        salary_values = [
            int("".join(character for character in token if character.isdigit()))
            for token in re.findall(r"\d[\d.,]*", job.salary_raw)
        ]
        if salary_values and max(salary_values) >= profile.minimum_salary:
            score += 10
    return min(score, 100)


def _same_source_content(current: Job, previous: Job) -> bool:
    return all(
        getattr(current, field) == getattr(previous, field)
        for field in (
            "title",
            "company",
            "location",
            "modality",
            "salary_raw",
            "contract_raw",
            "description",
        )
    )


def _string_value(payload: dict[str, object], key: str, current: str) -> str:
    value = payload.get(key, current)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} debe ser texto no vacío")
    return value.strip()
