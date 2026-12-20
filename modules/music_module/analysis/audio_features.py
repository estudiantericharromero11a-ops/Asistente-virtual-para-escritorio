"""Extracción temporal de tempo y energía sin conservar audio descargado."""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path


def analyze_track_audio(source_url: str) -> tuple[float, float]:
    """Analiza hasta cuatro minutos y devuelve tempo BPM y energía RMS."""
    if not isinstance(source_url, str) or not source_url.strip():
        raise ValueError("La fuente de audio no es válida.")

    import yt_dlp

    with tempfile.TemporaryDirectory(prefix="thania-music-analysis-") as directory:
        temporary_path = Path(directory)
        options = {
            "format": "bestaudio/best",
            "outtmpl": str(temporary_path / "source.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 20,
            "retries": 1,
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(source_url.strip(), download=True)
            if not isinstance(info, dict):
                raise LookupError("El proveedor no devolvió audio analizable.")
            downloaded = Path(downloader.prepare_filename(info))
        if not downloaded.is_file():
            raise FileNotFoundError("yt-dlp no dejó un archivo de audio temporal.")

        wav_path = temporary_path / "analysis.wav"
        _convert_audio_to_wav(downloaded, wav_path)
        return _extract_audio_features(wav_path)


def _convert_audio_to_wav(source_path: Path, destination_path: Path) -> None:
    import imageio_ffmpeg

    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source_path),
            "-t",
            "240",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "22050",
            str(destination_path),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )


def _extract_audio_features(wav_path: Path) -> tuple[float, float]:
    import librosa
    from librosa.feature import rhythm

    samples, sample_rate = librosa.load(
        str(wav_path),
        sr=22050,
        mono=True,
    )
    if len(samples) < sample_rate * 10:
        raise ValueError("La muestra de audio es demasiado corta.")
    tempo_values = rhythm.tempo(
        y=samples,
        sr=sample_rate,
    )
    tempo = float(tempo_values[0])
    energy = float(librosa.feature.rms(y=samples).mean())
    if (
        not math.isfinite(tempo)
        or not math.isfinite(energy)
        or not 30 <= tempo <= 300
        or not 0 <= energy <= 1
    ):
        raise ValueError("El análisis devolvió valores fuera de rango.")
    return tempo, energy
