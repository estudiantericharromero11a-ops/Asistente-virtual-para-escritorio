"""Ventana para configurar la clave de YouTube Data API."""

import tkinter as tk
import webbrowser
from collections.abc import Callable, Mapping
from tkinter import messagebox, ttk

YOUTUBE_API_LIBRARY_URL = (
    "https://console.cloud.google.com/apis/library/youtube.googleapis.com"
)
GOOGLE_CLOUD_CREDENTIALS_URL = (
    "https://console.cloud.google.com/apis/credentials"
)
YOUTUBE_API_KEY_GUIDE = (
    "Para habilitar la búsqueda de música en YouTube:\n"
    "1. Inicia sesión en Google Cloud y selecciona o crea un proyecto.\n"
    "2. Activa YouTube Data API v3 desde la biblioteca de APIs.\n"
    "3. Crea una clave en Credenciales.\n"
    "4. Pégala en THANIA, pulsa Guardar y vuelve a pedir la canción."
)


class YouTubeSettingsDialog:
    """Guarda la clave de YouTube sin volver a mostrarla después."""

    def __init__(
        self,
        parent: tk.Misc,
        save_api_key: Callable[[str | None], None],
        api_key_is_configured: Callable[[], bool],
        on_close: Callable[[], None],
        theme_colors: Mapping[str, str],
        font_family: str,
        font_scale: float,
        font_style: str,
    ) -> None:
        self.save_api_key = save_api_key
        self.api_key_is_configured = api_key_is_configured
        self.on_close = on_close
        self._status_color = "muted"

        self.window = tk.Toplevel(parent)
        self.window.title("YouTube · THANIA")
        self.window.geometry("580x500")
        self.window.minsize(520, 460)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(self.window, padx=22, pady=18)
        self.container = container
        container.pack(fill=tk.BOTH, expand=True)
        self.title_label = tk.Label(
            container,
            text="Configurar YouTube",
            anchor="w",
        )
        self.title_label.pack(fill=tk.X)
        self.description_label = tk.Label(
            container,
            text=(
                "Sigue la guía para obtener una clave. Se guardará en el "
                "archivo .env de THANIA, que no se incluye en Git."
            ),
            wraplength=470,
            justify=tk.LEFT,
            anchor="w",
        )
        self.description_label.pack(fill=tk.X, pady=(4, 10))

        self.guide_label = tk.Label(
            container,
            text=YOUTUBE_API_KEY_GUIDE,
            wraplength=500,
            justify=tk.LEFT,
            anchor="w",
        )
        self.guide_label.pack(fill=tk.X, pady=(0, 10))

        cloud_links = tk.Frame(container)
        self.cloud_links = cloud_links
        cloud_links.pack(fill=tk.X, pady=(0, 12))
        self.api_library_button = tk.Button(
            cloud_links,
            text="Abrir biblioteca de APIs",
            command=self.open_api_library,
        )
        self.api_library_button.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.credentials_button = tk.Button(
            cloud_links,
            text="Abrir credenciales",
            command=self.open_credentials,
        )
        self.credentials_button.pack(
            side=tk.LEFT,
            fill=tk.X,
            expand=True,
            padx=(8, 0),
        )

        self.key_label = tk.Label(
            container,
            text="Clave de API",
            anchor="w",
        )
        self.key_label.pack(fill=tk.X, pady=(0, 5))
        self.api_key = tk.StringVar()
        self.entry = ttk.Entry(
            container,
            textvariable=self.api_key,
            show="*",
            style="Thania.YouTube.TEntry",
        )
        self.entry.pack(fill=tk.X)
        self.entry.focus_set()

        self.status = tk.StringVar()
        self.status_label = tk.Label(
            container,
            textvariable=self.status,
            justify=tk.LEFT,
            anchor="w",
            wraplength=470,
        )
        self.status_label.pack(fill=tk.X, pady=(12, 4))
        self._refresh_status()

        footer = tk.Frame(container)
        self.footer = footer
        footer.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))
        self.clear_button = tk.Button(
            footer,
            text="Borrar clave",
            command=self.clear_key,
        )
        self.clear_button.pack(side=tk.LEFT)
        self.save_button = tk.Button(
            footer,
            text="Guardar",
            command=self.save_key,
        )
        self.save_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.close_button = tk.Button(
            footer,
            text="Cerrar",
            command=self.close,
        )
        self.close_button.pack(side=tk.RIGHT)
        self._font_specs = (
            (self.title_label, 17, "bold"),
            (self.description_label, 10, "normal"),
            (self.guide_label, 9, "normal"),
            (self.key_label, 10, "normal"),
            (self.entry, 10, "normal"),
            (self.status_label, 9, "normal"),
            (self.api_library_button, 9, "normal"),
            (self.credentials_button, 9, "normal"),
            (self.clear_button, 9, "normal"),
            (self.save_button, 9, "bold"),
            (self.close_button, 9, "normal"),
        )
        self.apply_theme(
            theme_colors,
            font_family,
            font_scale,
            font_style,
        )
        self.window.after_idle(self.window.lift)
        self.window.after_idle(self.window.focus_force)

    def apply_theme(
        self,
        colors: Mapping[str, str],
        font_family: str,
        font_scale: float,
        font_style: str,
    ) -> None:
        """Aplica a la ventana la paleta y tipografía actuales de THANIA."""
        self._theme_colors = colors
        background = colors["background"]
        self.window.configure(bg=background)
        self.container.configure(bg=background)
        self.footer.configure(bg=background)
        self.cloud_links.configure(bg=background)
        self.title_label.configure(bg=background, fg=colors["text"])
        self.description_label.configure(bg=background, fg=colors["muted"])
        self.guide_label.configure(bg=background, fg=colors["text"])
        self.key_label.configure(bg=background, fg=colors["text"])
        self.status_label.configure(
            bg=background,
            fg=colors[self._status_color],
        )

        style = ttk.Style(self.window)
        style.configure(
            "Thania.YouTube.TEntry",
            fieldbackground=colors["surface"],
            foreground=colors["text"],
        )
        style.map(
            "Thania.YouTube.TEntry",
            fieldbackground=[("disabled", colors["surface_alt"])],
            foreground=[("disabled", colors["muted"])],
        )

        for button, role, foreground, active_role in (
            (self.api_library_button, "surface_alt", "text", "selected"),
            (self.credentials_button, "surface_alt", "text", "selected"),
            (self.clear_button, "surface_alt", "text", "selected"),
            (self.save_button, "primary", "on_primary", "primary_dark"),
            (self.close_button, "surface_alt", "text", "selected"),
        ):
            button.configure(
                bg=colors[role],
                fg=colors[foreground],
                activebackground=colors[active_role],
                activeforeground=colors[foreground],
                disabledforeground=colors["muted"],
                relief=tk.FLAT,
                borderwidth=0,
                cursor="hand2",
            )

        for widget, base_size, base_weight in self._font_specs:
            weight = (
                "bold"
                if font_style == "Negrita" or base_weight == "bold"
                else "normal"
            )
            slant = "italic" if font_style == "Cursiva" else "roman"
            widget.configure(
                font=(
                    font_family,
                    max(6, round(base_size * font_scale)),
                    weight,
                    slant,
                )
            )

    def open_api_library(self) -> None:
        """Abre la página de Google Cloud para habilitar YouTube Data API v3."""
        self._open_google_cloud_page(YOUTUBE_API_LIBRARY_URL)

    def open_credentials(self) -> None:
        """Abre la página de credenciales para crear una clave de API."""
        self._open_google_cloud_page(GOOGLE_CLOUD_CREDENTIALS_URL)

    def _open_google_cloud_page(self, url: str) -> None:
        try:
            opened = webbrowser.open(url, new=2)
        except (OSError, webbrowser.Error) as error:
            self._set_status(
                f"No pude abrir Google Cloud en el navegador: {error}",
                "error",
            )
            return
        if not opened:
            self._set_status(
                "No se pudo abrir el navegador. Copia la dirección desde "
                "la guía y ábrela manualmente.",
                "error",
            )
            return
        self._set_status("Google Cloud se abrió en el navegador.", "success")

    def save_key(self) -> None:
        """Persiste el valor escrito y limpia el campo para no exponerlo."""
        api_key = self.api_key.get().strip()
        if not api_key:
            messagebox.showwarning(
                "Clave requerida",
                "Pega una clave de YouTube Data API v3 para guardarla.",
                parent=self.window,
            )
            return
        try:
            self.save_api_key(api_key)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            messagebox.showerror(
                "No se pudo guardar",
                f"No se pudo guardar la clave: {error}",
                parent=self.window,
            )
            return
        self.api_key.set("")
        self._set_status(
            "Clave guardada y aplicada. No necesitas reiniciar THANIA; por "
            "seguridad, no se volverá a mostrar aquí.",
            "success",
        )

    def clear_key(self) -> None:
        """Elimina la clave local tras confirmar la acción."""
        if not self.api_key_is_configured():
            self._set_status("No hay una clave guardada para borrar.", "muted")
            return
        confirmed = messagebox.askyesno(
            "Borrar clave",
            "¿Quieres borrar la clave de YouTube guardada en este equipo?",
            parent=self.window,
        )
        if not confirmed:
            return
        try:
            self.save_api_key(None)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            messagebox.showerror(
                "No se pudo borrar",
                f"No se pudo borrar la clave: {error}",
                parent=self.window,
            )
            return
        self.api_key.set("")
        self._set_status("Clave borrada de la configuración de THANIA.", "success")

    def close(self) -> None:
        """Cierra la ventana y libera su referencia en la interfaz."""
        if self.window.winfo_exists():
            self.window.destroy()
        self.on_close()

    def _refresh_status(self) -> None:
        if self.api_key_is_configured():
            self._set_status(
                "Ya hay una clave configurada. Puedes pegar otra para "
                "reemplazarla; el valor guardado no se muestra.",
                "muted",
            )
        else:
            self._set_status("Todavía no hay una clave configurada.", "muted")

    def _set_status(self, message: str, color_role: str) -> None:
        self._status_color = color_role
        self.status.set(message)
        status_label = getattr(self, "status_label", None)
        colors = getattr(self, "_theme_colors", None)
        if status_label is not None and colors is not None:
            status_label.configure(fg=colors[color_role])
