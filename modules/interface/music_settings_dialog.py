"""Panel de control del módulo musical integrado con el tema de THANIA."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable, Mapping
from datetime import datetime
from tkinter import messagebox, ttk

from modules.music_module.storage.settings import MusicBehaviorSettings
from modules.interface.window_geometry import WindowGeometryManager

_ENTITY_TYPE_LABELS = {
    "artist": "Artista",
    "song": "Canción",
    "genre": "Género",
}
_ENTITY_TYPE_VALUES = {
    label.casefold(): entity_type
    for entity_type, label in _ENTITY_TYPE_LABELS.items()
}
_BLOCK_SCOPE_LABELS = {
    "session": "Esta sesión",
    "temporary": "Temporal",
    "permanent": "Permanente",
}


class MusicSettingsDialog:
    """Agrupa reproducción, perfiles, biblioteca y sesiones musicales."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        get_state: Callable[[], Mapping[str, object]] | None,
        execute_command: Callable[[str, Callable[[str], None]], object],
        set_volume: Callable[[int], object] | None,
        get_settings: Callable[[], Mapping[str, object]] | None,
        get_library_state: (
            Callable[[str | None], Mapping[str, object]] | None
        ),
        save_settings: (
            Callable[[Mapping[str, object]], Mapping[str, object]] | None
        ),
        open_player: Callable[[], object],
        is_player_visible: Callable[[], bool],
        colors: Mapping[str, str],
        font_family: str,
        font_scale: float,
        font_style: str,
        on_close: Callable[[], None],
        window_geometry_manager: WindowGeometryManager | None = None,
    ) -> None:
        self._get_state = get_state
        self._execute_command = execute_command
        self._set_volume = set_volume
        self._get_settings = get_settings
        self._get_library_state = get_library_state
        self._save_settings = save_settings
        self._window_geometry_manager = window_geometry_manager
        self._open_player = open_player
        self._is_player_visible = is_player_visible
        self._on_close = on_close
        self._font_family = font_family
        self._font_scale = font_scale
        self._font_style = font_style
        self._colors = dict(colors)
        self._frames: list[tuple[tk.Frame, str]] = []
        self._scrollable_canvases: list[tk.Canvas] = []
        self._labels: list[tuple[tk.Label, str, str, int, bool]] = []
        self._buttons: list[tuple[tk.Button, str, str]] = []
        self._entries: list[tk.Entry] = []
        self._checkbuttons: list[tk.Checkbutton] = []
        self._spinboxes: list[tk.Spinbox] = []
        self._policy_int_vars: dict[str, tk.IntVar] = {}
        self._policy_bool_vars: dict[str, tk.BooleanVar] = {}
        self._command_pending = False
        self._state_pending = False
        self._settings_pending = False
        self._library_request_id = 0
        self._selected_playlist: str | None = None
        self._closed = False
        self._confirm_clear_queue = True
        self._last_playback_state: Mapping[str, object] | None = None
        self._results: queue.Queue[tuple[str, object]] = queue.Queue()
        self._result_window: tk.Toplevel | None = None
        self._result_output: tk.Text | None = None

        self.window = tk.Toplevel(parent)
        self.window.title("Configuración de música · THANIA")
        self.window.configure(bg=self._colors["background"])
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        if window_geometry_manager is None:
            self.window.geometry("860x690")
            self.window.minsize(720, 600)
        else:
            window_geometry_manager.attach(
                self.window,
                "music_settings",
            )

        self._build_ui()
        self.window.bind("<F6>", self._previous_from_keyboard)
        self.window.bind("<F7>", self._toggle_playback_from_keyboard)
        self.window.bind("<F8>", self._skip_from_keyboard)
        self.apply_theme(
            colors,
            font_family=font_family,
            font_scale=font_scale,
            font_style=font_style,
        )
        self._poll_id = self.window.after(100, self._drain_results)
        self._refresh_id = self.window.after(2500, self._refresh_state)
        self.window.after_idle(self.window.lift)
        self.window.after_idle(self.window.focus_force)
        self._refresh_state()
        self._refresh_policy()
        self._refresh_library_state()

    def _font(self, size: int, bold: bool = False) -> tuple[str, int, str, str]:
        weight = "bold" if bold or self._font_style == "Negrita" else "normal"
        slant = "italic" if self._font_style == "Cursiva" else "roman"
        return (
            self._font_family,
            max(7, round(size * self._font_scale)),
            weight,
            slant,
        )

    def _frame(
        self,
        parent: tk.Misc,
        *,
        color: str = "surface",
        **options: object,
    ) -> tk.Frame:
        frame = tk.Frame(parent, bg=self._colors[color], **options)
        self._frames.append((frame, color))
        return frame

    def _label(
        self,
        parent: tk.Misc,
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
            font=self._font(size, bold),
            **options,
        )
        self._labels.append((label, foreground, background, size, bold))
        return label

    def _button(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], object],
        *,
        primary: bool = False,
        **options: object,
    ) -> tk.Button:
        background = "primary" if primary else "surface_alt"
        foreground = "on_primary" if primary else "text"
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=self._colors[background],
            fg=self._colors[foreground],
            activebackground=self._colors[
                "primary_dark" if primary else "selected"
            ],
            activeforeground=self._colors[foreground],
            disabledforeground=self._colors["muted"],
            relief=tk.FLAT,
            borderwidth=0,
            cursor="hand2",
            font=self._font(9, primary),
            padx=10,
            pady=6,
            **options,
        )
        self._buttons.append((button, background, foreground))
        return button

    def _entry(self, parent: tk.Misc, *, width: int = 30) -> tk.Entry:
        entry = tk.Entry(
            parent,
            width=width,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=self._colors["border"],
            highlightcolor=self._colors["primary"],
            bg=self._colors["surface_alt"],
            fg=self._colors["text"],
            insertbackground=self._colors["primary"],
            selectbackground=self._colors["primary"],
            selectforeground=self._colors["on_primary"],
            font=self._font(9),
        )
        self._entries.append(entry)
        return entry

    def _policy_integer(
        self,
        parent: tk.Misc,
        key: str,
        label: str,
        minimum: int,
        maximum: int,
    ) -> None:
        row = self._frame(parent)
        row.pack(fill=tk.X, pady=3)
        self._label(row, label, size=9, anchor="w").pack(
            side=tk.LEFT,
            fill=tk.X,
            expand=True,
        )
        variable = tk.IntVar(value=getattr(MusicBehaviorSettings(), key))
        self._policy_int_vars[key] = variable
        spinbox = tk.Spinbox(
            row,
            from_=minimum,
            to=maximum,
            textvariable=variable,
            width=6,
            relief=tk.FLAT,
            bg=self._colors["surface_alt"],
            fg=self._colors["text"],
            buttonbackground=self._colors["surface_alt"],
            insertbackground=self._colors["primary"],
            font=self._font(9),
        )
        spinbox.pack(side=tk.RIGHT)
        self._spinboxes.append(spinbox)

    def _policy_boolean(
        self,
        parent: tk.Misc,
        key: str,
        label: str,
    ) -> None:
        variable = tk.BooleanVar(
            value=getattr(MusicBehaviorSettings(), key)
        )
        self._policy_bool_vars[key] = variable
        checkbutton = tk.Checkbutton(
            parent,
            text=label,
            variable=variable,
            bg=self._colors["surface"],
            fg=self._colors["text"],
            activebackground=self._colors["surface"],
            activeforeground=self._colors["text"],
            selectcolor=self._colors["surface_alt"],
            anchor="w",
            justify=tk.LEFT,
            wraplength=680,
            font=self._font(9),
        )
        self._checkbuttons.append(checkbutton)
        checkbutton.bind(
            "<Configure>",
            lambda event, widget=checkbutton: widget.configure(
                wraplength=max(200, event.width - 12)
            ),
            add="+",
        )
        checkbutton.pack(fill=tk.X, pady=2)

    def _build_policy_tabs(self) -> None:
        mix = self._tab("Mezcla", scrollable=True)
        mix_section = self._section(mix, "Personalización y diversidad")
        for key, label, minimum, maximum in (
            ("mix_length", "Canciones por mezcla", 1, 30),
            ("profile_percent", "Basadas en tus gustos (%)", 0, 100),
            ("discovery_percent", "Descubrimiento similar (%)", 0, 100),
            ("surprise_percent", "Sorpresa (%)", 0, 100),
            ("artist_repeat_limit", "Máximo por artista en la mezcla", 1, 5),
            ("artist_cooldown", "Canciones distintas antes de repetir artista", 0, 10),
            ("artist_focus_min", "Mínimo de canciones al pedir un artista", 1, 10),
            ("artist_focus_max", "Máximo de canciones al pedir un artista", 1, 10),
        ):
            self._policy_integer(mix_section, key, label, minimum, maximum)
        self._policy_boolean(
            mix_section,
            "avoid_disliked_tracks",
            "Excluir canciones marcadas como no me gusta",
        )
        self._policy_boolean(
            mix_section,
            "avoid_recent_tracks",
            "Evitar canciones del historial reciente",
        )
        region = self._section(mix, "Región para perfiles nuevos")
        region_row = self._frame(region)
        region_row.pack(fill=tk.X)
        self._label(region_row, "País o región").pack(side=tk.LEFT, padx=(0, 8))
        self._region_entry = self._entry(region_row, width=24)
        self._region_entry.insert(0, MusicBehaviorSettings().region)
        self._region_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._policy_boolean(
            region,
            "ask_new_user_preferences",
            "Preguntar por gustos cuando el perfil aún no tiene señales",
        )

        feedback = self._tab("Feedback", scrollable=True)
        feedback_section = self._section(feedback, "Aprendizaje de gustos")
        for key, label, minimum, maximum in (
            ("feedback_interval_min", "Preguntar desde cada N canciones", 1, 20),
            ("feedback_interval_max", "Preguntar como máximo cada N canciones", 1, 20),
            ("feedback_timeout_seconds", "Esperar respuesta (segundos)", 2, 60),
        ):
            self._policy_integer(
                feedback_section,
                key,
                label,
                minimum,
                maximum,
            )
        self._policy_boolean(
            feedback_section,
            "feedback_enabled",
            "Preguntar si gusta una canción y guardar la respuesta por perfil",
        )
        self._policy_boolean(
            feedback_section,
            "respect_requested_context",
            "Priorizar el género, ánimo o actividad que se pidió",
        )

        session = self._tab("Sesión y cola", scrollable=True)
        session_section = self._section(session, "Reanudación y límites")
        for key, label, minimum, maximum in (
            ("history_context_limit", "Canciones recientes para personalizar", 1, 5000),
            ("affinity_half_life_days", "Vida media de afinidad (días)", 1, 365),
            ("session_affinity_limit", "Tamaño del perfil de sesión", 1, 30),
            ("session_affinity_weight", "Peso del perfil de sesión (%)", 0, 100),
            ("session_expiration_hours", "Caducar sesión tras inactividad (horas)", 1, 720),
            ("session_duration_minutes", "Duración de sesión musical (minutos)", 5, 240),
        ):
            self._policy_integer(
                session_section,
                key,
                label,
                minimum,
                maximum,
            )
        self._policy_boolean(
            session_section,
            "resume_session",
            "Conservar canción, posición y cola al cerrar la aplicación",
        )
        self._policy_boolean(
            session_section,
            "confirm_clear_queue",
            "Pedir confirmación antes de vaciar la cola",
        )

    def _build_ui(self) -> None:
        content = self._frame(self.window, color="background")
        content.pack(fill=tk.BOTH, expand=True, padx=20, pady=16)
        self._label(
            content,
            "Música",
            background="background",
            size=18,
            bold=True,
            anchor="w",
        ).pack(fill=tk.X)
        self._label(
            content,
            "Administra la reproducción, tus gustos y tu biblioteca musical.",
            foreground="muted",
            background="background",
            size=9,
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 12))

        self.notebook = ttk.Notebook(content, style="Music.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self._build_playback_tab()
        self._build_queue_tab()
        self._build_profile_tab()
        self._build_library_tab()
        self._build_session_tab()
        self._build_policy_tabs()
        self._button(
            content,
            "Guardar reglas musicales",
            self._save_policy,
            primary=True,
        ).pack(anchor="e", pady=(8, 0))

        activity = self._frame(content, color="surface")
        activity.pack(fill=tk.X, pady=(10, 0))
        self._label(
            activity,
            "Actividad de reproducción y cola",
            size=9,
            bold=True,
            anchor="w",
        ).pack(fill=tk.X, padx=10, pady=(7, 2))
        output_frame = self._frame(activity, color="surface")
        output_frame.pack(fill=tk.X, padx=10, pady=(0, 8))
        self.output = tk.Text(
            output_frame,
            height=4,
            wrap=tk.WORD,
            state=tk.DISABLED,
            relief=tk.FLAT,
            bg=self._colors["surface_alt"],
            fg=self._colors["text"],
            insertbackground=self._colors["primary"],
            font=self._font(9),
        )
        self.output.pack(fill=tk.X)

    def _tab(self, title: str, *, scrollable: bool = False) -> tk.Frame:
        frame = self._frame(self.notebook, color="background", padx=12, pady=12)
        self.notebook.add(frame, text=title)
        if not scrollable:
            return frame

        canvas = tk.Canvas(
            frame,
            bg=self._colors["background"],
            highlightthickness=0,
            borderwidth=0,
        )
        scrollbar = ttk.Scrollbar(
            frame,
            orient=tk.VERTICAL,
            command=canvas.yview,
        )
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.configure(yscrollcommand=scrollbar.set)
        content = self._frame(canvas, color="background")
        content_window = canvas.create_window(
            (0, 0),
            window=content,
            anchor=tk.NW,
        )
        content.bind(
            "<Configure>",
            lambda event: canvas.configure(
                scrollregion=(0, 0, event.width, event.height)
            ),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(
                content_window,
                width=event.width,
            ),
        )
        self._scrollable_canvases.append(canvas)
        return content

    def show_queue(self) -> None:
        """Selecciona la vista de canción actual, cola e historial."""
        self.notebook.select(self._queue_tab)
        self.refresh_state()

    def _section(self, parent: tk.Misc, title: str) -> tk.Frame:
        section = self._frame(
            parent,
            color="surface",
            highlightbackground=self._colors["border"],
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        section.pack(fill=tk.X, pady=(0, 9))
        self._label(section, title, size=10, bold=True, anchor="w").pack(
            fill=tk.X,
            pady=(0, 7),
        )
        return section

    def _build_playback_tab(self) -> None:
        tab = self._tab("Reproducción", scrollable=True)
        current = self._section(tab, "Reproducción actual")
        self._state_text = tk.StringVar(value="Consultando el reproductor…")
        state_label = self._label(
            current,
            "",
            size=10,
            bold=True,
            anchor="w",
            textvariable=self._state_text,
            justify=tk.LEFT,
            wraplength=760,
        )
        state_label.pack(fill=tk.X)
        state_label.bind(
            "<Configure>",
            lambda event: state_label.configure(
                wraplength=max(200, event.width)
            ),
            add="+",
        )
        controls = self._frame(current)
        controls.pack(fill=tk.X, pady=(9, 0))
        for label, command in (
            ("Anterior", "/previous"),
            ("Pausar", "/pause"),
            ("Reanudar", "/resume"),
            ("Siguiente", "/skip"),
            ("Detener", "/stop"),
            ("Favorita", "/favorite"),
        ):
            self._button(
                controls,
                label,
                lambda value=command: self._send_command(value),
            ).pack(side=tk.LEFT, padx=(0, 5))

        search = self._section(tab, "Buscar música")
        row = self._frame(search)
        row.pack(fill=tk.X)
        self._search_type = tk.StringVar(value="Canción o búsqueda")
        ttk.Combobox(
            row,
            textvariable=self._search_type,
            values=("Canción o búsqueda", "Artista"),
            state="readonly",
            width=20,
            style="Music.TCombobox",
        ).pack(side=tk.LEFT, padx=(0, 7))
        self._search_entry = self._entry(row)
        self._search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._search_entry.bind("<Return>", self._submit_search_event)
        self._button(
            row,
            "Buscar y reproducir",
            self._play_search,
            primary=True,
        ).pack(side=tk.LEFT, padx=(7, 0))
        self._button(
            search,
            "Elegir música para mí",
            lambda: self._send_command("Thania, pon música"),
        ).pack(anchor="w", pady=(8, 0))

        preferences = self._section(tab, "Opciones de reproducción")
        mode_row = self._frame(preferences)
        mode_row.pack(fill=tk.X, pady=(0, 8))
        self._label(mode_row, "Repetir").pack(side=tk.LEFT, padx=(0, 8))
        self._repeat_mode = tk.StringVar(value="off")
        repeat = ttk.Combobox(
            mode_row,
            textvariable=self._repeat_mode,
            values=("off", "track", "playlist"),
            state="readonly",
            width=14,
            style="Music.TCombobox",
        )
        self._repeat_combobox = repeat
        repeat.pack(side=tk.LEFT)
        repeat.bind("<<ComboboxSelected>>", self._repeat_changed)
        self._shuffle = tk.BooleanVar(value=False)
        self._shuffle_checkbutton = tk.Checkbutton(
            mode_row,
            text="Reproducción aleatoria",
            variable=self._shuffle,
            command=self._toggle_shuffle,
            bg=self._colors["surface"],
            fg=self._colors["text"],
            activebackground=self._colors["surface"],
            activeforeground=self._colors["text"],
            selectcolor=self._colors["surface_alt"],
            font=self._font(9),
        )
        self._checkbuttons.append(self._shuffle_checkbutton)
        self._shuffle_checkbutton.pack(side=tk.LEFT, padx=(18, 0))
        volume_row = self._frame(preferences)
        volume_row.pack(fill=tk.X)
        self._label(volume_row, "Volumen").pack(side=tk.LEFT, padx=(0, 8))
        self._volume_value = tk.IntVar(value=70)
        self._volume_label = self._label(volume_row, "70%", foreground="numbers")
        self._volume_label.pack(side=tk.RIGHT)
        self._volume_scale = tk.Scale(
            volume_row,
            from_=0,
            to=100,
            resolution=1,
            orient=tk.HORIZONTAL,
            showvalue=False,
            variable=self._volume_value,
            command=self._show_volume,
            bg=self._colors["surface"],
            fg=self._colors["text"],
            troughcolor=self._colors["surface_alt"],
            activebackground=self._colors["primary"],
            highlightthickness=0,
            relief=tk.FLAT,
        )
        self._volume_scale.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._volume_scale.bind("<ButtonRelease-1>", self._apply_volume)

        self._player_button = self._button(
            tab,
            "Abrir reproductor de música",
            self._toggle_player,
        )
        self._player_button.pack(anchor="e", pady=(0, 2))
        self._label(
            tab,
            "Atajos: F6 anterior · F7 pausar o reanudar · F8 siguiente",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 0))
        self._update_player_button()

    def _build_queue_tab(self) -> None:
        tab = self._tab("Cola e historial", scrollable=True)
        self._queue_tab = tab.master.master
        current = self._section(tab, "Sonando ahora")
        self._queue_current = tk.StringVar(value="Nada reproduciéndose")
        self._label(
            current,
            "",
            size=10,
            bold=True,
            anchor="w",
            textvariable=self._queue_current,
        ).pack(fill=tk.X)

        upcoming = self._section(
            tab,
            "En reproducción y siguientes · selecciona para ordenar",
        )
        self._queue_tree = self._build_track_tree(upcoming, height=6)
        queue_controls = self._frame(upcoming)
        queue_controls.pack(fill=tk.X, pady=(7, 0))
        for label, direction in (("Subir", -1), ("Bajar", 1)):
            self._button(
                queue_controls,
                label,
                lambda value=direction: self._move_selected_queue(value),
            ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            queue_controls,
            "Quitar",
            self._remove_selected_queue,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            queue_controls,
            "Me gusta",
            lambda: self._set_selected_feedback("like"),
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            queue_controls,
            "No me gusta",
            lambda: self._set_selected_feedback("dislike"),
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            queue_controls,
            "Vaciar cola",
            self._clear_queue_from_ui,
        ).pack(side=tk.LEFT)

        history = self._section(tab, "Historial reciente")
        self._history_tree = self._build_track_tree(history, height=6)

    def _build_track_tree(
        self,
        parent: tk.Misc,
        *,
        height: int,
    ) -> ttk.Treeview:
        tree = ttk.Treeview(
            parent,
            columns=("title", "artist", "genre", "origin"),
            show="headings",
            height=height,
            style="Music.Treeview",
            selectmode="browse",
        )
        tree.heading("title", text="Canción", anchor=tk.CENTER)
        tree.heading("artist", text="Artista", anchor=tk.CENTER)
        tree.heading("genre", text="Género", anchor=tk.CENTER)
        tree.heading("origin", text="Origen", anchor=tk.CENTER)
        tree.column("title", width=250, anchor=tk.CENTER, minwidth=140)
        tree.column("artist", width=160, anchor=tk.CENTER, minwidth=110)
        tree.column("genre", width=120, anchor=tk.CENTER, minwidth=90)
        tree.column("origin", width=130, anchor=tk.CENTER, minwidth=90)
        tree.pack(fill=tk.X, expand=True)
        return tree

    def _build_selection_tree(
        self,
        parent: tk.Misc,
        columns: tuple[tuple[str, str, int], ...],
        *,
        height: int = 5,
    ) -> ttk.Treeview:
        container = self._frame(parent, color="surface")
        container.pack(fill=tk.X, pady=(6, 0))
        tree = ttk.Treeview(
            container,
            columns=tuple(column[0] for column in columns),
            show="headings",
            height=height,
            style="Music.Treeview",
            selectmode="browse",
        )
        for key, heading, width in columns:
            tree.heading(key, text=heading, anchor=tk.CENTER)
            tree.column(
                key,
                width=width,
                anchor=tk.CENTER,
                minwidth=min(width, 110),
            )
        scrollbar = ttk.Scrollbar(
            container,
            orient=tk.VERTICAL,
            command=tree.yview,
        )
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        return tree

    def _build_profile_tab(self) -> None:
        tab = self._tab("Perfil y gustos", scrollable=True)
        profile = self._section(tab, "Perfil musical")
        self._label(
            profile,
            "Nombre del perfil",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X)
        profile_row = self._frame(profile)
        profile_row.pack(fill=tk.X)
        self._profile_entry = self._entry(profile_row, width=28)
        self._profile_entry.pack(fill=tk.X, expand=True)
        actions = self._frame(profile)
        actions.pack(fill=tk.X, pady=(8, 0))
        for label, prefix in (
            ("Crear", "/music profile create "),
            ("Usar", "/music profile use "),
        ):
            self._button(
                actions,
                label,
                lambda start=prefix: self._send_value_command(
                    self._profile_entry,
                    start,
                    "Escribe el nombre del perfil.",
                ),
            ).pack(side=tk.LEFT, padx=(6, 0))
        for label, command, result_title in (
            ("Ver perfiles", "/music profile list", "Perfiles musicales"),
            ("Perfil actual", "/music profile current", "Perfil musical actual"),
        ):
            self._button(
                actions,
                label,
                lambda value=command, title=result_title: self._send_command(
                    value,
                    result_title=title,
                ),
            ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            profile,
            "Eliminar perfil seleccionado",
            self._delete_selected_profile,
        ).pack(anchor=tk.W, pady=(8, 0))
        self._label(
            profile,
            "También elimina sus playlists, favoritos, gustos, bloqueos e historial.",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 0))
        self._label(
            profile,
            "Selecciona un perfil para cargarlo en el campo.",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        self._profile_tree = self._build_selection_tree(
            profile,
            (("name", "Perfil", 300), ("status", "Estado", 110)),
            height=4,
        )
        self._profile_tree.bind(
            "<<TreeviewSelect>>",
            self._select_profile,
        )

        tastes = self._section(tab, "Preferencias y gustos")
        row = self._frame(tastes)
        row.pack(fill=tk.X)
        self._preference_category = tk.StringVar(value="artista")
        ttk.Combobox(
            row,
            textvariable=self._preference_category,
            values=("artista", "género", "estilo"),
            state="readonly",
            width=12,
            style="Music.TCombobox",
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._preference_entry = self._entry(row)
        self._preference_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._button(
            row,
            "Guardar",
            self._save_preference,
            primary=True,
        ).pack(side=tk.LEFT, padx=(6, 0))
        taste_actions = self._frame(tastes)
        taste_actions.pack(fill=tk.X, pady=(8, 0))
        self._button(
            taste_actions,
            "Eliminar preferencia",
            self._remove_preference,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            taste_actions,
            "Ver gustos guardados",
            lambda: self._send_command(
                "/music preferences",
                result_title="Gustos y preferencias",
            ),
        ).pack(side=tk.LEFT)
        self._label(
            tastes,
            "Preferencias guardadas",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        self._preferences_tree = self._build_selection_tree(
            tastes,
            (("category", "Tipo", 120), ("value", "Gusto", 360)),
            height=4,
        )
        blocked = self._section(tab, "Canciones y artistas que no quieres volver a escuchar")
        blocked_row = self._frame(blocked)
        blocked_row.pack(fill=tk.X)
        self._block_type = tk.StringVar(value="Artista")
        ttk.Combobox(
            blocked_row,
            textvariable=self._block_type,
            values=("Artista", "Canción", "Género"),
            state="readonly",
            width=12,
            style="Music.TCombobox",
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._block_entry = self._entry(blocked_row)
        self._block_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        block_actions = self._frame(blocked)
        block_actions.pack(fill=tk.X, pady=(8, 0))
        self._button(
            block_actions,
            "Banear",
            self._ban_music,
            primary=True,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            block_actions,
            "Desbloquear",
            self._unblock_music,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            block_actions,
            "Actualizar bloqueos",
            self._refresh_library_state,
        ).pack(side=tk.LEFT)
        self._label(
            blocked,
            "Artistas, canciones y géneros bloqueados",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        self._blocks_tree = self._build_selection_tree(
            blocked,
            (
                ("type", "Tipo", 100),
                ("value", "Artista o canción", 280),
                ("scope", "Duración", 130),
            ),
            height=5,
        )
        self._blocks_tree.bind(
            "<<TreeviewSelect>>",
            self._select_block,
        )

    def _build_library_tab(self) -> None:
        tab = self._tab("Biblioteca", scrollable=True)
        saved = self._section(tab, "Favoritos e historial")
        actions = self._frame(saved)
        actions.pack(fill=tk.X)
        for label, command, result_title in (
            ("Ver favoritos", "/favorites", "Canciones favoritas"),
            ("Guardar canción actual", "/favorite", None),
            ("Ver últimas 100", "/music history 100", "Historial musical"),
            ("Recomendar", "/music recommend", "Recomendaciones musicales"),
        ):
            self._button(
                actions,
                label,
                lambda value=command, title=result_title: self._send_command(
                    value,
                    result_title=title,
                ),
            ).pack(side=tk.LEFT, padx=(0, 6))
        self._label(
            saved,
            "Selecciona una canción para quitarla de favoritos.",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 2))
        self._favorites_tree = self._build_selection_tree(
            saved,
            (
                ("title", "Canción", 300),
                ("artist", "Artista", 230),
                ("genre", "Género", 140),
            ),
            height=5,
        )
        self._button(
            saved,
            "Quitar favorito",
            self._remove_favorite,
        ).pack(anchor="e", pady=(6, 0))
        self._button(
            saved,
            "Actualizar favoritos",
            self._refresh_library_state,
        ).pack(anchor="e", pady=(4, 0))

        playlists = self._section(tab, "Playlists locales")
        self._label(
            playlists,
            "Nombre de la playlist (nuevo nombre al cambiarla)",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X)
        name_row = self._frame(playlists)
        name_row.pack(fill=tk.X)
        self._playlist_entry = self._entry(name_row, width=26)
        self._playlist_entry.pack(fill=tk.X, expand=True)
        playlist_actions = self._frame(playlists)
        playlist_actions.pack(fill=tk.X, pady=(6, 0))
        self._button(
            playlist_actions,
            "Crear",
            lambda: self._send_value_command(
                self._playlist_entry,
                "/playlist create ",
                "Escribe el nombre de la playlist.",
            ),
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            playlist_actions,
            "Cambiar nombre",
            self._rename_selected_playlist,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._button(
            playlist_actions,
            "Listar",
            lambda: self._send_command(
                "/playlist list",
                result_title="Playlists locales",
            ),
        ).pack(side=tk.LEFT)
        self._label(
            playlists,
            "Selecciona una playlist para ver sus canciones.",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        self._playlists_tree = self._build_selection_tree(
            playlists,
            (("name", "Playlist", 300), ("count", "Canciones", 100)),
            height=4,
        )
        self._playlists_tree.bind(
            "<<TreeviewSelect>>",
            self._select_playlist,
        )
        self._label(
            playlists,
            "Haz clic en una fila para seleccionarla; la selección se conserva al actualizar.",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        self._button(
            playlists,
            "Eliminar playlist seleccionada",
            self._delete_selected_playlist,
        ).pack(anchor="e", pady=(6, 0))
        self._label(
            playlists,
            "Canciones de la playlist seleccionada",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        self._playlist_tracks_tree = self._build_selection_tree(
            playlists,
            (("title", "Canción", 300), ("source", "Búsqueda", 300)),
            height=4,
        )
        self._playlist_tracks_tree.bind(
            "<<TreeviewSelect>>",
            self._select_playlist_track,
        )

        self._label(
            playlists,
            "Canción o búsqueda para añadir o quitar",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))
        query_row = self._frame(playlists)
        query_row.pack(fill=tk.X)
        self._playlist_query = self._entry(query_row)
        self._playlist_query.pack(fill=tk.X, expand=True)
        query_actions = self._frame(playlists)
        query_actions.pack(fill=tk.X, pady=(6, 0))
        for label, operation in (
            ("Añadir", "add"),
            ("Quitar canción", "remove"),
            ("Reproducir", "play"),
        ):
            self._button(
                query_actions,
                label,
                lambda action=operation: self._playlist_action(action),
            ).pack(side=tk.LEFT, padx=(0, 6))

        self._label(
            playlists,
            "Importar una playlist de YouTube (pega aquí su URL)",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(10, 3))
        import_row = self._frame(playlists)
        import_row.pack(fill=tk.X)
        self._playlist_url = self._entry(import_row)
        self._playlist_url.pack(fill=tk.X, expand=True)
        import_actions = self._frame(playlists)
        import_actions.pack(fill=tk.X, pady=(6, 0))
        self._button(
            import_actions,
            "Importar",
            self._import_playlist,
        ).pack(side=tk.LEFT)

    def _build_session_tab(self) -> None:
        tab = self._tab("Sesión", scrollable=True)
        session = self._section(tab, "Sesión musical")
        description = self._label(
            session,
            "Reproduce sugerencias de tu perfil durante un máximo de 30 minutos. "
            "Al llegar al límite, THANIA espera tu confirmación.",
            foreground="muted",
            justify=tk.LEFT,
            wraplength=730,
            anchor="w",
        )
        description.pack(fill=tk.X, pady=(0, 8))
        description.bind(
            "<Configure>",
            lambda event: description.configure(
                wraplength=max(200, event.width)
            ),
            add="+",
        )
        row = self._frame(session)
        row.pack(fill=tk.X)
        self._session_entry = self._entry(row)
        self._session_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._button(
            row,
            "Iniciar",
            self._start_session,
            primary=True,
        ).pack(side=tk.LEFT, padx=(6, 0))
        actions = self._frame(session)
        actions.pack(fill=tk.X, pady=(8, 0))
        for label, command in (
            ("Consultar estado", "/music session status"),
            ("Continuar", "/music session continue"),
            ("Detener sesión", "/music session stop"),
        ):
            self._button(
                actions,
                label,
                lambda value=command: self._send_command(value),
            ).pack(side=tk.LEFT, padx=(0, 6))

    def _send_value_command(
        self,
        entry: tk.Entry,
        prefix: str,
        error: str,
    ) -> None:
        value = entry.get().strip()
        if not value:
            self._append_output(error)
            return
        self._send_command(prefix + value)

    def _remove_favorite(self) -> None:
        selected = self._favorites_tree.selection()
        if not selected:
            self._append_output("Selecciona la canción que quieres quitar de favoritos.")
            self._favorites_tree.focus_set()
            return
        values = self._favorites_tree.item(selected[0], "values")
        if not values or not str(values[0]).strip():
            self._append_output("No pude identificar la canción seleccionada.")
            return
        title = str(values[0]).strip()
        artist = str(values[1]).strip() if len(values) > 1 else ""
        query = f"{title} — {artist}" if artist else title
        self._send_command(
            f"/favorite remove {query}",
            result_title="Quitar favorito",
        )

    def _play_search(self) -> None:
        query = self._search_entry.get().strip()
        if query:
            command = (
                "/artist"
                if self._search_type.get() == "Artista"
                else "/play"
            )
            self._send_command(f"{command} {query}")

    def _ban_music(self) -> None:
        value = self._block_entry.get().strip()
        if not value:
            self._append_output("Escribe la canción, artista o género que quieres excluir.")
            self._block_entry.focus_set()
            return
        entity_type = _ENTITY_TYPE_VALUES.get(
            self._block_type.get().casefold()
        )
        if entity_type is None:
            self._append_output("Selecciona artista, canción o género.")
            return
        self._send_command(
            f"/music block {entity_type} -- {value}",
            result_title="Bloqueo musical",
        )

    def _unblock_music(self) -> None:
        selected = self._blocks_tree.selection()
        if selected:
            values = self._blocks_tree.item(selected[0], "values")
            if len(values) < 2:
                self._append_output("No pude identificar el bloqueo seleccionado.")
                return
            entity_type = _ENTITY_TYPE_VALUES.get(str(values[0]).casefold())
            value = str(values[1]).strip()
        else:
            entity_type = _ENTITY_TYPE_VALUES.get(
                self._block_type.get().casefold()
            )
            value = self._block_entry.get().strip()
        if not value:
            self._append_output(
                "Selecciona un bloqueo o escribe qué quieres desbloquear."
            )
            self._blocks_tree.focus_set()
            return
        if entity_type is None:
            self._append_output("Selecciona artista, canción o género.")
            return
        self._send_command(
            f"/music unblock {entity_type} -- {value}",
            result_title="Desbloquear música",
        )

    def _select_profile(self, event: tk.Event) -> None:
        if event.widget is not self._profile_tree:
            return
        selected = self._profile_tree.selection()
        if not selected:
            return
        values = self._profile_tree.item(selected[0], "values")
        if values and str(values[0]).strip():
            self._profile_entry.delete(0, tk.END)
            self._profile_entry.insert(0, str(values[0]))

    def _delete_selected_profile(self) -> None:
        selected = self._profile_tree.selection()
        if not selected:
            self._append_output("Selecciona el perfil que quieres eliminar.")
            self._profile_tree.focus_set()
            return
        values = self._profile_tree.item(selected[0], "values")
        if not values or not str(values[0]).strip():
            self._append_output("No pude identificar el perfil seleccionado.")
            return
        profile_name = str(values[0]).strip()
        if not messagebox.askyesno(
            "Eliminar perfil musical",
            (
                f"¿Eliminar «{profile_name}» y todos sus datos musicales, "
                "incluidos playlists, favoritos, gustos, bloqueos e historial? "
                "Esta acción no se puede deshacer."
            ),
            parent=self.window,
        ):
            return
        self._send_command(
            f"/music profile delete {profile_name}",
            result_title="Eliminar perfil musical",
        )

    def _select_block(self, event: tk.Event) -> None:
        if event.widget is not self._blocks_tree:
            return
        selected = self._blocks_tree.selection()
        if not selected:
            return
        values = self._blocks_tree.item(selected[0], "values")
        if len(values) < 2:
            return
        entity_type = _ENTITY_TYPE_VALUES.get(str(values[0]).casefold())
        if entity_type is None:
            return
        self._block_type.set(_ENTITY_TYPE_LABELS[entity_type])
        self._block_entry.delete(0, tk.END)
        self._block_entry.insert(0, str(values[1]))

    def _select_playlist(self, event: tk.Event) -> None:
        if event.widget is not self._playlists_tree:
            return
        selected = self._playlists_tree.selection()
        if not selected:
            return
        values = self._playlists_tree.item(selected[0], "values")
        if not values or not str(values[0]).strip():
            return
        playlist_name = str(values[0]).strip()
        already_selected = playlist_name == self._selected_playlist
        self._selected_playlist = playlist_name
        self._playlist_entry.delete(0, tk.END)
        self._playlist_entry.insert(0, playlist_name)
        self._playlist_query.delete(0, tk.END)
        if not already_selected:
            self._refresh_library_state(playlist_name)

    def _select_playlist_track(self, event: tk.Event) -> None:
        if event.widget is not self._playlist_tracks_tree:
            return
        selected = self._playlist_tracks_tree.selection()
        if not selected:
            return
        values = self._playlist_tracks_tree.item(selected[0], "values")
        if values and str(values[0]).strip():
            self._playlist_query.delete(0, tk.END)
            self._playlist_query.insert(0, str(values[0]))

    def _delete_selected_playlist(self) -> None:
        playlist_info = self._selected_playlist_info()
        if playlist_info is None:
            self._append_output("Selecciona la playlist que quieres eliminar.")
            self._playlists_tree.focus_set()
            return
        playlist_name, track_count = playlist_info
        count_description = (
            f" y sus {track_count} canciones guardadas"
            if track_count
            else " y sus canciones guardadas"
        )
        if not messagebox.askyesno(
            "Eliminar playlist local",
            (
                f"¿Eliminar la playlist local «{playlist_name}»"
                f"{count_description}? "
                "Esto no afecta la cola de reproducción ni listas externas "
                "y no se puede deshacer."
            ),
            parent=self.window,
        ):
            return
        self._send_command(
            f"/playlist delete {playlist_name}",
            result_title="Eliminar playlist local",
        )

    def _rename_selected_playlist(self) -> None:
        playlist_info = self._selected_playlist_info()
        if playlist_info is None:
            self._append_output("Selecciona la playlist que quieres renombrar.")
            self._playlists_tree.focus_set()
            return
        old_name, _ = playlist_info
        new_name = self._playlist_entry.get().strip()
        if not new_name:
            self._append_output("Escribe el nuevo nombre de la playlist.")
            self._playlist_entry.focus_set()
            return
        if new_name == old_name:
            self._append_output("Escribe un nombre distinto para la playlist.")
            self._playlist_entry.focus_set()
            return
        self._send_command(
            f"/playlist rename {old_name} -- {new_name}",
            result_title="Cambiar nombre de playlist",
        )

    def _selected_playlist_info(self) -> tuple[str, str] | None:
        selected = self._playlists_tree.selection()
        if selected:
            values = self._playlists_tree.item(selected[0], "values")
            if values and str(values[0]).strip():
                return (
                    str(values[0]).strip(),
                    str(values[1]).strip() if len(values) > 1 else "",
                )
            return None
        if self._selected_playlist is None:
            return None
        return self._selected_playlist, ""

    def _submit_search_event(self, event: tk.Event) -> str | None:
        if event.widget is self._search_entry:
            self._play_search()
            return "break"
        return None

    def _repeat_changed(self, event: tk.Event) -> None:
        if event.widget is self._repeat_combobox:
            self._send_command(f"/repeat {self._repeat_mode.get()}")

    def _save_preference(self) -> None:
        self._send_value_command(
            self._preference_entry,
            f"/music prefer {self._preference_category.get()} ",
            "Escribe un artista, género o estilo.",
        )

    def _remove_preference(self) -> None:
        self._send_value_command(
            self._preference_entry,
            f"/music forget {self._preference_category.get()} ",
            "Escribe la preferencia que quieres eliminar.",
        )

    def _playlist_action(self, action: str) -> None:
        name = (
            self._playlist_entry.get().strip()
            or self._selected_playlist
            or ""
        )
        query = self._playlist_query.get().strip()
        if not name:
            self._append_output("Escribe el nombre de la playlist.")
            return
        if action == "play":
            self._send_command(f"/playlist play {name}")
            return
        if not query:
            selected = self._playlist_tracks_tree.selection()
            if selected:
                values = self._playlist_tracks_tree.item(
                    selected[0],
                    "values",
                )
                if values:
                    query = str(values[0]).strip()
        if not query:
            self._append_output(
                "Escribe o selecciona una canción de la playlist."
            )
            self._playlist_query.focus_set()
            return
        self._send_command(f"/playlist {action} {name} -- {query}")

    def _import_playlist(self) -> None:
        url = self._playlist_url.get().strip()
        if not url:
            self._append_output("Pega la URL de una playlist de YouTube.")
            self._playlist_url.focus_set()
            return
        self._send_command(f"/playlist import {url}")

    def _start_session(self) -> None:
        source = self._session_entry.get().strip()
        command = "/music session start"
        if source:
            command += f" {source}"
        self._send_command(command)

    def _refresh_policy(self) -> None:
        if self._closed or self._settings_pending:
            return
        if self._get_settings is None:
            self._append_output("La configuración musical no está conectada.")
            return
        self._settings_pending = True
        worker = threading.Thread(
            target=self._get_policy_worker,
            name="thania-music-settings-policy",
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError as error:
            self._settings_pending = False
            self._append_output(
                f"No se pudo cargar la configuración musical: {error}"
            )

    def _get_policy_worker(self) -> None:
        try:
            if self._get_settings is None:
                return
            value = self._get_settings()
            settings = MusicBehaviorSettings.from_mapping(value)
            self._results.put(("policy", settings.to_dict()))
        except Exception as error:
            self._results.put(("policy_error", str(error)))
        finally:
            self._results.put(("policy_done", None))

    def _refresh_library_state(
        self,
        playlist_name: str | None = None,
    ) -> None:
        if self._closed:
            return
        provider = self._get_library_state
        if provider is None:
            self._append_output("La biblioteca musical no está conectada.")
            return
        self._library_request_id += 1
        request_id = self._library_request_id
        worker = threading.Thread(
            target=self._get_library_state_worker,
            args=(request_id, playlist_name, provider),
            name="thania-music-library-state",
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError as error:
            self._append_output(
                f"No se pudo actualizar la biblioteca musical: {error}"
            )

    def _get_library_state_worker(
        self,
        request_id: int,
        playlist_name: str | None,
        provider: Callable[[str | None], Mapping[str, object]],
    ) -> None:
        try:
            state = provider(playlist_name)
            if not isinstance(state, Mapping):
                raise TypeError("El módulo devolvió datos de biblioteca inválidos.")
            self._results.put(
                ("library_state", (request_id, playlist_name, state))
            )
        except Exception as error:
            self._results.put(
                ("library_state_error", (request_id, str(error)))
            )

    def _render_library_state(
        self,
        state: Mapping[str, object],
        playlist_name: str | None,
    ) -> None:
        profiles = state.get("profiles")
        self._populate_selection_tree(
            self._profile_tree,
            [
                {
                    "name": item["name"],
                    "status": "Activo" if item.get("active") else "",
                }
                for item in profiles
                if isinstance(item, Mapping)
                and isinstance(item.get("name"), str)
            ]
            if isinstance(profiles, list)
            else [],
            "profile",
            ("name", "status"),
        )

        preferences = state.get("preferences")
        self._populate_selection_tree(
            self._preferences_tree,
            [
                {
                    "category": {
                        "artist": "Artista",
                        "genre": "Género",
                        "style": "Estilo",
                    }.get(
                        str(item.get("category", "")),
                        str(item.get("category", "")),
                    ),
                    "value": item.get("value", ""),
                }
                for item in preferences
                if isinstance(item, Mapping)
            ]
            if isinstance(preferences, list)
            else [],
            "preference",
            ("category", "value"),
        )

        blocks = state.get("blocks")
        self._populate_selection_tree(
            self._blocks_tree,
            [
                {
                    "type": _ENTITY_TYPE_LABELS.get(
                        str(item.get("entity_type", "")),
                        str(item.get("entity_type", "")),
                    ),
                    "value": item.get("value", ""),
                    "scope": _BLOCK_SCOPE_LABELS.get(
                        str(item.get("scope", "")),
                        str(item.get("scope", "")),
                    ),
                }
                for item in blocks
                if isinstance(item, Mapping)
            ]
            if isinstance(blocks, list)
            else [],
            "block",
            ("type", "value", "scope"),
        )

        favorites = state.get("favorites")
        self._populate_selection_tree(
            self._favorites_tree,
            [
                {
                    "title": item.get("title", ""),
                    "artist": item.get("artist", ""),
                    "genre": item.get("genre", ""),
                }
                for item in favorites
                if isinstance(item, Mapping)
            ]
            if isinstance(favorites, list)
            else [],
            "favorite",
            ("title", "artist", "genre"),
        )

        playlists = state.get("playlists")
        playlist_items = (
            [
                {
                    "name": item.get("name", ""),
                    "count": item.get("count", 0),
                }
                for item in playlists
                if isinstance(item, Mapping)
            ]
            if isinstance(playlists, list)
            else []
        )
        self._populate_selection_tree(
            self._playlists_tree,
            playlist_items,
            "playlist",
            ("name", "count"),
        )

        if playlist_name is not None:
            self._selected_playlist = playlist_name
            entries = state.get("playlist_entries")
            self._populate_selection_tree(
                self._playlist_tracks_tree,
                [
                    {
                        "title": item.get("title", ""),
                        "source": item.get("source", ""),
                    }
                    for item in entries
                    if isinstance(item, Mapping)
                ]
                if isinstance(entries, list)
                else [],
                "playlist-track",
                ("title", "source"),
            )
        elif self._selected_playlist is not None:
            playlist_names = {
                str(item.get("name"))
                for item in playlist_items
                if item.get("name")
            }
            if self._selected_playlist in playlist_names:
                self._refresh_library_state(self._selected_playlist)
            else:
                self._selected_playlist = None
                self._playlist_entry.delete(0, tk.END)
                self._populate_selection_tree(
                    self._playlist_tracks_tree,
                    [],
                    "playlist-track",
                    ("title", "source"),
                )

    @staticmethod
    def _populate_selection_tree(
        tree: ttk.Treeview,
        items: list[Mapping[str, object]],
        prefix: str,
        columns: tuple[str, ...],
    ) -> None:
        selected = tree.selection()
        selected_values = (
            tuple(str(value) for value in tree.item(selected[0], "values"))
            if selected
            else None
        )
        for item_id in tree.get_children():
            tree.delete(item_id)
        for index, item in enumerate(items):
            values = tuple(str(item.get(column, "") or "") for column in columns)
            item_id = tree.insert(
                "",
                tk.END,
                iid=f"{prefix}-{index}",
                values=values,
            )
            if selected_values == values:
                tree.selection_set(item_id)
                tree.focus(item_id)

    def _apply_policy_values(self, value: object) -> None:
        if not isinstance(value, Mapping):
            self._append_output("El módulo devolvió opciones musicales inválidas.")
            return
        try:
            settings = MusicBehaviorSettings.from_mapping(value)
        except (TypeError, ValueError) as error:
            self._append_output(f"No pude aplicar las reglas musicales: {error}")
            return
        for key, variable in self._policy_int_vars.items():
            variable.set(getattr(settings, key))
        for key, variable in self._policy_bool_vars.items():
            variable.set(getattr(settings, key))
        self._confirm_clear_queue = settings.confirm_clear_queue
        self._region_entry.delete(0, tk.END)
        self._region_entry.insert(0, settings.region)

    def _save_policy(self) -> None:
        if self._save_settings is None:
            self._append_output("No está disponible el guardado de reglas musicales.")
            return
        values = MusicBehaviorSettings().to_dict()
        values.update(
            {
                key: variable.get()
                for key, variable in self._policy_int_vars.items()
            }
        )
        values.update(
            {
                key: variable.get()
                for key, variable in self._policy_bool_vars.items()
            }
        )
        values["region"] = self._region_entry.get().strip()
        try:
            settings = MusicBehaviorSettings.from_mapping(values)
        except (TypeError, ValueError) as error:
            self._append_output(f"Revisa las reglas musicales: {error}")
            return
        save_settings = self._save_settings
        self._run_task(
            lambda report: self._save_policy_worker(
                save_settings,
                settings.to_dict(),
                report,
            ),
            "Configuración musical guardada.",
        )

    def _save_policy_worker(
        self,
        save_settings: Callable[
            [Mapping[str, object]],
            Mapping[str, object],
        ],
        values: Mapping[str, object],
        report: Callable[[str], None],
    ) -> object:
        updated = save_settings(values)
        self._results.put(("policy", dict(updated)))
        report("Configuración musical guardada.")
        return updated

    def _toggle_shuffle(self) -> None:
        state = "on" if self._shuffle.get() else "off"
        self._send_command(f"/shuffle {state}")

    def _show_volume(self, value: str) -> None:
        self._volume_label.configure(text=f"{round(float(value))}%")

    def _apply_volume(self, _event: tk.Event) -> None:
        setter = self._set_volume
        if setter is None:
            self._append_output("El control de volumen no está conectado.")
            return
        if _event.widget is not self._volume_scale:
            return
        level = self._volume_value.get()
        self._run_task(
            lambda report: self._set_volume_with_report(setter, level, report),
            f"Volumen ajustado a {level}%.",
        )

    @staticmethod
    def _set_volume_with_report(
        setter: Callable[[int], object],
        level: int,
        report: Callable[[str], None],
    ) -> object:
        result = setter(level)
        if isinstance(result, str) and result:
            report(result)
        return result

    def _send_command(
        self,
        command: str,
        *,
        result_title: str | None = None,
    ) -> None:
        self._run_task(
            lambda report: self._execute_command(command, report),
            f"Orden enviada: {command}",
            result_title=result_title,
        )

    def _previous_from_keyboard(self, _event: tk.Event) -> str:
        self._send_command("/previous")
        return "break"

    def _toggle_playback_from_keyboard(self, _event: tk.Event) -> str:
        state = self._last_playback_state
        if state is not None and state.get("active"):
            command = "/resume" if state.get("paused") else "/pause"
            self._send_command(command)
        return "break"

    def _skip_from_keyboard(self, _event: tk.Event) -> str:
        self._send_command("/skip")
        return "break"

    def _selected_queue_index(self) -> int | None:
        selected = self._queue_tree.selection()
        if not selected:
            self._append_output("Selecciona una canción de la cola.")
            return None
        try:
            return int(selected[0].split("-", 1)[1])
        except ValueError:
            self._append_output("No pude identificar la canción seleccionada.")
            return None

    def _move_selected_queue(self, offset: int) -> None:
        index = self._selected_queue_index()
        if index is None:
            return
        target = index + offset
        if target < 0:
            return
        self._send_command(f"/queue move {index + 1} {target + 1}")

    def _remove_selected_queue(self) -> None:
        index = self._selected_queue_index()
        if index is not None:
            self._send_command(f"/queue remove {index + 1}")

    def _set_selected_feedback(self, response: str) -> None:
        for tree in (self._queue_tree, self._history_tree):
            selected = tree.selection()
            if not selected:
                continue
            values = tree.item(selected[0], "values")
            if len(values) < 3 or not str(values[0]).strip():
                self._append_output("Selecciona una canción del historial o cola.")
                return
            title, artist, genre = (str(value) for value in values[:3])
            self._send_command(
                f"/music feedback {response} -- {title} -- {artist} -- {genre}"
            )
            return
        self._append_output("Selecciona una canción del historial o cola.")

    def _clear_queue_from_ui(self) -> None:
        if self._confirm_clear_queue and not messagebox.askyesno(
            "Vaciar cola",
            "¿Quieres quitar todas las canciones pendientes?",
            parent=self.window,
        ):
            return
        command = (
            "/queue clear confirmed"
            if self._confirm_clear_queue
            else "/queue clear"
        )
        self._send_command(command)

    def _run_task(
        self,
        operation: Callable[[Callable[[str], None]], object],
        description: str,
        *,
        result_title: str | None = None,
    ) -> None:
        if self._closed:
            return
        if self._command_pending:
            self._append_output("Espera a que termine la operación actual.")
            return
        self._command_pending = True
        worker = threading.Thread(
            target=self._run_task_worker,
            args=(operation, description, result_title),
            name="thania-music-settings",
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError as error:
            self._command_pending = False
            self._append_output(
                f"No se pudo iniciar la operación musical: {error}"
            )

    def _run_task_worker(
        self,
        operation: Callable[[Callable[[str], None]], object],
        description: str,
        result_title: str | None = None,
    ) -> None:
        reported: list[str] = []

        def report(message: str) -> None:
            reported.append(message)
            self._report_message(message, result_title=result_title)

        try:
            result = operation(report)
            payload = getattr(result, "payload", None)
            response_text = (
                payload.get("text")
                if isinstance(payload, Mapping)
                else None
            )
            if isinstance(response_text, str) and response_text not in reported:
                self._queue_message(response_text, result_title=result_title)
            elif not reported:
                self._queue_message(description, result_title=result_title)
        except Exception as error:
            self._queue_message(
                f"No se pudo completar la acción musical: {error}",
                result_title=result_title,
            )
        finally:
            self._results.put(("task_done", None))

    def _queue_message(
        self,
        message: str,
        *,
        result_title: str | None = None,
    ) -> None:
        if result_title is None:
            self._results.put(("message", message))
        else:
            self._results.put(("result", (result_title, message)))

    def _report_message(
        self,
        message: str,
        *,
        result_title: str | None = None,
    ) -> None:
        if self._closed:
            return
        self._queue_message(message, result_title=result_title)

    def _refresh_state(self) -> None:
        if self._closed:
            return
        self.refresh_state()
        self._refresh_id = self.window.after(2500, self._refresh_state)

    def refresh_state(self) -> None:
        """Solicita una actualización inmediata del estado musical."""
        if self._closed:
            return
        if self._get_state is None:
            self._state_text.set("El estado del reproductor no está disponible.")
        elif not self._state_pending:
            self._state_pending = True
            worker = threading.Thread(
                target=self._get_state_worker,
                name="thania-music-settings-state",
                daemon=True,
            )
            try:
                worker.start()
            except RuntimeError as error:
                self._state_pending = False
                self._state_text.set(
                    f"No se pudo consultar el reproductor: {error}"
                )

    def _get_state_worker(self) -> None:
        try:
            if self._get_state is None:
                return
            self._results.put(("state", self._get_state()))
        except Exception as error:
            self._results.put(("state_error", str(error)))
        finally:
            self._results.put(("state_done", None))

    def _drain_results(self) -> None:
        if self._closed:
            return
        try:
            while True:
                kind, value = self._results.get_nowait()
                if kind == "message":
                    self._append_output(str(value))
                elif kind == "result":
                    if (
                        isinstance(value, tuple)
                        and len(value) == 2
                        and isinstance(value[0], str)
                        and isinstance(value[1], str)
                    ):
                        title, message = value
                        self._append_output(message)
                        self._show_result_window(title, message)
                elif kind == "state":
                    self._render_state(value)
                elif kind == "state_error":
                    self._state_text.set(f"No se pudo consultar el reproductor: {value}")
                elif kind == "policy":
                    self._apply_policy_values(value)
                elif kind == "policy_error":
                    self._append_output(
                        f"No pude cargar las reglas musicales: {value}"
                    )
                elif kind == "state_done":
                    self._state_pending = False
                elif kind == "library_state":
                    if (
                        isinstance(value, tuple)
                        and len(value) == 3
                        and isinstance(value[0], int)
                        and (value[1] is None or isinstance(value[1], str))
                        and isinstance(value[2], Mapping)
                        and value[0] == self._library_request_id
                    ):
                        self._render_library_state(value[2], value[1])
                elif kind == "library_state_error":
                    if (
                        isinstance(value, tuple)
                        and len(value) == 2
                        and isinstance(value[0], int)
                        and isinstance(value[1], str)
                        and value[0] == self._library_request_id
                    ):
                        self._append_output(
                            f"No se pudo cargar la biblioteca musical: {value[1]}"
                        )
                elif kind == "policy_done":
                    self._settings_pending = False
                elif kind == "task_done":
                    self._command_pending = False
                    self.refresh_state()
                    self._refresh_library_state()
        except queue.Empty:
            pass
        self._update_player_button()
        self._poll_id = self.window.after(100, self._drain_results)

    def _toggle_player(self) -> None:
        self._open_player()
        self._update_player_button()

    def _update_player_button(self) -> None:
        if self._is_player_visible():
            text = "Cerrar reproductor de música"
        else:
            text = "Abrir reproductor de música"
        self._player_button.configure(text=text)

    def _render_state(self, value: object) -> None:
        if not isinstance(value, Mapping):
            return
        self._last_playback_state = value
        title = str(value.get("title") or "Nada reproduciéndose")
        artist = str(value.get("artist") or "")
        active = bool(value.get("active"))
        paused = bool(value.get("paused"))
        queued = value.get("queued")
        queued_tracks = queued if isinstance(queued, list) else []
        current_track = value.get("current_track")
        status = "Pausada" if paused else "En reproducción" if active else "En espera"
        details = f"{status}: {title}"
        if artist:
            details += f" — {artist}"
        profile = value.get("profile_name")
        if isinstance(profile, str) and profile:
            details += f"\nPerfil: {profile}"
        elapsed = value.get("elapsed")
        duration = value.get("duration")
        if (
            isinstance(elapsed, (int, float))
            and not isinstance(elapsed, bool)
            and isinstance(duration, (int, float))
            and not isinstance(duration, bool)
        ):
            elapsed_text = self._format_time(elapsed)
            duration_text = self._format_time(duration)
            details += f"  ·  {elapsed_text} / {duration_text}"
        if queued_tracks:
            visible_queue = ", ".join(str(track) for track in queued_tracks[:3])
            remaining = len(queued_tracks) - 3
            if remaining > 0:
                visible_queue += f" y {remaining} más"
            details += f"\nCola ({len(queued_tracks)}): {visible_queue}"
        else:
            details += "\nCola vacía"
        if value.get("is_favorite") is True:
            details += "\nCanción guardada en favoritos"
        self._state_text.set(details)
        if isinstance(current_track, Mapping):
            current_title = str(current_track.get("title") or title)
            current_artist = str(current_track.get("artist") or artist)
        else:
            current_title, current_artist = title, artist
        self._queue_current.set(
            f"{current_title} — {current_artist}"
            if current_artist
            else current_title
        )
        self._populate_track_tree(
            self._queue_tree,
            value.get("queued_tracks"),
            "queue",
            current_track=(
                current_track
                if active and isinstance(current_track, Mapping)
                else None
            ),
        )
        self._populate_track_tree(
            self._history_tree,
            value.get("history_tracks"),
            "history",
        )
        volume = value.get("volume")
        if isinstance(volume, int) and not isinstance(volume, bool):
            self._volume_value.set(volume)
            self._volume_label.configure(text=f"{volume}%")
        repeat_mode = value.get("repeat_mode")
        if repeat_mode in ("off", "track", "playlist"):
            self._repeat_mode.set(str(repeat_mode))
        shuffle = value.get("shuffle")
        if isinstance(shuffle, bool):
            self._shuffle.set(shuffle)
        playback_state = (active, paused, title, artist)
        previous_playback_state = getattr(
            self,
            "_last_activity_playback_state",
            None,
        )
        if playback_state != previous_playback_state:
            if active:
                activity = (
                    "Pausada"
                    if paused
                    else "Reproduciendo"
                )
                track_label = (
                    f"{title} — {artist}"
                    if artist
                    else title
                )
                self.add_activity(f"{activity}: {track_label}")
            elif previous_playback_state is not None and previous_playback_state[0]:
                self.add_activity("La reproducción terminó.")
            self._last_activity_playback_state = playback_state

    @staticmethod
    def _populate_track_tree(
        tree: ttk.Treeview,
        value: object,
        prefix: str,
        *,
        current_track: Mapping[str, object] | None = None,
    ) -> None:
        if not isinstance(value, list):
            value = []
        selected = tree.selection()
        selected_index: int | None = None
        if selected:
            try:
                selected_index = int(selected[0].split("-", 1)[1])
            except ValueError:
                pass
        for item in tree.get_children():
            tree.delete(item)
        if current_track is not None:
            title = current_track.get("title")
            artist = current_track.get("artist", "")
            genre = current_track.get("genre", "")
            origin = current_track.get("playback_origin", "unknown")
            if isinstance(title, str):
                tree.insert(
                    "",
                    tk.END,
                    iid="now-playing",
                    values=(
                        f"▶ {title}",
                        artist if isinstance(artist, str) else "",
                        _display_genre(genre),
                        _playback_origin_label(origin),
                    ),
                )
        for index, track in enumerate(value):
            if not isinstance(track, Mapping):
                continue
            title = track.get("title")
            artist = track.get("artist", "")
            origin = track.get("playback_origin", "unknown")
            if not isinstance(title, str):
                continue
            tree.insert(
                "",
                tk.END,
                iid=f"{prefix}-{index}",
                values=(
                    title,
                    artist if isinstance(artist, str) else "",
                    _display_genre(track.get("genre", "")),
                    _playback_origin_label(origin),
                ),
            )
        if selected_index is not None:
            selected_item = f"{prefix}-{selected_index}"
            if tree.exists(selected_item):
                tree.selection_set(selected_item)

    @staticmethod
    def _format_time(seconds: int | float) -> str:
        total_seconds = max(0, int(seconds))
        minutes, remainder = divmod(total_seconds, 60)
        return f"{minutes}:{remainder:02d}"

    def _append_output(self, message: str) -> None:
        if self._closed or not self.window.winfo_exists():
            return
        self.output.configure(state=tk.NORMAL)
        self.output.insert(tk.END, message + "\n")
        line_count = int(self.output.index("end-1c").split(".", 1)[0])
        if line_count > 100:
            self.output.delete("1.0", f"{line_count - 100}.0")
        self.output.see(tk.END)
        self.output.configure(state=tk.DISABLED)

    def _show_result_window(self, title: str, message: str) -> None:
        if self._closed or not self.window.winfo_exists():
            return
        result_window = self._result_window
        result_output = self._result_output
        if (
            result_window is None
            or result_output is None
            or not result_window.winfo_exists()
        ):
            result_window = tk.Toplevel(self.window)
            result_window.title(title)
            if self._window_geometry_manager is None:
                result_window.geometry("620x420")
                result_window.minsize(480, 300)
            else:
                self._window_geometry_manager.attach(
                    result_window,
                    "music_results",
                )
            result_window.transient(self.window)
            result_window.configure(bg=self._colors["background"])
            result_window.protocol("WM_DELETE_WINDOW", self._close_result_window)
            content = self._frame(result_window, color="background")
            content.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            result_output = tk.Text(
                content,
                wrap=tk.WORD,
                bg=self._colors["surface_alt"],
                fg=self._colors["text"],
                insertbackground=self._colors["primary"],
                font=self._font(9),
                relief=tk.FLAT,
            )
            scrollbar = ttk.Scrollbar(
                content,
                orient=tk.VERTICAL,
                command=result_output.yview,
            )
            result_output.configure(yscrollcommand=scrollbar.set)
            result_output.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            self._button(
                result_window,
                "Cerrar",
                self._close_result_window,
            ).pack(anchor="e", padx=12, pady=(0, 12))
            self._result_window = result_window
            self._result_output = result_output
        else:
            result_window.title(title)
            result_window.lift()
        result_output.configure(state=tk.NORMAL)
        result_output.delete("1.0", tk.END)
        result_output.insert("1.0", message)
        result_output.configure(state=tk.DISABLED)

    def _close_result_window(self) -> None:
        result_window = self._result_window
        self._result_window = None
        self._result_output = None
        if result_window is not None and result_window.winfo_exists():
            result_window.destroy()

    def add_activity(self, message: str) -> None:
        """Muestra un aviso del reproductor en la actividad de música."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self._append_output(f"{timestamp} · {message}")

    def apply_theme(
        self,
        colors: Mapping[str, str],
        *,
        font_family: str | None = None,
        font_scale: float | None = None,
        font_style: str | None = None,
    ) -> None:
        """Aplica en vivo la paleta y tipografía actuales de THANIA."""
        self._colors = dict(colors)
        if font_family is not None:
            self._font_family = font_family
        if font_scale is not None:
            self._font_scale = font_scale
        if font_style is not None:
            self._font_style = font_style
        if not hasattr(self, "window") or not self.window.winfo_exists():
            return
        self.window.configure(bg=self._colors["background"])
        for frame, role in self._frames:
            if frame.winfo_exists():
                options: dict[str, object] = {"bg": self._colors[role]}
                if int(frame.cget("highlightthickness")):
                    options["highlightbackground"] = self._colors["border"]
                frame.configure(**options)
        for label, foreground, background, size, bold in self._labels:
            if label.winfo_exists():
                label.configure(
                    bg=self._colors[background],
                    fg=self._colors[foreground],
                    font=self._font(size, bold),
                )
        for button, background, foreground in self._buttons:
            if button.winfo_exists():
                button.configure(
                    bg=self._colors[background],
                    fg=self._colors[foreground],
                    activebackground=self._colors[
                        "primary_dark"
                        if background == "primary"
                        else "selected"
                    ],
                    activeforeground=self._colors[foreground],
                    font=self._font(9, background == "primary"),
                )
        for entry in self._entries:
            if entry.winfo_exists():
                entry.configure(
                    bg=self._colors["surface_alt"],
                    fg=self._colors["text"],
                    insertbackground=self._colors["primary"],
                    highlightbackground=self._colors["border"],
                    highlightcolor=self._colors["primary"],
                    font=self._font(9),
                )
        for checkbutton in self._checkbuttons:
            if checkbutton.winfo_exists():
                checkbutton.configure(
                    bg=self._colors["surface"],
                    fg=self._colors["text"],
                    activebackground=self._colors["surface"],
                    activeforeground=self._colors["text"],
                    selectcolor=self._colors["surface_alt"],
                    font=self._font(9),
                )
        for spinbox in self._spinboxes:
            if spinbox.winfo_exists():
                spinbox.configure(
                    bg=self._colors["surface_alt"],
                    fg=self._colors["text"],
                    buttonbackground=self._colors["surface_alt"],
                    insertbackground=self._colors["primary"],
                    font=self._font(9),
                )
        self.output.configure(
            bg=self._colors["surface_alt"],
            fg=self._colors["text"],
            insertbackground=self._colors["primary"],
            font=self._font(9),
        )
        result_output = self._result_output
        if result_output is not None and result_output.winfo_exists():
            result_output.configure(
                bg=self._colors["surface_alt"],
                fg=self._colors["text"],
                insertbackground=self._colors["primary"],
                font=self._font(9),
            )
        for canvas in self._scrollable_canvases:
            if canvas.winfo_exists():
                canvas.configure(bg=self._colors["background"])
        self._volume_scale.configure(
            bg=self._colors["surface"],
            fg=self._colors["text"],
            troughcolor=self._colors["surface_alt"],
            activebackground=self._colors["primary"],
        )
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure(
            "Music.TNotebook",
            background=self._colors["background"],
            borderwidth=0,
        )
        style.configure(
            "Music.TNotebook.Tab",
            background=self._colors["surface_alt"],
            foreground=self._colors["text"],
            padding=(12, 7),
            font=self._font(9),
        )
        style.map(
            "Music.TNotebook.Tab",
            background=[("selected", self._colors["surface_alt"])],
            foreground=[("selected", self._colors["text"])],
        )
        style.configure(
            "Music.TCombobox",
            fieldbackground=self._colors["surface"],
            background=self._colors["surface_alt"],
            foreground=self._colors["text"],
            arrowcolor=self._colors["primary"],
            font=self._font(9),
        )
        style.map(
            "Music.TCombobox",
            fieldbackground=[("readonly", self._colors["surface"])],
            foreground=[("readonly", self._colors["text"])],
        )
        style.configure(
            "Music.Treeview",
            background=self._colors["surface_alt"],
            fieldbackground=self._colors["surface_alt"],
            foreground=self._colors["text"],
            rowheight=max(22, round(26 * self._font_scale)),
            font=self._font(9),
        )
        style.configure(
            "Music.Treeview.Heading",
            background=self._colors["surface"],
            foreground=self._colors["text"],
            font=self._font(9, True),
        )
        style.map(
            "Music.Treeview",
            background=[("selected", self._colors["selected"])],
            foreground=[("selected", self._colors["text"])],
        )

    def close(self) -> None:
        """Detiene los sondeos y cierra el panel."""
        if self._closed:
            return
        self._closed = True
        self._close_result_window()
        for callback_id in (
            getattr(self, "_poll_id", None),
            getattr(self, "_refresh_id", None),
        ):
            if callback_id is not None:
                try:
                    self.window.after_cancel(callback_id)
                except tk.TclError:
                    pass
        if self.window.winfo_exists():
            self.window.destroy()
        self._on_close()


def _playback_origin_label(origin: object) -> str:
    if not isinstance(origin, str):
        return "Desconocido"
    return {
        "manual": "Manual",
        "playlist": "Playlist",
        "autoplay": "Automática",
        "unknown": "Desconocido",
    }.get(origin, "Desconocido")


def _display_genre(genre: object) -> str:
    if not isinstance(genre, str) or not genre.strip():
        return "No disponible"
    return genre.strip()
