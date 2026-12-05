"""Gestión del inicio y cierre de los módulos registrados."""

from core.registry import ModuleRegistry
from core.process_log import log_process


class ModuleLifecycle:
    """Inicia y detiene módulos en orden seguro."""

    def __init__(self, registry: ModuleRegistry) -> None:
        self._registry = registry
        self._started_modules: list[str] = []
        self._running = False

    @property
    def running(self) -> bool:
        """Indica si el coordinador está activo."""
        return self._running

    def is_started(self, module_id: str) -> bool:
        """Indica si el módulo terminó correctamente su inicialización."""
        return module_id in self._started_modules

    def start(self) -> None:
        """Inicia todos los módulos y limpia los ya iniciados si alguno falla."""
        if self._running:
            raise RuntimeError("El Core ya está iniciado")

        self._running = True
        try:
            for module_id, module in self._registry.modules():
                log_process(
                    "core.lifecycle", f"Iniciando módulo: {module_id}", status="RUN"
                )
                module.start()
                self._started_modules.append(module_id)
                log_process(
                    "core.lifecycle", f"Módulo iniciado: {module_id}", status="OK"
                )
        except Exception as start_error:
            log_process(
                "core.lifecycle",
                f"Falló el inicio de un módulo: {type(start_error).__name__}",
                status="ERROR",
            )
            try:
                self.stop()
            except Exception as stop_error:
                raise ExceptionGroup(
                    "Fallaron el inicio y la limpieza de los módulos",
                    [start_error, stop_error],
                )
            raise

    def stop(self) -> None:
        """Detiene módulos en orden inverso y conserva los fallidos para reintento."""
        errores: list[Exception] = []
        fallidos: list[str] = []
        for module_id in reversed(self._started_modules):
            log_process(
                "core.lifecycle", f"Deteniendo módulo: {module_id}", status="RUN"
            )
            try:
                self._registry.get_module(module_id).stop()
            except Exception as error:
                log_process(
                    "core.lifecycle",
                    f"Error al detener '{module_id}': {type(error).__name__}",
                    status="ERROR",
                )
                errores.append(error)
                fallidos.append(module_id)
            else:
                log_process(
                    "core.lifecycle", f"Módulo detenido: {module_id}", status="OK"
                )

        self._started_modules = list(reversed(fallidos))
        self._running = bool(self._started_modules)
        if errores:
            raise ExceptionGroup("Uno o más módulos fallaron al detenerse", errores)
