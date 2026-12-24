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
    VOICE_ENROLLMENT_PHRASES,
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
        biometric_provider: Callable[[], object] | None = None,
        biometric_setter: Callable[[Mapping[str, object]], object] | None = None,
    ) -> None:
        self._colors = dict(colors)
        self._font_family = font_family
        self._font_scale = font_scale
        self._settings_setter = settings_setter
        self._test_provider = test_provider
        self._biometric_provider = biometric_provider
        self._biometric_setter = biometric_setter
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
        self.biometric_enabled = tk.BooleanVar(
            value=self.settings.biometric_enabled
        )
        self.biometric_threshold = tk.DoubleVar(
            value=self.settings.biometric_threshold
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

        biometric = tk.LabelFrame(frame, text="Identidad vocal")
        biometric.pack(fill=tk.X, padx=24, pady=(0, 12), ipady=8)
        tk.Checkbutton(
            biometric,
            text="Activar identificación de hablantes",
            variable=self.biometric_enabled,
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 3))
        tk.Label(
            biometric,
            text="Solo se aceptan voces registradas.",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 3))
        tk.Label(
            biometric,
            text="Sensibilidad de reconocimiento",
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        tk.Scale(
            biometric,
            from_=0.50,
            to=0.95,
            resolution=0.01,
            orient=tk.HORIZONTAL,
            variable=self.biometric_threshold,
            showvalue=True,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        tk.Label(
            biometric,
            text="Registrar propietario (requiere consentimiento explícito)",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 3))
        tk.Label(
            biometric,
            text="Frases de calibración:",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 2))
        self.enrollment_phrases = tk.Label(
            biometric,
            text="\n".join(
                f"{index}. {phrase}"
                for index, phrase in enumerate(
                    VOICE_ENROLLMENT_PHRASES,
                    start=1,
                )
            ),
            anchor="w",
            justify=tk.LEFT,
            wraplength=620,
        )
        self.enrollment_phrases.pack(
            fill=tk.X,
            padx=12,
            pady=(0, 6),
        )
        self.enrollment_phrase = tk.Label(
            biometric,
            text="La frase activa aparecerá aquí durante el registro.",
            anchor="w",
            justify=tk.LEFT,
            wraplength=620,
        )
        self.enrollment_phrase.pack(
            fill=tk.X,
            padx=12,
            pady=(0, 6),
        )
        tk.Label(
            biometric,
            text="Nombre del propietario",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 2))
        self.owner_name = tk.StringVar()
        ttk.Entry(biometric, textvariable=self.owner_name).pack(
            fill=tk.X,
            padx=12,
            pady=(0, 5),
        )
        self.owner_consent = tk.BooleanVar(value=False)
        tk.Checkbutton(
            biometric,
            text="Autorizo el procesamiento biométrico local",
            variable=self.owner_consent,
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(0, 5))
        tk.Label(
            biometric,
            text="PIN del propietario (4 a 64 caracteres)",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 2))
        self.owner_pin = tk.StringVar()
        ttk.Entry(
            biometric,
            textvariable=self.owner_pin,
            show="*",
        ).pack(fill=tk.X, padx=12, pady=(0, 5))
        tk.Button(
            biometric,
            text="Registrar propietario",
            command=self.start_owner_enrollment,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        tk.Label(
            biometric,
            text="Registrar usuario autorizado",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 3))
        tk.Label(
            biometric,
            text="Nombre del usuario autorizado",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 2))
        self.authorized_name = tk.StringVar()
        ttk.Entry(biometric, textvariable=self.authorized_name).pack(
            fill=tk.X,
            padx=12,
            pady=(0, 5),
        )
        tk.Label(
            biometric,
            text="PIN del propietario que autoriza el registro",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 2))
        self.authorized_owner_pin = tk.StringVar()
        ttk.Entry(
            biometric,
            textvariable=self.authorized_owner_pin,
            show="*",
        ).pack(fill=tk.X, padx=12, pady=(0, 5))
        tk.Button(
            biometric,
            text="Registrar usuario autorizado",
            command=self.start_authorized_enrollment,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        self.profile_list = tk.Listbox(
            biometric,
            height=5,
            exportselection=False,
        )
        self.profile_list.pack(fill=tk.X, padx=12, pady=(8, 5))
        self.profile_list.bind(
            "<<ListboxSelect>>",
            self._select_biometric_profile,
        )
        tk.Button(
            biometric,
            text="Actualizar perfiles",
            command=self.refresh_biometric_profiles,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))
        self.profile_id = tk.StringVar()
        ttk.Entry(
            biometric,
            textvariable=self.profile_id,
        ).pack(fill=tk.X, padx=12, pady=(0, 5))
        tk.Label(
            biometric,
            text="PIN del propietario para gestionar el perfil",
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(3, 2))
        self.profile_owner_pin = tk.StringVar()
        ttk.Entry(
            biometric,
            textvariable=self.profile_owner_pin,
            show="*",
        ).pack(fill=tk.X, padx=12, pady=(0, 5))
        self.permission_music = tk.BooleanVar(value=True)
        self.permission_volume = tk.BooleanVar(value=True)
        self.permission_controls = tk.BooleanVar(value=True)
        self.permission_memory = tk.BooleanVar(value=False)
        self.permission_admin = tk.BooleanVar(value=False)
        self.permission_delete = tk.BooleanVar(value=False)
        for text, variable in (
            ("Reproducir música", self.permission_music),
            ("Controlar volumen", self.permission_volume),
            ("Controles musicales", self.permission_controls),
            ("Acceder a memoria personal", self.permission_memory),
            ("Administrar usuarios", self.permission_admin),
            ("Eliminar información", self.permission_delete),
        ):
            tk.Checkbutton(
                biometric,
                text=text,
                variable=variable,
                anchor="w",
            ).pack(fill=tk.X, padx=12)
        tk.Button(
            biometric,
            text="Guardar permisos",
            command=self.save_biometric_permissions,
        ).pack(fill=tk.X, padx=12, pady=(5, 5))
        tk.Button(
            biometric,
            text="Suspender/Reactivar perfil",
            command=self.toggle_biometric_profile,
        ).pack(fill=tk.X, padx=12, pady=(0, 5))
        tk.Button(
            biometric,
            text="Eliminar perfil biométrico",
            command=self.delete_biometric_profile,
        ).pack(fill=tk.X, padx=12, pady=(0, 8))
        self.biometric_status = tk.Label(
            biometric,
            text="Sin perfiles consultados.",
            anchor="w",
            justify=tk.LEFT,
            wraplength=620,
        )
        self.biometric_status.pack(fill=tk.X, padx=12, pady=(0, 8))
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
        self.window.after(150, self.refresh_biometric_profiles)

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
            biometric_enabled=bool(self.biometric_enabled.get()),
            biometric_threshold=float(self.biometric_threshold.get()),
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
                    "biometric_enabled": settings.biometric_enabled,
                    "biometric_threshold": settings.biometric_threshold,
                }
            )
        self.status.configure(
            text="Escucha activada" if settings.listening else "Escucha desactivada"
        )

    def _biometric_action(self, action: str, **payload: object) -> None:
        if self._biometric_setter is None:
            self.biometric_status.configure(
                text="Administración biométrica no disponible."
            )
            return
        try:
            self._biometric_setter({"action": action, **payload})
            self.biometric_status.configure(
                text="Solicitud biométrica enviada."
            )
        except Exception as error:
            self.biometric_status.configure(
                text=f"No pude completar la solicitud: {error}"
            )

    def start_owner_enrollment(self) -> None:
        name = self.owner_name.get().strip()
        if not name or not self.owner_consent.get():
            self.biometric_status.configure(
                text="Indica el nombre y autoriza el procesamiento."
            )
            return
        self._biometric_action(
            "biometric_enroll_owner",
            name=name,
            consent=True,
            admin_pin=self.owner_pin.get(),
        )

    def start_authorized_enrollment(self) -> None:
        name = self.authorized_name.get().strip()
        if not name:
            self.biometric_status.configure(text="Indica el nombre del usuario.")
            return
        self._biometric_action(
            "biometric_enroll_authorized",
            name=name,
            owner_pin=self.authorized_owner_pin.get(),
        )

    def refresh_biometric_profiles(self) -> None:
        if self._biometric_provider is None:
            return
        try:
            result = self._biometric_provider()
            profiles = (
                result.get("profiles", [])
                if isinstance(result, Mapping)
                else []
            )
            self.profile_list.delete(0, tk.END)
            self._profile_ids = []
            self._profile_suspended = {}
            for profile in profiles:
                if isinstance(profile, dict):
                    profile_id = str(profile.get("profile_id", ""))
                    self._profile_ids.append(profile_id)
                    self._profile_suspended[profile_id] = bool(
                        profile.get("suspended")
                    )
                    state = "suspendido" if profile.get("suspended") else "activo"
                    quality = profile.get("quality")
                    quality_score = (
                        quality.get("score")
                        if isinstance(quality, dict)
                        else None
                    )
                    self.profile_list.insert(
                        tk.END,
                        (
                            f"{profile.get('name')} · {profile.get('role')} · "
                            f"{state} · calidad "
                            f"{float(quality_score or 0):.2f} · "
                            f"actualizado {profile.get('updated_at', '')[:10]}"
                        ),
                    )
            self.biometric_status.configure(
                text=f"{len(profiles)} perfiles biométricos."
            )
        except Exception as error:
            self.biometric_status.configure(
                text=f"No pude consultar perfiles: {error}"
            )

    def _select_biometric_profile(self, _event: tk.Event) -> None:
        selection = self.profile_list.curselection()
        if not selection:
            return
        index = selection[0]
        if 0 <= index < len(getattr(self, "_profile_ids", [])):
            self.profile_id.set(self._profile_ids[index])

    def save_biometric_permissions(self) -> None:
        profile_id = self.profile_id.get().strip()
        if not profile_id:
            self.biometric_status.configure(text="Indica el ID del perfil.")
            return
        self._biometric_action(
            "biometric_set_permissions",
            profile_id=profile_id,
            owner_pin=self.profile_owner_pin.get(),
            permissions={
                "music_play": bool(self.permission_music.get()),
                "music_volume": bool(self.permission_volume.get()),
                "music_controls": bool(self.permission_controls.get()),
                "personal_memory": bool(self.permission_memory.get()),
                "manage_users": bool(self.permission_admin.get()),
                "delete_information": bool(self.permission_delete.get()),
            },
        )

    def toggle_biometric_profile(self) -> None:
        profile_id = self.profile_id.get().strip()
        if not profile_id:
            self.biometric_status.configure(text="Indica el ID del perfil.")
            return
        self._biometric_action(
            "biometric_suspend",
            profile_id=profile_id,
            suspended=not getattr(
                self,
                "_profile_suspended",
                {},
            ).get(profile_id, False),
            owner_pin=self.profile_owner_pin.get(),
        )

    def delete_biometric_profile(self) -> None:
        profile_id = self.profile_id.get().strip()
        if not profile_id:
            self.biometric_status.configure(text="Indica el ID del perfil.")
            return
        self._biometric_action(
            "biometric_delete",
            profile_id=profile_id,
            owner_pin=self.profile_owner_pin.get(),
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
            "enrollment": "Registro biométrico",
            "biometric_enrolled": "Perfil biométrico creado",
            "no_identity": "Hablante no reconocido",
            "permission_denied": "Permiso denegado",
        }
        self.status.configure(text=message or labels.get(state, "Pausado"))
        if state == "enrollment":
            self.enrollment_phrase.configure(
                text=message or "Preparando frase de calibración..."
            )
        elif state in {"biometric_enrolled", "error"}:
            self.enrollment_phrase.configure(
                text=message or "Registro biométrico finalizado."
            )
        if state == "biometric_enrolled":
            self.refresh_biometric_profiles()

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
