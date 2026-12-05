"""Adaptador para el listado público de programación de Get on Board."""

import re
from html.parser import HTMLParser
from threading import Event
from urllib.parse import urljoin, urlparse

from core.process_log import log_process
from modules.job_module.cancellation import check_search_cancelled
from modules.job_module.models import Job
from modules.job_module.scrapers.base import JobScraper, request_public_html


class _ListingParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._active: dict[str, object] | None = None
        self._in_title = False
        self._in_company = False
        self.entries: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and _is_job_url(attributes.get("href", "")):
            self._active = {
                "href": attributes.get("href", ""),
                "description": attributes.get("title", ""),
                "title_parts": [],
                "company_parts": [],
                "text_parts": [],
            }
        elif self._active is not None and tag == "h4":
            self._in_title = True
        elif self._active is not None and tag == "strong" and not self._in_title:
            self._in_company = True

    def handle_data(self, data: str) -> None:
        if self._active is None or not data.strip():
            return
        self._active["text_parts"].append(data.strip())
        if self._in_title:
            self._active["title_parts"].append(data.strip())
        elif self._in_company:
            self._active["company_parts"].append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == "h4":
            self._in_title = False
        elif tag == "strong":
            self._in_company = False
        elif tag == "a" and self._active is not None:
            self.entries.append(
                {
                    "href": str(self._active["href"]),
                    "description": str(self._active["description"]),
                    "title": " ".join(self._active["title_parts"]),
                    "company": " ".join(self._active["company_parts"]),
                    "text": " ".join(self._active["text_parts"]),
                }
            )
            self._active = None
            self._in_title = False
            self._in_company = False


class _DetailParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._depth = 0
        self._parts: list[str] = []
        self.sections: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "div":
            classes = dict(attrs).get("class", "") or ""
            if self._depth or "gb-rich-txt" in classes.split():
                self._depth += 1
        elif tag == "li" and self._depth:
            self._parts.append("\n- ")

    def handle_data(self, data: str) -> None:
        if self._depth and data.strip():
            self._parts.append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == "li" and self._depth:
            self._parts.append("\n")
        elif tag == "div" and self._depth:
            self._depth -= 1
            if self._depth == 0:
                section = " ".join(self._parts).strip()
                if section:
                    self.sections.append(section)
                self._parts = []


class GetOnBoardScraper(JobScraper):
    """Lee tarjetas de empleo públicas; no requiere cuenta ni API privada."""

    source = "Get on Board"
    listing_url = "https://www.getonbrd.com/jobs/programming"

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        cancel_event: Event | None = None,
    ) -> list[Job]:
        if limit < 1:
            raise ValueError("limit debe ser mayor que cero")
        parser = _ListingParser()
        parser.feed(request_public_html(self.listing_url, cancel_event))

        terms = _search_terms(query)
        jobs = []
        seen_urls: set[str] = set()
        for entry in parser.entries:
            check_search_cancelled(cancel_event)
            url = urljoin(self.listing_url, entry["href"])
            if url in seen_urls:
                continue
            seen_urls.add(url)
            title = entry["title"].strip()
            title = re.sub(
                r"\s+(?:Full time|Part time|Freelance|Contract|Temporary)$",
                "",
                title,
                flags=re.IGNORECASE,
            )
            description = entry["description"].strip().lstrip("✨ ").strip()
            if not title:
                continue
            searchable = f"{title} {description}".casefold()
            if terms and not any(term in searchable for term in terms):
                continue
            full_description = _get_full_description(
                url,
                description,
                cancel_event,
            )
            visible_text = entry["text"]
            modality = _modality(visible_text)
            jobs.append(
                self.build_job(
                    title=title,
                    company=entry["company"] or "No especificada",
                    url=url,
                    location=_location(visible_text),
                    modality=modality,
                    salary_raw=_salary(visible_text),
                    contract_raw=_contract(visible_text),
                    description=full_description or description or visible_text,
                )
            )
            if len(jobs) >= limit:
                break
        return jobs


def _is_job_url(value: str) -> bool:
    if not value:
        return False
    path = urlparse(value).path
    return (
        path.startswith("/jobs/programming/")
        or path.startswith("/empleos/programacion/")
    )


def _search_terms(query: str) -> tuple[str, ...]:
    excluded = {
        "trabajo", "empleo", "empleos", "vacante", "vacantes", "oferta",
        "ofertas", "laboral", "busca", "buscar", "encuentra", "remoto",
        "remota", "remote", "hibrido", "hibrida", "hybrid", "presencial",
        "colombia", "colombiano", "colombiana", "latam", "en", "de", "para",
    }
    return tuple(
        word.casefold()
        for word in re.findall(r"[\w+#.]+", query, flags=re.UNICODE)
        if len(word) > 1 and word.casefold() not in excluded
    )


def _modality(text: str) -> str:
    normalized = text.casefold()
    if "hybrid" in normalized or "partly from home" in normalized:
        return "Híbrido"
    if "remote" in normalized or "remoto" in normalized:
        return "Remoto"
    return "No especificada"


def _location(text: str) -> str:
    remote = re.search(r"Remote\s*(\([^)]*\))?", text, flags=re.IGNORECASE)
    if remote:
        return ("Remoto " + (remote.group(1) or "")).strip()
    hybrid = re.search(
        r"partly from home and partly at the office in:\s*(.*?)(?:\s*\(|$)",
        text,
        flags=re.IGNORECASE,
    )
    if hybrid:
        return hybrid.group(1).strip()
    hybrid = re.search(
        r"·\s*(.*?)(?:\s+This job is performed|\s+New\b|"
        r"\s+\d[\d,.]*\s*(?:USD|CLP|COP)|$)",
        text,
        flags=re.IGNORECASE,
    )
    if hybrid:
        location = re.sub(r"\s*\(Hybrid\)$", "", hybrid.group(1).strip(" ·"), flags=re.I)
        if location:
            return location
    return "No especificada"


def _salary(text: str) -> str:
    match = re.search(
        r"\d[\d,.]*\s*-\s*\d[\d,.]*\s*(?:USD|CLP|COP)(?:/\w+)?"
        r"|\d[\d,.]*\s*(?:USD|CLP|COP)(?:/\w+)?",
        text,
        flags=re.IGNORECASE,
    )
    return match.group(0) if match else ""


def _contract(text: str) -> str:
    match = re.search(
        r"\b(?:Full time|Part time|Freelance|Contract|Temporary)\b",
        text,
        flags=re.IGNORECASE,
    )
    return match.group(0) if match else ""


def _get_full_description(
    url: str,
    summary: str,
    cancel_event: Event | None = None,
) -> str:
    try:
        parser = _DetailParser()
        parser.feed(request_public_html(url, cancel_event))
    except RuntimeError as error:
        log_process(
            "jobs.getonboard",
            f"Detalle no disponible para {url}: {error}",
            status="WARN",
        )
        return summary
    return "\n".join(parser.sections)
