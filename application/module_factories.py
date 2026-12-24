"""Fábricas diferidas para los módulos funcionales de THANIA."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from core.contracts import ModuleRequest
from core.core import Core
from modules.model_settings import ModelPreferences

if TYPE_CHECKING:
    from modules.IA_module.adapter import IAModule
    from modules.IA_module.conversation_store import ConversationStore
    from modules.memory_module import MemoryModule
    from modules.music_module.adapter import MusicModule
    from modules.voice_module.adapter import VoiceModule
    from modules.voice_module.parser import VoiceCommand


def register_lazy_modules(
    core: Core,
    model_preferences: ModelPreferences,
    *,
    music_status_callback: Callable[[str], None],
    music_preferences_provider: Callable[[], list[str]],
    conversation_store: ConversationStore | None = None,
    voice_utterance_callback: Callable[[str], None] | None = None,
    voice_status_callback: Callable[[dict[str, object]], None] | None = None,
    voice_command_callback: Callable[[VoiceCommand, str], None] | None = None,
) -> None:
    """Registra fábricas sin importar ni construir módulos funcionales."""

    def create_memory_module() -> MemoryModule:
        from modules.memory_module import MemoryModule

        return MemoryModule(model_preferences=model_preferences)

    def create_ia_module() -> IAModule:
        from modules.IA_module.adapter import IAModule

        return IAModule(
            model_preferences=model_preferences,
            memory_dispatcher=lambda request: core.dispatch("memoria", request),
            conversation_store=conversation_store,
        )

    def create_music_module() -> MusicModule:
        from modules.music_module.adapter import MusicModule

        module = MusicModule()
        module.set_music_preferences_provider(music_preferences_provider)
        module.set_status_callback(music_status_callback)
        return module

    def create_voice_module() -> VoiceModule:
        from modules.voice_module.adapter import VoiceModule

        return VoiceModule(
            utterance_callback=voice_utterance_callback,
            status_callback=voice_status_callback,
            command_callback=voice_command_callback,
            music_state_provider=lambda: (
                core.dispatch(
                    "musica",
                    ModuleRequest("player_state"),
                ).payload
                if core.is_module_active("musica")
                else {}
            ),
        )

    core.register_module_factory("memoria", create_memory_module)
    core.register_module_factory("ia", create_ia_module)
    core.register_module_factory("musica", create_music_module)
    core.register_module_factory("voz", create_voice_module)
