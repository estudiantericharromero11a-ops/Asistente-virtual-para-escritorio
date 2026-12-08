"""Gestión de activación diferida e inactividad de los módulos."""

import threading

from core.process_log import log_process
from core.registry import ModuleRegistry


class ModuleLifecycle:
    """Activa módulos al despachar y los descarga tras un periodo inactivo."""

    def __init__(
        self,
        registry: ModuleRegistry,
        *,
        idle_timeout: float = 120,
    ) -> None:
        if idle_timeout <= 0:
            raise ValueError("El tiempo de inactividad debe ser positivo")
        self._registry = registry
        self._idle_timeout = idle_timeout
        self._started_modules: list[str] = []
        self._in_flight: dict[str, int] = {}
        self._in_flight_threads: dict[int, int] = {}
        self._idle_timers: dict[str, threading.Timer] = {}
        self._idle_generations: dict[str, int] = {}
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._running = False
        self._stopping = False

    @property
    def running(self) -> bool:
        """Indica si el coordinador acepta solicitudes."""
        with self._lock:
            return self._running and not self._stopping

    @property
    def stopping(self) -> bool:
        """Indica si el coordinador está cerrándose."""
        with self._lock:
            return self._stopping

    def is_started(self, module_id: str) -> bool:
        """Indica si el módulo tiene sus recursos activos."""
        with self._lock:
            return module_id in self._started_modules

    def start(self) -> None:
        """Activa el coordinador sin iniciar módulos todavía."""
        with self._lock:
            if self._running or self._stopping:
                raise RuntimeError("El Core ya está iniciado o cerrándose")
            self._running = True
        log_process(
            "core.lifecycle",
            "Core listo; los módulos se iniciarán bajo demanda",
            status="OK",
        )

    def acquire(self, module_id: str) -> None:
        """Inicia el módulo si hace falta y registra una solicitud en curso."""
        with self._lock:
            if self._stopping:
                raise RuntimeError("El Core se está cerrando")
            if not self._running:
                raise RuntimeError("El Core no está iniciado")
            self._cancel_idle_timer(module_id)
            if module_id not in self._started_modules:
                module = self._registry.get_module(module_id)
                log_process(
                    "core.lifecycle",
                    f"Iniciando módulo bajo demanda: {module_id}",
                    status="RUN",
                )
                try:
                    module.start()
                except Exception as error:
                    log_process(
                        "core.lifecycle",
                        f"Falló el inicio de '{module_id}': "
                        f"{type(error).__name__}: {error}",
                        status="ERROR",
                    )
                    raise
                self._started_modules.append(module_id)
                log_process(
                    "core.lifecycle",
                    f"Módulo iniciado: {module_id}",
                    status="OK",
                )
            self._in_flight[module_id] = (
                self._in_flight.get(module_id, 0) + 1
            )
            thread_id = threading.get_ident()
            self._in_flight_threads[thread_id] = (
                self._in_flight_threads.get(thread_id, 0) + 1
            )

    def release(self, module_id: str) -> None:
        """Programa la descarga cuando termina la última solicitud activa."""
        with self._lock:
            active_requests = self._in_flight.get(module_id, 0)
            if active_requests < 1:
                raise RuntimeError(
                    f"El módulo '{module_id}' no tiene solicitudes activas"
                )
            thread_id = threading.get_ident()
            active_thread_requests = self._in_flight_threads.get(thread_id, 0)
            if active_thread_requests < 1:
                raise RuntimeError(
                    "La solicitud debe liberarse desde el hilo que la inició"
                )
            if active_thread_requests == 1:
                del self._in_flight_threads[thread_id]
            else:
                self._in_flight_threads[thread_id] = active_thread_requests - 1
            if active_requests == 1:
                del self._in_flight[module_id]
                if self._stopping:
                    if not self._in_flight:
                        self._condition.notify_all()
                elif self._running:
                    self._schedule_idle_stop(module_id)
                return
            self._in_flight[module_id] = active_requests - 1

    def _schedule_idle_stop(self, module_id: str) -> None:
        self._cancel_idle_timer(module_id)
        generation = self._idle_generations.get(module_id, 0) + 1
        self._idle_generations[module_id] = generation
        timer = threading.Timer(
            self._idle_timeout,
            self._stop_if_idle,
            args=(module_id, generation),
        )
        timer.daemon = True
        self._idle_timers[module_id] = timer
        timer.start()

    def _cancel_idle_timer(self, module_id: str) -> None:
        self._idle_generations[module_id] = (
            self._idle_generations.get(module_id, 0) + 1
        )
        timer = self._idle_timers.pop(module_id, None)
        if timer is not None:
            timer.cancel()

    def _stop_if_idle(self, module_id: str, generation: int) -> None:
        with self._lock:
            if self._idle_generations.get(module_id) != generation:
                return
            self._idle_timers.pop(module_id, None)
            if (
                not self._running
                or module_id not in self._started_modules
                or self._in_flight.get(module_id, 0) > 0
            ):
                return

            module = self._registry.get_module(module_id)
            busy_check = getattr(module, "is_busy", None)
            if callable(busy_check):
                try:
                    if busy_check():
                        log_process(
                            "core.lifecycle",
                            f"Se mantiene '{module_id}' activo por trabajo "
                            "en segundo plano",
                            status="RUN",
                        )
                        self._schedule_idle_stop(module_id)
                        return
                except Exception as error:
                    log_process(
                        "core.lifecycle",
                        f"No se pudo comprobar si '{module_id}' está ocupado: "
                        f"{type(error).__name__}: {error}",
                        status="ERROR",
                    )
                    self._schedule_idle_stop(module_id)
                    return

            try:
                module.stop()
            except Exception as error:
                log_process(
                    "core.lifecycle",
                    f"Falló la descarga de '{module_id}': "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                self._schedule_idle_stop(module_id)
                return

            self._started_modules.remove(module_id)
            log_process(
                "core.lifecycle",
                f"Módulo descargado por inactividad: {module_id}",
                status="OK",
            )

    def stop(self) -> None:
        """Drena solicitudes activas y detiene los módulos en orden inverso."""
        with self._condition:
            if self._in_flight_threads.get(threading.get_ident(), 0):
                raise RuntimeError(
                    "No se puede cerrar Core desde una solicitud activa"
                )
            if self._stopping:
                while self._stopping:
                    self._condition.wait()
                if self._started_modules:
                    raise RuntimeError(
                        "El cierre anterior terminó con módulos aún activos"
                    )
                return

            self._stopping = True
            try:
                for module_id in tuple(self._idle_timers):
                    self._cancel_idle_timer(module_id)
                while self._in_flight:
                    self._condition.wait()

                self._running = False
                errores: list[Exception] = []
                fallidos: list[str] = []
                for module_id in reversed(self._started_modules):
                    log_process(
                        "core.lifecycle",
                        f"Deteniendo módulo: {module_id}",
                        status="RUN",
                    )
                    try:
                        self._registry.get_module(module_id).stop()
                    except Exception as error:
                        log_process(
                            "core.lifecycle",
                            f"Error al detener '{module_id}': "
                            f"{type(error).__name__}: {error}",
                            status="ERROR",
                        )
                        errores.append(error)
                        fallidos.append(module_id)
                    else:
                        log_process(
                            "core.lifecycle",
                            f"Módulo detenido: {module_id}",
                            status="OK",
                        )

                self._started_modules = list(reversed(fallidos))
                self._running = bool(self._started_modules)
            finally:
                self._stopping = False
                self._condition.notify_all()

        if errores:
            raise ExceptionGroup(
                "Uno o más módulos fallaron al detenerse",
                errores,
            )
