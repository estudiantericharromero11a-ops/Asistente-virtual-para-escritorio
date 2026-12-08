"""Ventana para elegir modelos Ollama instalados en el equipo."""

import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk
from typing import Literal

from modules.model_settings import (
    LocalModel,
    ModelPreferences,
    list_local_models,
    models_for_role,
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

        self.window = tk.Toplevel(parent)
        self.window.title("Modelos de IA · THANIA")
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        if window_geometry_manager is None:
            self.window.geometry("620x390")
            self.window.minsize(540, 350)
        else:
            window_geometry_manager.attach(
                self.window,
                "model_settings",
            )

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
                "Elige entre los modelos instalados localmente en Ollama. "
                "Los cambios se aplican al reiniciar THANIA."
            ),
            wraplength=560,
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
            self.variables[role] = variable
            self.selectors[role] = selector

        self.status = tk.StringVar()
        tk.Label(
            container,
            textvariable=self.status,
            justify=tk.LEFT,
            anchor="w",
            wraplength=560,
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
        tk.Button(
            footer,
            text="Guardar",
            command=self.save,
        ).pack(side=tk.RIGHT)

        self.refresh_models(show_errors=False)
        self.window.after_idle(self.window.lift)
        self.window.after_idle(self.window.focus_force)

    def refresh_models(self, *, show_errors: bool = True) -> None:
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
            return

        if not self.models:
            self.status.set(
                "Ollama no tiene modelos instalados. Instala uno con "
                "'ollama pull <modelo>' y actualiza la lista."
            )
        else:
            embedding = self.variables["embedding"].get()
            installed_embeddings = {
                model.name
                for model in models_for_role(self.models, "embedding")
            }
            if embedding and embedding not in installed_embeddings:
                self.status.set(
                    f"'{embedding}' no está instalado. Instálalo o deja vacío "
                    "el selector para desactivar la memoria semántica."
                )
            else:
                self.status.set(
                    "Los recuerdos se indexan con el modelo elegido al "
                    "necesitarse. '/memoria reindexar' fuerza su regeneración. "
                    "Deja vacío ese selector para desactivar la memoria "
                    "semántica."
                )
        self._update_selectors()

    def save(self) -> None:
        """Valida las capacidades y persiste las selecciones del usuario."""
        try:
            preferences = validate_model_preferences(
                {
                    "chat_model": self.variables["chat"].get(),
                    "classification_model": self.variables["classification"].get(),
                    "embedding_model": self.variables["embedding"].get(),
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
            available = models_for_role(self.models, role)
            if selected not in {model.name for model in available}:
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

        self.on_saved(preferences)
        embedding_changed = (
            preferences.embedding_model != self.preferences.embedding_model
        )
        if embedding_changed and preferences.embedding_model:
            notice = (
                "\nLos recuerdos que falten se indexarán con el nuevo modelo "
                "al realizar la primera búsqueda después de reiniciar. "
                "'/memoria reindexar' permite regenerarlos manualmente."
            )
        elif embedding_changed:
            notice = (
                "\nLa memoria semántica quedó desactivada; los recuerdos "
                "se conservan."
            )
        else:
            notice = ""
        messagebox.showinfo(
            "Modelos guardados",
            "Las preferencias se guardaron. Reinicia THANIA para aplicarlas."
            + notice,
            parent=self.window,
        )
        self.close()

    def close(self) -> None:
        """Cierra la ventana y notifica a la interfaz principal."""
        if self.window.winfo_exists():
            self.window.destroy()
        self.on_close()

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
