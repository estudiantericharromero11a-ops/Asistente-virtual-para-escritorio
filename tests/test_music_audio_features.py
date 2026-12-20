"""Pruebas offline del análisis de características musicales."""

import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from modules.music_module.audio_features import (
    _convert_audio_to_wav,
    _extract_audio_features,
)


class MusicAudioFeatureTests(unittest.TestCase):
    def test_extracts_bounded_features_from_a_temporary_audio_sample(self) -> None:
        sample_rate = 22050
        with tempfile.TemporaryDirectory() as directory:
            wav_path = Path(directory) / "sample.wav"
            with wave.open(str(wav_path), "wb") as audio_file:
                audio_file.setnchannels(1)
                audio_file.setsampwidth(2)
                audio_file.setframerate(sample_rate)
                frames = (
                    struct.pack(
                        "<h",
                        round(12000 * math.sin(2 * math.pi * 440 * index / sample_rate)),
                    )
                    for index in range(sample_rate * 12)
                )
                audio_file.writeframes(b"".join(frames))

            converted_path = Path(directory) / "converted.wav"
            _convert_audio_to_wav(wav_path, converted_path)
            tempo, energy = _extract_audio_features(converted_path)

        self.assertGreaterEqual(tempo, 30)
        self.assertLessEqual(tempo, 300)
        self.assertGreater(energy, 0)
        self.assertLessEqual(energy, 1)


if __name__ == "__main__":
    unittest.main()
