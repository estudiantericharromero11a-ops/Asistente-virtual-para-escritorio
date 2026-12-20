"""Contratos neutrales que usan el Core y los módulos funcionales."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Protocol


def _snapshot_payload(payload: Mapping[str, object]) -> Mapping[str, object]:
    """Valida y crea una copia superficial de solo lectura del payload."""
    if not isinstance(payload, Mapping):
        raise TypeError("El payload debe ser un mapa")
    snapshot = dict(payload)
    if any(not isinstance(key, str) for key in snapshot):
        raise TypeError("Las claves del payload deben ser texto")
    return MappingProxyType(snapshot)


@dataclass(frozen=True)
class ModuleRequest:
    """Solicitud genérica dirigida a un módulo.

    Attributes:
        action: Operación que el módulo debe realizar.
        payload: Datos de entrada definidos por el contrato de esa operación.
            Core valida el mapa, pero no interpreta sus campos de dominio; cada
            módulo los valida y administra.
    """

    action: str
    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("La acción debe ser texto no vacío")
        object.__setattr__(self, "payload", _snapshot_payload(self.payload))


@dataclass(frozen=True)
class ModuleResponse:
    """Respuesta genérica devuelta por un módulo.

    Attributes:
        payload: Datos de salida de la operación solicitada. Core comprueba el
            tipo de respuesta, pero no interpreta este contenido.
    """

    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", _snapshot_payload(self.payload))


@dataclass(frozen=True)
class ModuleEvent:
    """Evento que un módulo emite mientras procesa una solicitud.

    Attributes:
        source: Identificador del módulo que originó el evento.
        name: Nombre del evento, independiente de su implementación.
        payload: Datos asociados al evento.
    """

    source: str
    name: str
    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("El origen del evento debe ser texto no vacío")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("El nombre del evento debe ser texto no vacío")
        object.__setattr__(self, "payload", _snapshot_payload(self.payload))


EventHandler = Callable[[ModuleEvent], None]
RequestRouter = Callable[[ModuleRequest], ModuleRequest | None]


class Module(Protocol):
    """Interfaz estable para los módulos que coordina el Core."""

    module_id: str

    def start(self) -> None:
        """Prepara los recursos del módulo.

        Si falla durante la preparación, debe liberar los recursos parciales
        antes de propagar la excepción.
        """
        ...

    def handle(
        self, request: ModuleRequest, emit: EventHandler | None
    ) -> ModuleResponse:
        """Procesa una solicitud y puede emitir eventos durante su ejecución."""
        ...

    def stop(self) -> None:
        """Libera los recursos del módulo."""
        ...
