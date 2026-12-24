"""Entrada de voz para THANIA."""

from .settings import VoiceSettings, load_voice_settings, save_voice_settings
from .parser import strip_wake_word, normalize_voice_text, parse_voice_command

__all__ = [
    "VoiceSettings",
    "load_voice_settings",
    "save_voice_settings",
    "strip_wake_word",
    "normalize_voice_text",
    "parse_voice_command",
]
