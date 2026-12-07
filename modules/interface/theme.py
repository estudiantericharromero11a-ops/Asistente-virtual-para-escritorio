"""Tokens, paletas, contraste y reglas visuales centralizadas de THANIA."""

import re
from collections.abc import Mapping
from typing import Any

DEFAULT_COLORS = {
    "primary": "#5B4AE4",
    "primary_dark": "#4938C9",
    "secondary": "#434C61",
    "tertiary": "#A44800",
    "neutral": "#717A8A",
    "background": "#F4F6FE",
    "sidebar": "#EEF0FF",
    "surface": "#FDFDFD",
    "surface_alt": "#E9EAF8",
    "text": "#202536",
    "muted": "#606775",
    "numbers": "#3B4260",
    "border": "#E0E4F0",
    "error": "#B42332",
    "on_primary": "#FFFFFF",
    "on_error": "#FEFEFE",
    "success": "#357A58",
    "selected": "#E2E4FA",
    "scrollbar": "#C8CEE0",
    "error_dark": "#8F1C28",
}

PALETTES = {
    "Cielo": {
        **DEFAULT_COLORS,
        "primary": "#006FE6",
        "primary_dark": "#005BC0",
        "secondary": "#3F5670",
        "tertiary": "#B25B12",
        "neutral": "#5C718A",
        "background": "#F8FAFE",
        "sidebar": "#F0F6FF",
        "surface": "#FFFFFF",
        "surface_alt": "#E8F2FF",
        "text": "#192F49",
        "muted": "#4F637A",
        "numbers": "#294A6B",
        "border": "#BCD1EC",
        "error": "#C43344",
        "on_primary": "#FFFFFF",
        "on_error": "#FFFFFF",
        "success": "#236D48",
        "selected": "#DCEBFC",
        "scrollbar": "#B9D0EB",
        "error_dark": "#992333",
    },
    "Lavanda": dict(DEFAULT_COLORS),
    "Oscura": {
        **DEFAULT_COLORS,
        "primary": "#9B8CFF",
        "primary_dark": "#7668D8",
        "secondary": "#B8B8C8",
        "tertiary": "#FFB454",
        "neutral": "#888899",
        "background": "#101014",
        "sidebar": "#17171D",
        "surface": "#1E1E26",
        "surface_alt": "#2A2934",
        "text": "#F2F1F7",
        "muted": "#A4A2B0",
        "numbers": "#C2BEDF",
        "border": "#34333E",
        "error": "#FF6B75",
        "on_primary": "#101014",
        "on_error": "#FEFEFE",
        "success": "#62D69B",
        "selected": "#38334F",
        "scrollbar": "#4A4856",
        "error_dark": "#C54854",
    },
    "Oceano": {
        **DEFAULT_COLORS,
        "primary": "#087E8B",
        "primary_dark": "#06636E",
        "secondary": "#315C68",
        "tertiary": "#D97736",
        "neutral": "#617D86",
        "background": "#F1FAFB",
        "sidebar": "#E5F4F5",
        "surface": "#FFFFFF",
        "surface_alt": "#DCEFF1",
        "text": "#15343A",
        "muted": "#55696D",
        "numbers": "#315C68",
        "border": "#C8E0E3",
        "error": "#B42332",
        "on_primary": "#FFFFFF",
        "on_error": "#FEFEFE",
        "success": "#26734D",
        "selected": "#CDE9EC",
        "scrollbar": "#B5D4D8",
        "error_dark": "#8F1C28",
    },
    "Bosque": {
        **DEFAULT_COLORS,
        "primary": "#347A58",
        "primary_dark": "#286246",
        "secondary": "#465B4F",
        "tertiary": "#B36A2E",
        "neutral": "#718176",
        "background": "#F4F8F3",
        "sidebar": "#EAF1E8",
        "surface": "#FFFFFF",
        "surface_alt": "#E4EDE1",
        "text": "#26342A",
        "muted": "#5D675D",
        "numbers": "#465B4F",
        "border": "#D8E3D4",
        "error": "#A8353D",
        "on_primary": "#FFFFFF",
        "on_error": "#FEFEFE",
        "success": "#347A58",
        "selected": "#D7E6D2",
        "scrollbar": "#C6D5C2",
        "error_dark": "#842A31",
    },
    "Ámbar": {
        **DEFAULT_COLORS,
        "primary": "#A85A12",
        "primary_dark": "#85470E",
        "secondary": "#62513D",
        "tertiary": "#8A4F24",
        "neutral": "#827667",
        "background": "#FBF7F1",
        "sidebar": "#F3EBDD",
        "surface": "#FFFEFC",
        "surface_alt": "#F1E8D9",
        "text": "#34291E",
        "muted": "#685E52",
        "numbers": "#62513D",
        "border": "#E7DCCB",
        "error": "#AC3038",
        "on_primary": "#FFFFFF",
        "on_error": "#FEFEFE",
        "success": "#3E7651",
        "selected": "#E8D9C2",
        "scrollbar": "#D8C8AE",
        "error_dark": "#84242A",
    },
}

COLOR_LABELS = {
    "primary": "Acento principal",
    "primary_dark": "Acento al pulsar",
    "secondary": "Acento secundario",
    "tertiary": "Acento terciario",
    "neutral": "Neutro",
    "background": "Fondo principal",
    "sidebar": "Barra lateral",
    "surface": "Paneles y controles",
    "surface_alt": "Superficie secundaria",
    "text": "Texto principal",
    "muted": "Texto secundario",
    "numbers": "Números y datos",
    "border": "Bordes",
    "error": "Alertas y detener",
    "on_primary": "Texto sobre acento",
    "success": "Estado correcto",
    "selected": "Elemento seleccionado",
    "scrollbar": "Barra de desplazamiento",
    "error_dark": "Detener al pulsar",
}

FONT_STYLES = ("Normal", "Cursiva", "Negrita")
_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
COLOR_KEYS = frozenset(DEFAULT_COLORS)
_CONTRAST_BACKGROUNDS = {
    "text": ("background", "surface", "surface_alt", "sidebar", "selected"),
    "muted": ("background", "surface", "surface_alt", "sidebar", "selected"),
    "numbers": ("background", "surface", "surface_alt", "sidebar", "selected"),
    "on_primary": ("primary",),
}


def is_valid_color(value: str) -> bool:
    """Indica si el valor es un color hexadecimal RGB válido."""
    return bool(_HEX_COLOR.fullmatch(value))


def validate_color(value: str) -> str:
    """Normaliza un color hexadecimal o informa del valor inválido."""
    if not isinstance(value, str) or not is_valid_color(value):
        raise ValueError("El color debe usar formato #RRGGBB")
    return value.upper()


def blend_colors(first: str, second: str, amount: float) -> str:
    """Mezcla dos colores RGB con una proporción entre cero y uno."""
    if not 0 <= amount <= 1:
        raise ValueError("La proporción de mezcla debe estar entre cero y uno")
    left = _rgb(first)
    right = _rgb(second)
    channels = (
        round(start + (end - start) * amount)
        for start, end in zip(left, right, strict=True)
    )
    return "#" + "".join(f"{channel:02X}" for channel in channels)


def darken_color(color: str, amount: float = 0.8) -> str:
    """Oscurece un color en la proporción indicada."""
    return blend_colors(color, "#000000", amount)


def contrast_ratio(foreground: str, background: str) -> float:
    """Calcula el contraste WCAG entre dos colores sRGB."""
    luminancia_texto = _luminancia(validate_color(foreground))
    luminancia_fondo = _luminancia(validate_color(background))
    mayor, menor = sorted((luminancia_texto, luminancia_fondo), reverse=True)
    return (mayor + 0.05) / (menor + 0.05)


def best_contrast_text(background: str) -> str:
    """Elige blanco o negro para maximizar el contraste con un fondo."""
    fondo = validate_color(background)
    blanco = "#FFFFFF"
    negro = "#000000"
    return (
        blanco
        if contrast_ratio(blanco, fondo) >= contrast_ratio(negro, fondo)
        else negro
    )


def correct_contrast_color(
    foreground: str,
    background: str,
    minimum: float = 4.5,
) -> str:
    """Ajusta gradualmente el texto hasta cumplir el contraste mínimo."""
    foreground = validate_color(foreground)
    background = validate_color(background)
    if contrast_ratio(foreground, background) >= minimum:
        return foreground

    destino = best_contrast_text(background)
    origen_rgb = _rgb(foreground)
    destino_rgb = _rgb(destino)
    for paso in range(1, 101):
        proporcion = paso / 100
        mezcla = tuple(
            round(origen + (objetivo - origen) * proporcion)
            for origen, objetivo in zip(origen_rgb, destino_rgb)
        )
        candidato = "#" + "".join(f"{canal:02X}" for canal in mezcla)
        if contrast_ratio(candidato, background) >= minimum:
            return candidato
    return destino


def contrast_feedback(
    role: str,
    colors: Mapping[str, str],
) -> tuple[float, float]:
    """Devuelve el peor ratio WCAG y el mínimo aplicable."""
    ratio, minimo, _ = contrast_details(role, colors)
    return ratio, minimo


def contrast_details(
    role: str,
    colors: Mapping[str, str],
) -> tuple[float, float, str]:
    """Devuelve el peor ratio WCAG, el mínimo y el fondo asociado."""
    fondos = _CONTRAST_BACKGROUNDS.get(role)
    if fondos is None:
        raise ValueError(f"El token '{role}' no es un color de texto")
    ratio, fondo = min(
        (
            (contrast_ratio(colors[role], colors[fondo]), fondo)
            for fondo in fondos
        ),
        key=lambda resultado: resultado[0],
    )
    return ratio, 4.5, fondo


class Theme:
    """Vista resuelta de las preferencias visuales y sus tokens derivados."""

    def __init__(self, preferences: Mapping[str, Any]) -> None:
        colors = dict(DEFAULT_COLORS)
        colors.update(preferences["colors"])
        if preferences.get("numbers_same_as_primary", True):
            colors["numbers"] = colors["text"]
        if preferences.get("on_primary_auto", True):
            colors["on_primary"] = best_contrast_text(colors["primary"])
        colors["on_error"] = best_contrast_text(colors["error"])
        self.colors = colors


def _luminancia(color: str) -> float:
    canales = _rgb(color)
    lineales = tuple(
        canal / 12.92 if canal <= 0.04045 else ((canal + 0.055) / 1.055) ** 2.4
        for canal in (value / 255 for value in canales)
    )
    return (
        0.2126 * lineales[0]
        + 0.7152 * lineales[1]
        + 0.0722 * lineales[2]
    )


def _rgb(color: str) -> tuple[int, int, int]:
    normalizado = validate_color(color)
    return tuple(
        int(normalizado[indice:indice + 2], 16)
        for indice in (1, 3, 5)
    )
