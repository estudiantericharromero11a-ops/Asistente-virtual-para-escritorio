"""Contratos neutrales que usan el Core y los módulos funcionales."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ModuleRequest:
    """Solicitud genérica dirigida a un módulo.

    Attributes:
        action: Operación que el módulo debe realizar.
        payload: Datos de entrada definidos por el contrato de esa operación.
    """

    action: str
    payload: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ModuleResponse:
    """Respuesta genérica devuelta por un módulo.

    Attributes:
        payload: Datos de salida de la operación solicitada.
    """

    payload: Mapping[str, object] = field(default_factory=dict)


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
