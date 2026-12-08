"""Fachada pública que coordina los servicios internos de Core."""

from collections.abc import Callable

from core.contracts import (
    EventHandler,
    Module,
    ModuleRequest,
    ModuleResponse,
    RequestRouter,
)
from core.dispatcher import ModuleDispatcher
from core.lifecycle import ModuleLifecycle
from core.registry import ModuleRegistry


class Core:
    """Coordina registro, ciclo de vida y despacho sin conocer módulos concretos.

    La implementación se divide en componentes internos para facilitar su
    mantenimiento. La API pública de ``Core`` se conserva para el lanzador.
    """

    def __init__(self, *, idle_timeout: float = 120) -> None:
        """Crea el registro, el ciclo de vida y el despachador."""
        self._registry = ModuleRegistry()
        self._lifecycle = ModuleLifecycle(
            self._registry,
            idle_timeout=idle_timeout,
        )
        self._dispatcher = ModuleDispatcher(self._registry, self._lifecycle)

    def register_module(self, module: Module) -> None:
        """Registra un módulo antes del inicio del coordinador."""
        if self._lifecycle.running or self._lifecycle.stopping:
            raise RuntimeError("No se pueden registrar módulos después del inicio")
        self._registry.register_module(module)

    def register_module_factory(
        self,
        module_id: str,
        factory: Callable[[], Module],
    ) -> None:
        """Registra una fábrica que se ejecuta al usar el módulo por primera vez."""
        if self._lifecycle.running or self._lifecycle.stopping:
            raise RuntimeError("No se pueden registrar módulos después del inicio")
        self._registry.register_factory(module_id, factory)

    def register_route(self, module_id: str, router: RequestRouter) -> None:
        """Registra una regla de enrutamiento hacia un módulo existente."""
        if self._lifecycle.running or self._lifecycle.stopping:
            raise RuntimeError("No se pueden registrar rutas después del inicio")
        self._registry.register_route(module_id, router)

    def start(self) -> None:
        """Inicia el coordinador sin construir los módulos diferidos."""
        self._lifecycle.start()

    def dispatch(
        self,
        module_id: str,
        request: ModuleRequest,
        emit: EventHandler | None = None,
        *,
        log_request: bool = True,
    ) -> ModuleResponse:
        """Despacha una solicitud al módulo indicado."""
        return self._dispatcher.dispatch(
            module_id,
            request,
            emit,
            log_request=log_request,
        )

    def is_module_active(self, module_id: str) -> bool:
        """Indica si el módulo ya inició y aún no se ha descargado."""
        return self._lifecycle.is_started(module_id)

    def dispatch_routed(
        self,
        default_module_id: str,
        request: ModuleRequest,
        emit: EventHandler | None = None,
    ) -> ModuleResponse:
        """Enruta la solicitud y usa el módulo predeterminado si no hay coincidencia."""
        return self._dispatcher.dispatch_routed(
            default_module_id,
            request,
            emit,
        )

    def stop(self) -> None:
        """Detiene los módulos iniciados."""
        self._lifecycle.stop()
