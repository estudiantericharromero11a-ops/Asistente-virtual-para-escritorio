from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from core.process_log import log_process


VOICE_ENROLLMENT_PHRASES = (
    "Thania, abre la cola de canciones.",
    "Richard utiliza el asistente para escuchar música.",
    "La casa tiene ventanas, luces y puertas abiertas.",
    "Quiero reproducir Too Sweet y controlar el volumen.",
    "Siguiente canción, pausa, reanuda y detente.",
)


@dataclass(frozen=True)
class VoiceSettings:
    microphone: str = "default"
    microphones: tuple[str, ...] = ()
    listening: bool = False
    tts: bool = False
    language: str = "es"
    aliases: tuple[str, ...] = ()
    noise_suppression: bool = True
    noise_strength: int = 70
    monitor_enabled: bool = False
    monitor_volume: int = 70
    vad_threshold: float = 0.35
    vad_min_speech_ms: int = 180
    biometric_enabled: bool = False
    biometric_threshold: float = 0.85
    allow_unknown_conversation: bool = False


def voice_settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".thania"
    return base / "THANIA" / "voice.json" if appdata else base / "voice.json"


def validate_voice_settings(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("La configuración de voz debe ser un objeto")
    defaults = VoiceSettings()
    microphone = value.get("microphone", defaults.microphone)
    microphones_value = value.get("microphones", defaults.microphones)
    listening = value.get("listening", defaults.listening)
    tts = value.get("tts", defaults.tts)
    language = value.get("language", defaults.language)
    aliases_value = value.get("aliases", defaults.aliases)
    noise_suppression = value.get(
        "noise_suppression",
        defaults.noise_suppression,
    )
    noise_strength = value.get("noise_strength", defaults.noise_strength)
    monitor_enabled = value.get("monitor_enabled", defaults.monitor_enabled)
    monitor_volume = value.get("monitor_volume", defaults.monitor_volume)
    vad_threshold = value.get("vad_threshold", defaults.vad_threshold)
    vad_min_speech_ms = value.get(
        "vad_min_speech_ms",
        defaults.vad_min_speech_ms,
    )
    biometric_enabled = value.get(
        "biometric_enabled",
        defaults.biometric_enabled,
    )
    biometric_threshold = value.get(
        "biometric_threshold",
        defaults.biometric_threshold,
    )
    allow_unknown_conversation = value.get(
        "allow_unknown_conversation",
        defaults.allow_unknown_conversation,
    )
    if not isinstance(microphone, str) or len(microphone) > 256:
        raise ValueError("El micrófono no es válido")
    if not isinstance(microphones_value, (list, tuple)) or not all(
        isinstance(device, str) and len(device) <= 256
        for device in microphones_value
    ):
        raise ValueError("Las entradas de audio deben ser una lista de textos")
    microphones = tuple(dict.fromkeys(str(device) for device in microphones_value))
    if not microphones:
        microphones = (microphone,)
    if not isinstance(listening, bool) or not isinstance(tts, bool):
        raise ValueError("Los interruptores de voz deben ser booleanos")
    if language not in {"es", "en", "auto", "es-en"}:
        raise ValueError("El idioma de voz no es válido")
    if not isinstance(aliases_value, (list, tuple)) or not all(
        isinstance(alias, str) for alias in aliases_value
    ):
        raise ValueError("Los apodos deben ser una lista de textos")
    if not isinstance(noise_suppression, bool):
        raise ValueError("La supresión de ruido debe ser booleana")
    if (
        isinstance(noise_strength, bool)
        or not isinstance(noise_strength, int)
        or not 0 <= noise_strength <= 100
    ):
        raise ValueError("La intensidad de ruido debe estar entre 0 y 100")
    if not isinstance(monitor_enabled, bool):
        raise ValueError("La monitorización debe ser booleana")
    if (
        isinstance(monitor_volume, bool)
        or not isinstance(monitor_volume, int)
        or not 0 <= monitor_volume <= 100
    ):
        raise ValueError("El volumen de monitorización debe estar entre 0 y 100")
    if (
        isinstance(vad_threshold, bool)
        or not isinstance(vad_threshold, (int, float))
        or not 0.0 <= float(vad_threshold) <= 1.0
    ):
        raise ValueError("El umbral VAD debe estar entre 0 y 1")
    if (
        isinstance(vad_min_speech_ms, bool)
        or not isinstance(vad_min_speech_ms, int)
        or not 100 <= vad_min_speech_ms <= 1000
    ):
        raise ValueError("La duración mínima de voz debe estar entre 100 y 1000 ms")
    if not isinstance(biometric_enabled, bool):
        raise ValueError("La identificación biométrica debe ser booleana")
    if (
        isinstance(biometric_threshold, bool)
        or not isinstance(biometric_threshold, (int, float))
        or not 0.0 <= float(biometric_threshold) <= 1.0
    ):
        raise ValueError("El umbral biométrico debe estar entre 0 y 1")
    if not isinstance(allow_unknown_conversation, bool):
        raise ValueError("La conversación desconocida debe ser booleana")
    aliases = []
    seen: set[str] = set()
    reserved_aliases = {
        "you", "it", "i", "he", "she", "we", "they", "hi", "hey",
        "what", "how", "the", "a", "to", "of", "and", "is", "are",
        "um", "oh", "ah",
    }
    for alias in aliases_value:
        cleaned = " ".join(alias.strip().split())
        key = cleaned.casefold()
        if not cleaned or len(cleaned) > 32:
            raise ValueError("Cada apodo debe tener entre 1 y 32 caracteres")
        if key in reserved_aliases:
            continue
        if key not in seen:
            aliases.append(cleaned)
            seen.add(key)
    if "thania" not in {alias.casefold() for alias in aliases}:
        aliases.insert(0, "Thania")
    return {
        "microphone": microphone,
        "microphones": microphones,
        "listening": listening,
        "tts": tts,
        "language": language,
        "aliases": tuple(aliases),
        "noise_suppression": noise_suppression,
        "noise_strength": noise_strength,
        "monitor_enabled": monitor_enabled,
        "monitor_volume": monitor_volume,
        "vad_threshold": float(vad_threshold),
        "vad_min_speech_ms": vad_min_speech_ms,
        "biometric_enabled": biometric_enabled,
        "biometric_threshold": float(biometric_threshold),
        "allow_unknown_conversation": allow_unknown_conversation,
    }


def load_voice_settings(path: Path | None = None) -> VoiceSettings:
    target = path or voice_settings_path()
    try:
        value = json.loads(target.read_text(encoding="utf-8"))
        normalized = validate_voice_settings(value)
        return VoiceSettings(**normalized)
    except FileNotFoundError:
        return VoiceSettings()
    except (OSError, json.JSONDecodeError, ValueError) as error:
        log_process(
            "voice.settings",
            f"No se pudieron cargar los ajustes de voz: {error}",
            status="WARN",
        )
        return VoiceSettings()


def save_voice_settings(settings: VoiceSettings | object, path: Path | None = None) -> None:
    if isinstance(settings, VoiceSettings):
        value = asdict(settings)
    else:
        value = settings
    normalized = validate_voice_settings(value)
    target = path or voice_settings_path()
    temporary = target.with_name(target.name + ".tmp")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        temporary.write_text(
            json.dumps(normalized, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(target)
    except OSError:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise
