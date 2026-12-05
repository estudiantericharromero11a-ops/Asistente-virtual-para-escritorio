"""Adaptador conservador para ofertas públicas de Computrabajo Colombia."""

import json
import re
from html.parser import HTMLParser
from threading import Event
from urllib.parse import quote, urljoin

from modules.job_module.cancellation import check_search_cancelled
from modules.job_module.models import Job
from modules.job_module.scrapers.base import (
    JobScraper,
    html_to_text,
    request_public_html,
)


class _JsonLdParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_jsonld = False
        self._current: list[str] = []
        self.documents: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() != "script":
            return
        attributes = dict(attrs)
        self._in_jsonld = attributes.get("type", "").casefold() == "application/ld+json"
        if self._in_jsonld:
            self._current = []

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._current.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "script" and self._in_jsonld:
            self.documents.append("".join(self._current))
            self._in_jsonld = False


class ComputrabajoScraper(JobScraper):
    """Lee datos estructurados JSON-LD sin iniciar sesión ni eludir bloqueos."""

    source = "Computrabajo"
    base_url = "https://co.computrabajo.com"

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        cancel_event: Event | None = None,
    ) -> list[Job]:
        if limit < 1:
            raise ValueError("limit debe ser mayor que cero")
        check_search_cancelled(cancel_event)
        slug = re.sub(r"[^a-z0-9-]+", "-", query.casefold()).strip("-")
        url = f"{self.base_url}/trabajo-de-{quote(slug or 'programador')}"
        parser = _JsonLdParser()
        parser.feed(request_public_html(url, cancel_event))
        postings: list[dict[str, object]] = []
        for document in parser.documents:
            try:
                data = json.loads(document)
            except json.JSONDecodeError:
                continue
            postings.extend(_job_postings(data))

        jobs = []
        for posting in postings[:limit]:
            title = posting.get("title")
            organization = posting.get("hiringOrganization")
            company = (
                organization.get("name")
                if isinstance(organization, dict)
                else "No especificada"
            )
            job_url = posting.get("url")
            if not isinstance(job_url, str):
                continue
            job_url = urljoin(self.base_url, job_url)
            salary = posting.get("baseSalary")
            location = _location(posting.get("jobLocation"))
            jobs.append(
                self.build_job(
                    title=str(title or "Vacante sin título"),
                    company=str(company or "No especificada"),
                    url=job_url,
                    location=location or "Colombia",
                    modality="No especificada",
                    salary_raw=json.dumps(salary, ensure_ascii=False)
                    if salary is not None
                    else "",
                    contract_raw=str(posting.get("employmentType") or ""),
                    description=html_to_text(
                        str(posting.get("description") or "")
                    ),
                )
            )
        return jobs


def _job_postings(value: object) -> list[dict[str, object]]:
    if isinstance(value, list):
        return [item for child in value for item in _job_postings(child)]
    if not isinstance(value, dict):
        return []
    item_type = value.get("@type")
    is_posting = item_type == "JobPosting" or (
        isinstance(item_type, str) and item_type.endswith("/JobPosting")
    )
    if isinstance(item_type, list):
        is_posting = any(
            item == "JobPosting"
            or (isinstance(item, str) and item.endswith("/JobPosting"))
            for item in item_type
        )
    if is_posting:
        return [value]
    nested = value.get("itemListElement")
    if isinstance(nested, list):
        results = []
        for item in nested:
            if isinstance(item, dict):
                results.extend(_job_postings(item.get("item") or item))
        return results
    graph = value.get("@graph")
    return _job_postings(graph) if graph is not None else []


def _location(value: object) -> str:
    locations = value if isinstance(value, list) else [value]
    found = []
    for location in locations:
        if not isinstance(location, dict):
            continue
        address = location.get("address")
        if isinstance(address, dict):
            parts = [
                address.get(key)
                for key in ("addressLocality", "addressRegion", "addressCountry")
                if isinstance(address.get(key), str)
            ]
            found.extend(parts)
    return ", ".join(dict.fromkeys(found))
