"""Panel de control del módulo musical integrado con el tema de THANIA."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable, Mapping
from tkinter import messagebox, ttk

from modules.music_module.music_settings import MusicBehaviorSettings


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
        save_settings: (
            Callable[[Mapping[str, object]], Mapping[str, object]] | None
        ),
        open_player: Callable[[], object],
        colors: Mapping[str, str],
        font_family: str,
        font_scale: float,
        font_style: str,
        on_close: Callable[[], None],
    ) -> None:
        self._get_state = get_state
        self._execute_command = execute_command
        self._set_volume = set_volume
        self._get_settings = get_settings
        self._save_settings = save_settings
        self._open_player = open_player
        self._on_close = on_close
        self._font_family = font_family
        self._font_scale = font_scale
        self._font_style = font_style
        self._colors = dict(colors)
        self._frames: list[tuple[tk.Frame, str]] = []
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
        self._closed = False
        self._confirm_clear_queue = True
        self._results: queue.Queue[tuple[str, object]] = queue.Queue()

        self.window = tk.Toplevel(parent)
        self.window.title("Configuración de música · THANIA")
        self.window.geometry("860x690")
        self.window.minsize(720, 580)
        self.window.configure(bg=self._colors["background"])
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        self._build_ui()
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
            bg=self._colors["surface"],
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
        checkbutton.pack(fill=tk.X, pady=2)

    def _build_policy_tabs(self) -> None:
        mix = self._tab("Mezcla")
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

        feedback = self._tab("Feedback")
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

        session = self._tab("Sesión y cola")
        session_section = self._section(session, "Reanudación y límites")
        for key, label, minimum, maximum in (
            ("history_context_limit", "Canciones recientes para personalizar", 1, 100),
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
            "Actividad",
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

    def _tab(self, title: str) -> tk.Frame:
        frame = self._frame(self.notebook, color="background", padx=12, pady=12)
        self.notebook.add(frame, text=title)
        return frame

    def show_queue(self) -> None:
        """Selecciona la vista de canción actual, cola e historial."""
        self.notebook.select(self._queue_tab)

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
        tab = self._tab("Reproducción")
        current = self._section(tab, "Reproducción actual")
        self._state_text = tk.StringVar(value="Consultando el reproductor…")
        self._label(
            current,
            "",
            size=10,
            bold=True,
            anchor="w",
            textvariable=self._state_text,
            justify=tk.LEFT,
            wraplength=760,
        ).pack(fill=tk.X)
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

        self._button(
            tab,
            "Abrir reproductor flotante",
            self._open_player,
        ).pack(anchor="e", pady=(0, 2))

    def _build_queue_tab(self) -> None:
        tab = self._tab("Cola e historial")
        self._queue_tab = tab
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

        upcoming = self._section(tab, "Siguientes · selecciona para ordenar")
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
            columns=("title", "artist", "genre"),
            show="headings",
            height=height,
            style="Music.Treeview",
            selectmode="browse",
        )
        tree.heading("title", text="Canción")
        tree.heading("artist", text="Artista")
        tree.heading("genre", text="Género")
        tree.column("title", width=300, anchor=tk.W)
        tree.column("artist", width=180, anchor=tk.W)
        tree.column("genre", width=150, anchor=tk.W)
        tree.pack(fill=tk.X, expand=True)
        return tree

    def _build_profile_tab(self) -> None:
        tab = self._tab("Perfil y gustos")
        profile = self._section(tab, "Perfil musical")
        profile_row = self._frame(profile)
        profile_row.pack(fill=tk.X)
        self._profile_entry = self._entry(profile_row, width=28)
        self._profile_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        for label, prefix in (
            ("Crear", "/music profile create "),
            ("Usar", "/music profile use "),
        ):
            self._button(
                profile_row,
                label,
                lambda start=prefix: self._send_value_command(
                    self._profile_entry,
                    start,
                    "Escribe el nombre del perfil.",
                ),
            ).pack(side=tk.LEFT, padx=(6, 0))
        actions = self._frame(profile)
        actions.pack(fill=tk.X, pady=(8, 0))
        for label, command in (
            ("Ver perfiles", "/music profile list"),
            ("Perfil actual", "/music profile current"),
        ):
            self._button(
                actions,
                label,
                lambda value=command: self._send_command(value),
            ).pack(side=tk.LEFT, padx=(0, 6))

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
            lambda: self._send_command("/music preferences"),
        ).pack(side=tk.LEFT)

    def _build_library_tab(self) -> None:
        tab = self._tab("Biblioteca")
        saved = self._section(tab, "Favoritos e historial")
        for label, command in (
            ("Ver favoritos", "/favorites"),
            ("Guardar canción actual", "/favorite"),
            ("Ver últimas 100", "/music history 100"),
            ("Recomendar", "/music recommend"),
        ):
            self._button(
                saved,
                label,
                lambda value=command: self._send_command(value),
            ).pack(side=tk.LEFT, padx=(0, 6))
        remove_favorite = self._frame(saved)
        remove_favorite.pack(fill=tk.X, pady=(9, 0))
        self._favorite_entry = self._entry(remove_favorite)
        self._favorite_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._button(
            remove_favorite,
            "Quitar favorito",
            lambda: self._send_value_command(
                self._favorite_entry,
                "/favorite remove ",
                "Escribe el título que quieres quitar.",
            ),
        ).pack(side=tk.LEFT, padx=(6, 0))

        playlists = self._section(tab, "Playlists locales")
        name_row = self._frame(playlists)
        name_row.pack(fill=tk.X)
        self._playlist_entry = self._entry(name_row, width=26)
        self._playlist_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._button(
            name_row,
            "Crear",
            lambda: self._send_value_command(
                self._playlist_entry,
                "/playlist create ",
                "Escribe el nombre de la playlist.",
            ),
        ).pack(side=tk.LEFT, padx=(6, 0))
        self._button(
            name_row,
            "Listar",
            lambda: self._send_command("/playlist list"),
        ).pack(side=tk.LEFT, padx=(6, 0))

        query_row = self._frame(playlists)
        query_row.pack(fill=tk.X, pady=(8, 0))
        self._playlist_query = self._entry(query_row)
        self._playlist_query.pack(side=tk.LEFT, fill=tk.X, expand=True)
        for label, operation in (
            ("Añadir", "add"),
            ("Quitar canción", "remove"),
            ("Reproducir", "play"),
        ):
            self._button(
                query_row,
                label,
                lambda action=operation: self._playlist_action(action),
            ).pack(side=tk.LEFT, padx=(6, 0))

        self._label(
            playlists,
            "Importar una playlist de YouTube",
            foreground="muted",
            size=8,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 3))
        import_row = self._frame(playlists)
        import_row.pack(fill=tk.X, pady=(8, 0))
        self._playlist_url = self._entry(import_row)
        self._playlist_url.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._button(
            import_row,
            "Importar",
            self._import_playlist,
        ).pack(side=tk.LEFT, padx=(6, 0))

    def _build_session_tab(self) -> None:
        tab = self._tab("Sesión")
        session = self._section(tab, "Sesión musical")
        self._label(
            session,
            "Reproduce sugerencias de tu perfil durante un máximo de 30 minutos. "
            "Al llegar al límite, THANIA espera tu confirmación.",
            foreground="muted",
            justify=tk.LEFT,
            wraplength=730,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 8))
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

    def _play_search(self) -> None:
        query = self._search_entry.get().strip()
        if query:
            command = (
                "/artist"
                if self._search_type.get() == "Artista"
                else "/play"
            )
            self._send_command(f"{command} {query}")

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
        name = self._playlist_entry.get().strip()
        query = self._playlist_query.get().strip()
        if not name:
            self._append_output("Escribe el nombre de la playlist.")
            return
        if action == "play":
            self._send_command(f"/playlist play {name}")
            return
        if not query:
            self._append_output("Escribe el título o búsqueda de la canción.")
            return
        self._send_command(f"/playlist {action} {name} -- {query}")

    def _import_playlist(self) -> None:
        url = self._playlist_url.get().strip()
        if not url:
            self._append_output("Pega la URL de una playlist de YouTube.")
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

    def _send_command(self, command: str) -> None:
        self._run_task(
            lambda report: self._execute_command(command, report),
            f"Orden enviada: {command}",
        )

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
    ) -> None:
        if self._closed:
            return
        if self._command_pending:
            self._append_output("Espera a que termine la operación actual.")
            return
        self._command_pending = True
        worker = threading.Thread(
            target=self._run_task_worker,
            args=(operation, description),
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
    ) -> None:
        reported: list[str] = []

        def report(message: str) -> None:
            reported.append(message)
            self._report_message(message)

        try:
            result = operation(report)
            payload = getattr(result, "payload", None)
            response_text = (
                payload.get("text")
                if isinstance(payload, Mapping)
                else None
            )
            if isinstance(response_text, str) and response_text not in reported:
                self._results.put(("message", response_text))
            elif not reported:
                self._results.put(("message", description))
        except Exception as error:
            self._results.put(
                ("message", f"No se pudo completar la acción musical: {error}")
            )
        finally:
            self._results.put(("task_done", None))

    def _report_message(self, message: str) -> None:
        if self._closed:
            return
        self._results.put(("message", message))

    def _refresh_state(self) -> None:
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
        self._refresh_id = self.window.after(2500, self._refresh_state)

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
                elif kind == "policy_done":
                    self._settings_pending = False
                elif kind == "task_done":
                    self._command_pending = False
                    self._refresh_state()
        except queue.Empty:
            pass
        self._poll_id = self.window.after(100, self._drain_results)

    def _render_state(self, value: object) -> None:
        if not isinstance(value, Mapping):
            return
        title = str(value.get("title") or "Nada reproduciéndose")
        artist = str(value.get("artist") or "")
        active = bool(value.get("active"))
        paused = bool(value.get("paused"))
        queued = value.get("queued")
        queued_tracks = queued if isinstance(queued, list) else []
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
        current_track = value.get("current_track")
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

    @staticmethod
    def _populate_track_tree(
        tree: ttk.Treeview,
        value: object,
        prefix: str,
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
        for index, track in enumerate(value):
            if not isinstance(track, Mapping):
                continue
            title = track.get("title")
            artist = track.get("artist", "")
            if not isinstance(title, str):
                continue
            tree.insert(
                "",
                tk.END,
                iid=f"{prefix}-{index}",
                values=(
                    title,
                    artist if isinstance(artist, str) else "",
                    (
                        track.get("genre", "")
                        if isinstance(track.get("genre", ""), str)
                        else ""
                    ),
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
        self.output.see(tk.END)
        self.output.configure(state=tk.DISABLED)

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
                    bg=self._colors["surface"],
                    fg=self._colors["text"],
                    insertbackground=self._colors["primary"],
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
        self._volume_scale.configure(
            bg=self._colors["surface"],
            fg=self._colors["text"],
            troughcolor=self._colors["surface_alt"],
            activebackground=self._colors["primary"],
        )
        style = ttk.Style(self.window)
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
            background=[("selected", self._colors["primary"])],
            foreground=[("selected", self._colors["on_primary"])],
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
