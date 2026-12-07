"""Pruebas unitarias del módulo de búsqueda laboral."""

import json
import threading
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from core.contracts import ModuleRequest
from core.core import Core
from modules.job_module.adapter import (
    JobModule,
    _format_red_flags,
    _format_search_results,
)
from modules.job_module.cancellation import JobSearchCancelled
from modules.job_module.classifier import JobClassifier
from modules.job_module.database import JobDatabase
from modules.job_module.intent import detectar_busqueda_empleo, parse_job_command
from modules.job_module.models import Job, RedFlag, UserProfile
from modules.job_module.scrapers.computrabajo import ComputrabajoScraper
from modules.job_module.scrapers.getonboard import GetOnBoardScraper, _location
from modules.job_module.service import JobSearchService, _profile_match


class JobModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.job = Job(
            id="job-1",
            title="Senior Python Developer",
            company="Example",
            source="Get on Board",
            url="https://www.getonbrd.com/jobs/python",
            location="Colombia",
            modality="Remoto",
            salary_raw="$5.000.000 COP",
            contract_raw="Indefinido",
            description="Python, Django y PostgreSQL",
            extracted_at="2026-01-01T00:00:00+00:00",
            seniority="Senior",
        )

    def test_profile_commands_are_parsed_and_validated(self) -> None:
        self.assertEqual(
            parse_job_command("/perfil empleo"),
            ("jobs.profile.get", {}),
        )
        self.assertEqual(
            parse_job_command(
                "/perfil empleo skills=Python,React; seniority=Senior; "
                "modality=Remoto; minimum_salary=5000000"
            ),
            (
                "jobs.profile.update",
                {
                    "skills": "Python,React",
                    "seniority": "Senior",
                    "modality": "Remoto",
                    "minimum_salary": 5000000,
                },
            ),
        )
        with self.assertRaisesRegex(ValueError, "desconocido"):
            parse_job_command("/perfil empleo foo=bar")

    @patch("modules.job_module.intent._ollama_chat")
    def test_detects_plural_job_search_request_without_model_guessing(
        self, chat: Mock
    ) -> None:
        query = detectar_busqueda_empleo(
            "ayúdame a buscar trabajos par ingenieros de sistemas"
        )

        self.assertEqual(query, "ingenieros de sistemas")
        chat.assert_not_called()

    def test_database_round_trips_jobs_and_profile(self) -> None:
        database = JobDatabase(":memory:")
        database.open()
        try:
            database.save_job(self.job)
            database.save_profile(
                UserProfile(
                    skills=("Python", "Django"),
                    seniority="Senior",
                    modality="Remoto",
                    location="Colombia",
                    minimum_salary=5_000_000,
                )
            )
            self.assertEqual(database.get_jobs(), [self.job])
            self.assertEqual(
                database.get_profile(),
                UserProfile(
                    skills=("Python", "Django"),
                    seniority="Senior",
                    modality="Remoto",
                    location="Colombia",
                    minimum_salary=5_000_000,
                ),
            )
        finally:
            database.close()

    def test_module_exposes_local_profile_actions(self) -> None:
        module = JobModule(JobDatabase(":memory:"))
        module.start()
        try:
            updated = module.handle(
                ModuleRequest(
                    "profile.update",
                    {
                        "skills": "Python,React",
                        "seniority": "Semi-Senior",
                        "modality": "Remoto",
                        "location": "Colombia",
                    },
                ),
                emit=None,
            )
            self.assertIn("Python, React", updated.payload["text"])
            loaded = module.handle(
                ModuleRequest("profile.get"),
                emit=None,
            )
            self.assertEqual(
                loaded.payload["profile"].skills,
                ("Python", "React"),
            )
            with self.assertRaisesRegex(ValueError, "negativo"):
                module.handle(
                    ModuleRequest(
                        "profile.update",
                        {"minimum_salary": -1},
                    ),
                    emit=None,
                )
        finally:
            module.stop()

    def test_disabled_module_does_not_open_database_and_explains(self) -> None:
        database = Mock(spec=JobDatabase)
        module = JobModule(database, enabled=False)

        module.start()
        response = module.handle(
            ModuleRequest("search", {"query": "Python"}),
            emit=None,
        )
        module.stop()

        self.assertIn("temporalmente inhabilitado", response.payload["text"])
        database.open.assert_not_called()
        database.close.assert_not_called()

    def test_module_can_share_cancellation_with_lazy_chat_start(self) -> None:
        cancel_event = threading.Event()
        module = JobModule(enabled=False, cancel_event=cancel_event)

        module.cancel_search()
        self.assertTrue(cancel_event.is_set())

        module.begin_request()
        self.assertFalse(cancel_event.is_set())

    def test_search_cancellation_controls_are_dispatched_through_core(self) -> None:
        module = JobModule(enabled=False)
        core = Core()
        core.register_module(module)
        core.start()
        try:
            module._cancel_event.set()
            started = core.dispatch(
                "empleos",
                ModuleRequest("search.begin"),
            )
            self.assertEqual(started.payload["ready"], True)
            self.assertFalse(module._cancel_event.is_set())

            core.dispatch("empleos", ModuleRequest("stop"))
            self.assertTrue(module._cancel_event.is_set())
        finally:
            core.stop()

    @patch("modules.job_module.classifier._ollama_chat")
    def test_classifier_cancels_streaming_ollama_request(self, chat: Mock) -> None:
        cancel_event = threading.Event()

        def response_stream():
            yield {"message": {"content": "{"}}
            cancel_event.set()
            yield {"message": {"content": "}"}}

        chat.return_value = response_stream()
        with self.assertRaises(JobSearchCancelled):
            JobClassifier().classify(self.job, cancel_event=cancel_event)
        self.assertTrue(chat.call_args.kwargs["stream"])

    @patch("modules.job_module.scrapers.getonboard.request_public_html")
    def test_getonboard_normalizes_public_listing_and_detail(
        self, request_html: Mock
    ) -> None:
        request_html.side_effect = [
            """
            <a href="/jobs/programming/python-developer" title="Python role">
              <h4>Python Developer</h4>Full time
              <strong>Example</strong> · Remote (Colombia) New
              5000 USD/month
            </a>
            """,
            """
            <div class="gb-rich-txt">
              <p>Build APIs with Python.</p>
              <ul><li>Use Django</li></ul>
            </div>
            """,
        ]
        jobs = GetOnBoardScraper().search("Python", limit=3)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Python Developer")
        self.assertEqual(jobs[0].company, "Example")
        self.assertEqual(jobs[0].modality, "Remoto")
        self.assertIn("Build APIs", jobs[0].description)

    @patch("modules.job_module.scrapers.computrabajo.request_public_html")
    def test_computrabajo_reads_public_jobposting_jsonld(
        self, request_html: Mock
    ) -> None:
        request_html.return_value = """
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "JobPosting",
          "title": "Desarrollador Python",
          "url": "/oferta-de-trabajo/123",
          "hiringOrganization": {"name": "Empresa Ejemplo"},
          "jobLocation": {
            "address": {
              "addressLocality": "Bogotá",
              "addressCountry": "CO"
            }
          },
          "description": "<p>Python y APIs REST</p>",
          "employmentType": "FULL_TIME"
        }
        </script>
        """
        jobs = ComputrabajoScraper().search("Python", limit=2)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].company, "Empresa Ejemplo")
        self.assertIn("Bogotá", jobs[0].location)
        self.assertEqual(
            jobs[0].url,
            "https://co.computrabajo.com/oferta-de-trabajo/123",
        )
        self.assertEqual(jobs[0].description, "Python y APIs REST")

    @patch("modules.job_module.classifier._ollama_chat")
    def test_classifier_retries_invalid_json_then_validates_schema(
        self, chat: Mock
    ) -> None:
        valid = {
            "categoria": "Tech & Remoto",
            "seniority": "Senior",
            "stack": ["Python"],
            "salario_transparente": True,
            "tipo_contrato_detectado": "Indefinido",
            "puntaje_riesgo": 10,
            "nivel_riesgo": "Bajo",
            "red_flags_detectadas": [],
            "explicacion_ia": "Sin alertas relevantes.",
        }
        chat.side_effect = [
            {"message": {"content": "not json"}},
            {"message": {"content": json.dumps(valid)}},
        ]
        result = JobClassifier(
            model="local-classifier",
            attempts=2,
        ).classify(self.job)
        self.assertEqual(chat.call_count, 2)
        self.assertEqual(
            chat.call_args_list[-1].kwargs["model"],
            "local-classifier",
        )
        self.assertEqual(result.stack, ("Python",))
        self.assertFalse(result.es_red_flag)

    @patch("modules.job_module.classifier._ollama_chat")
    def test_classifier_retries_nonliteral_flag_evidence(self, chat: Mock) -> None:
        result = {
            "categoria": "Tech & Remoto",
            "seniority": "Senior",
            "stack": ["Python"],
            "salario_transparente": False,
            "tipo_contrato_detectado": "No especificado",
            "puntaje_riesgo": 40,
            "nivel_riesgo": "Medio",
            "red_flags_detectadas": [
                {
                    "etiqueta": "Opacidad salarial",
                    "evidencia": "salario competitivo sin límites",
                }
            ],
            "explicacion_ia": "No se publicó un rango de pago.",
        }
        valid = {
            **result,
            "red_flags_detectadas": [
                {"etiqueta": "Opacidad salarial", "evidencia": "Salario competitivo"}
            ],
        }
        chat.side_effect = [
            {"message": {"content": json.dumps(result)}},
            {"message": {"content": json.dumps(valid)}},
        ]
        job = replace(self.job, salary_raw="Salario competitivo")
        classified = JobClassifier(attempts=2).classify(job)
        self.assertEqual(chat.call_count, 2)
        self.assertTrue(classified.es_red_flag)
        self.assertEqual(
            classified.red_flags[0].evidence,
            "Salario competitivo",
        )

    def test_profile_match_scores_skills_seniority_and_salary(self) -> None:
        profile = UserProfile(
            skills=("Python", "Django"),
            seniority="Senior",
            modality="Remoto",
            location="Colombia",
            minimum_salary=4_000_000,
        )
        self.assertEqual(_profile_match(self.job, profile), 100)

    def test_search_keeps_partial_results_after_source_and_ai_failures(self) -> None:
        second_job = replace(self.job, id="job-2", title="Python Developer")
        available_source = Mock()
        available_source.source = "Get on Board"
        available_source.search.return_value = [self.job, second_job]
        blocked_source = Mock()
        blocked_source.source = "Computrabajo"
        blocked_source.search.side_effect = RuntimeError("403 Forbidden")
        classifier = Mock()
        classifier.classify.side_effect = [
            ValueError("evidencia no literal"),
            second_job,
        ]
        database = JobDatabase(":memory:")
        database.open()
        service = JobSearchService(
            database,
            classifier=classifier,
            scrapers=(available_source, blocked_source),
        )
        try:
            jobs, errors = service.search("ingenieros de sistemas")
            self.assertEqual([job.id for job in jobs], ["job-2"])
            self.assertTrue(any("Computrabajo" in error for error in errors))
            self.assertTrue(
                any("Clasificación IA fallida" in error for error in errors)
            )
            self.assertEqual([job.id for job in database.get_jobs()], ["job-2"])
        finally:
            database.close()

    def test_search_reports_all_offers_omitted_after_ai_validation_failure(self) -> None:
        source = Mock()
        source.source = "Get on Board"
        source.search.return_value = [self.job]
        classifier = Mock()
        classifier.classify.side_effect = ValueError("evidencia no literal")
        database = JobDatabase(":memory:")
        database.open()
        service = JobSearchService(database, classifier, (source,))
        try:
            jobs, warnings = service.search("ingenieros de sistemas")

            self.assertEqual(jobs, [])
            self.assertIn("Clasificación IA fallida", warnings[0])
            self.assertIn(
                "no pude validarlas con IA",
                _format_search_results(jobs, warnings),
            )
        finally:
            database.close()

    def test_search_stops_after_ollama_becomes_unavailable(self) -> None:
        source = Mock()
        source.source = "Get on Board"
        source.search.return_value = [
            self.job,
            replace(self.job, id="job-2"),
        ]
        classifier = Mock()
        classifier.classify.side_effect = RuntimeError("Ollama unavailable")
        database = JobDatabase(":memory:")
        database.open()
        service = JobSearchService(database, classifier, (source,))
        try:
            jobs, warnings = service.search("ingenieros de sistemas")

            self.assertEqual(jobs, [])
            self.assertEqual(classifier.classify.call_count, 1)
            self.assertIn("se detiene el análisis restante", warnings[0])
        finally:
            database.close()

    def test_search_cancels_before_starting_a_source(self) -> None:
        cancel_event = threading.Event()
        cancel_event.set()
        source = Mock()
        source.source = "Get on Board"
        database = JobDatabase(":memory:")
        database.open()
        service = JobSearchService(database, scrapers=(source,))
        try:
            jobs, warnings = service.search(
                "ingenieros de sistemas",
                cancel_event=cancel_event,
            )
            self.assertEqual(jobs, [])
            self.assertIn("Búsqueda detenida", warnings[0])
            source.search.assert_not_called()
        finally:
            database.close()

    def test_getonboard_location_extracts_hybrid_city(self) -> None:
        self.assertEqual(
            _location(
                "Líder · Santiago This job is performed partly from home "
                "and partly at the office in: Santiago (Hybrid)"
            ),
            "Santiago",
        )

    def test_flagged_job_round_trips_evidence(self) -> None:
        flagged = Job(
            **{
                **self.job.__dict__,
                "red_flags": (RedFlag("Cultura tóxica", "disponibilidad 24/7"),),
            }
        )
        database = JobDatabase(":memory:")
        database.open()
        try:
            database.save_job(flagged)
            saved = database.get_jobs()[0]
            self.assertTrue(saved.es_red_flag)
            self.assertEqual(
                saved.red_flags[0].evidence,
                "disponibilidad 24/7",
            )
        finally:
            database.close()

    def test_red_flag_radar_ranks_companies_by_alert_count(self) -> None:
        flagged = replace(
            self.job,
            red_flags=(
                RedFlag("Opacidad salarial", "No indicado"),
                RedFlag("Cultura tóxica", "bajo presión"),
            ),
        )
        text = _format_red_flags([flagged])
        self.assertIn("Empresas con más alertas:", text)
        self.assertIn("Example: 2 alertas", text)
        self.assertIn("No indicado", text)

if __name__ == "__main__":
    unittest.main()
