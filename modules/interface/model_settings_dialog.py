"""Ventana para elegir modelos Ollama instalados en el equipo."""

import queue
import threading
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk
from typing import Literal

from modules.model_settings import (
    LocalModel,
    ModelPreferences,
    install_local_model,
    list_local_models,
    models_for_role,
    resolve_installed_model_name,
    save_model_preferences,
    validate_model_preferences,
)
from modules.interface.window_geometry import WindowGeometryManager

ModelRole = Literal["chat", "classification", "embedding"]
_ROLES: tuple[tuple[ModelRole, str], ...] = (
    ("chat", "Conversación"),
    ("classification", "Clasificación"),
    ("embedding", "Memoria semántica (embeddings)"),
)
_ROLE_DESCRIPTIONS: dict[ModelRole, str] = {
    "chat": "Genera las respuestas de texto del chat.",
    "classification": (
        "Clasifica intenciones, como órdenes de música, para dirigirlas; "
        "no redacta respuestas."
    ),
    "embedding": (
        "Busca recuerdos por significado; requiere un modelo que genere "
        "embeddings."
    ),
}


class ModelSettingsDialog:
    """Permite seleccionar y guardar modelos instalados de Ollama."""

    def __init__(
        self,
        parent: tk.Misc,
        preferences: ModelPreferences,
        on_saved: Callable[[ModelPreferences], None],
        on_close: Callable[[], None],
        *,
        window_geometry_manager: WindowGeometryManager | None = None,
    ) -> None:
        self.preferences = preferences
        self.on_saved = on_saved
        self.on_close = on_close
        self.models: tuple[LocalModel, ...] = ()
        self.variables: dict[str, tk.StringVar] = {}
        self.selectors: dict[str, ttk.Combobox] = {}
        self.temperature = tk.StringVar(value=str(preferences.temperature))
        self.context_size = tk.StringVar(value=str(preferences.num_ctx))
        self.response_tokens = tk.StringVar(
            value=str(preferences.max_response_tokens)
        )
        self.model_to_install = tk.StringVar()
        self._install_queue: queue.Queue[
            tuple[str, str, int | None, int | None]
        ] = queue.Queue()
        self._installing = False

        self.window = tk.Toplevel(parent)
        self.window.title("Modelos de IA · THANIA")
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        if window_geometry_manager is None:
            self.window.geometry("760x700")
            self.window.minsize(680, 620)
        else:
            window_geometry_manager.attach(
                self.window,
                "model_settings",
            )
            self.window.minsize(680, 620)

        container = tk.Frame(self.window, padx=22, pady=18)
        container.pack(fill=tk.BOTH, expand=True)
        tk.Label(
            container,
            text="Modelos de IA",
            font=("Segoe UI", 17, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            container,
            text=(
                "Selecciona modelos instalados o instala otros desde Ollama. "
                "Los cambios se aplican a los siguientes mensajes sin reiniciar."
            ),
            wraplength=680,
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 18))

        for role, label in _ROLES:
            row = tk.Frame(container)
            row.pack(fill=tk.X, pady=6)
            tk.Label(
                row,
                text=label,
                width=30,
                anchor="w",
            ).pack(side=tk.LEFT)
            variable = tk.StringVar(value=getattr(preferences, f"{role}_model"))
            selector = ttk.Combobox(
                row,
                textvariable=variable,
                state="readonly",
                width=34,
            )
            selector.pack(side=tk.RIGHT, fill=tk.X, expand=True)
            tk.Label(
                container,
                text=_ROLE_DESCRIPTIONS[role],
                anchor="w",
                justify=tk.LEFT,
                wraplength=680,
            ).pack(fill=tk.X, padx=(8, 0), pady=(0, 3))
            self.variables[role] = variable
            self.selectors[role] = selector

        generation = tk.LabelFrame(
            container,
            text="Generación de respuestas",
            padx=10,
            pady=6,
        )
        generation.pack(fill=tk.X, pady=(12, 4))
        self._add_number_setting(
            generation,
            0,
            "Temperatura (0–2)",
            self.temperature,
            from_=0,
            to=2,
            increment=0.1,
        )
        self._add_number_setting(
            generation,
            1,
            "Contexto (tokens, 512–32768)",
            self.context_size,
            from_=512,
            to=32768,
            increment=512,
        )
        self._add_number_setting(
            generation,
            2,
            "Longitud máxima (tokens, 64–4096)",
            self.response_tokens,
            from_=64,
            to=4096,
            increment=64,
        )
        tk.Label(
            generation,
            text=(
                "Un contexto o una respuesta mayores pueden usar más "
                "memoria y tardar más."
            ),
            anchor="w",
            justify=tk.LEFT,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(5, 0))

        install_frame = tk.LabelFrame(
            container,
            text="Instalar modelo desde Ollama",
            padx=10,
            pady=8,
        )
        install_frame.pack(fill=tk.X, pady=(8, 2))
        tk.Label(
            install_frame,
            text="Nombre (por ejemplo, llama3.2:3b)",
            anchor="w",
        ).pack(side=tk.LEFT)
        self._install_entry = ttk.Entry(
            install_frame,
            textvariable=self.model_to_install,
            width=28,
        )
        self._install_entry.pack(side=tk.LEFT, padx=(8, 8), fill=tk.X, expand=True)
        self._install_button = ttk.Button(
            install_frame,
            text="Instalar",
            command=self.install_model,
        )
        self._install_button.pack(side=tk.RIGHT)

        progress_row = tk.Frame(container)
        progress_row.pack(fill=tk.X, pady=(2, 0))
        self._install_status = tk.StringVar(
            value="La descarga requiere conexión a Internet."
        )
        tk.Label(
            progress_row,
            textvariable=self._install_status,
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._install_progress = ttk.Progressbar(
            progress_row,
            mode="determinate",
            maximum=100,
            length=180,
        )
        self._install_progress.pack(side=tk.RIGHT, padx=(8, 0))

        self.status = tk.StringVar()
        tk.Label(
            container,
            textvariable=self.status,
            justify=tk.LEFT,
            anchor="w",
            wraplength=680,
            height=3,
        ).pack(fill=tk.X, pady=(12, 4))

        footer = tk.Frame(container)
        footer.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))
        tk.Button(
            footer,
            text="Actualizar lista",
            command=self.refresh_models,
        ).pack(side=tk.LEFT)
        tk.Button(
            footer,
            text="Cancelar",
            command=self.close,
        ).pack(side=tk.RIGHT, padx=(8, 0))
        self._save_button = tk.Button(
            footer,
            text="Guardar",
            command=self.save,
        )
        self._save_button.pack(side=tk.RIGHT)

        self.refresh_models(show_errors=False)
        self.window.after_idle(self.window.lift)
        self.window.after_idle(self.window.focus_force)

    def refresh_models(self, *, show_errors: bool = True) -> bool:
        """Consulta Ollama y refresca las opciones de cada función."""
        try:
            self.models = list_local_models()
        except RuntimeError as error:
            self.status.set(
                f"No se pudo actualizar la lista: {error} "
                "Comprueba que Ollama esté activo."
            )
            if show_errors:
                messagebox.showerror(
                    "No se pudieron cargar los modelos",
                    str(error),
                    parent=self.window,
                )
            self._update_selectors()
            return False

        configured_embedding = self.variables["embedding"].get()
        resolved_embedding = resolve_installed_model_name(
            configured_embedding,
            self.models,
            "embedding",
        ) if configured_embedding else None
        for role, _ in _ROLES:
            selected = self.variables[role].get()
            if not selected:
                continue
            resolved = resolve_installed_model_name(
                selected,
                self.models,
                role,
            )
            if resolved is not None and resolved != selected:
                self.variables[role].set(resolved)

        if not self.models:
            self.status.set(
                "Ollama no tiene modelos instalados. Usa el campo de instalación "
                "de este panel para agregar uno."
            )
        else:
            if configured_embedding and resolved_embedding is None:
                self.status.set(
                    f"'{configured_embedding}' no está instalado. Instálalo o "
                    "deja vacío el selector para desactivar la memoria semántica."
                )
            elif (
                configured_embedding
                and resolved_embedding != configured_embedding
            ):
                self.status.set(
                    f"'{configured_embedding}' sí está instalado: Ollama lo "
                    f"muestra como '{resolved_embedding}' con la etiqueta "
                    "predeterminada ':latest'. Está disponible para la "
                    "memoria semántica."
                )
            elif configured_embedding:
                self.status.set(
                    f"'{resolved_embedding}' está instalado y disponible para "
                    "la memoria semántica. Los vectores se generan al necesitarse; "
                    "'/memoria reindexar' permite regenerarlos."
                )
            else:
                self.status.set(
                    "Los embeddings usan cualquier modelo local que Ollama "
                    "marque compatible. Los vectores se generan al necesitarse; "
                    "'/memoria reindexar' fuerza su regeneración. "
                    "Deja vacío ese selector para desactivar la memoria "
                    "semántica."
                )
        self._update_selectors()
        return True

    def save(self) -> None:
        """Valida las capacidades y persiste las selecciones del usuario."""
        try:
            preferences = validate_model_preferences(
                {
                    "chat_model": self.variables["chat"].get(),
                    "classification_model": self.variables["classification"].get(),
                    "embedding_model": self.variables["embedding"].get(),
                    "temperature": float(self.temperature.get()),
                    "num_ctx": int(self.context_size.get()),
                    "max_response_tokens": int(self.response_tokens.get()),
                }
            )
        except ValueError as error:
            messagebox.showerror(
                "Selección no válida",
                str(error),
                parent=self.window,
            )
            return

        for role, label in _ROLES:
            selected = getattr(preferences, f"{role}_model")
            if not selected and role == "embedding":
                continue
            resolved = resolve_installed_model_name(
                selected,
                self.models,
                role,
            )
            if resolved is not None:
                previous = getattr(self.preferences, f"{role}_model")
                previous_resolved = resolve_installed_model_name(
                    previous,
                    self.models,
                    role,
                ) if previous else None
                setattr(
                    preferences,
                    f"{role}_model",
                    previous if previous_resolved == resolved else resolved,
                )
                continue
            if (
                role == "embedding"
                and selected == self.preferences.embedding_model
            ):
                continue
            messagebox.showerror(
                "Modelo no disponible",
                f"'{selected}' no aparece instalado para {label.casefold()}. "
                "Instálalo en Ollama o elige un modelo de la lista.",
                parent=self.window,
            )
            return

        try:
            save_model_preferences(preferences)
        except OSError as error:
            messagebox.showerror(
                "No se pudieron guardar los modelos",
                str(error),
                parent=self.window,
            )
            return

        previous_embedding_model = self.preferences.embedding_model
        previous_chat_model = self.preferences.chat_model
        self.on_saved(preferences)
        embedding_changed = (
            preferences.embedding_model != previous_embedding_model
        )
        if embedding_changed and preferences.embedding_model:
            notice = (
                "\nLos recuerdos que falten se indexarán con el nuevo modelo "
                "al realizar la primera búsqueda. "
                "'/memoria reindexar' permite regenerarlos manualmente."
            )
        elif embedding_changed:
            notice = (
                "\nLa memoria semántica quedó desactivada; los recuerdos "
                "se conservan."
            )
        else:
            notice = ""
        model_notice = (
            "\nEl nuevo modelo conversacional se cargará al enviar el "
            "siguiente mensaje."
            if preferences.chat_model != previous_chat_model
            else ""
        )
        messagebox.showinfo(
            "Modelos guardados",
            "Las preferencias se guardaron y se aplican sin reiniciar."
            + model_notice
            + notice,
            parent=self.window,
        )
        self.close()

    def close(self) -> None:
        """Cierra la ventana y notifica a la interfaz principal."""
        if self._installing:
            messagebox.showinfo(
                "Instalación en curso",
                "Espera a que termine la descarga del modelo antes de cerrar.",
                parent=self.window,
            )
            return
        if self.window.winfo_exists():
            self.window.destroy()
        self.on_close()

    def install_model(self) -> None:
        """Descarga el modelo seleccionado sin bloquear el hilo de Tkinter."""
        name = self.model_to_install.get().strip()
        if (
            not name
            or len(name) > 256
            or any(
                character.isspace() or ord(character) < 32
                for character in name
            )
        ):
            messagebox.showerror(
                "Nombre de modelo no válido",
                "Escribe un nombre Ollama sin espacios, por ejemplo "
                "'llama3.2:3b'.",
                parent=self.window,
            )
            return
        self._installing = True
        self._install_button.configure(state=tk.DISABLED)
        self._save_button.configure(state=tk.DISABLED)
        self._install_entry.configure(state=tk.DISABLED)
        self._install_progress.configure(value=0)
        self._install_status.set(f"Preparando descarga de {name}...")
        worker = threading.Thread(
            target=self._install_model_worker,
            args=(name,),
            name="thania-model-download",
            daemon=True,
        )
        worker.start()
        self.window.after(100, self._poll_install_queue)

    def _install_model_worker(self, name: str) -> None:
        try:
            install_local_model(
                name,
                lambda status, completed, total: self._install_queue.put(
                    ("progress", status, completed, total)
                ),
            )
        except Exception as error:
            self._install_queue.put(
                ("error", f"{type(error).__name__}: {error}", None, None)
            )
        else:
            self._install_queue.put(("complete", name, None, None))

    def _poll_install_queue(self) -> None:
        if not self.window.winfo_exists():
            return
        try:
            while True:
                event, message, completed, total = self._install_queue.get_nowait()
                if event == "progress":
                    if total and completed is not None:
                        percent = min(100, completed * 100 / total)
                        self._install_progress.configure(value=percent)
                        self._install_status.set(
                            f"{message}: {percent:.0f}%"
                        )
                    else:
                        self._install_status.set(message)
                    continue
                self._finish_install(event, message)
                return
        except queue.Empty:
            pass
        if self._installing:
            self.window.after(100, self._poll_install_queue)

    def _finish_install(self, event: str, message: str) -> None:
        self._installing = False
        self._install_button.configure(state=tk.NORMAL)
        self._save_button.configure(state=tk.NORMAL)
        self._install_entry.configure(state=tk.NORMAL)
        if event == "complete":
            self.model_to_install.set("")
            self._install_status.set(
                f"'{message}' se instaló. Actualizando modelos..."
            )
            if not self.refresh_models(show_errors=False):
                self._install_status.set(
                    f"'{message}' se instaló, pero no se pudo actualizar la lista. "
                    "Pulsa «Actualizar lista» para volver a intentarlo."
                )
                return
            if message not in {model.name for model in self.models}:
                self._install_status.set(
                    f"'{message}' se instaló, pero Ollama aún no lo muestra en "
                    "la lista. Pulsa «Actualizar lista»."
                )
                return
            self._install_status.set(
                f"'{message}' quedó instalado y disponible para seleccionar."
            )
            return
        self._install_status.set("La instalación del modelo falló.")
        messagebox.showerror(
            "No se pudo instalar el modelo",
            message,
            parent=self.window,
        )

    @staticmethod
    def _add_number_setting(
        parent: tk.Misc,
        row: int,
        label: str,
        variable: tk.StringVar,
        *,
        from_: int | float,
        to: int | float,
        increment: int | float,
    ) -> None:
        tk.Label(parent, text=label, anchor="w").grid(
            row=row,
            column=0,
            sticky="w",
            pady=2,
        )
        ttk.Spinbox(
            parent,
            textvariable=variable,
            from_=from_,
            to=to,
            increment=increment,
            width=12,
        ).grid(row=row, column=1, sticky="e", pady=2)

    def _update_selectors(self) -> None:
        for role, _ in _ROLES:
            models = models_for_role(self.models, role)
            options = [model.name for model in models]
            selected = self.variables[role].get()
            if role == "embedding":
                options.insert(0, "")
            if selected and selected not in options:
                options.append(selected)
            self.selectors[role].configure(values=options)
