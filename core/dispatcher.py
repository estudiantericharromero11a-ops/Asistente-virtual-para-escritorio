"""Despacho directo y enrutado de solicitudes a módulos."""

from core.contracts import (
    EventHandler,
    ModuleEvent,
    ModuleRequest,
    ModuleResponse,
)
from core.lifecycle import ModuleLifecycle
from core.registry import ModuleRegistry
from core.process_log import log_process


class ModuleDispatcher:
    """Valida el destino y delega solicitudes a módulos activos."""

    def __init__(
        self,
        registry: ModuleRegistry,
        lifecycle: ModuleLifecycle,
    ) -> None:
        self._registry = registry
        self._lifecycle = lifecycle

    def dispatch(
        self,
        module_id: str,
        request: ModuleRequest,
        emit: EventHandler | None = None,
        *,
        log_request: bool = True,
    ) -> ModuleResponse:
        """Envía una solicitud al módulo especificado."""
        if not isinstance(request, ModuleRequest):
            raise TypeError("La solicitud debe ser ModuleRequest")
        if not self._registry.has_module(module_id):
            raise KeyError(f"El módulo '{module_id}' no está registrado")
        self._lifecycle.acquire(module_id)
        try:
            module = self._registry.get_module(module_id)
            cantidad_eventos = 0

            def reenviar_evento(evento: ModuleEvent) -> None:
                """Cuenta los eventos y los devuelve al solicitante."""
                nonlocal cantidad_eventos
                if not isinstance(evento, ModuleEvent):
                    raise TypeError(
                        f"El módulo '{module_id}' debe emitir ModuleEvent"
                    )
                if evento.source != module_id:
                    raise ValueError(
                        f"El evento del módulo '{module_id}' declara un origen "
                        f"distinto: '{evento.source}'"
                    )
                cantidad_eventos += 1
                if emit is not None:
                    emit(evento)

            if log_request:
                log_process(
                    "core.dispatcher",
                    f"Enviando acción '{request.action}' al módulo "
                    f"'{module_id}'",
                    status="RUN",
                )
            try:
                respuesta = module.handle(request, reenviar_evento)
                if not isinstance(respuesta, ModuleResponse):
                    raise TypeError(
                        f"El módulo '{module_id}' debe devolver ModuleResponse"
                    )
            except Exception as error:
                log_process(
                    "core.dispatcher",
                    f"Error en '{module_id}.{request.action}': "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                raise
            if log_request:
                log_process(
                    "core.dispatcher",
                    f"Acción completada por '{module_id}'; "
                    f"eventos={cantidad_eventos}",
                    status="OK",
                )
            return respuesta
        finally:
            self._lifecycle.release(module_id)

    def dispatch_routed(
        self,
        default_module_id: str,
        request: ModuleRequest,
        emit: EventHandler | None = None,
    ) -> ModuleResponse:
        """Despacha al primer destino coincidente o al módulo predeterminado."""
        if not isinstance(request, ModuleRequest):
            raise TypeError("La solicitud debe ser ModuleRequest")
        if not self._lifecycle.running:
            raise RuntimeError("El Core no está iniciado")

        for module_id, router in self._registry.routes():
            solicitud_enrutada = router(request)
            if solicitud_enrutada is None:
                continue
            if not isinstance(solicitud_enrutada, ModuleRequest):
                raise TypeError(
                    f"La ruta hacia '{module_id}' debe devolver ModuleRequest "
                    "o None"
                )
            log_process(
                "core.dispatcher",
                f"Solicitud '{request.action}' enrutada al módulo '{module_id}'",
                status="OK",
            )
            return self.dispatch(module_id, solicitud_enrutada, emit)

        log_process(
            "core.dispatcher",
            f"Sin ruta coincidente; usando módulo '{default_module_id}'",
        )
        return self.dispatch(default_module_id, request, emit)
