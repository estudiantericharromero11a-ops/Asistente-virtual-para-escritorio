"""Persistencia de tamaño y posición para las ventanas de THANIA."""

import tkinter as tk
from collections.abc import Callable
from typing import Any

from modules.interface.settings import (
    WINDOW_GEOMETRY_DEFAULTS,
    WINDOW_GEOMETRY_MINIMUMS,
    parse_window_geometry,
)


class WindowGeometryManager:
    """Aplica y guarda geometrías independientes para cada ventana."""

    def __init__(
        self,
        preferences: dict[str, Any],
        on_change: Callable[[], None],
    ) -> None:
        self._preferences = preferences
        self._on_change = on_change
        self._windows: dict[str, tk.Tk | tk.Toplevel] = {}

    def update_preferences(self, preferences: dict[str, Any]) -> None:
        """Actualiza el diccionario cuando la interfaz restablece los ajustes."""
        self._preferences = preferences

    def attach(
        self,
        window: tk.Tk | tk.Toplevel,
        key: str,
        *,
        apply_default: bool = True,
    ) -> None:
        """Restaura la geometría y empieza a guardar cambios de esa ventana."""
        if key not in WINDOW_GEOMETRY_DEFAULTS:
            raise ValueError(f"Ventana no reconocida: {key}")

        window.minsize(*WINDOW_GEOMETRY_MINIMUMS[key])
        saved = self._preferences["window_geometries"].get(key)
        if saved is not None:
            window.geometry(self._fit_to_screen(window, key, saved))
        elif apply_default:
            window.geometry(
                self._fit_to_screen(
                    window,
                    key,
                    WINDOW_GEOMETRY_DEFAULTS[key],
                )
            )

        self._windows[key] = window
        window.bind(
            "<Configure>",
            lambda event: self._capture(key, window, event),
            add="+",
        )
        window.bind(
            "<Destroy>",
            lambda event: self._forget(key, window, event),
            add="+",
        )

    def reset_all(self) -> None:
        """Borra las geometrías guardadas y centra las ventanas abiertas."""
        self._preferences["window_geometries"] = {}
        for key, window in tuple(self._windows.items()):
            if not window.winfo_exists():
                continue
            geometry = WINDOW_GEOMETRY_DEFAULTS[key]
            width, height, _, _ = parse_window_geometry(geometry)
            screen_width = window.winfo_screenwidth()
            screen_height = window.winfo_screenheight()
            x = max(0, (screen_width - width) // 2)
            y = max(0, (screen_height - height) // 2)
            window.geometry(f"{width}x{height}+{x}+{y}")
        self._on_change()

    def _capture(
        self,
        key: str,
        window: tk.Tk | tk.Toplevel,
        event: tk.Event,
    ) -> None:
        if event.widget is not window or not window.winfo_exists():
            return
        geometry = window.geometry()
        try:
            width, height, _, _ = parse_window_geometry(geometry)
        except ValueError:
            return
        minimum_width, minimum_height = WINDOW_GEOMETRY_MINIMUMS[key]
        if width < minimum_width or height < minimum_height:
            return

        geometries = self._preferences["window_geometries"]
        if geometries.get(key) == geometry:
            return
        geometries[key] = geometry
        self._on_change()

    def _forget(
        self,
        key: str,
        window: tk.Tk | tk.Toplevel,
        event: tk.Event,
    ) -> None:
        if event.widget is window and self._windows.get(key) is window:
            del self._windows[key]

    @staticmethod
    def _fit_to_screen(
        window: tk.Tk | tk.Toplevel,
        key: str,
        geometry: str,
    ) -> str:
        width, height, x_offset, y_offset = parse_window_geometry(geometry)
        minimum_width, minimum_height = WINDOW_GEOMETRY_MINIMUMS[key]
        screen_width = max(1, window.winfo_screenwidth())
        screen_height = max(1, window.winfo_screenheight())
        width = min(width, max(minimum_width, screen_width))
        height = min(height, max(minimum_height, screen_height))

        if x_offset is None or y_offset is None:
            return f"{width}x{height}"

        x = (
            screen_width - width + int(x_offset)
            if x_offset.startswith("-")
            else int(x_offset)
        )
        y = (
            screen_height - height + int(y_offset)
            if y_offset.startswith("-")
            else int(y_offset)
        )
        x = max(0, min(x, max(0, screen_width - width)))
        y = max(0, min(y, max(0, screen_height - height)))
        return f"{width}x{height}+{x}+{y}"
