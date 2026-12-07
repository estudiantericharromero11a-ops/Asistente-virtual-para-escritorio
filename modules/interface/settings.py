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
        "music_player_corner_scale": 2,
        "music_player_always_on_top": True,
        "music_player_position": None,
        "numbers_same_as_primary": True,
        "on_primary_auto": True,
        "scroll_on_user_message": True,
        "scroll_during_thania_response": True,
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

    if "music_player_corner_scale" in value:
        music_player_corner_scale = value["music_player_corner_scale"]
        if (
            isinstance(music_player_corner_scale, bool)
            or not isinstance(music_player_corner_scale, int)
            or not 0 <= music_player_corner_scale <= 2
        ):
            raise ValueError(
                "'music_player_corner_scale' debe ser un entero entre 0 y 2"
            )
    else:
        legacy_corner_radius = value.get("music_player_corner_radius", 20)
        if (
            isinstance(legacy_corner_radius, bool)
            or not isinstance(legacy_corner_radius, int)
            or not 0 <= legacy_corner_radius <= 36
        ):
            raise ValueError(
                "'music_player_corner_radius' debe ser un entero entre 0 y 36"
            )
        music_player_corner_scale = (
            0 if legacy_corner_radius == 0
            else 1 if legacy_corner_radius <= 12
            else 2
        )

    music_player_always_on_top = value.get(
        "music_player_always_on_top",
        defaults["music_player_always_on_top"],
    )
    if not isinstance(music_player_always_on_top, bool):
        raise ValueError("'music_player_always_on_top' debe ser booleano")

    music_player_position = value.get(
        "music_player_position",
        defaults["music_player_position"],
    )
    if music_player_position is not None:
        if (
            not isinstance(music_player_position, dict)
            or set(music_player_position) != {"x", "y"}
        ):
            raise ValueError(
                "'music_player_position' debe contener coordenadas x e y"
            )
        x = music_player_position["x"]
        y = music_player_position["y"]
        if (
            isinstance(x, bool)
            or not isinstance(x, int)
            or x < 0
            or isinstance(y, bool)
            or not isinstance(y, int)
            or y < 0
        ):
            raise ValueError(
                "'music_player_position' debe usar coordenadas "
                "enteras no negativas"
            )
        music_player_position = {"x": x, "y": y}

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

    scroll_on_user_message = value.get(
        "scroll_on_user_message", defaults["scroll_on_user_message"]
    )
    if not isinstance(scroll_on_user_message, bool):
        raise ValueError("'scroll_on_user_message' debe ser booleano")

    scroll_during_thania_response = value.get(
        "scroll_during_thania_response",
        defaults["scroll_during_thania_response"],
    )
    if not isinstance(scroll_during_thania_response, bool):
        raise ValueError("'scroll_during_thania_response' debe ser booleano")

    return {
        "palette": palette,
        "colors": colors,
        "font_family": family.strip(),
        "font_scale": float(scale),
        "font_style": style,
        "music_player_corner_scale": music_player_corner_scale,
        "music_player_always_on_top": music_player_always_on_top,
        "music_player_position": music_player_position,
        "numbers_same_as_primary": numbers_same,
        "on_primary_auto": on_primary_auto,
        "scroll_on_user_message": scroll_on_user_message,
        "scroll_during_thania_response": scroll_during_thania_response,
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
