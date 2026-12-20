"""Adaptador Core para el módulo de música de escritorio."""

from __future__ import annotations

from collections.abc import Callable

from core.contracts import EventHandler, ModuleRequest, ModuleResponse
from modules.music_module.genre_metadata import MusicBrainzGenreResolver
from modules.music_module.music_controller import ThaniaMusicController
from modules.music_module.storage.library import MusicLibrary


class MusicModule:
    """Conecta el ciclo de vida de Core con el controlador musical."""

    module_id = "musica"

    def __init__(self) -> None:
        library = MusicLibrary()
        self._controller = ThaniaMusicController(
            music_library=library,
            genre_resolver=MusicBrainzGenreResolver(library),
        )

    def start(self) -> None:
        """Inicia el controlador del reproductor."""
        self._controller.start()

    def handle(
        self,
        request: ModuleRequest,
        emit: EventHandler | None,
    ) -> ModuleResponse:
        """Delega las solicitudes de Core al controlador musical."""
        return self._controller.handle(request, emit)

    def stop(self) -> None:
        """Detiene el controlador y libera sus recursos."""
        self._controller.stop()

    def is_busy(self) -> bool:
        """Indica si el controlador tiene búsquedas o audio en curso."""
        return self._controller.is_busy()

    def set_status_callback(
        self,
        callback: Callable[[str], None] | None,
    ) -> None:
        """Conecta el estado del reproductor con la interfaz."""
        self._controller.set_status_callback(callback)

    def set_music_preferences_provider(
        self,
        provider: Callable[[], list[str]] | None,
    ) -> None:
        """Conecta la lectura de preferencias musicales."""
        self._controller.set_music_preferences_provider(provider)
