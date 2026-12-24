"""Reproductor visual compacto integrado con la interfaz de THANIA."""

from __future__ import annotations

import ctypes
import colorsys
from io import BytesIO
import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable, Mapping
from ctypes import wintypes
from typing import Any
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk

from core.process_log import log_process
from modules.interface.theme import correct_contrast_color, darken_color
from modules.interface.window_geometry import WindowGeometryManager

_COVER_IMAGE_SIZE = 96
_COVER_EDGE_CROP = 0.1
_MAX_THUMBNAIL_BYTES = 8 * 1024 * 1024
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWCP_DONOTROUND = 1
_DWMWCP_ROUND = 2
_DWMWCP_ROUNDSMALL = 3
_DWMWA_COLOR_NONE = 0xFFFFFFFE
class MusicPlayerDialog:
    """Presenta controles de música en un panel flotante compacto."""

    def __init__(
        self,
        parent: tk.Tk,
        *,
        get_state: Callable[[], Mapping[str, object]],
        send_command: Callable[[str], None],
        set_volume: Callable[[int], object],
        seek_to: Callable[[float], object],
        colors: Mapping[str, str],
        on_close: Callable[[], None],
        on_position_change: Callable[[tuple[int, int]], None],
        font_family: str = "Segoe UI",
        font_scale: float = 1.0,
        font_style: str = "Normal",
        corner_scale: int = 2,
        always_on_top: bool = True,
        locked: bool = False,
        position: tuple[int, int] | None = None,
        window_geometry_manager: WindowGeometryManager | None = None,
        on_locked_change: Callable[[bool], None] | None = None,
    ) -> None:
        self._get_state = get_state
        self._send_command = send_command
        self._set_volume = set_volume
        self._seek_to = seek_to
        self._on_close = on_close
        self._on_position_change = on_position_change
        self._always_on_top = always_on_top
        self._locked = locked
        self._on_locked_change = on_locked_change
        self._position = position
        self._drag_origin: tuple[int, int, int, int] | None = None
        self._drag_bounds: tuple[int, int, int, int] | None = None
        self._drag_moved = False
        self._results: queue.Queue[
            tuple[bool, Mapping[str, object] | str]
        ] = queue.Queue()
        self._thumbnail_results: queue.Queue[
            tuple[str, Image.Image | str]
        ] = queue.Queue()
        self._thumbnail_url: str | None = None
        self._cover_image: ImageTk.PhotoImage | None = None
        self._cover_thumbnail: Image.Image | None = None
        self._closed = False
        self._visible = True
        self._request_pending = False
        self._paused = False
        self._is_favorite = False
        self._profile_name = ""
        self._repeat_current = False
        self._repeat_mode = "off"
        self._shuffle = False
        self._duration = 0.0
        self._track_title = ""
        self._track_artist = ""
        self._layout_signature: tuple[str, str] | None = None
        self._last_volume = 70
        self._pending_volume: int | None = None
        self._pending_seek: float | None = None
        self._seek_track_title: str | None = None
        self._progress_fraction = 0.0
        self._volume_after: str | None = None
        self._volume_sync_after: str | None = None
        self._seek_after: str | None = None
        self._seek_sync_after: str | None = None
        self._poll_after: str | None = None
        self._font_family = font_family
        self._font_scale = font_scale
        self._font_style = font_style
        _dwm_corner_preference(corner_scale)
        self._corner_scale = corner_scale
        self._last_corner_scale_applied: int | None = None
        self._theme_frames: list[tuple[tk.Frame, str]] = []
        self._theme_labels: list[
            tuple[tk.Label, str, str, int, bool]
        ] = []
        self._theme_buttons: list[tuple[tk.Button, bool, int]] = []
        self._artist_block_icon: tk.Canvas | None = None
        self._artist_block_image: ImageTk.PhotoImage | None = None
        self._artist_block_image_item: int | None = None
        self._artist_block_enabled = False
        self._artist_block_colors: tuple[str, str] | None = None
        self._colors: dict[str, str] = {}
        self._base_colors = dict(colors)
        self._cover_accent: str | None = None
        self._accent = ""

        self.window = tk.Toplevel(parent)
        self.window.withdraw()
        self.window.title("")
        self.window.overrideredirect(True)
        self.window.geometry("420x190")
        self.window.minsize(390, 180)
        self.window.configure(bg=colors["surface"])
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.attributes("-topmost", self._always_on_top)
        self.window.bind("<FocusOut>", self._schedule_topmost_restore, add="+")
        self.apply_theme(
            colors,
            font_family=font_family,
            font_scale=font_scale,
            font_style=font_style,
        )
        self._build_ui()
        self._bind_drag_handles()
        self.apply_theme(
            colors,
            font_family=font_family,
            font_scale=font_scale,
            font_style=font_style,
        )
        if self._position is None:
            self._position_bottom_right()
        else:
            self._set_window_position(*self._position)
        if window_geometry_manager is not None:
            window_geometry_manager.attach(
                self.window,
                "music_player",
                apply_default=False,
            )
        self.window.deiconify()
        self.window.lift()
        self.window.after_idle(self._apply_topmost)
        self.window.after_idle(self._apply_corner_style)
        self._request_state()

    def set_corner_scale(self, scale: int) -> None:
        """Cambia inmediatamente entre los tres niveles nativos de esquina."""
        _dwm_corner_preference(scale)
        self._corner_scale = scale
        self._apply_corner_style()

    def set_always_on_top(self, enabled: bool) -> None:
        """Activa o desactiva que el reproductor quede sobre otras ventanas."""
        if not isinstance(enabled, bool):
            raise TypeError("El ajuste de primer plano debe ser booleano.")
        self._always_on_top = enabled
        if self.window.winfo_exists():
            self.window.attributes("-topmost", enabled)
            if enabled and self._visible:
                self.window.after_idle(self._apply_topmost)

    def toggle_locked(self) -> None:
        self._locked = not self._locked
        self._update_pin_button()
        if self._on_locked_change is not None:
            self._on_locked_change(self._locked)

    def set_locked(self, locked: bool) -> None:
        if not isinstance(locked, bool):
            raise TypeError("El estado fijado debe ser booleano.")
        self._locked = locked
        self._update_pin_button()

    def _update_pin_button(self) -> None:
        button = getattr(self, "pin_button", None)
        if button is None:
            return
        button.configure(
            text="📌",
            fg=(
                self._colors["primary"]
                if getattr(self, "_locked", False)
                else self._colors["text"]
            ),
        )

    def _schedule_topmost_restore(self, event: tk.Event) -> None:
        if (
            self._always_on_top
            and self._visible
            and not self._closed
            and event.widget.winfo_toplevel() == self.window
        ):
            self.window.after_idle(self._apply_topmost)

    def _apply_topmost(self) -> None:
        if (
            self._always_on_top
            and self._visible
            and not self._closed
            and self.window.winfo_exists()
        ):
            self.window.attributes("-topmost", True)

    def set_position(self, position: tuple[int, int] | None) -> None:
        """Restaura la posición guardada o vuelve a la esquina predeterminada."""
        self.window.update_idletasks()
        if position is None:
            self._position_bottom_right()
        else:
            self._set_window_position(*position)

    def _bind_drag_handles(self) -> None:
        widgets = [
            self.window,
            self.panel,
            self.cover,
            *(frame for frame, _ in self._theme_frames),
            *(label for label, *_ in self._theme_labels),
        ]
        for widget in widgets:
            widget.bind("<ButtonPress-1>", self._start_drag, add="+")
            widget.bind("<B1-Motion>", self._drag, add="+")
            widget.bind("<ButtonRelease-1>", self._finish_drag, add="+")

    def _start_drag(self, event: tk.Event) -> None:
        if self._closed or self._locked:
            return
        self._drag_origin = (
            event.x_root,
            event.y_root,
            self.window.winfo_rootx(),
            self.window.winfo_rooty(),
        )
        self._drag_bounds = _work_area_bounds(self.window)
        self._drag_moved = False

    def _drag(self, event: tk.Event) -> None:
        if self._drag_origin is None:
            return
        pointer_x, pointer_y, window_x, window_y = self._drag_origin
        x = window_x + event.x_root - pointer_x
        y = window_y + event.y_root - pointer_y
        previous_position = self._position
        if (x, y) != self._position:
            self._set_window_position(x, y, bounds=self._drag_bounds)
        self._drag_moved = self._drag_moved or (
            self._position != previous_position
        )

    def _finish_drag(self, event: tk.Event) -> None:
        if self._drag_origin is None:
            return
        self._drag(event)
        position = self._position if self._drag_moved else None
        self._drag_origin = None
        self._drag_bounds = None
        self._drag_moved = False
        if position is not None:
            self._on_position_change(position)

    def _apply_corner_style(self) -> None:
        if sys.platform != "win32" or not self.window.winfo_exists():
            return
        if self._corner_scale == self._last_corner_scale_applied:
            return

        try:
            _set_dwm_corner_style(
                _top_level_hwnd(self.window),
                self._corner_scale,
            )
        except (AttributeError, OSError, ctypes.ArgumentError) as error:
            log_process(
                "interface.music_player",
                f"No se pudo actualizar el estilo de las esquinas: {error}",
                status="WARN",
            )
            return
        self._last_corner_scale_applied = self._corner_scale

    def _frame(
        self,
        parent: tk.Widget,
        *,
        background: str = "surface",
        **options: object,
    ) -> tk.Frame:
        frame = tk.Frame(parent, bg=self._colors[background], **options)
        self._theme_frames.append((frame, background))
        return frame

    def _label(
        self,
        parent: tk.Widget,
        text: str,
        *,
        foreground: str = "text",
        background: str = "surface",
        size: int = 9,
        bold: bool = False,
        **options: object,
    ) -> tk.Label:
        label = tk.Label(
            parent,
            text=text,
            bg=self._colors[background],
            fg=self._colors[foreground],
            font=self._font(size, bold=bold),
            **options,
        )
        self._theme_labels.append(
            (label, foreground, background, size, bold)
        )
        return label

    def _font(self, size: int, *, bold: bool = False) -> tuple[str, int, str, str]:
        weight = "bold" if bold or self._font_style == "Negrita" else "normal"
        slant = "italic" if self._font_style == "Cursiva" else "roman"
        return (
            self._font_family,
            max(7, round(size * self._font_scale)),
            weight,
            slant,
        )

    def _build_ui(self) -> None:
        self.panel = tk.Frame(self.window, bd=0, highlightthickness=0)
        self.panel.pack(fill=tk.BOTH, expand=True)

        content = self._frame(self.panel)
        content.pack(fill=tk.BOTH, expand=True)
        player = self._frame(content)
        player.pack(fill=tk.X, expand=True)

        artwork = self._frame(player, width=96)
        artwork.pack(side=tk.LEFT, fill=tk.Y)
        artwork.pack_propagate(False)
        self.cover = tk.Canvas(
            artwork,
            width=96,
            height=96,
            bg=self._colors["surface"],
            highlightthickness=0,
            borderwidth=0,
        )
        self.cover.pack()
        self.cover.bind("<Configure>", self._draw_cover)

        details = self._frame(player, background="surface_alt")
        details.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True,
        )
        self.title_label = self._label(
            details,
            "Nada reproduciéndose",
            background="surface_alt",
            size=10,
            anchor=tk.W,
            justify=tk.LEFT,
            wraplength=270,
        )
        self.title_label.pack(fill=tk.X, pady=(0, 2))
        self.subtitle_label = self._label(
            details,
            "THANIA · música",
            foreground="muted",
            background="surface_alt",
            size=8,
            anchor=tk.W,
        )
        self.subtitle_label.pack(fill=tk.X)

        timeline = self._frame(details, background="surface_alt")
        timeline.pack(fill=tk.X, pady=(2, 0))
        self.elapsed_label = self._label(
            timeline,
            "0:00",
            foreground="numbers",
            background="surface_alt",
            size=9,
        )
        self.elapsed_label.pack(side=tk.LEFT)
        self.duration_label = self._label(
            timeline,
            "0:00",
            foreground="numbers",
            background="surface_alt",
            size=9,
        )
        self.duration_label.pack(side=tk.RIGHT)
        self.progress = tk.Canvas(
            details,
            height=14,
            bg=self._colors["surface_alt"],
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        self.progress.pack(fill=tk.X)
        self.progress.bind("<Configure>", self._draw_progress)
        self.progress.bind("<Button-1>", self._seek_from_pointer)
        self.progress.bind("<B1-Motion>", self._seek_from_pointer)

        controls = self._frame(details, background="surface_alt")
        controls.pack(anchor=tk.CENTER, pady=(0, 2))
        control_padding = {"padx": 3, "pady": 1}
        self.pin_button = self._button(
            controls,
            "📌",
            self.toggle_locked,
            size=22,
            width=2,
        )
        self.pin_button.grid(row=1, column=1, **control_padding)
        self._update_pin_button()
        self.favorite_button = self._button(
            controls,
            "♡",
            lambda: self._send_command("/favorite"),
            size=28,
        )
        self.favorite_button.grid(row=0, column=0, **control_padding)
        self.stop_button = self._button(
            controls,
            "■",
            lambda: self._send_command("/stop"),
            size=28,
        )
        self.stop_button.grid(row=0, column=1, **control_padding)
        self.previous_button = self._button(
            controls,
            "◀◀",
            lambda: self._send_command("/previous"),
            size=28,
        )
        self.previous_button.grid(row=0, column=2, **control_padding)
        self.pause_button = self._button(
            controls,
            "||",
            self._toggle_pause,
            size=42,
            prominent=True,
        )
        self.pause_button.grid(row=0, column=3, padx=5, pady=1)
        self.skip_button = self._button(
            controls,
            "▶▶",
            lambda: self._send_command("/skip"),
            size=28,
        )
        self.skip_button.grid(row=0, column=4, **control_padding)
        self.shuffle_button = self._button(
            controls,
            "🔀",
            self._toggle_shuffle,
            size=28,
        )
        self.shuffle_button.grid(row=0, column=5, **control_padding)
        self.not_recommend_button = self._button(
            controls,
            "⊘",
            lambda: self._send_command("no recomiendes esta canción"),
            size=28,
        )
        self.not_recommend_button.grid(row=1, column=5, **control_padding)
        self.ban_artist_button = self._button(
            controls,
            " ",
            self._ban_current_artist,
            size=28,
        )
        self.ban_artist_button.configure(text="")
        self.ban_artist_button.grid(row=1, column=6, **control_padding)
        self.ban_artist_button.configure(state=tk.DISABLED)
        self._artist_block_icon = tk.Canvas(
            self.ban_artist_button,
            width=24,
            height=24,
            bg=self._colors["surface_alt"],
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        self._artist_block_icon.pack()
        self._artist_block_icon.bind(
            "<Button-1>",
            lambda _event: self._ban_current_artist(),
        )
        self._artist_block_icon.configure(state=tk.DISABLED, cursor="arrow")
        self._draw_artist_block_icon()
        self.repeat_button = self._button(
            controls,
            "🔁",
            self._toggle_repeat,
            size=28,
        )
        self.repeat_button.grid(row=0, column=6, **control_padding)

        volume_row = self._frame(controls, background="surface_alt")
        volume_row.grid(
            row=1,
            column=2,
            columnspan=3,
            padx=3,
            pady=1,
        )
        self.volume_low = self._button(
            volume_row,
            "−",
            lambda: self._adjust_volume(-5),
            size=22,
        )
        self.volume_low.pack(side=tk.LEFT, padx=(0, 2))
        self.volume_scale = tk.Canvas(
            volume_row,
            width=82,
            height=12,
            bg=self._colors["surface_alt"],
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        self.volume_scale.pack(side=tk.LEFT)
        self.volume_scale.bind("<Configure>", self._draw_volume)
        self.volume_scale.bind("<Button-1>", self._set_volume_from_pointer)
        self.volume_scale.bind("<B1-Motion>", self._set_volume_from_pointer)
        self.volume_high = self._button(
            volume_row,
            "+",
            lambda: self._adjust_volume(5),
            size=22,
        )
        self.volume_high.pack(side=tk.LEFT, padx=(2, 0))

    def _button(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], object],
        *,
        size: int,
        prominent: bool = False,
        width: int | None = None,
    ) -> tk.Button:
        button = tk.Button(
            parent,
            text=text,
            command=command,
            width=width if width is not None else (2 if size < 45 else 3),
            height=1,
            relief=tk.FLAT,
            borderwidth=0,
            cursor="hand2",
            font=self._font(17 if size < 45 else 22, bold=True),
            padx=4,
            pady=1,
        )
        button.configure(bg=self._colors["surface_alt"])
        self._theme_buttons.append((button, prominent, size))
        return button

    def apply_theme(
        self,
        colors: Mapping[str, str],
        *,
        font_family: str | None = None,
        font_scale: float | None = None,
        font_style: str | None = None,
    ) -> None:
        """Aplica al reproductor la paleta y tipografía actuales de THANIA."""
        self._base_colors = dict(colors)
        self._colors = _cover_palette(self._cover_accent, self._base_colors)
        self._accent = self._colors["primary"]
        if font_family is not None:
            self._font_family = font_family
        if font_scale is not None:
            self._font_scale = font_scale
        if font_style is not None:
            self._font_style = font_style

        if hasattr(self, "window"):
            self.window.configure(bg=self._colors["surface"])
        if not hasattr(self, "panel"):
            return
        self.panel.configure(bg=self._colors["surface"])
        for frame, role in self._theme_frames:
            frame.configure(bg=self._colors[role])
        for label, foreground, background, size, bold in self._theme_labels:
            label.configure(
                bg=self._colors[background],
                fg=self._colors[foreground],
                font=self._font(size, bold=bold),
            )
        for button, prominent, size in self._theme_buttons:
            button.configure(
                bg=self._colors["surface_alt"],
                fg=(
                    self._colors["primary"]
                    if prominent
                    else self._colors["text"]
                ),
                activebackground=self._colors["surface_alt"],
                activeforeground=self._colors["primary_dark"],
                disabledforeground=self._colors["muted"],
                font=self._font(17 if size < 45 else 22, bold=True),
            )
        pin_button = getattr(self, "pin_button", None)
        if pin_button is not None:
            pin_button.configure(
                fg=(
                    self._colors["primary"]
                    if getattr(self, "_locked", False)
                    else self._colors["text"]
                )
            )
        if hasattr(self, "ban_artist_button"):
            self.ban_artist_button.configure(
                fg=self._colors["text"],
                bg=self._colors["surface_alt"],
                activebackground=self._colors["surface_alt"],
                activeforeground=self._colors["primary_dark"],
            )
        if hasattr(self, "repeat_button"):
            self.repeat_button.configure(
                fg=(
                    self._colors["primary"]
                    if self._repeat_current
                    else self._colors["text"]
                )
            )
        artist_block_icon = getattr(self, "_artist_block_icon", None)
        if artist_block_icon is not None:
            artist_block_icon.configure(
                bg=self._colors["surface_alt"]
            )
            self._draw_artist_block_icon()
        if hasattr(self, "favorite_button"):
            self.favorite_button.configure(
                fg=(
                    self._colors["primary"]
                    if self._is_favorite
                    else self._colors["text"]
                )
            )

        self.cover.configure(bg=self._colors["surface"])
        if self._cover_thumbnail is not None:
            cover = _thumbnail_for_surface(
                self._cover_thumbnail,
                self._colors["surface"],
                self._colors["primary"],
            )
            self._cover_image = ImageTk.PhotoImage(cover, master=self.cover)
        self.progress.configure(bg=self._colors["surface_alt"])
        self.volume_scale.configure(bg=self._colors["surface_alt"])
        self._draw_cover()
        self._draw_progress()
        self._draw_volume()
        if self.window.winfo_exists() and not self._closed:
            self.window.after_idle(self._fit_to_content)

    def _fit_to_content(self) -> None:
        if self._closed or not self.window.winfo_exists():
            return

        self.window.update_idletasks()
        left, top, right, bottom = _work_area_bounds(self.window)
        available_width = max(1, right - left)
        available_height = max(1, bottom - top)
        width = min(
            max(420, self.window.winfo_width()),
            available_width,
        )
        for _ in range(3):
            detail_width = max(180, width - 96 - 24)
            self.title_label.configure(wraplength=detail_width)
            self.subtitle_label.configure(wraplength=detail_width)
            self.window.update_idletasks()
            requested_width = max(
                self.window.winfo_reqwidth(),
                self.panel.winfo_reqwidth(),
            )
            adjusted_width = min(
                max(420, requested_width),
                available_width,
            )
            if adjusted_width == width:
                break
            width = adjusted_width

        requested_height = max(
            self.window.winfo_reqheight(),
            self.panel.winfo_reqheight(),
        )
        height = min(max(190, requested_height), available_height)
        minimum_width = min(max(390, requested_width), available_width)
        minimum_height = min(max(180, requested_height), available_height)
        self.window.minsize(minimum_width, minimum_height)

        x = max(left, min(self.window.winfo_rootx(), right - width))
        y = max(top, min(self.window.winfo_rooty(), bottom - height))
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self._position = (x, y)

    def _draw_artist_block_icon(self) -> None:
        icon = getattr(self, "_artist_block_icon", None)
        if icon is None:
            return
        color = (
            self._colors["text"]
            if self._track_artist and getattr(self, "_active", False)
            else self._colors["muted"]
        )
        background = self._colors["surface_alt"]
        icon_colors = (color, background)
        if icon_colors == getattr(self, "_artist_block_colors", None):
            return
        size = 24
        scale = 4
        image = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)

        def point(value: int) -> int:
            return value * scale

        draw.ellipse(
            (point(8), point(2), point(16), point(10)),
            fill=color,
        )
        draw.polygon(
            [
                (point(4), point(22)),
                (point(4), point(19)),
                (point(6), point(16)),
                (point(9), point(13)),
                (point(12), point(12)),
                (point(15), point(13)),
                (point(18), point(16)),
                (point(20), point(19)),
                (point(20), point(22)),
            ],
            fill=color,
        )
        draw.line(
            (point(2), point(2), point(22), point(22)),
            fill=background,
            width=point(5),
        )
        draw.line(
            (point(2), point(2), point(22), point(22)),
            fill=color,
            width=point(2),
        )
        image = image.resize((size, size), Image.Resampling.LANCZOS)
        self._artist_block_image = ImageTk.PhotoImage(image, master=self.window)
        self._artist_block_colors = icon_colors
        if self._artist_block_image_item is None:
            self._artist_block_image_item = icon.create_image(
                size // 2,
                size // 2,
                image=self._artist_block_image,
            )
        else:
            icon.itemconfigure(
                self._artist_block_image_item,
                image=self._artist_block_image,
            )

    def _draw_cover(self, event: tk.Event | None = None) -> None:
        if not hasattr(self, "cover"):
            return
        event_width = event.width if event is not None else 0
        event_height = event.height if event is not None else 0
        width = max(self.cover.winfo_width(), event_width, 96)
        height = max(self.cover.winfo_height(), event_height, 96)
        self.cover.delete("all")
        if self._cover_image is not None:
            self.cover.create_image(
                width / 2,
                height / 2,
                image=self._cover_image,
            )

    def _draw_progress(self, event: tk.Event | None = None) -> None:
        if not hasattr(self, "progress"):
            return
        self.progress.delete("all")
        event_width = event.width if event is not None else 0
        width = max(self.progress.winfo_width(), event_width, 200)
        center_y = 7
        start = 2
        end = width - 2
        position = start + (end - start) * self._progress_fraction
        self.progress.create_line(
            start,
            center_y,
            end,
            center_y,
            fill=self._colors["border"],
            width=3,
            capstyle=tk.ROUND,
        )
        self.progress.create_line(
            start,
            center_y,
            position,
            center_y,
            fill=self._accent,
            width=3,
            capstyle=tk.ROUND,
        )
        self.progress.create_oval(
            position - 4,
            center_y - 4,
            position + 4,
            center_y + 4,
            fill=self._accent,
            outline=self._accent,
        )

    def _seek_from_pointer(self, event: tk.Event) -> None:
        if self._duration <= 0 or not getattr(self, "_active", False):
            return
        width = self.progress.winfo_width()
        if width <= 4:
            return
        fraction = min(1.0, max(0.0, (event.x - 2) / (width - 4)))
        self._queue_seek(fraction * self._duration)

    def _queue_seek(self, position: float) -> None:
        self._pending_seek = min(self._duration, max(0.0, position))
        self._seek_track_title = self._track_title
        self._progress_fraction = self._pending_seek / self._duration
        self.elapsed_label.configure(text=_format_time(self._pending_seek))
        self._draw_progress()
        if self._seek_sync_after is not None:
            self.window.after_cancel(self._seek_sync_after)
            self._seek_sync_after = None
        if self._seek_after is not None:
            self.window.after_cancel(self._seek_after)
        self._seek_after = self.window.after(160, self._apply_seek)

    def _apply_seek(self) -> None:
        self._seek_after = None
        if self._pending_seek is None:
            return
        try:
            self._seek_to(self._pending_seek)
        except (KeyError, RuntimeError, TypeError, ValueError) as error:
            self._cancel_pending_seek()
            self.subtitle_label.configure(
                text=f"No se pudo cambiar la posición: {error}"
            )
            self.window.after_idle(self._fit_to_content)
        else:
            self._seek_sync_after = self.window.after(
                1500,
                self._clear_pending_seek,
            )

    def _clear_pending_seek(self) -> None:
        self._pending_seek = None
        self._seek_track_title = None
        self._seek_after = None
        self._seek_sync_after = None

    def _cancel_pending_seek(self) -> None:
        for callback_id in (self._seek_after, self._seek_sync_after):
            if callback_id is not None:
                self.window.after_cancel(callback_id)
        self._clear_pending_seek()

    def _draw_volume(self, event: tk.Event | None = None) -> None:
        if not hasattr(self, "volume_scale"):
            return
        self.volume_scale.delete("all")
        event_width = event.width if event is not None else 0
        width = max(self.volume_scale.winfo_width(), event_width, 82)
        center_y = 6
        start = 4
        end = width - 4
        position = start + (end - start) * self._last_volume / 100
        self.volume_scale.create_line(
            start,
            center_y,
            end,
            center_y,
            fill=self._colors["border"],
            width=2,
            capstyle=tk.ROUND,
        )
        self.volume_scale.create_line(
            start,
            center_y,
            position,
            center_y,
            fill=self._accent,
            width=2,
            capstyle=tk.ROUND,
        )
        self.volume_scale.create_oval(
            position - 4,
            center_y - 4,
            position + 4,
            center_y + 4,
            fill=self._accent,
            outline=self._accent,
        )

    def _set_volume_from_pointer(self, event: tk.Event) -> None:
        width = max(self.volume_scale.winfo_width() - 8, 1)
        self._queue_volume(min(
            100,
            max(0, round((event.x - 4) / width * 100)),
        ))

    def _adjust_volume(self, amount: int) -> None:
        self._queue_volume(min(100, max(0, self._last_volume + amount)))

    def _queue_volume(self, level: int) -> None:
        self._last_volume = level
        self._pending_volume = level
        if self._volume_sync_after is not None:
            self.window.after_cancel(self._volume_sync_after)
            self._volume_sync_after = None
        self._draw_volume()
        if self._volume_after is not None:
            self.window.after_cancel(self._volume_after)
        self._volume_after = self.window.after(160, self._apply_volume)

    def toggle_visibility(self) -> None:
        if self._closed:
            return
        if self._visible:
            self.hide()
        else:
            self.show()

    def hide(self) -> None:
        """Oculta el panel sin cerrar el reproductor ni perder su posición."""
        if getattr(self, "_closed", False) or not getattr(self, "_visible", True):
            return
        poll_after = getattr(self, "_poll_after", None)
        if poll_after is not None:
            try:
                self.window.after_cancel(poll_after)
            except tk.TclError:
                pass
            self._poll_after = None
        self.window.withdraw()
        self._visible = False

    def show(self) -> None:
        """Muestra el panel en su posición actual."""
        if getattr(self, "_closed", False) or getattr(self, "_visible", True):
            return
        self.window.attributes("-topmost", self._always_on_top)
        self.window.deiconify()
        self.window.lift()
        self._visible = True
        if getattr(self, "_poll_after", None) is None:
            callback = (
                self._drain_results
                if getattr(self, "_request_pending", False)
                else self._request_state
            )
            self._poll_after = self.window.after(100, callback)
        self.window.after_idle(self._apply_topmost)

    def _position_bottom_right(self) -> None:
        self.window.update_idletasks()
        left, top, right, bottom = _work_area_bounds(self.window)
        width = max(self.window.winfo_width(), self.window.winfo_reqwidth())
        height = max(self.window.winfo_height(), self.window.winfo_reqheight())
        x = max(left, right - width - 12)
        y = max(top, bottom - height - 12)
        self._set_window_position(x, y)

    def _set_window_position(
        self,
        x: int,
        y: int,
        *,
        bounds: tuple[int, int, int, int] | None = None,
    ) -> None:
        left, top, right, bottom = bounds or _work_area_bounds(self.window)
        width = max(self.window.winfo_width(), self.window.winfo_reqwidth())
        height = max(self.window.winfo_height(), self.window.winfo_reqheight())
        x = max(left, min(x, max(left, right - width)))
        y = max(top, min(y, max(top, bottom - height)))
        self.window.geometry(f"+{x}+{y}")
        self._position = (x, y)

    def _apply_volume(self) -> None:
        self._volume_after = None
        try:
            self._set_volume(self._last_volume)
        except (KeyError, RuntimeError, TypeError, ValueError) as error:
            self._clear_pending_volume()
            self.subtitle_label.configure(
                text=f"No se pudo cambiar el volumen: {error}"
            )
            self.window.after_idle(self._fit_to_content)
        else:
            if self._volume_sync_after is not None:
                self.window.after_cancel(self._volume_sync_after)
            self._volume_sync_after = self.window.after(
                1000,
                self._clear_pending_volume,
            )

    def _clear_pending_volume(self) -> None:
        self._pending_volume = None
        self._volume_sync_after = None

    def _request_state(self) -> None:
        if (
            getattr(self, "_closed", False)
            or not getattr(self, "_visible", True)
            or getattr(self, "_request_pending", False)
        ):
            return
        self._request_pending = True
        threading.Thread(
            target=self._read_state,
            name="thania-music-ui-state",
            daemon=True,
        ).start()
        self._poll_after = self.window.after(100, self._drain_results)

    def _read_state(self) -> None:
        try:
            state = self._get_state()
        except Exception as error:
            self._results.put((False, str(error)))
        else:
            self._results.put((True, state))

    def _drain_results(self) -> None:
        if self._closed or not self._visible:
            return
        self._drain_thumbnail_results()
        try:
            succeeded, result = self._results.get_nowait()
        except queue.Empty:
            self._poll_after = self.window.after(100, self._drain_results)
            return
        self._request_pending = False
        if succeeded and isinstance(result, Mapping):
            try:
                self._render_state(result)
            except Exception as error:
                log_process(
                    "interface.music_player",
                    f"No se pudo actualizar el estado: {error}",
                    status="WARN",
                )
                self.subtitle_label.configure(
                    text="No se pudo actualizar el reproductor."
                )
                self.window.after_idle(self._fit_to_content)
        else:
            self.subtitle_label.configure(
                text=f"No se pudo leer el reproductor: {result}"
            )
            self.window.after_idle(self._fit_to_content)
        self._poll_after = self.window.after(250, self._request_state)

    def _render_state(self, state: Mapping[str, object]) -> None:
        title = state["title"]
        duration = float(state["duration"])
        elapsed = float(state["elapsed"])
        active = bool(state["active"])
        repeat_current = state["repeat_current"]
        repeat_mode = state["repeat_mode"]
        shuffle = state["shuffle"]
        can_previous = state["can_previous"]
        can_replay = state["can_replay"]
        is_favorite = state.get("is_favorite", False)
        profile_name = state.get("profile_name", "")
        if not all(
            isinstance(value, bool)
            for value in (
                repeat_current,
                shuffle,
                can_previous,
                can_replay,
                is_favorite,
            )
        ):
            raise TypeError("El estado del reproductor contiene controles inválidos.")
        if not isinstance(profile_name, str):
            raise TypeError("El estado del reproductor contiene un perfil inválido.")
        if repeat_mode not in ("off", "track", "playlist"):
            raise TypeError("El estado del reproductor tiene repetición inválida.")
        if repeat_current != (repeat_mode == "track"):
            raise TypeError("El estado de repetición del reproductor es inconsistente.")
        track_title = str(title) if active or can_replay else ""
        previous_artist_icon_state = (
            bool(getattr(self, "_track_artist", ""))
            and bool(getattr(self, "_active", False))
        )
        artist_value = state.get("artist", "")
        self._track_artist = (
            str(artist_value).strip()
            if isinstance(artist_value, str)
            else ""
        )
        if self._pending_seek is not None and (
            not active or self._seek_track_title != track_title
        ):
            self._cancel_pending_seek()
        self._duration = duration
        self._track_title = track_title
        self._active = active
        if previous_artist_icon_state != bool(self._track_artist and active):
            self._draw_artist_block_icon()
        self._is_favorite = is_favorite
        self._profile_name = profile_name
        thumbnail_url = state.get("thumbnail_url")
        if thumbnail_url is not None and not isinstance(thumbnail_url, str):
            raise TypeError(
                "El estado del reproductor contiene una portada inválida."
            )
        if thumbnail_url is not None:
            parsed_thumbnail = urlsplit(thumbnail_url)
            if parsed_thumbnail.scheme != "https" or not parsed_thumbnail.netloc:
                raise TypeError("La portada del reproductor debe usar HTTPS.")
        self._set_thumbnail(thumbnail_url)
        self._paused = bool(state["paused"])
        queued = state["queued"]
        if not isinstance(queued, list):
            raise TypeError("El estado del reproductor contiene una cola inválida.")
        volume = int(state["volume"])

        display_title = (
            str(title)
            if active or can_replay
            else "Nada reproduciéndose"
        )
        self.title_label.configure(text=display_title)
        status = (
            "En pausa"
            if active and self._paused
            else "Reproduciendo"
            if active
            else "Finalizada · puedes repetirla"
            if can_replay
            else "THANIA · música"
        )
        if queued:
            status += f" · {len(queued)} en cola"
        if profile_name:
            status += f" · Perfil: {profile_name}"
        self.subtitle_label.configure(text=status)
        layout_signature = (display_title, status)
        if layout_signature != getattr(self, "_layout_signature", None):
            self._layout_signature = layout_signature
            self.window.after_idle(self._fit_to_content)
        if can_replay and not active:
            self.pause_button.configure(
                text="↻",
                command=self._replay_last,
                state=tk.NORMAL,
            )
        else:
            self.pause_button.configure(
                text="▶" if self._paused else "||",
                command=self._toggle_pause,
                state=tk.NORMAL if active else tk.DISABLED,
            )
        self.previous_button.configure(
            state=tk.NORMAL if can_previous else tk.DISABLED
        )
        if hasattr(self, "favorite_button"):
            self.favorite_button.configure(
                text="♥" if is_favorite else "♡",
                state=tk.NORMAL if active else tk.DISABLED,
                fg=(
                    self._colors["primary"]
                    if is_favorite
                    else self._colors["text"]
                ),
            )
        self._repeat_current = repeat_current
        self._repeat_mode = repeat_mode
        self._shuffle = shuffle
        self.repeat_button.configure(
            state=tk.NORMAL if active else tk.DISABLED,
            text={
                "off": "🔁",
                "track": "🔂",
                "playlist": "🔁∞",
            }[repeat_mode],
            fg=(
                self._colors["primary"]
                if repeat_mode != "off"
                else self._colors["text"]
            ),
        )
        self.shuffle_button.configure(
            state=tk.NORMAL if active or queued else tk.DISABLED,
            fg=(
                self._colors["primary"]
                if shuffle
                else self._colors["text"]
            ),
        )
        self.stop_button.configure(state=tk.NORMAL if active else tk.DISABLED)
        self.skip_button.configure(state=tk.NORMAL if active else tk.DISABLED)
        if hasattr(self, "not_recommend_button"):
            self.not_recommend_button.configure(
                state=tk.NORMAL if active else tk.DISABLED
            )
        can_block_artist = active and bool(self._track_artist)
        if can_block_artist != getattr(self, "_artist_block_enabled", False):
            self._artist_block_enabled = can_block_artist
            if hasattr(self, "ban_artist_button"):
                self.ban_artist_button.configure(
                    state=tk.NORMAL if can_block_artist else tk.DISABLED,
                    cursor="hand2" if can_block_artist else "arrow",
                )
            artist_block_icon = getattr(self, "_artist_block_icon", None)
            if artist_block_icon is not None:
                artist_block_icon.configure(
                    state=tk.NORMAL if can_block_artist else tk.DISABLED,
                    cursor="hand2" if can_block_artist else "arrow",
                )
        if (
            self._pending_seek is not None
            and abs(elapsed - self._pending_seek) <= 1.5
        ):
            self._cancel_pending_seek()
        shown_elapsed = (
            self._pending_seek
            if self._pending_seek is not None
            else elapsed
        )
        self._progress_fraction = (
            min(1.0, shown_elapsed / duration)
            if active and duration > 0
            else 0.0
        )
        self.elapsed_label.configure(text=_format_time(shown_elapsed))
        self.duration_label.configure(text=_format_time(duration))
        self._draw_progress()
        if self._pending_volume is None or volume == self._pending_volume:
            if self._pending_volume == volume:
                if self._volume_sync_after is not None:
                    self.window.after_cancel(self._volume_sync_after)
                self._clear_pending_volume()
            self._last_volume = volume
        self._draw_volume()

    def _set_thumbnail(self, thumbnail_url: str | None) -> None:
        if thumbnail_url == self._thumbnail_url:
            return
        self._thumbnail_url = thumbnail_url
        self._cover_image = None
        self._cover_accent = None
        self.apply_theme(
            self._base_colors,
            font_family=self._font_family,
            font_scale=self._font_scale,
            font_style=self._font_style,
        )
        if thumbnail_url is not None:
            threading.Thread(
                target=self._load_thumbnail,
                args=(thumbnail_url,),
                name="thania-music-thumbnail",
                daemon=True,
            ).start()

    def _load_thumbnail(self, thumbnail_url: str) -> None:
        try:
            with requests.get(
                thumbnail_url,
                timeout=(3.05, 8),
                stream=True,
                allow_redirects=False,
            ) as response:
                response.raise_for_status()
                content_length = response.headers.get("Content-Length")
                if (
                    content_length is not None
                    and int(content_length) > _MAX_THUMBNAIL_BYTES
                ):
                    raise ValueError("La portada supera el tamaño permitido.")
                image_data = bytearray()
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    image_data.extend(chunk)
                    if len(image_data) > _MAX_THUMBNAIL_BYTES:
                        raise ValueError("La portada supera el tamaño permitido.")
            image = _create_circular_thumbnail(
                bytes(image_data),
                _COVER_IMAGE_SIZE,
            )
        except (
            requests.RequestException,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ) as error:
            self._thumbnail_results.put(
                (thumbnail_url, f"{type(error).__name__}: {error}")
            )
        else:
            self._thumbnail_results.put((thumbnail_url, image))

    def _drain_thumbnail_results(self) -> None:
        while True:
            try:
                thumbnail_url, result = self._thumbnail_results.get_nowait()
            except queue.Empty:
                return
            if thumbnail_url != self._thumbnail_url:
                continue
            if isinstance(result, str):
                log_process(
                    "interface.music_player",
                    f"No se pudo cargar la portada ({result}).",
                    status="WARN",
                )
                continue
            self._cover_thumbnail = result
            self._cover_accent = _dominant_cover_color(result)
            self.apply_theme(
                self._base_colors,
                font_family=self._font_family,
                font_scale=self._font_scale,
                font_style=self._font_style,
            )
            self._draw_cover()

    def _toggle_pause(self) -> None:
        if not getattr(self, "_active", False):
            return
        resume_requested = self._paused
        self._paused = not resume_requested
        self.pause_button.configure(
            text="||" if not self._paused else "▶",
            state=tk.NORMAL,
        )
        self._send_command("/resume" if resume_requested else "/pause")

    def _ban_current_artist(self) -> None:
        artist = self._track_artist.strip()
        if not artist or not getattr(self, "_active", False):
            return
        self._send_command(f"no pongas más a {artist}")

    def _toggle_repeat(self) -> None:
        next_mode = {
            "off": "track",
            "track": "playlist",
            "playlist": "off",
        }[self._repeat_mode]
        self._repeat_mode = next_mode
        self._repeat_current = next_mode == "track"
        self.repeat_button.configure(
            text={
                "off": "🔁",
                "track": "🔂",
                "playlist": "🔁∞",
            }[next_mode],
            fg=(
                self._colors["primary"]
                if next_mode != "off"
                else self._colors["text"]
            )
        )
        self._send_command(f"/repeat {next_mode}")

    def _toggle_shuffle(self) -> None:
        self._shuffle = not self._shuffle
        self.shuffle_button.configure(
            fg=(
                self._colors["primary"]
                if self._shuffle
                else self._colors["text"]
            )
        )
        self._send_command(
            "/shuffle on" if self._shuffle else "/shuffle off"
        )

    def _replay_last(self) -> None:
        self._active = True
        self._paused = False
        self.pause_button.configure(
            text="||",
            command=self._toggle_pause,
            state=tk.NORMAL,
        )
        self._send_command("/replay")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for callback_id in (
            self._poll_after,
            self._volume_after,
            self._volume_sync_after,
            self._seek_after,
            self._seek_sync_after,
        ):
            if callback_id is not None:
                try:
                    self.window.after_cancel(callback_id)
                except tk.TclError:
                    pass
        self.window.destroy()
        self._on_close()


def _dwm_corner_preference(scale: int) -> int:
    if isinstance(scale, bool) or not isinstance(scale, int):
        raise TypeError("La escala de las esquinas debe ser un entero.")
    preferences = {
        0: _DWMWCP_DONOTROUND,
        1: _DWMWCP_ROUNDSMALL,
        2: _DWMWCP_ROUND,
    }
    try:
        return preferences[scale]
    except KeyError as error:
        raise ValueError("La escala de las esquinas debe estar entre 0 y 2.") from error


def _set_dwm_corner_style(hwnd: wintypes.HWND, scale: int) -> None:
    dwmapi = ctypes.windll.dwmapi
    corner_preference = _dwm_corner_preference(scale)
    _set_dwm_window_attribute(
        dwmapi,
        hwnd,
        _DWMWA_WINDOW_CORNER_PREFERENCE,
        corner_preference,
    )
    _set_dwm_window_attribute(
        dwmapi,
        hwnd,
        _DWMWA_BORDER_COLOR,
        _DWMWA_COLOR_NONE,
    )


def _top_level_hwnd(window: tk.Toplevel) -> wintypes.HWND:
    native_handle = window.wm_frame()
    try:
        handle_value = (
            int(native_handle, 0)
            if isinstance(native_handle, str)
            else int(native_handle)
        )
    except (TypeError, ValueError) as error:
        raise OSError("Tk no devolvió un identificador HWND válido.") from error
    if not handle_value:
        raise OSError("Tk no devolvió un identificador HWND válido.")
    return wintypes.HWND(handle_value)


def _set_dwm_window_attribute(
    dwmapi: Any,
    hwnd: wintypes.HWND,
    attribute: int,
    value: int,
) -> None:
    set_window_attribute = dwmapi.DwmSetWindowAttribute
    set_window_attribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    set_window_attribute.restype = ctypes.c_int32
    native_value = wintypes.DWORD(value)
    result = set_window_attribute(
        hwnd,
        attribute,
        ctypes.byref(native_value),
        ctypes.sizeof(native_value),
    )
    if result != 0:
        raise OSError(
            f"DwmSetWindowAttribute falló "
            f"(HRESULT 0x{result & 0xFFFFFFFF:08X})."
        )


def _work_area_bounds(window: tk.Toplevel) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    try:
        succeeded = ctypes.windll.user32.SystemParametersInfoW(
            0x0030,
            0,
            ctypes.byref(rect),
            0,
        )
    except (AttributeError, OSError):
        succeeded = False
    if succeeded:
        return rect.left, rect.top, rect.right, rect.bottom
    log_process(
        "interface.music_player",
        "No se pudo consultar el área de trabajo de Windows; "
        "se usará el tamaño completo de la pantalla.",
        status="WARN",
    )
    return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()


def _format_time(seconds: float) -> str:
    total = max(0, int(seconds))
    minutes, seconds_left = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds_left:02d}"
    return f"{minutes:02d}:{seconds_left:02d}"


def _create_circular_thumbnail(image_data: bytes, size: int) -> Image.Image:
    with Image.open(BytesIO(image_data)) as source:
        if source.width * source.height > 40_000_000:
            raise ValueError("La portada tiene una resolución excesiva.")
        image = ImageOps.fit(
            source.convert("RGBA"),
            (size, size),
            method=Image.Resampling.LANCZOS,
            bleed=_COVER_EDGE_CROP,
        )
    supersampled_size = size * 8
    mask = Image.new("L", (supersampled_size, supersampled_size), 0)
    ImageDraw.Draw(mask).ellipse(
        (0, 0, supersampled_size - 1, supersampled_size - 1),
        fill=255,
    )
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def _thumbnail_for_surface(
    image: Image.Image,
    surface: str,
    ring_color: str | None = None,
) -> Image.Image:
    artwork = image.convert("RGBA")
    if ring_color is not None:
        size = image.width
        scale = 16
        stroke_width = 1.5
        supersampled_size = size * scale
        ring_mask = Image.new("L", (supersampled_size, supersampled_size), 0)
        inset = round((stroke_width / 2 + 1) * scale)
        ImageDraw.Draw(ring_mask).ellipse(
            (
                inset,
                inset,
                supersampled_size - 1 - inset,
                supersampled_size - 1 - inset,
            ),
            outline=255,
            width=round(stroke_width * scale),
        )
        ring_mask = ring_mask.resize(
            (size, size),
            Image.Resampling.LANCZOS,
        )
        ring = Image.new("RGBA", image.size, ring_color)
        ring.putalpha(ring_mask)
        artwork = Image.alpha_composite(artwork, ring)

    background = Image.new("RGB", image.size, surface)
    background.paste(artwork.convert("RGB"), mask=artwork.getchannel("A"))
    return background


def _dominant_cover_color(image: Image.Image) -> str | None:
    pixels = image.convert("RGBA").resize((24, 24)).tobytes()
    opaque_pixels = [
        tuple(pixels[index:index + 3])
        for index in range(0, len(pixels), 4)
        if pixels[index + 3] >= 192
    ]
    if not opaque_pixels:
        return None
    samples = Image.new("RGB", (len(opaque_pixels), 1))
    samples.putdata(opaque_pixels)
    palette = samples.quantize(
        colors=12,
        method=Image.Quantize.MEDIANCUT,
    ).convert("RGB")
    color_counts = palette.getcolors(len(opaque_pixels)) or []
    candidates: list[tuple[float, tuple[int, int, int]]] = []
    for count, color in color_counts:
        _, saturation, brightness = colorsys.rgb_to_hsv(
            *(channel / 255 for channel in color)
        )
        if saturation < 0.2 or brightness < 0.18:
            continue
        candidates.append(
            (count * saturation * (0.5 + brightness), color)
        )
    if not candidates:
        return None
    _, (red, green, blue) = max(candidates)
    return f"#{red:02X}{green:02X}{blue:02X}"


def _cover_palette(
    accent: str | None,
    base_colors: Mapping[str, str],
) -> dict[str, str]:
    colors = dict(base_colors)
    if accent is None:
        return colors

    channels = tuple(
        int(accent[index:index + 2], 16)
        for index in (1, 3, 5)
    )
    hue, saturation, _ = colorsys.rgb_to_hsv(
        *(channel / 255 for channel in channels)
    )
    saturation = max(0.48, saturation)
    background = _hsv_color(hue, saturation * 0.5, 0.095)
    surface = _hsv_color(hue, saturation * 0.42, 0.15)
    surface_alt = _hsv_color(hue, saturation * 0.42, 0.22)
    primary = _hsv_color(hue, saturation, 0.96)
    primary = correct_contrast_color(primary, surface_alt)

    colors.update(
        {
            "background": background,
            "sidebar": background,
            "surface": surface,
            "surface_alt": surface_alt,
            "selected": surface_alt,
            "border": correct_contrast_color(
                _hsv_color(hue, saturation * 0.28, 0.3),
                surface_alt,
                minimum=3.0,
            ),
            "text": correct_contrast_color(
                base_colors["text"],
                surface_alt,
            ),
            "muted": correct_contrast_color(
                base_colors["muted"],
                surface_alt,
                minimum=3.0,
            ),
            "numbers": correct_contrast_color(
                base_colors["numbers"],
                surface_alt,
            ),
            "primary": primary,
            "primary_dark": primary,
            "on_primary": correct_contrast_color(surface, primary),
        }
    )
    return colors


def _hsv_color(hue: float, saturation: float, value: float) -> str:
    channels = colorsys.hsv_to_rgb(hue, saturation, value)
    return "#" + "".join(f"{round(channel * 255):02X}" for channel in channels)
