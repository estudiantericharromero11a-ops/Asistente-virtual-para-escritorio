"""Filtros locales para entrada de voz humana."""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any


_LOOPBACK_MARKERS = (
    "stereo mix",
    "mezcla estereo",
    "what u hear",
    "cable output",
    "vb audio",
    "loopback",
)


def normalize_echo_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.strip().casefold())
    normalized = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


def is_loopback_device(name: str) -> bool:
    normalized = normalize_echo_text(name)
    return any(marker in normalized for marker in _LOOPBACK_MARKERS)


def enumerate_physical_input_devices(
    sounddevice: object,
) -> list[tuple[int, str]]:
    devices = sounddevice.query_devices()
    return [
        (index, str(device.get("name", "")))
        for index, device in enumerate(devices)
        if int(device.get("max_input_channels", 0)) > 0
        and not is_loopback_device(str(device.get("name", "")))
    ]


def default_input_is_physical(sounddevice: object) -> bool:
    device = sounddevice.query_devices(kind="input")
    return not is_loopback_device(str(device.get("name", "")))


def resolve_physical_input_devices(
    sounddevice: object,
    selected: Sequence[str],
) -> list[object]:
    available = enumerate_physical_input_devices(sounddevice)
    available_by_id = {str(index): name for index, name in available}
    available_by_name = {
        normalize_echo_text(name): (index, name) for index, name in available
    }
    resolved: list[object] = []
    rejected: list[str] = []

    for value in selected:
        if value == "default":
            if default_input_is_physical(sounddevice):
                resolved.append(None)
            else:
                rejected.append("default")
            continue
        if value.isdecimal() and value in available_by_id:
            resolved.append(int(value))
            continue
        normalized = normalize_echo_text(value)
        if normalized in available_by_name:
            resolved.append(available_by_name[normalized][0])
            continue
        rejected.append(value)

    if not resolved:
        detail = ", ".join(rejected) if rejected else "ninguna entrada"
        raise RuntimeError(
            "No hay un micrófono físico válido; se descartó una entrada "
            f"loopback/sistema: {detail}"
        )
    return list(dict.fromkeys(resolved))


def human_speech_detected(
    audio: Any,
    *,
    threshold: float,
    min_speech_duration_ms: int,
) -> bool:
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    timestamps = get_speech_timestamps(
        samples,
        vad_options=VadOptions(
            threshold=threshold,
            min_speech_duration_ms=min_speech_duration_ms,
        ),
        sampling_rate=16000,
    )
    return bool(timestamps)


def is_playback_echo(text: str, state: Mapping[str, object]) -> bool:
    if state.get("active") is not True or state.get("paused") is True:
        return False
    normalized_text = normalize_echo_text(text)
    if not normalized_text:
        return False
    targets = (
        normalize_echo_text(str(state.get("title", ""))),
        normalize_echo_text(str(state.get("artist", ""))),
    )
    for target in targets:
        if len(target) < 3:
            continue
        if target in normalized_text or normalized_text in target:
            return True
        if difflib.SequenceMatcher(None, normalized_text, target).ratio() >= 0.88:
            return True
    return False
