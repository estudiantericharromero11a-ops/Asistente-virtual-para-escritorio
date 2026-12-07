"""Adaptador de búsqueda laboral para el contrato del Core."""

from collections import Counter
from threading import Event

from core.contracts import EventHandler, ModuleRequest, ModuleResponse
from core.process_log import log_process
from modules.job_module.classifier import JobClassifier
from modules.job_module.database import JobDatabase
from modules.job_module.models import Job, UserProfile
from modules.model_settings import ModelPreferences
from modules.job_module.service import JobSearchService


class JobModule:
    """Expone búsqueda, perfil y radar de alertas como acciones del Core."""

    module_id = "empleos"

    def __init__(
        self,
        database: JobDatabase | None = None,
        *,
        enabled: bool = True,
        classifier: JobClassifier | None = None,
        model_preferences: ModelPreferences | None = None,
        cancel_event: Event | None = None,
    ) -> None:
        self._database = database or JobDatabase()
        self._service = JobSearchService(self._database, classifier=classifier)
        self._model_preferences = model_preferences
        self._enabled = enabled
        self._cancel_event = cancel_event or Event()

    def start(self) -> None:
        if self._model_preferences is not None:
            self._service.classifier.model = (
                self._model_preferences.classification_model
            )
        if not self._enabled:
            log_process(
                "jobs.adapter",
                "Módulo de búsqueda de empleo inhabilitado",
                status="WARN",
            )
            return
        log_process("jobs.adapter", "Abriendo base local de empleo", status="RUN")
        self._database.open()
        log_process("jobs.adapter", "Módulo de empleo preparado", status="OK")

    def begin_request(self) -> None:
        """Prepara el token de cancelación para una nueva solicitud de chat."""
        self._cancel_event.clear()

    def cancel_search(self) -> None:
        """Solicita la cancelación cooperativa de una búsqueda activa."""
        self._cancel_event.set()

    def handle(
        self, request: ModuleRequest, emit: EventHandler | None
    ) -> ModuleResponse:
        _ = emit
        if request.action == "search.begin":
            self.begin_request()
            return ModuleResponse({"ready": True})
        if request.action == "stop":
            self.cancel_search()
            return ModuleResponse({"text": "Búsqueda de empleo detenida."})
        if not self._enabled:
            return ModuleResponse(
                {"text": "El módulo de búsqueda de empleo está temporalmente inhabilitado."}
            )
        if request.action == "search":
            query = request.payload.get("query", "")
            if not isinstance(query, str):
                raise ValueError("La consulta de empleo debe ser texto")
            jobs, errors = self._service.search(
                query,
                cancel_event=self._cancel_event,
            )
            flagged_count = sum(job.es_red_flag for job in jobs)
            clean_jobs = [job for job in jobs if not job.es_red_flag]
            text = _format_search_results(clean_jobs, errors)
            if flagged_count:
                text += (
                    f"\n\nSe omitieron {flagged_count} ofertas con alertas. "
                    "Usa /alertas empleo para revisar el radar."
                )
            return ModuleResponse(
                {
                    "text": text,
                    "jobs": clean_jobs,
                    "flagged_count": flagged_count,
                    "source_errors": errors,
                }
            )
        if request.action == "profile.get":
            profile = self._database.get_profile()
            return ModuleResponse(
                {"profile": profile, "text": _format_profile(profile)}
            )
        if request.action == "profile.update":
            profile = self._service.update_profile(dict(request.payload))
            return ModuleResponse(
                {"profile": profile, "text": _format_profile(profile)}
            )
        if request.action == "red_flags.list":
            jobs = [job for job in self._database.get_jobs() if job.red_flags]
            jobs.sort(key=lambda job: job.risk_score, reverse=True)
            return ModuleResponse(
                {
                    "text": _format_red_flags(jobs),
                    "jobs": jobs,
                }
            )
        raise ValueError(f"Acción de empleos no soportada: {request.action}")

    def stop(self) -> None:
        self.cancel_search()
        if self._enabled:
            self._database.close()
        log_process("jobs.adapter", "Módulo de empleo cerrado", status="OK")


def _format_search_results(jobs: list[Job], errors: list[str]) -> str:
    if not jobs:
        if any(
            error.startswith(
                ("Clasificación IA fallida", "Ollama no pudo clasificar")
            )
            for error in errors
        ):
            text = (
                "Encontré ofertas, pero no pude validarlas con IA. "
                "No las mostraré como ofertas limpias."
            )
        else:
            text = "No encontré ofertas para esa búsqueda."
    else:
        rows = ["Ofertas encontradas (ordenadas según tu perfil):"]
        for index, job in enumerate(jobs, start=1):
            stack = ", ".join(job.stack) or "stack no identificado"
            salary = job.salary_raw or "salario no publicado"
            risk = f"{job.risk_level} ({job.risk_score}/100)"
            rows.append(
                f"{index}. {job.title} — {job.company} | {job.location} | "
                f"{job.modality} | {job.seniority}\n"
                f"   Perfil: {job.profile_match}% · Stack: {stack}\n"
                f"   Salario: {salary} · Explícito: "
                f"{'sí' if job.salary_transparent else 'no'} · Riesgo: {risk}\n"
                f"   Contrato: {job.contract_detected} · "
                f"Categoría: {job.category}\n"
                f"   {job.url}"
            )
            for flag in job.red_flags:
                evidence = f' «{flag.evidence}»' if flag.evidence else ""
                rows.append(f"   Alerta: {flag.label}{evidence}")
            if job.explanation:
                rows.append(f"   Análisis: {job.explanation}")
        text = "\n".join(rows)
    if errors:
        text += "\n\nAvisos de búsqueda y análisis:\n" + "\n".join(errors)
    return text


def _format_red_flags(jobs: list[Job]) -> str:
    if not jobs:
        return "El radar no tiene ofertas con alertas guardadas."
    companies: Counter[str] = Counter()
    for job in jobs:
        companies[job.company] += len(job.red_flags)
    ranking = [
        "Empresas con más alertas:",
        *(
            f"{index}. {company}: {count} alertas"
            for index, (company, count) in enumerate(
                companies.most_common(10),
                start=1,
            )
        ),
        "",
    ]
    return "\n".join(ranking) + _format_search_results(jobs, [])


def _format_profile(profile: UserProfile) -> str:
    skills = ", ".join(profile.skills) if profile.skills else "sin definir"
    salary = (
        f"${profile.minimum_salary:,} COP"
        if profile.minimum_salary is not None
        else "sin mínimo"
    )
    return (
        "Perfil laboral guardado localmente:\n"
        f"Tecnologías: {skills}\n"
        f"Seniority: {profile.seniority}\n"
        f"Modalidad: {profile.modality}\n"
        f"Ubicación: {profile.location}\n"
        f"Salario mínimo: {salary}\n"
        "Actualízalo con /perfil empleo skills=Python,React; "
        "seniority=Senior; modality=Remoto; location=Colombia"
    )
