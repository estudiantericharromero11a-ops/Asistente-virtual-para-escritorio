"""Contrato y utilidades compartidas para fuentes de empleo."""

import hashlib
import re
import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from html.parser import HTMLParser
from threading import Event
from urllib.parse import urlparse

from modules.job_module.cancellation import check_search_cancelled
from modules.job_module.models import Job

_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_BY_HOST: dict[str, float] = {}


class JobScraper(ABC):
    """Interfaz para un adaptador de una fuente de ofertas."""

    source: str

    @abstractmethod
    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        cancel_event: Event | None = None,
    ) -> list[Job]:
        """Obtiene y normaliza ofertas sin descargarlas ni eludir controles."""

    def build_job(
        self,
        *,
        title: str,
        company: str = "No especificada",
        url: str,
        location: str = "No especificada",
        modality: str = "No especificada",
        salary_raw: str = "",
        contract_raw: str = "",
        description: str = "",
    ) -> Job:
        canonical_url = url.strip()
        if not canonical_url.startswith(("http://", "https://")):
            raise ValueError(f"URL inválida en {self.source}: {canonical_url!r}")
        source_host = urlparse(canonical_url).netloc.casefold()
        source_name = self.source.casefold().replace(" ", "")
        if source_name == "getonboard":
            source_name = "getonbrd"
        if source_name not in source_host.replace(".", ""):
            raise ValueError(
                f"La URL de la oferta no pertenece a {self.source}: {canonical_url}"
            )
        identity = hashlib.sha256(
            f"{self.source}:{canonical_url}".encode("utf-8")
        ).hexdigest()
        return Job(
            id=identity,
            title=_clean_text(title),
            company=_clean_text(company) or "No especificada",
            source=self.source,
            url=canonical_url,
            location=_clean_text(location) or "No especificada",
            modality=_clean_text(modality) or "No especificada",
            salary_raw=_clean_text(salary_raw),
            contract_raw=_clean_text(contract_raw),
            description=_clean_text(description),
            extracted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def html_to_text(value: str) -> str:
    """Elimina etiquetas HTML de descripciones JSON-LD."""
    parser = _TextExtractor()
    parser.feed(value)
    return _clean_text(" ".join(parser.parts))


def request_public_html(url: str, cancel_event: Event | None = None) -> str:
    """Obtiene HTML público con espera mínima por host y tiempo límite."""
    import requests

    check_search_cancelled(cancel_event)
    host = urlparse(url).netloc.casefold()
    with _REQUEST_LOCK:
        elapsed = time.monotonic() - _LAST_REQUEST_BY_HOST.get(host, 0)
        if elapsed < 1:
            time.sleep(1 - elapsed)
        try:
            response = requests.get(
                url,
                headers={
                    "Accept": "text/html",
                    "User-Agent": (
                        "THANIA-job-search/1.0 "
                        "(public listings; contact: local app)"
                    ),
                },
                timeout=(5, 20),
            )
            response.raise_for_status()
            check_search_cancelled(cancel_event)
        except requests.RequestException as error:
            raise RuntimeError(f"No se pudo consultar {host}: {error}") from error
        finally:
            _LAST_REQUEST_BY_HOST[host] = time.monotonic()
    return response.text


def _clean_text(value: object) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text
