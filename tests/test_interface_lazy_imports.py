"""Pruebas de carga diferida de los paneles de interfaz."""

import subprocess
import sys
import unittest
from pathlib import Path


class InterfaceLazyImportTests(unittest.TestCase):
    def test_chat_ui_defers_optional_dialog_and_image_dependencies(self) -> None:
        root = Path(__file__).resolve().parents[1]
        script = """
import sys
import modules.interface.chat_ui

assert "modules.interface.model_settings_dialog" not in sys.modules
assert "modules.interface.music_player_dialog" not in sys.modules
assert "modules.interface.music_settings_dialog" not in sys.modules
assert "PIL" not in sys.modules
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
