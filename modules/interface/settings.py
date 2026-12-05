"""Persistencia y validación de preferencias visuales de THANIA."""

import json
import os
from pathlib import Path
from typing import Any

from core.process_log import log_process
from modules.interface.theme import (
    DEFAULT_COLORS,
    FONT_STYLES,
    PALETTES,
    COLOR_KEYS,
    validate_color,
)


def settings_path() -> Path:
    """Devuelve la ruta de preferencias del usuario en Windows o su fallback."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".thania"
    return base / "THANIA" / "interface.json" if appdata else base / "interface.json"


def default_settings() -> dict[str, Any]:
    """Crea preferencias nuevas con la paleta y tipografía originales."""
    return {
        "palette": "Cielo",
        "colors": dict(PALETTES["Cielo"]),
        "font_family": "Segoe UI",
        "font_scale": 1.0,
        "font_style": "Normal",
        "numbers_same_as_primary": True,
        "on_primary_auto": True,
    }


def validate_settings(value: object) -> dict[str, Any]:
    """Valida y normaliza una estructura de preferencias."""
    if not isinstance(value, dict):
        raise ValueError("Las preferencias deben ser un objeto JSON")

    defaults = default_settings()
    palette = value.get("palette", defaults["palette"])
    if palette not in (*PALETTES, "Personalizada"):
        raise ValueError("La paleta seleccionada no es válida")

    colors_value = value.get("colors", defaults["colors"])
    if not isinstance(colors_value, dict):
        raise ValueError("La paleta de colores debe ser un objeto")
    colors = dict(DEFAULT_COLORS)
    for key, color in colors_value.items():
        if key not in COLOR_KEYS:
            raise ValueError(f"Color no válido: {key}")
        try:
            colors[key] = validate_color(color)
        except ValueError as error:
            raise ValueError(f"Color no válido para '{key}': {error}") from error

    family = value.get("font_family", defaults["font_family"])
    if not isinstance(family, str) or not family.strip() or len(family) > 128:
        raise ValueError("La familia tipográfica no es válida")

    scale = value.get("font_scale", defaults["font_scale"])
    if (
        isinstance(scale, bool)
        or not isinstance(scale, (int, float))
        or not 0.7 <= scale <= 1.6
    ):
        raise ValueError("El tamaño de fuente debe estar entre 70% y 160%")

    style = value.get("font_style", defaults["font_style"])
    if style not in FONT_STYLES:
        raise ValueError("El estilo tipográfico no es válido")

    numbers_same = value.get(
        "numbers_same_as_primary", defaults["numbers_same_as_primary"]
    )
    if not isinstance(numbers_same, bool):
        raise ValueError("'numbers_same_as_primary' debe ser booleano")

    on_primary_auto = value.get(
        "on_primary_auto", defaults["on_primary_auto"]
    )
    if not isinstance(on_primary_auto, bool):
        raise ValueError("'on_primary_auto' debe ser booleano")

    return {
        "palette": palette,
        "colors": colors,
        "font_family": family.strip(),
        "font_scale": float(scale),
        "font_style": style,
        "numbers_same_as_primary": numbers_same,
        "on_primary_auto": on_primary_auto,
    }


def load_settings(path: Path | None = None) -> dict[str, Any]:
    """Carga las preferencias y reporta errores de archivo o formato."""
    target = path or settings_path()
    try:
        value = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default_settings()
    except (OSError, json.JSONDecodeError) as error:
        log_process(
            "interface.settings",
            f"No se pudieron leer las preferencias: {error}",
            status="WARN",
        )
        return default_settings()

    try:
        return validate_settings(value)
    except ValueError as error:
        log_process(
            "interface.settings",
            f"Se ignoraron preferencias no válidas: {error}",
            status="WARN",
        )
        return default_settings()


def save_settings(value: object, path: Path | None = None) -> None:
    """Valida y guarda las preferencias usando reemplazo atómico."""
    target = path or settings_path()
    normalized = validate_settings(value)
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
