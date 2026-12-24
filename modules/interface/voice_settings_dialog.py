"""Ventana responsiva y temática para las preferencias de voz."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping
from tkinter import ttk

from modules.voice_module.audio_filter import (
    default_input_is_physical,
    enumerate_physical_input_devices,
)
from modules.voice_module.settings import (
    VoiceSettings,
    load_voice_settings,
    save_voice_settings,
)


class VoiceSettingsDialog:
    def __init__(
        self,
        root: tk.Misc,
        *,
        colors: Mapping[str, str],
        font_family: str,
        font_scale: float,
        on_close: Callable[[], None],
        settings_setter: Callable[[Mapping[str, object]], object] | None = None,
        test_provider: Callable[[], object] | None = None,
    ) -> None:
        self._colors = dict(colors)
        self._font_family = font_family
        self._font_scale = font_scale
        self._settings_setter = settings_setter
        self._test_provider = test_provider
        self._on_close = on_close
        self.settings = load_voice_settings()
        self._level = 0.0

        self.window = tk.Toplevel(root)
        self.window.title("Ajustes de voz")
        self.window.transient(root)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.geometry("760x680")
        self.window.minsize(620, 520)

        style = ttk.Style(self.window)
        style.theme_use("clam")

        header = tk.Frame(self.window)
        header.pack(fill=tk.X, padx=24, pady=(18, 10))
        tk.Label(
            header,
            text="Voz",
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            header,
            text="Micrófono, activación e idioma",
            anchor="e",
        ).pack(side=tk.RIGHT)

        canvas = tk.Canvas(self.window, highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            self.window,
            orient=tk.VERTICAL,
            command=canvas.yview,
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        frame = tk.Frame(canvas)
        window_id = canvas.create_window((0, 0), window=frame, anchor="nw")

        def resize(_event: tk.Event) -> None:
            canvas.itemconfigure(window_id, width=canvas.winfo_width())
            canvas.configure(scrollregion=canvas.bbox("all"))

        frame.bind("<Configure>", resize)
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(window_id, width=event.width),
        )

        section = tk.LabelFrame(frame, text="Entrada")
        section.pack(fill=tk.X, padx=24, pady=(8, 12), ipady=8)
        tk.Label(section, text="Micrófono", anchor="w").pack(
            fill=tk.X,
            padx=12,
            pady=(8, 3),
        )
        self.microphone = tk.StringVar(value=self.settings.microphone)
        tk.Label(
            section,
            text="Entradas activas (Ctrl para seleccionar varias)",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 3))
        self.microphone_list = tk.Listbox(
            section,
            selectmode=tk.MULTIPLE,
            height=4,
            exportselection=False,
        )
        self.microphone_list.pack(fill=tk.X, padx=12)
        tk.Label(section, text="Entrada principal", anchor="w").pack(
            fill=tk.X,
            padx=12,
            pady=(8, 3),
        )
        self.microphone_combo = ttk.Combobox(
            section,
            textvariable=self.microphone,
            state="readonly",
        )
        self.microphone_combo.pack(fill=tk.X, padx=12)
        self.refresh_devices()

        self.listening = tk.BooleanVar(value=self.settings.listening)
        self.tts = tk.BooleanVar(value=self.settings.tts)
        self.noise_suppression = tk.BooleanVar(
            value=self.settings.noise_suppression
        )
        self.noise_strength = tk.IntVar(
            value=self.settings.noise_strength
        )
        self.monitor_enabled = tk.BooleanVar(
            value=self.settings.monitor_enabled
        )
        self.monitor_volume = tk.IntVar(
            value=self.settings.monitor_volume
        )
        self.vad_threshold = tk.DoubleVar(
            value=self.settings.vad_threshold
        )
        self.vad_min_speech_ms = tk.IntVar(
            value=self.settings.vad_min_speech_ms
        )
        tk.Checkbutton(
            section,
            text="Escuchar órdenes con el nombre de activación",
            variable=self.listening,
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(12, 3))
        tk.Checkbutton(
            section,
            text="Leer respuestas en voz alta",
            variable=self.tts,
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        tk.Checkbutton(
            section,
            text="Suprimir ruido de fondo y detectar voz",
            variable=self.noise_suppression,
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(10, 3))
        tk.Label(
            section,
            text="Intensidad de supresión",
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        tk.Scale(
            section,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.noise_strength,
            showvalue=True,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))
        tk.Label(
            section,
            text="Umbral de detección de voz",
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        tk.Scale(
            section,
            from_=0.20,
            to=0.95,
            resolution=0.05,
            orient=tk.HORIZONTAL,
            variable=self.vad_threshold,
            showvalue=True,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))
        tk.Label(
            section,
            text="Duración mínima de habla (ms)",
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        tk.Scale(
            section,
            from_=100,
            to=1000,
            resolution=50,
            orient=tk.HORIZONTAL,
            variable=self.vad_min_speech_ms,
            showvalue=True,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))
        tk.Checkbutton(
            section,
            text="Monitorear voz a tiempo real",
            variable=self.monitor_enabled,
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(6, 3))
        tk.Label(
            section,
            text="Volumen de monitorización",
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        tk.Scale(
            section,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.monitor_volume,
            showvalue=True,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        tk.Label(section, text="Nivel de entrada", anchor="w").pack(
            fill=tk.X,
            padx=12,
            pady=(14, 3),
        )
        self.level_canvas = tk.Canvas(
            section,
            height=16,
            highlightthickness=1,
        )
        self.level_canvas.pack(fill=tk.X, padx=12)

        activation = tk.LabelFrame(frame, text="Nombre y apodos")
        activation.pack(fill=tk.X, padx=24, pady=(0, 12), ipady=8)
        tk.Label(
            activation,
            text=(
                "Separa varios apodos con comas. «Thania» se conserva "
                "como nombre predeterminado."
            ),
            anchor="w",
            justify=tk.LEFT,
            wraplength=620,
        ).pack(fill=tk.X, padx=12, pady=(8, 4))
        self.aliases = tk.StringVar(
            value=", ".join(self.settings.aliases)
            if self.settings.aliases
            else "Thania"
        )
        ttk.Entry(
            activation,
            textvariable=self.aliases,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        language = tk.LabelFrame(frame, text="Idioma")
        language.pack(fill=tk.X, padx=24, pady=(0, 12), ipady=8)
        self.language = tk.StringVar(value=self.settings.language)
        language_options = (
            ("Español", "es"),
            ("English", "en"),
            ("Español + English (mezclado)", "es-en"),
            ("Detectar idioma automáticamente", "auto"),
        )
        for label, value in language_options:
            tk.Radiobutton(
                language,
                text=label,
                variable=self.language,
                value=value,
                anchor="w",
            ).pack(fill=tk.X, padx=12, pady=2)

        buttons = tk.Frame(frame)
        buttons.pack(fill=tk.X, padx=24, pady=(2, 12))
        self._update_button = tk.Button(
            buttons,
            text="Actualizar micrófonos",
            command=self.refresh_devices,
        )
        self._test_button = tk.Button(
            buttons,
            text="Probar micrófono",
            command=self.test_microphone,
        )
        self._save_button = tk.Button(
            buttons,
            text="Guardar",
            command=self.save,
        )
        self._update_button.pack(side=tk.LEFT)
        self._test_button.pack(side=tk.LEFT, padx=(8, 0))
        self._save_button.pack(side=tk.RIGHT)

        self.status = tk.Label(
            frame,
            text="Escucha desactivada",
            anchor="w",
            justify=tk.LEFT,
            wraplength=650,
        )
        self.status.pack(fill=tk.X, padx=24, pady=(0, 18))

        self.apply_theme(colors)

    def refresh_devices(self) -> None:
        labels: list[str] = []
        device_ids: list[str] = []
        try:
            import sounddevice as sd

            if default_input_is_physical(sd):
                labels.append("Predeterminado del sistema")
                device_ids.append("default")
            for index, name in enumerate_physical_input_devices(sd):
                labels.append(f"{index}: {name}")
                device_ids.append(str(index))
        except Exception:
            pass
        if not labels:
            labels = ["Sin micrófono físico válido"]
        self._device_labels = labels
        self._device_ids = device_ids
        self.microphone_list.delete(0, tk.END)
        for label in labels:
            self.microphone_list.insert(tk.END, label)
        selected = set(self.settings.microphones or (self.settings.microphone,))
        for index, device_id in enumerate(device_ids):
            if device_id in selected or (
                device_id == "default"
                and "default" in selected
            ):
                self.microphone_list.selection_set(index)
        self.microphone_combo.configure(values=labels)
        selected = self.microphone.get()
        primary_label = next(
            (
                label
                for device_id, label in zip(device_ids, labels)
                if device_id == selected
            ),
            labels[0],
        )
        self.microphone_combo.set(primary_label)

    def save(self) -> None:
        selected = self.microphone_combo.get()
        microphone = "default"
        if selected != "Predeterminado del sistema":
            microphone = selected.split(":", 1)[0].strip()
        microphones = []
        for index in self.microphone_list.curselection():
            if 0 <= index < len(getattr(self, "_device_ids", [])):
                microphones.append(self._device_ids[index])
        if not microphones:
            microphones = [microphone]
        aliases = []
        seen: set[str] = set()
        for alias in self.aliases.get().split(","):
            cleaned = " ".join(alias.strip().split())
            key = cleaned.casefold()
            if cleaned and key not in seen:
                aliases.append(cleaned)
                seen.add(key)
        if "thania" not in {alias.casefold() for alias in aliases}:
            aliases.insert(0, "Thania")
        settings = VoiceSettings(
            microphone=microphone,
            listening=bool(self.listening.get()),
            tts=bool(self.tts.get()),
            language=self.language.get(),
            aliases=tuple(aliases),
            microphones=tuple(microphones),
            noise_suppression=bool(self.noise_suppression.get()),
            noise_strength=int(self.noise_strength.get()),
            monitor_enabled=bool(self.monitor_enabled.get()),
            monitor_volume=int(self.monitor_volume.get()),
            vad_threshold=float(self.vad_threshold.get()),
            vad_min_speech_ms=int(self.vad_min_speech_ms.get()),
        )
        save_voice_settings(settings)
        if self._settings_setter is not None:
            self._settings_setter(
                {
                    "microphone": settings.microphone,
                    "listening": settings.listening,
                    "tts": settings.tts,
                    "language": settings.language,
                    "aliases": list(settings.aliases),
                    "microphones": list(settings.microphones),
                    "noise_suppression": settings.noise_suppression,
                    "noise_strength": settings.noise_strength,
                    "monitor_enabled": settings.monitor_enabled,
                    "monitor_volume": settings.monitor_volume,
                    "vad_threshold": settings.vad_threshold,
                    "vad_min_speech_ms": settings.vad_min_speech_ms,
                }
            )
        self.status.configure(
            text="Escucha activada" if settings.listening else "Escucha desactivada"
        )

    def test_microphone(self) -> None:
        self.status.configure(text="Prueba iniciada...")
        self.save()
        if self._test_provider is None:
            self.status.configure(text="Prueba no disponible.")
            return
        try:
            self._test_provider()
        except Exception as error:
            self.status.configure(text=f"No pude probar el micrófono: {error}")

    def set_voice_status(self, status: Mapping[str, object]) -> None:
        state = str(status.get("state", ""))
        level = status.get("level", 0.0)
        message = str(status.get("message", "")).strip()
        self._level = (
            max(0.0, min(1.0, float(level)))
            if isinstance(level, (int, float)) and not isinstance(level, bool)
            else 0.0
        )
        self.level_canvas.delete("all")
        width = max(1, self.level_canvas.winfo_width())
        fill_width = int(width * self._level)
        if fill_width:
            self.level_canvas.create_rectangle(
                1,
                1,
                fill_width,
                15,
                fill=self._colors["primary"],
                outline="",
            )
        labels = {
            "listening": "Escuchando",
            "processing": "Procesando",
            "loading": "Cargando modelo de voz",
            "paused": "Pausado",
            "testing": "Probando micrófono",
            "no_microphone": "Sin micrófono",
            "error": "Error de reconocimiento",
            "no_activation": "Sin activación",
        }
        self.status.configure(text=message or labels.get(state, "Pausado"))

    def apply_theme(
        self,
        colors: Mapping[str, str],
        *,
        font_family: str | None = None,
        font_scale: float | None = None,
    ) -> None:
        self._colors = dict(colors)
        if font_family is not None:
            self._font_family = font_family
        if font_scale is not None:
            self._font_scale = font_scale
        if not self.window.winfo_exists():
            return
        c = self._colors
        font = lambda size=10, bold=False: (
            self._font_family,
            max(8, round(size * self._font_scale)),
            "bold" if bold else "normal",
        )
        self.window.configure(bg=c["background"])
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure(
            "TScrollbar",
            background=c["surface_alt"],
            troughcolor=c["background"],
            arrowcolor=c["text"],
        )
        style.configure(
            "TCombobox",
            fieldbackground=c["surface"],
            background=c["surface_alt"],
            foreground=c["text"],
            arrowcolor=c["primary"],
            font=font(9),
        )
        style.configure(
            "TEntry",
            fieldbackground=c["surface"],
            foreground=c["text"],
            font=font(9),
        )
        for widget in self.window.winfo_children():
            self._apply_theme_to_tree(widget, c, font)

    def _apply_theme_to_tree(self, widget: tk.Misc, c: Mapping[str, str], font) -> None:
        try:
            if isinstance(widget, tk.Frame) or isinstance(widget, tk.LabelFrame):
                widget.configure(
                    bg=c["background"]
                    if isinstance(widget, tk.Frame)
                    else c["surface"],
                )
            elif isinstance(widget, tk.Label):
                widget.configure(bg=c["background"], fg=c["text"], font=font(9))
            elif isinstance(widget, tk.Checkbutton) or isinstance(widget, tk.Radiobutton):
                widget.configure(
                    bg=c["surface"],
                    fg=c["text"],
                    activebackground=c["surface"],
                    activeforeground=c["text"],
                    selectcolor=c["surface_alt"],
                    font=font(9),
                )
            elif isinstance(widget, tk.Button):
                widget.configure(
                    bg=c["primary"],
                    fg=c["on_primary"],
                    activebackground=c["primary_dark"],
                    activeforeground=c["on_primary"],
                    relief=tk.FLAT,
                    borderwidth=0,
                    font=font(9, True),
                    padx=12,
                    pady=6,
                )
            elif isinstance(widget, tk.Canvas):
                widget.configure(
                    bg=c["background"],
                    highlightbackground=c["border"],
                )
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            self._apply_theme_to_tree(child, c, font)

    def close(self) -> None:
        self.save()
        self.window.destroy()
        self._on_close()
