"""Registro de módulos y reglas de enrutamiento del coordinador."""

from core.contracts import Module, RequestRouter
from core.process_log import log_process


class ModuleRegistry:
    """Almacena módulos y rutas sin ejecutar su ciclo de vida."""

    def __init__(self) -> None:
        self._modules: dict[str, Module] = {}
        self._routes: list[tuple[str, RequestRouter]] = []

    def register_module(self, module: Module) -> None:
        """Valida y añade un módulo al registro."""
        module_id = getattr(module, "module_id", None)
        if not isinstance(module_id, str) or not module_id.strip():
            raise ValueError("El módulo debe tener un identificador no vacío")
        if module_id != module_id.strip():
            raise ValueError(
                "El identificador del módulo no puede tener espacios externos"
            )
        if module_id in self._modules:
            raise ValueError(f"El módulo '{module_id}' ya está registrado")
        for method_name in ("start", "handle", "stop"):
            if not callable(getattr(module, method_name, None)):
                raise TypeError(
                    f"El módulo '{module_id}' debe implementar {method_name}()"
                )

        self._modules[module_id] = module
        log_process("core.registry", f"Módulo registrado: {module_id}", status="OK")

    def register_route(self, module_id: str, router: RequestRouter) -> None:
        """Añade una regla y verifica que su módulo destino exista."""
        if module_id not in self._modules:
            raise KeyError(f"El módulo '{module_id}' no está registrado")
        if not callable(router):
            raise TypeError("El enrutador debe ser invocable")

        self._routes.append((module_id, router))
        log_process(
            "core.registry",
            f"Ruta registrada hacia el módulo: {module_id}",
            status="OK",
        )

    def get_module(self, module_id: str) -> Module:
        """Devuelve el módulo registrado o eleva ``KeyError``."""
        try:
            return self._modules[module_id]
        except KeyError:
            raise KeyError(f"El módulo '{module_id}' no está registrado") from None

    def has_module(self, module_id: str) -> bool:
        """Indica si el identificador está registrado."""
        return module_id in self._modules

    def modules(self) -> tuple[tuple[str, Module], ...]:
        """Devuelve una instantánea del registro en orden de alta."""
        return tuple(self._modules.items())

    def routes(self) -> tuple[tuple[str, RequestRouter], ...]:
        """Devuelve las reglas en orden de evaluación."""
        return tuple(self._routes)
