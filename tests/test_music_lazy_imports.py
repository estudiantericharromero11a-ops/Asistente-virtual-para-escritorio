"""Pruebas de carga diferida de los componentes musicales."""

import subprocess
import sys
import unittest
from pathlib import Path


class MusicLazyImportTests(unittest.TestCase):
    def test_controller_and_command_package_do_not_load_implementations(self) -> None:
        script = """
import sys

import modules.music_module.music_controller
assert "modules.music_module.youtube_player.player" not in sys.modules

import modules.music_module.youtube_player
assert "modules.music_module.youtube_player.player" not in sys.modules

import modules.music_module.music_commands
assert "modules.music_module.music_commands.parser" not in sys.modules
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
