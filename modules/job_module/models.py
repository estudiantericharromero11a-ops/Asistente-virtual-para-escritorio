"""Modelos y reglas de dominio para la búsqueda de empleo."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class UserProfile:
    """Preferencias locales usadas para ordenar las vacantes."""

    skills: tuple[str, ...] = ()
    seniority: str = "No especificado"
    modality: str = "Cualquiera"
    location: str = "Colombia"
    minimum_salary: int | None = None


@dataclass(frozen=True)
class RedFlag:
    """Alerta detectada con la evidencia textual de la oferta."""

    label: str
    evidence: str


@dataclass(frozen=True)
class Job:
    """Oferta normalizada y enriquecida por el clasificador local."""

    id: str
    title: str
    company: str
    source: str
    url: str
    location: str
    modality: str
    salary_raw: str
    contract_raw: str
    description: str
    extracted_at: str
    category: str = "Otro"
    seniority: str = "No especificado"
    stack: tuple[str, ...] = ()
    salary_transparent: bool = False
    contract_detected: str = "No especificado"
    risk_score: int = 0
    risk_level: str = "Bajo"
    red_flags: tuple[RedFlag, ...] = field(default_factory=tuple)
    explanation: str = ""
    profile_match: int = 0

    @property
    def es_red_flag(self) -> bool:
        """Indica si el clasificador detectó al menos una alerta."""
        return bool(self.red_flags)
