"""Pruebas de importación y construcción diferida de servicios."""

import subprocess
import sys
import unittest
from pathlib import Path


class ApplicationLazyImportTests(unittest.TestCase):
    def test_functional_modules_load_only_when_dispatched(self) -> None:
        script = """
import sys

import main
assert "requests" not in sys.modules

from application.chat_router import ChatRouter
from application.module_factories import register_lazy_modules
from core.contracts import ModuleRequest
from core.core import Core
from modules.model_settings import ModelPreferences

for module in (
    "modules.IA_module.adapter",
    "modules.memory_module.adapter",
    "modules.music_module.adapter",
    "modules.music_module.music_controller",
    "modules.job_module.adapter",
):
    assert module not in sys.modules, module

status_callback = lambda _message: None
preferences_provider = lambda: []
core = Core()
register_lazy_modules(
    core,
    ModelPreferences(),
    music_status_callback=status_callback,
    music_preferences_provider=preferences_provider,
)
core.start()
for module in (
    "modules.IA_module.adapter",
    "modules.memory_module.adapter",
    "modules.music_module.adapter",
    "modules.music_module.music_controller",
    "modules.job_module.adapter",
):
    assert module not in sys.modules, module

messages = []
router = ChatRouter(core)
response = router.enviar("/queue", messages.append)
assert response.payload["text"] == "La cola de música está vacía."
assert messages == ["La cola de música está vacía."]
state = router.music_player_state()
assert state["title"] == ""
assert state["active"] is False
assert state["volume"] == 70
music_module = core._registry.get_module("musica")
assert type(music_module).__module__ == "modules.music_module.adapter"
assert type(music_module).__name__ == "MusicModule"
assert type(music_module._controller).__module__ == "modules.music_module.music_controller"
assert music_module._controller._status_callback is status_callback
assert music_module._controller._music_preferences_provider is preferences_provider
assert type(music_module._controller._playback).__module__ == "modules.music_module.desktop_player"
assert "modules.music_module.music_controller" in sys.modules
assert "modules.IA_module.adapter" not in sys.modules
assert "modules.memory_module.adapter" not in sys.modules
assert "modules.job_module.adapter" not in sys.modules
assert "yt_dlp" not in sys.modules
assert "vlc" not in sys.modules
try:
    core.dispatch("empleos", ModuleRequest("search", {"query": "Python"}))
except KeyError:
    pass
else:
    raise AssertionError("El módulo de empleo no debe estar registrado")
core.stop()
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
