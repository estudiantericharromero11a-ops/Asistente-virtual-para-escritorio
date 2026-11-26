"""Fachada pública que coordina los servicios internos de Core."""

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

    def __init__(self) -> None:
        """Crea el registro, el ciclo de vida y el despachador."""
        self._registry = ModuleRegistry()
        self._lifecycle = ModuleLifecycle(self._registry)
        self._dispatcher = ModuleDispatcher(self._registry, self._lifecycle)

    def register_module(self, module: Module) -> None:
        """Registra un módulo antes del inicio del coordinador."""
        if self._lifecycle.running:
            raise RuntimeError("No se pueden registrar módulos después del inicio")
        self._registry.register_module(module)

    def register_route(self, module_id: str, router: RequestRouter) -> None:
        """Registra una regla de enrutamiento hacia un módulo existente."""
        if self._lifecycle.running:
            raise RuntimeError("No se pueden registrar rutas después del inicio")
        self._registry.register_route(module_id, router)

    def start(self) -> None:
        """Inicia los módulos registrados."""
        self._lifecycle.start()

    def dispatch(
        self,
        module_id: str,
        request: ModuleRequest,
        emit: EventHandler | None = None,
    ) -> ModuleResponse:
        """Despacha una solicitud al módulo indicado."""
        return self._dispatcher.dispatch(module_id, request, emit)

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
