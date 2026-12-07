"""Registro de módulos y reglas de enrutamiento del coordinador."""

from collections.abc import Callable

from core.contracts import Module, RequestRouter
from core.process_log import log_process


class ModuleRegistry:
    """Almacena instancias, fábricas diferidas y reglas de enrutamiento."""

    def __init__(self) -> None:
        self._modules: dict[str, Module] = {}
        self._factories: dict[str, Callable[[], Module]] = {}
        self._routes: list[tuple[str, RequestRouter]] = []

    def register_module(self, module: Module) -> None:
        """Valida y añade un módulo al registro."""
        module_id = getattr(module, "module_id", None)
        module_id = self._validate_module_id(module_id)
        if module_id in self._modules or module_id in self._factories:
            raise ValueError(f"El módulo '{module_id}' ya está registrado")
        self._validate_module(module, module_id)

        self._modules[module_id] = module
        log_process("core.registry", f"Módulo registrado: {module_id}", status="OK")

    def register_factory(
        self,
        module_id: str,
        factory: Callable[[], Module],
    ) -> None:
        """Registra una fábrica que crea el módulo en su primer despacho."""
        module_id = self._validate_module_id(module_id)
        if module_id in self._modules or module_id in self._factories:
            raise ValueError(f"El módulo '{module_id}' ya está registrado")
        if not callable(factory):
            raise TypeError("La fábrica del módulo debe ser invocable")
        self._factories[module_id] = factory
        log_process(
            "core.registry",
            f"Fábrica de módulo registrada: {module_id}",
            status="OK",
        )

    @staticmethod
    def _validate_module_id(module_id: object) -> str:
        if not isinstance(module_id, str) or not module_id.strip():
            raise ValueError("El módulo debe tener un identificador no vacío")
        if module_id != module_id.strip():
            raise ValueError(
                "El identificador del módulo no puede tener espacios externos"
            )
        return module_id

    @staticmethod
    def _validate_module(module: Module, module_id: str) -> None:
        actual_id = getattr(module, "module_id", None)
        if actual_id != module_id:
            raise ValueError(
                f"La fábrica de '{module_id}' creó un módulo con ID "
                f"'{actual_id}'"
            )
        for method_name in ("start", "handle", "stop"):
            if not callable(getattr(module, method_name, None)):
                raise TypeError(
                    f"El módulo '{module_id}' debe implementar {method_name}()"
                )

    def register_route(self, module_id: str, router: RequestRouter) -> None:
        """Añade una regla y verifica que su módulo destino exista."""
        if not self.has_module(module_id):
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
        """Obtiene o crea la instancia registrada del módulo."""
        if module_id in self._modules:
            return self._modules[module_id]
        factory = self._factories.get(module_id)
        if factory is None:
            raise KeyError(f"El módulo '{module_id}' no está registrado") from None
        try:
            module = factory()
            self._validate_module(module, module_id)
        except Exception as error:
            log_process(
                "core.registry",
                f"Falló la creación diferida de '{module_id}': "
                f"{type(error).__name__}: {error}",
                status="ERROR",
            )
            raise
        self._modules[module_id] = module
        self._factories.pop(module_id)
        log_process(
            "core.registry",
            f"Instancia diferida creada: {module_id} "
            f"({type(module).__module__}.{type(module).__qualname__})",
            status="OK",
        )
        return module

    def has_module(self, module_id: str) -> bool:
        """Indica si el identificador está registrado."""
        return module_id in self._modules or module_id in self._factories

    def modules(self) -> tuple[tuple[str, Module], ...]:
        """Devuelve las instancias ya creadas, en orden de alta."""
        return tuple(self._modules.items())

    def routes(self) -> tuple[tuple[str, RequestRouter], ...]:
        """Devuelve las reglas en orden de evaluación."""
        return tuple(self._routes)
