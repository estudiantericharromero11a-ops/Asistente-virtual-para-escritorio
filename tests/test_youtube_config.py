"""Pruebas de carga y persistencia local de la clave de YouTube."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.music_module.youtube_config import (
    load_youtube_api_key,
    save_youtube_api_key,
    youtube_api_key_is_configured,
)


class YouTubeConfigTests(unittest.TestCase):
    def test_key_is_saved_loaded_and_cleared_without_displaying_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            with patch.dict(os.environ, {}, clear=True):
                self._assert_key_round_trip(env_path)

    def _assert_key_round_trip(self, env_path: Path) -> None:
        save_youtube_api_key("test-secret-key", env_path)

        self.assertTrue(youtube_api_key_is_configured(env_path))
        self.assertEqual(os.environ["YOUTUBE_API_KEY"], "test-secret-key")
        os.environ.pop("YOUTUBE_API_KEY", None)
        self.assertEqual(load_youtube_api_key(env_path), "test-secret-key")

        save_youtube_api_key(None, env_path)

        self.assertFalse(youtube_api_key_is_configured(env_path))
        self.assertNotIn("YOUTUBE_API_KEY", os.environ)

    def test_empty_key_is_rejected_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"

            with self.assertRaisesRegex(ValueError, "no puede estar vacía"):
                save_youtube_api_key("  ", env_path)

            self.assertFalse(env_path.exists())


if __name__ == "__main__":
    unittest.main()
