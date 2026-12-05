"""Interfaz gráfica de THANIA, desacoplada del modelo y del Core."""

import queue
import threading
import tkinter as tk
from collections.abc import Callable, Mapping
from pathlib import Path
from tkinter import colorchooser, font as tkfont, messagebox, ttk

from core.process_log import log_process
from modules.interface.settings import (
    default_settings,
    load_settings,
    save_settings,
)
from modules.interface.model_settings_dialog import ModelSettingsDialog
from modules.interface.youtube_settings_dialog import (
    YOUTUBE_API_KEY_GUIDE,
    YouTubeSettingsDialog,
)
from modules.interface.theme import (
    COLOR_LABELS,
    DEFAULT_COLORS,
    FONT_STYLES,
    PALETTES,
    Theme,
    contrast_details,
    contrast_feedback,
    correct_contrast_color,
)
from modules.model_settings import ModelPreferences, load_model_preferences

_COLORES = DEFAULT_COLORS

_FUENTE = "Segoe UI"
_OPCIONES_COLOR = (
    "bg",
    "fg",
    "activebackground",
    "activeforeground",
    "disabledforeground",
    "insertbackground",
    "troughcolor",
    "highlightbackground",
    "highlightcolor",
    "selectbackground",
    "selectforeground",
    "selectcolor",
)


class ChatUI:
    """Presenta conversaciones y entrega mensajes mediante callbacks.

    La UI no conoce el modelo ni el protocolo del Core. ``al_enviar`` procesa
    cada mensaje y ``nueva_conversacion`` solicita un contexto conversacional
    nuevo cuando el usuario pulsa el botón correspondiente.
    """

    def __init__(
        self,
        root: tk.Tk,
        al_enviar: Callable[[str, Callable[[str], None]], object],
        titulo: str = "THANIA",
        mensaje_inicial: str = "",
        nueva_conversacion: Callable[[], str] | None = None,
        detener_generacion: Callable[[], object] | None = None,
        iniciar_generacion: Callable[[], object] | None = None,
        model_preferences: ModelPreferences | None = None,
        save_youtube_api_key: Callable[[str | None], None] | None = None,
        youtube_api_key_is_configured: Callable[[], bool] | None = None,
        open_youtube_search: Callable[[], str] | None = None,
        on_theme_change: Callable[[Mapping[str, str]], None] | None = None,
        inicializando: bool = False,
    ) -> None:
        """Crea la ventana, sus controles y la conversación inicial.

        Args:
            root: Ventana principal de Tkinter.
            al_enviar: Callback que recibe el texto y el callback de fragmentos.
            titulo: Título de la ventana.
            mensaje_inicial: Bienvenida que se muestra al iniciar el chat.
            nueva_conversacion: Callback que reinicia el contexto y devuelve
                el mensaje de bienvenida de la nueva conversación.
            detener_generacion: Callback que cancela la respuesta activa.
            iniciar_generacion: Callback que prepara la cancelación para una
                nueva solicitud.
            save_youtube_api_key: Callback que persiste o borra la clave de YouTube.
            youtube_api_key_is_configured: Comprueba si hay una clave guardada.
            open_youtube_search: Abre resultados para la última canción del chat.
            on_theme_change: Sincroniza el tema con otras ventanas de THANIA.
            inicializando: Deshabilita el chat mientras se preparan los servicios.

        Returns:
            None.
        """
        self.root = root
        self.al_enviar = al_enviar
        self.nueva_conversacion = nueva_conversacion
        self.detener_generacion = detener_generacion
        self.iniciar_generacion = iniciar_generacion
        self.model_preferences = model_preferences or load_model_preferences()
        self.save_youtube_api_key = save_youtube_api_key
        self.youtube_api_key_is_configured = youtube_api_key_is_configured
        self.open_youtube_search = open_youtube_search
        self.on_theme_change = on_theme_change
        self._active_chat_model = self.model_preferences.chat_model
        self.cola: queue.Queue[tuple[str, object]] = queue.Queue()
        self.ocupado = False
        self._notificaciones_pendientes: list[str] = []
        self._mensajes: list[dict[str, str]] = []
        self._mensajes_visuales: list[tuple[str, tk.Label]] = []
        self._texto_respuesta = ""
        self._etiqueta_respuesta: tk.Label | None = None
        self._placeholder_activo = True
        self._generacion_cancelada = False
        self._cerrando = False
        self._iniciando = inicializando
        self._worker: threading.Thread | None = None
        self.preferencias = load_settings()
        self.tema = Theme(self.preferencias)
        avatar_dir = Path(__file__).parent / "assets"
        self._avatar = tk.PhotoImage(
            file=str(avatar_dir / "thania_avatar.png")
        )
        self._avatar_sidebar = tk.PhotoImage(
            file=str(avatar_dir / "thania_avatar_40.png")
        )
        self._avatar_mensaje = tk.PhotoImage(
            file=str(avatar_dir / "thania_avatar_64.png")
        )
        self._estilos_color: dict[tk.Widget, dict[str, str]] = {}
        self._fuentes: dict[tuple[int, str, str, bool, bool], tkfont.Font] = {}
        self._ventana_ajustes: tk.Toplevel | None = None
        self._dialogo_modelos: ModelSettingsDialog | None = None
        self._dialogo_youtube: YouTubeSettingsDialog | None = None
        self._muestras_color: dict[str, tk.Frame] = {}
        self._selector_paleta: tk.Menubutton | None = None
        self._selector_fuente: ttk.Combobox | None = None
        self._selector_estilo: tk.Menubutton | None = None
        self._escala_fuente: tk.Scale | None = None
        self._texto_escala: tk.Label | None = None
        self._variable_numeros_igual: tk.BooleanVar | None = None
        self._variable_on_acento_auto: tk.BooleanVar | None = None
        self._check_numeros_igual: tk.Checkbutton | None = None
        self._check_on_acento_auto: tk.Checkbutton | None = None
        self._botones_color: dict[str, tk.Button] = {}
        self._etiquetas_hex: dict[str, tk.Label] = {}
        self._etiquetas_contraste: dict[str, tk.Label] = {}
        self._botones_correccion: dict[str, tk.Button] = {}

        root.title(titulo)
        root.iconphoto(True, self._avatar)
        root.geometry("1180x780")
        root.minsize(780, 560)
        root.configure(bg=_COLORES["background"])
        root.protocol("WM_DELETE_WINDOW", self.cerrar)
        root.bind("<Configure>", self._ajustar_botones_compactos)

        self._crear_distribucion()
        self._crear_barra_lateral()
        self._crear_encabezado()
        self._crear_area_conversacion()
        self._crear_compositor()
        self._registrar_arbol_tema(root)
        self.apply_theme()

        if mensaje_inicial:
            self._agregar_mensaje("assistant", mensaje_inicial)

        root.after_idle(root.deiconify)
        root.after_idle(root.lift)
        root.after_idle(root.focus_force)
        if self._iniciando:
            self.entrada.configure(state=tk.DISABLED)
        else:
            root.after(100, self.entrada.focus_set)
        self.revisar_cola()

    def _crear_distribucion(self) -> None:
        """Crea la barra lateral y el contenedor principal."""
        self.lateral = tk.Frame(
            self.root, bg=_COLORES["sidebar"], width=238
        )
        self.lateral.pack(side=tk.LEFT, fill=tk.Y)
        self.lateral.pack_propagate(False)

        self.principal = tk.Frame(
            self.root, bg=_COLORES["background"]
        )
        self.principal.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _crear_barra_lateral(self) -> None:
        """Construye la marca, el control de chat nuevo y la lista actual."""
        marca = tk.Frame(self.lateral, bg=_COLORES["sidebar"])
        marca.pack(fill=tk.X, padx=18, pady=(22, 24))

        icono = tk.Label(
            marca,
            image=self._avatar_sidebar,
            bg=_COLORES["sidebar"],
            borderwidth=0,
            highlightthickness=0,
        )
        icono.pack(side=tk.LEFT, padx=(0, 9))
        tk.Label(
            marca,
            text="THANIA",
            bg=_COLORES["sidebar"],
            fg=_COLORES["text"],
            font=(_FUENTE, 13, "bold"),
        ).pack(side=tk.LEFT)

        self.boton_nuevo = self._crear_boton(
            self.lateral,
            "＋   Nuevo chat",
            self.iniciar_nueva_conversacion,
            bg=_COLORES["primary"],
            fg=_COLORES["on_primary"],
            active_bg=_COLORES["primary_dark"],
            font=(_FUENTE, 10, "bold"),
            anchor="w",
            padx=14,
            pady=11,
        )
        self.boton_nuevo.pack(fill=tk.X, padx=14, pady=(0, 24))
        if self.nueva_conversacion is None:
            self.boton_nuevo.configure(state=tk.DISABLED)

        tk.Label(
            self.lateral,
            text="HOY",
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=19, pady=(0, 7))

        self.chat_actual = self._crear_boton(
            self.lateral,
            "●   Nueva conversación",
            lambda: None,
            bg=_COLORES["selected"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["selected"],
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=9,
        )
        self.chat_actual.pack(fill=tk.X, padx=10)

        self.boton_modelos = self._crear_boton(
            self.lateral,
            "⚙   Modelos de IA",
            self.mostrar_ajustes_modelos,
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=9,
        )
        self.boton_modelos.pack(
            side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 0)
        )

        self.boton_buscar_youtube = self._crear_boton(
            self.lateral,
            "♫   Buscar en YouTube",
            self._buscar_ultima_cancion_youtube,
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=9,
        )
        self.boton_buscar_youtube.pack(
            side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 0)
        )

        self.boton_ajustes = self._crear_boton(
            self.lateral,
            "⚙   Ajustes de interfaz",
            self.mostrar_ajustes,
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=9,
        )
        self.boton_ajustes.pack(
            side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 10)
        )

        pie_lateral = tk.Frame(self.lateral, bg=_COLORES["sidebar"])
        pie_lateral.pack(side=tk.BOTTOM, fill=tk.X, padx=18, pady=17)
        tk.Label(
            pie_lateral,
            text="●  Ollama local",
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 9),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            pie_lateral,
            text="THANIA · Asistente personal",
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 8),
            anchor="w",
        ).pack(fill=tk.X, pady=(5, 0))

    def _crear_encabezado(self) -> None:
        """Añade el selector informativo de modelo y las acciones superiores."""
        encabezado = tk.Frame(
            self.principal,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        encabezado.pack(fill=tk.X)

        fila = tk.Frame(encabezado, bg=_COLORES["surface"])
        fila.pack(fill=tk.X, padx=24, pady=13)

        modelo = tk.Label(
            fila,
            text=self._active_chat_model,
            bg=_COLORES["surface_alt"],
            fg=_COLORES["text"],
            font=(_FUENTE, 9, "bold"),
            padx=11,
            pady=7,
        )
        modelo.pack(side=tk.LEFT)
        tk.Label(
            fila,
            text="●  Local",
            bg=_COLORES["surface"],
            fg=_COLORES["success"],
            font=(_FUENTE, 8),
            padx=10,
        ).pack(side=tk.LEFT)

        acciones = tk.Frame(fila, bg=_COLORES["surface"])
        acciones.pack(side=tk.RIGHT)
        for nombre in ("Biblioteca", "Documentos", "Métricas"):
            self._crear_boton(
                acciones,
                nombre,
                lambda: None,
                bg=_COLORES["surface"],
                fg=_COLORES["muted"],
                active_bg=_COLORES["surface_alt"],
                font=(_FUENTE, 8),
                padx=7,
                pady=6,
                state=tk.DISABLED,
            ).pack(side=tk.LEFT, padx=1)

        self._crear_boton(
            acciones,
            "Limpiar chat",
            self.iniciar_nueva_conversacion,
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 8),
            padx=8,
            pady=6,
        ).pack(side=tk.LEFT, padx=(5, 1))
        self._crear_boton(
            acciones,
            "Compartir",
            self.compartir_conversacion,
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 8),
            padx=8,
            pady=6,
        ).pack(side=tk.LEFT, padx=(1, 0))

    def _crear_area_conversacion(self) -> None:
        """Crea un área desplazable para los mensajes de la conversación."""
        contenedor = tk.Frame(self.principal, bg=_COLORES["background"])
        contenedor.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(
            contenedor,
            bg=_COLORES["background"],
            highlightthickness=0,
            borderwidth=0,
        )
        barra = tk.Scrollbar(
            contenedor,
            orient=tk.VERTICAL,
            command=self.canvas.yview,
            width=9,
            relief=tk.FLAT,
            bg=_COLORES["background"],
            troughcolor=_COLORES["background"],
            activebackground=_COLORES["scrollbar"],
        )
        self.canvas.configure(yscrollcommand=barra.set)
        barra.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.contenedor_mensajes = tk.Frame(
            self.canvas, bg=_COLORES["background"]
        )
        self._ventana_mensajes = self.canvas.create_window(
            (0, 0), window=self.contenedor_mensajes, anchor="nw"
        )
        self.contenedor_mensajes.bind(
            "<Configure>", self._actualizar_region_desplazamiento
        )
        self.canvas.bind("<Configure>", self._ajustar_ancho_mensajes)
        self.canvas.bind_all("<MouseWheel>", self._rueda_del_ratón)

    def _crear_compositor(self) -> None:
        """Crea la caja de texto y los controles disponibles del compositor."""
        pie = tk.Frame(self.principal, bg=_COLORES["background"])
        pie.pack(fill=tk.X, padx=42, pady=(7, 0))

        caja = tk.Frame(
            pie,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        caja.pack(fill=tk.X)

        self.entrada = tk.Text(
            caja,
            height=3,
            wrap=tk.WORD,
            undo=True,
            relief=tk.FLAT,
            borderwidth=0,
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            insertbackground=_COLORES["primary"],
            selectbackground=_COLORES["primary"],
            selectforeground=_COLORES["on_primary"],
            font=(_FUENTE, 10),
            padx=14,
            pady=11,
        )
        self.entrada.pack(fill=tk.X)
        self.entrada.insert("1.0", "Escribe un mensaje…")
        self.entrada.bind("<FocusIn>", self._quitar_placeholder)
        self.entrada.bind("<FocusOut>", self._poner_placeholder)
        self.entrada.bind("<Return>", self._al_presionar_enter)

        controles = tk.Frame(caja, bg=_COLORES["surface"])
        controles.pack(fill=tk.X, padx=10, pady=(0, 9))
        self._crear_boton(
            controles,
            "＋ Adjuntar",
            lambda: None,
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 8),
            padx=7,
            pady=5,
            state=tk.DISABLED,
        ).pack(side=tk.LEFT)
        self._crear_boton(
            controles,
            "⚙ Parámetros",
            lambda: None,
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 8),
            padx=7,
            pady=5,
            state=tk.DISABLED,
        ).pack(side=tk.LEFT, padx=(4, 0))

        self.boton_enviar = self._crear_boton(
            controles,
            "↑",
            self.enviar,
            bg=_COLORES["primary"],
            fg=_COLORES["on_primary"],
            active_bg=_COLORES["primary_dark"],
            font=(_FUENTE, 15, "bold"),
            padx=10,
            pady=1,
        )
        self.boton_enviar.pack(side=tk.RIGHT)
        self.boton_detener = self._crear_boton(
            controles,
            "■ Stop",
            self.detener,
            bg=_COLORES["error"],
            fg=_COLORES["on_error"],
            active_bg=_COLORES["error_dark"],
            font=(_FUENTE, 8, "bold"),
            padx=8,
            pady=5,
            state=tk.DISABLED,
        )
        self.boton_detener.pack(side=tk.RIGHT, padx=(0, 5))

        tk.Label(
            pie,
            text="THANIA puede cometer errores. Revisa la información importante.",
            bg=_COLORES["background"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 8),
        ).pack(pady=(8, 10))

    def _crear_boton(
        self,
        parent: tk.Widget,
        texto: str,
        comando: Callable[[], object],
        *,
        bg: str,
        fg: str,
        active_bg: str,
        font: tuple,
        state: str = tk.NORMAL,
        **opciones: object,
    ) -> tk.Button:
        """Crea un botón plano siguiendo la paleta de la interfaz."""
        boton = tk.Button(
            parent,
            text=texto,
            command=comando,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=fg,
            disabledforeground=_COLORES["muted"],
            relief=tk.FLAT,
            borderwidth=0,
            cursor="hand2" if state == tk.NORMAL else "arrow",
            font=font,
            state=state,
            **opciones,
        )
        boton._thania_idle_bg = bg
        if state == tk.NORMAL:
            boton.bind(
                "<Enter>",
                lambda event: event.widget.configure(
                    bg=event.widget.cget("activebackground")
                ),
            )
            boton.bind(
                "<Leave>",
                lambda event: event.widget.configure(
                    bg=event.widget._thania_idle_bg
                ),
            )
        return boton

    def _registrar_arbol_tema(self, raiz: tk.Widget) -> None:
        """Registra los colores y fuentes originales de widgets existentes."""
        roles_color = {
            color.casefold(): role for role, color in DEFAULT_COLORS.items()
        }
        pendientes = [raiz]
        while pendientes:
            widget = pendientes.pop()
            estilos: dict[str, str] = {}
            for opcion in _OPCIONES_COLOR:
                try:
                    valor = str(widget.cget(opcion)).casefold()
                except tk.TclError:
                    continue
                rol = roles_color.get(valor)
                if rol is not None:
                    estilos[opcion] = rol
            if estilos:
                self._estilos_color[widget] = estilos
            self._registrar_fuente(widget)
            pendientes.extend(widget.winfo_children())

    def _registrar_fuente(self, widget: tk.Widget) -> None:
        """Asocia el widget a una fuente mutable y conserva su tamaño base."""
        try:
            actual = tkfont.Font(
                root=self.root,
                font=widget.cget("font"),
            ).actual()
        except (tk.TclError, TypeError):
            return

        try:
            tamaño = abs(int(actual["size"]))
        except (TypeError, ValueError):
            return
        if tamaño == 0:
            return

        familia = str(actual["family"])
        peso = str(actual["weight"])
        inclinacion = str(actual["slant"])
        subrayado = bool(actual["underline"])
        tachado = bool(actual["overstrike"])
        clave = (tamaño, peso, inclinacion, subrayado, tachado)
        fuente = self._fuentes.get(clave)
        if fuente is None:
            fuente = tkfont.Font(
                root=self.root,
                family=familia,
                size=tamaño,
                weight=peso,
                slant=inclinacion,
                underline=subrayado,
                overstrike=tachado,
            )
            self._fuentes[clave] = fuente
        try:
            widget.configure(font=fuente)
        except tk.TclError:
            return

    def apply_theme(self) -> None:
        """Aplica los tokens actuales a widgets, mensajes y ajustes."""
        self.tema = Theme(self.preferencias)
        if self.on_theme_change is not None:
            self.on_theme_change(self.tema.colors)
        self._aplicar_estilos_color()
        self._aplicar_fuentes()
        self._actualizar_estilo_ttk()
        self._actualizar_menus_ajustes()
        if hasattr(self, "entrada"):
            color_entrada = (
                "muted" if self._placeholder_activo else "text"
            )
            self.entrada.configure(fg=self.tema.colors[color_entrada])
        if hasattr(self, "boton_enviar"):
            self._actualizar_estado_botones()

    def _aplicar_estilos_color(self) -> None:
        """Actualiza las opciones de color registradas por rol semántico."""
        eliminados = []
        for widget, estilos in self._estilos_color.items():
            try:
                if not widget.winfo_exists():
                    eliminados.append(widget)
                    continue
                opciones = {
                    opcion: self.tema.colors[rol]
                    for opcion, rol in estilos.items()
                }
                widget.configure(**opciones)
                if isinstance(widget, tk.Button) and "bg" in opciones:
                    widget._thania_idle_bg = opciones["bg"]
            except tk.TclError as error:
                log_process(
                    "interface.settings",
                    f"No se pudo aplicar el tema a un control: {error}",
                    status="WARN",
                )
                eliminados.append(widget)
        for widget in eliminados:
            self._estilos_color.pop(widget, None)

    def _aplicar_fuentes(self) -> None:
        """Aplica familia, escala y estilo a las fuentes de la interfaz."""
        escala = self.preferencias["font_scale"]
        estilo = self.preferencias["font_style"]
        for (tamaño, peso_base, inclinacion_base, subrayado, tachado), fuente in (
            self._fuentes.items()
        ):
            peso = "bold" if estilo == "Negrita" or peso_base == "bold" else "normal"
            inclinacion = (
                "italic"
                if estilo == "Cursiva"
                else inclinacion_base
            )
            fuente.configure(
                family=self.preferencias["font_family"],
                size=max(6, round(tamaño * escala)),
                weight=peso,
                slant=inclinacion,
                underline=subrayado,
                overstrike=tachado,
            )
        self._actualizar_tema_dialogo_youtube()

    def _actualizar_tema_dialogo_youtube(self) -> None:
        """Mantiene la ventana de YouTube sincronizada con el tema activo."""
        dialog = getattr(self, "_dialogo_youtube", None)
        if dialog is None or not dialog.window.winfo_exists():
            return
        dialog.apply_theme(
            self.tema.colors,
            self.preferencias["font_family"],
            self.preferencias["font_scale"],
            self.preferencias["font_style"],
        )

    def _actualizar_estilo_ttk(self) -> None:
        """Mantiene el selector de fuentes acorde con la paleta activa."""
        estilo = ttk.Style(self.root)
        estilo.configure(
            "Thania.TCombobox",
            fieldbackground=self.tema.colors["surface"],
            background=self.tema.colors["surface_alt"],
            foreground=self.tema.colors["text"],
            arrowcolor=self.tema.colors["primary"],
        )
        estilo.map(
            "Thania.TCombobox",
            fieldbackground=[
                ("readonly", self.tema.colors["surface"])
            ],
            foreground=[("readonly", self.tema.colors["text"])],
            selectbackground=[
                ("readonly", self.tema.colors["primary"])
            ],
            selectforeground=[
                ("readonly", self.tema.colors["on_primary"])
            ],
        )

    def _actualizar_menus_ajustes(self) -> None:
        """Actualiza menús nativos de paleta y estilo tipográfico."""
        for atributo in ("_menu_paleta", "_menu_estilo"):
            menu = getattr(self, atributo, None)
            if menu is None:
                continue
            try:
                if not menu.winfo_exists():
                    setattr(self, atributo, None)
                    continue
                menu.configure(
                    bg=self.tema.colors["surface"],
                    fg=self.tema.colors["text"],
                    activebackground=self.tema.colors["primary"],
                    activeforeground=self.tema.colors["on_primary"],
                )
            except tk.TclError:
                setattr(self, atributo, None)

    def _ajustar_botones_compactos(self, event: tk.Event) -> None:
        """Reduce el texto de enviar y detener cuando la ventana es estrecha."""
        if event.widget is not self.root or not hasattr(self, "boton_enviar"):
            return
        self._modo_compacto = event.width < 1020
        self._actualizar_estado_botones()

    def mostrar_ajustes_modelos(self) -> None:
        """Abre los selectores de modelos instalados en Ollama."""
        if (
            self._dialogo_modelos is not None
            and self._dialogo_modelos.window.winfo_exists()
        ):
            self._dialogo_modelos.window.lift()
            self._dialogo_modelos.window.focus_force()
            return
        self._dialogo_modelos = ModelSettingsDialog(
            self.root,
            self.model_preferences,
            self._actualizar_preferencias_modelo,
            self._cerrar_ajustes_modelos,
        )

    def mostrar_ajustes_youtube(self) -> None:
        """Abre la ventana para guardar la clave de YouTube."""
        if (
            self._dialogo_youtube is not None
            and self._dialogo_youtube.window.winfo_exists()
        ):
            self._dialogo_youtube.window.lift()
            self._dialogo_youtube.window.focus_force()
            return
        if (
            self.save_youtube_api_key is None
            or self.youtube_api_key_is_configured is None
        ):
            self.mostrar_notificacion(
                "La configuración de YouTube no está disponible."
            )
            return
        self._dialogo_youtube = YouTubeSettingsDialog(
            self.root,
            self.save_youtube_api_key,
            self.youtube_api_key_is_configured,
            self._cerrar_ajustes_youtube,
            self.tema.colors,
            self.preferencias["font_family"],
            self.preferencias["font_scale"],
            self.preferencias["font_style"],
        )

    def solicitar_guia_youtube(self) -> None:
        """Pide abrir la guía de configuración desde el hilo de la interfaz."""
        self.cola.put(("guia_youtube", None))

    def _buscar_ultima_cancion_youtube(self) -> None:
        """Pide al módulo de música abrir resultados de la última canción."""
        if (
            self.youtube_api_key_is_configured is not None
            and not self.youtube_api_key_is_configured()
        ):
            self.mostrar_ajustes_youtube()
            self.mostrar_notificacion(YOUTUBE_API_KEY_GUIDE)
            return
        if self.open_youtube_search is None:
            self.mostrar_notificacion(
                "La búsqueda de YouTube no está disponible."
            )
            return
        try:
            message = self.open_youtube_search()
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.mostrar_notificacion(
                f"No pude abrir la búsqueda de YouTube: {error}"
            )
            return
        if message:
            self.mostrar_notificacion(message)

    def _actualizar_preferencias_modelo(
        self,
        preferences: ModelPreferences,
    ) -> None:
        self.model_preferences = preferences

    def _cerrar_ajustes_modelos(self) -> None:
        self._dialogo_modelos = None

    def _cerrar_ajustes_youtube(self) -> None:
        self._dialogo_youtube = None

    def _actualizar_textos_envio(self) -> None:
        """Adapta los botones principales al ancho disponible y al estado."""
        compacto = getattr(self, "_modo_compacto", False)
        self.boton_enviar.configure(
            text="…" if self.ocupado else ("↑" if compacto else "↑ Enviar")
        )
        self.boton_detener.configure(
            text="■" if compacto else "■ Detener"
        )

    def mostrar_ajustes(self) -> None:
        """Abre el panel para personalizar colores y tipografía."""
        if (
            self._ventana_ajustes is not None
            and self._ventana_ajustes.winfo_exists()
        ):
            self._ventana_ajustes.lift()
            self._ventana_ajustes.focus_force()
            return

        ventana = tk.Toplevel(self.root)
        self._ventana_ajustes = ventana
        ventana.title("Ajustes de interfaz · THANIA")
        ventana.geometry("680x740")
        ventana.minsize(540, 600)
        ventana.configure(bg=_COLORES["background"])
        ventana.transient(self.root)
        ventana.protocol("WM_DELETE_WINDOW", self._guardar_y_cerrar_ajustes)

        contenedor = tk.Frame(ventana, bg=_COLORES["background"])
        contenedor.pack(fill=tk.BOTH, expand=True, padx=22, pady=18)
        tk.Label(
            contenedor,
            text="Ajustes de interfaz",
            bg=_COLORES["background"],
            fg=_COLORES["text"],
            font=(_FUENTE, 18, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            contenedor,
            text="Personaliza la paleta y la tipografía de THANIA.",
            bg=_COLORES["background"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 9),
            anchor="w",
        ).pack(fill=tk.X, pady=(3, 14))

        bloque_fuentes = tk.Frame(
            contenedor,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        bloque_fuentes.pack(fill=tk.X, pady=(0, 12))

        fila_paleta = tk.Frame(bloque_fuentes, bg=_COLORES["surface"])
        fila_paleta.pack(fill=tk.X, padx=14, pady=(12, 6))
        tk.Label(
            fila_paleta,
            text="Paleta de colores",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 9, "bold"),
        ).pack(side=tk.LEFT)
        self._variable_paleta = tk.StringVar(
            value=self.preferencias["palette"]
        )
        self._selector_paleta = tk.Menubutton(
            fila_paleta,
            textvariable=self._variable_paleta,
            relief=tk.FLAT,
            padx=10,
            pady=5,
            bg=_COLORES["surface_alt"],
            fg=_COLORES["text"],
            activebackground=_COLORES["selected"],
            activeforeground=_COLORES["text"],
            cursor="hand2",
        )
        self._selector_paleta.pack(side=tk.RIGHT)
        self._menu_paleta = tk.Menu(self._selector_paleta, tearoff=False)
        self._selector_paleta.configure(menu=self._menu_paleta)
        for nombre in (*PALETTES, "Personalizada"):
            self._menu_paleta.add_command(
                label=nombre,
                command=lambda paleta=nombre: self._seleccionar_paleta(paleta),
            )

        fila_fuente = tk.Frame(bloque_fuentes, bg=_COLORES["surface"])
        fila_fuente.pack(fill=tk.X, padx=14, pady=6)
        tk.Label(
            fila_fuente,
            text="Familia tipográfica",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 9),
        ).pack(side=tk.LEFT)
        familias = sorted(set(tkfont.families(self.root)), key=str.casefold)
        if not familias:
            raise RuntimeError("Tk no devolvió familias tipográficas disponibles")
        familia_actual = self.preferencias["font_family"]
        familia_instalada = next(
            (
                familia
                for familia in familias
                if familia.casefold() == familia_actual.casefold()
            ),
            None,
        )
        if familia_instalada is None:
            familia_instalada = next(
                (
                    familia
                    for familia in familias
                    if familia.casefold() == _FUENTE.casefold()
                ),
                familias[0],
            )
            log_process(
                "interface.settings",
                f"La fuente '{familia_actual}' no está instalada; se usará "
                f"'{familia_instalada}'",
                status="WARN",
            )
            self.preferencias["font_family"] = familia_instalada
        self._selector_fuente = ttk.Combobox(
            fila_fuente,
            values=familias,
            state="readonly",
            width=30,
            style="Thania.TCombobox",
        )
        self._selector_fuente.set(familia_instalada)
        self._selector_fuente.pack(side=tk.RIGHT)
        self._selector_fuente.bind(
            "<<ComboboxSelected>>", self._cambiar_familia_fuente
        )

        fila_estilo = tk.Frame(bloque_fuentes, bg=_COLORES["surface"])
        fila_estilo.pack(fill=tk.X, padx=14, pady=6)
        tk.Label(
            fila_estilo,
            text="Estilo de letras y números",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 9),
        ).pack(side=tk.LEFT)
        self._variable_estilo = tk.StringVar(
            value=self.preferencias["font_style"]
        )
        self._selector_estilo = tk.Menubutton(
            fila_estilo,
            textvariable=self._variable_estilo,
            relief=tk.FLAT,
            padx=10,
            pady=5,
            bg=_COLORES["surface_alt"],
            fg=_COLORES["text"],
            activebackground=_COLORES["selected"],
            activeforeground=_COLORES["text"],
            cursor="hand2",
        )
        self._selector_estilo.pack(side=tk.RIGHT)
        self._menu_estilo = tk.Menu(self._selector_estilo, tearoff=False)
        self._selector_estilo.configure(menu=self._menu_estilo)
        for nombre in FONT_STYLES:
            self._menu_estilo.add_command(
                label=nombre,
                command=lambda estilo=nombre: self._seleccionar_estilo(estilo),
            )

        fila_escala = tk.Frame(bloque_fuentes, bg=_COLORES["surface"])
        fila_escala.pack(fill=tk.X, padx=14, pady=(7, 12))
        tk.Label(
            fila_escala,
            text="Tamaño general",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 9),
        ).pack(side=tk.LEFT)
        self._texto_escala = tk.Label(
            fila_escala,
            text=f"{round(self.preferencias['font_scale'] * 100)}%",
            bg=_COLORES["surface"],
            fg=_COLORES["secondary"],
            font=(_FUENTE, 9, "bold"),
        )
        self._texto_escala.pack(side=tk.RIGHT, padx=(8, 0))
        self._escala_fuente = tk.Scale(
            fila_escala,
            from_=70,
            to=160,
            resolution=5,
            orient=tk.HORIZONTAL,
            showvalue=False,
            length=220,
            command=self._cambiar_escala_fuente,
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            troughcolor=_COLORES["surface_alt"],
            activebackground=_COLORES["primary"],
            highlightthickness=0,
            relief=tk.FLAT,
        )
        self._escala_fuente.set(
            round(self.preferencias["font_scale"] * 100)
        )
        self._escala_fuente.pack(side=tk.RIGHT)

        vista_previa = tk.Frame(
            contenedor,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        vista_previa.pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            vista_previa,
            text="Vista previa de texto y datos",
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 8),
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 2))
        muestra_previa = tk.Frame(vista_previa, bg=_COLORES["surface"])
        muestra_previa.pack(fill=tk.X, padx=12, pady=(0, 8))
        tk.Label(
            muestra_previa,
            text="THANIA  ·  Este es el texto principal",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 11, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            muestra_previa,
            text="1234567890  100%",
            bg=_COLORES["surface"],
            fg=_COLORES["numbers"],
            font=(_FUENTE, 10, "bold"),
        ).pack(side=tk.RIGHT)

        bloque_musica = tk.Frame(
            contenedor,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        bloque_musica.pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            bloque_musica,
            text="Música",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 2))
        tk.Label(
            bloque_musica,
            text="Configura la clave que habilita las búsquedas de YouTube.",
            bg=_COLORES["surface"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 8),
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(0, 6))
        acciones_musica = tk.Frame(bloque_musica, bg=_COLORES["surface"])
        acciones_musica.pack(fill=tk.X, padx=12, pady=(0, 9))
        self._crear_boton(
            acciones_musica,
            "Configurar YouTube",
            self.mostrar_ajustes_youtube,
            bg=_COLORES["surface_alt"],
            fg=_COLORES["text"],
            active_bg=_COLORES["selected"],
            font=(_FUENTE, 9),
            padx=10,
            pady=6,
        ).pack(fill=tk.X)

        tk.Label(
            contenedor,
            text="Colores personalizables",
            bg=_COLORES["background"],
            fg=_COLORES["text"],
            font=(_FUENTE, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        marco_colores = tk.Frame(
            contenedor,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        marco_colores.pack(fill=tk.BOTH, expand=True)
        opciones_texto = tk.Frame(marco_colores, bg=_COLORES["surface"])
        opciones_texto.pack(fill=tk.X, padx=12, pady=(8, 3))
        tk.Label(
            opciones_texto,
            text="Texto",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 3))
        self._variable_numeros_igual = tk.BooleanVar(
            value=self.preferencias["numbers_same_as_primary"]
        )
        self._check_numeros_igual = tk.Checkbutton(
            opciones_texto,
            text="Números y datos: igual que Texto principal",
            variable=self._variable_numeros_igual,
            command=self._cambiar_numeros_igual,
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            activebackground=_COLORES["surface"],
            activeforeground=_COLORES["text"],
            selectcolor=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
        )
        self._check_numeros_igual.pack(fill=tk.X)
        self._variable_on_acento_auto = tk.BooleanVar(
            value=self.preferencias["on_primary_auto"]
        )
        self._check_on_acento_auto = tk.Checkbutton(
            opciones_texto,
            text="Texto sobre acento: contraste automático",
            variable=self._variable_on_acento_auto,
            command=self._cambiar_texto_acento_automatico,
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            activebackground=_COLORES["surface"],
            activeforeground=_COLORES["text"],
            selectcolor=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
        )
        self._check_on_acento_auto.pack(fill=tk.X)

        canvas = tk.Canvas(
            marco_colores,
            bg=_COLORES["surface"],
            highlightthickness=0,
            borderwidth=0,
        )
        barra = tk.Scrollbar(
            marco_colores,
            orient=tk.VERTICAL,
            command=canvas.yview,
            bg=_COLORES["surface"],
            troughcolor=_COLORES["surface"],
            activebackground=_COLORES["scrollbar"],
        )
        filas_colores = tk.Frame(canvas, bg=_COLORES["surface"])
        ventana_filas = canvas.create_window(
            (0, 0), window=filas_colores, anchor="nw"
        )
        filas_colores.bind(
            "<Configure>",
            lambda event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(
                ventana_filas, width=event.width
            ),
        )
        canvas.configure(yscrollcommand=barra.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        barra.pack(side=tk.RIGHT, fill=tk.Y)

        self._muestras_color = {}
        self._botones_color = {}
        self._etiquetas_hex = {}
        self._etiquetas_contraste = {}
        self._botones_correccion = {}
        for clave, etiqueta in COLOR_LABELS.items():
            fila = tk.Frame(filas_colores, bg=_COLORES["surface"])
            fila.pack(fill=tk.X, padx=12, pady=4)
            tk.Label(
                fila,
                text=etiqueta,
                bg=_COLORES["surface"],
                fg=_COLORES["text"],
                font=(_FUENTE, 9),
                anchor="w",
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)
            if clave in ("text", "muted", "numbers", "on_primary"):
                etiqueta_contraste = tk.Label(
                    fila,
                    text="",
                    bg=_COLORES["surface"],
                    fg=_COLORES["numbers"],
                    font=(_FUENTE, 8),
                    width=9,
                )
                etiqueta_contraste.pack(side=tk.RIGHT, padx=(4, 2))
                self._etiquetas_contraste[clave] = etiqueta_contraste
                boton_corregir = self._crear_boton(
                    fila,
                    "Corregir automáticamente",
                    lambda color=clave: self._corregir_contraste(color),
                    bg=_COLORES["surface_alt"],
                    fg=_COLORES["text"],
                    active_bg=_COLORES["selected"],
                    font=(_FUENTE, 8),
                    padx=5,
                    pady=3,
                )
                self._botones_correccion[clave] = boton_corregir

            hexadecimal = tk.Label(
                fila,
                text=self.tema.colors[clave],
                bg=_COLORES["surface"],
                fg=_COLORES["numbers"],
                font=(_FUENTE, 8),
                width=9,
            )
            hexadecimal.pack(side=tk.RIGHT, padx=(5, 2))
            self._etiquetas_hex[clave] = hexadecimal
            muestra = tk.Frame(
                fila,
                bg=self.tema.colors[clave],
                width=34,
                height=20,
                highlightbackground=_COLORES["border"],
                highlightthickness=1,
            )
            muestra.pack(side=tk.RIGHT, padx=(8, 4))
            muestra.pack_propagate(False)
            self._muestras_color[clave] = muestra
            boton_color = self._crear_boton(
                fila,
                "Elegir",
                lambda color=clave: self._elegir_color(color),
                bg=_COLORES["surface_alt"],
                fg=_COLORES["text"],
                active_bg=_COLORES["selected"],
                font=(_FUENTE, 8),
                padx=8,
                pady=4,
            )
            boton_color.pack(side=tk.RIGHT)
            self._botones_color[clave] = boton_color
            boton_restaurar = self._crear_boton(
                fila,
                "↺",
                lambda color=clave: self._restablecer_color(color),
                bg=_COLORES["surface"],
                fg=_COLORES["muted"],
                active_bg=_COLORES["surface_alt"],
                font=(_FUENTE, 9),
                width=2,
                padx=2,
                pady=3,
            )
            boton_restaurar.pack(side=tk.RIGHT, padx=(3, 0))

        acciones = tk.Frame(contenedor, bg=_COLORES["background"])
        acciones.pack(fill=tk.X, pady=(12, 0))
        self._crear_boton(
            acciones,
            "Restablecer",
            self._restablecer_ajustes,
            bg=_COLORES["surface"],
            fg=_COLORES["secondary"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            padx=10,
            pady=7,
        ).pack(side=tk.LEFT)
        self._crear_boton(
            acciones,
            "Listo",
            self._guardar_y_cerrar_ajustes,
            bg=_COLORES["primary"],
            fg=_COLORES["on_primary"],
            active_bg=_COLORES["primary_dark"],
            font=(_FUENTE, 9, "bold"),
            padx=14,
            pady=7,
        ).pack(side=tk.RIGHT)

        self._registrar_arbol_tema(ventana)
        for muestra in self._muestras_color.values():
            estilos_muestra = self._estilos_color.get(muestra)
            if estilos_muestra is not None:
                estilos_muestra.pop("bg", None)
        self.apply_theme()
        self._actualizar_muestras_color()
        ventana.after_idle(ventana.lift)
        ventana.after_idle(ventana.focus_force)

    def _seleccionar_paleta(self, nombre: str) -> None:
        """Cambia a una paleta predefinida o conserva la paleta personalizada."""
        self.preferencias["palette"] = nombre
        if nombre in PALETTES:
            self.preferencias["colors"] = dict(PALETTES[nombre])
            self.preferencias["numbers_same_as_primary"] = True
            self.preferencias["on_primary_auto"] = True
        if hasattr(self, "_variable_paleta"):
            self._variable_paleta.set(nombre)
        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _cambiar_numeros_igual(self) -> None:
        """Vincula o separa números y datos del texto principal."""
        if self._variable_numeros_igual is None:
            return
        self.preferencias["numbers_same_as_primary"] = bool(
            self._variable_numeros_igual.get()
        )
        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _cambiar_texto_acento_automatico(self) -> None:
        """Alterna el contraste automático del texto sobre el acento."""
        if self._variable_on_acento_auto is None:
            return
        self.preferencias["on_primary_auto"] = bool(
            self._variable_on_acento_auto.get()
        )
        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _seleccionar_estilo(self, estilo: str) -> None:
        """Aplica estilo normal, cursivo o negrita."""
        self.preferencias["font_style"] = estilo
        self._variable_estilo.set(estilo)
        self._aplicar_fuentes()
        self._programar_guardado()

    def _cambiar_familia_fuente(self, event: tk.Event | None = None) -> None:
        """Aplica la familia elegida en el selector de fuentes."""
        if self._selector_fuente is None:
            return
        self.preferencias["font_family"] = self._selector_fuente.get()
        self._aplicar_fuentes()
        self._programar_guardado()

    def _cambiar_escala_fuente(self, valor: str) -> None:
        """Aplica el tamaño elegido mientras el usuario ajusta el control."""
        porcentaje = int(float(valor))
        self.preferencias["font_scale"] = porcentaje / 100
        if self._texto_escala is not None:
            self._texto_escala.configure(text=f"{porcentaje}%")
        self._aplicar_fuentes()
        self._programar_guardado()

    def _elegir_color(self, clave: str) -> None:
        """Abre el selector nativo y aplica el nuevo color elegido."""
        if self._ventana_ajustes is None:
            return
        if clave == "numbers" and self.preferencias["numbers_same_as_primary"]:
            return
        if clave == "on_primary" and self.preferencias["on_primary_auto"]:
            return
        _, hexadecimal = colorchooser.askcolor(
            color=self.tema.colors[clave],
            parent=self._ventana_ajustes,
            title=f"Elegir color: {COLOR_LABELS[clave]}",
        )
        if hexadecimal is None:
            return
        self.preferencias["palette"] = "Personalizada"
        self.preferencias["colors"][clave] = hexadecimal.upper()
        self._variable_paleta.set("Personalizada")
        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _actualizar_muestras_color(self) -> None:
        """Refleja la paleta actual en los cuadros de vista previa."""
        for clave, muestra in self._muestras_color.items():
            if muestra.winfo_exists():
                muestra.configure(bg=self.tema.colors[clave])
            hexadecimal = self._etiquetas_hex.get(clave)
            if hexadecimal is not None and hexadecimal.winfo_exists():
                hexadecimal.configure(text=self.tema.colors[clave])
        self._actualizar_controles_texto()
        self._actualizar_contrastes()

    def _actualizar_controles_texto(self) -> None:
        """Sincroniza modos y disponibilidad de los controles de texto."""
        if self._variable_numeros_igual is not None:
            self._variable_numeros_igual.set(
                self.preferencias["numbers_same_as_primary"]
            )
        if self._variable_on_acento_auto is not None:
            self._variable_on_acento_auto.set(
                self.preferencias["on_primary_auto"]
            )
        boton_numeros = self._botones_color.get("numbers")
        if boton_numeros is not None:
            boton_numeros.configure(
                state=(
                    tk.DISABLED
                    if self.preferencias["numbers_same_as_primary"]
                    else tk.NORMAL
                )
            )
        boton_acento = self._botones_color.get("on_primary")
        if boton_acento is not None:
            boton_acento.configure(
                state=(
                    tk.DISABLED
                    if self.preferencias["on_primary_auto"]
                    else tk.NORMAL
                )
            )

    def _actualizar_contrastes(self) -> None:
        """Muestra el ratio WCAG y habilita la corrección automática."""
        for clave, etiqueta in self._etiquetas_contraste.items():
            ratio, minimo = contrast_feedback(clave, self.tema.colors)
            bajo = ratio < minimo
            etiqueta.configure(
                text=f"{'⚠ ' if bajo else ''}{ratio:.1f}:1",
                fg=(
                    self.tema.colors["error"]
                    if bajo
                    else self.tema.colors["numbers"]
                ),
            )
            boton = self._botones_correccion[clave]
            if bajo:
                boton.pack(side=tk.RIGHT, padx=(2, 4))
            else:
                boton.pack_forget()

    def _corregir_contraste(self, clave: str) -> None:
        """Ajusta el texto del token hasta cumplir el mínimo WCAG."""
        if clave == "numbers":
            self.preferencias["numbers_same_as_primary"] = False
        if clave == "on_primary":
            self.preferencias["on_primary_auto"] = False

        for _ in range(5):
            self.tema = Theme(self.preferencias)
            ratio, minimo, fondo = contrast_details(clave, self.tema.colors)
            if ratio >= minimo:
                break
            self.preferencias["colors"][clave] = correct_contrast_color(
                self.tema.colors[clave],
                self.tema.colors[fondo],
                minimo,
            )

        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _restablecer_color(self, clave: str) -> None:
        """Restaura un solo token al valor de su paleta actual."""
        paleta = PALETTES.get(
            self.preferencias["palette"],
            DEFAULT_COLORS,
        )
        self.preferencias["colors"][clave] = paleta[clave]
        if clave == "numbers":
            self.preferencias["numbers_same_as_primary"] = True
        if clave == "on_primary":
            self.preferencias["on_primary_auto"] = True
        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _restablecer_ajustes(self) -> None:
        """Restaura la paleta, tipografía y escala originales."""
        self.preferencias = default_settings()
        if self._variable_paleta is not None:
            self._variable_paleta.set(self.preferencias["palette"])
            self._variable_estilo.set(self.preferencias["font_style"])
            self._variable_numeros_igual.set(
                self.preferencias["numbers_same_as_primary"]
            )
            self._variable_on_acento_auto.set(
                self.preferencias["on_primary_auto"]
            )
        if self._selector_fuente is not None:
            self._selector_fuente.set(self.preferencias["font_family"])
        if self._escala_fuente is not None:
            self._escala_fuente.set(100)
        if self._texto_escala is not None:
            self._texto_escala.configure(text="100%")
        self.apply_theme()
        self._actualizar_muestras_color()
        self._programar_guardado()

    def _programar_guardado(self) -> None:
        """Guarda cambios tras una breve pausa para evitar escrituras repetidas."""
        pendiente = getattr(self, "_guardado_pendiente", None)
        if pendiente is not None:
            self.root.after_cancel(pendiente)
        self._guardado_pendiente = self.root.after(
            400, self._guardar_preferencias
        )

    def _guardar_preferencias(self) -> bool:
        """Persiste los ajustes y muestra los errores de almacenamiento."""
        self._guardado_pendiente = None
        try:
            save_settings(self.preferencias)
        except OSError as error:
            log_process(
                "interface.settings",
                f"No se pudieron guardar los ajustes: {error}",
                status="ERROR",
            )
            messagebox.showerror(
                "No se pudieron guardar los ajustes",
                f"Verifica los permisos de la carpeta de configuración.\n\n{error}",
                parent=self._ventana_ajustes or self.root,
            )
            return False
        log_process(
            "interface.settings",
            "Preferencias de interfaz guardadas",
            status="OK",
        )
        return True

    def _guardar_y_cerrar_ajustes(self) -> None:
        """Guarda los cambios y cierra el panel si el guardado fue exitoso."""
        pendiente = getattr(self, "_guardado_pendiente", None)
        if pendiente is not None:
            self.root.after_cancel(pendiente)
            self._guardado_pendiente = None
        if not self._guardar_preferencias():
            return
        if (
            self._ventana_ajustes is not None
            and self._ventana_ajustes.winfo_exists()
        ):
            self._ventana_ajustes.destroy()
        self._limpiar_referencias_ajustes()

    def _limpiar_referencias_ajustes(self) -> None:
        """Libera referencias Python a widgets destruidos del panel."""
        self._ventana_ajustes = None
        self._menu_paleta = None
        self._menu_estilo = None
        self._selector_paleta = None
        self._selector_estilo = None
        self._selector_fuente = None
        self._escala_fuente = None
        self._texto_escala = None
        self._variable_paleta = None
        self._variable_estilo = None
        self._muestras_color.clear()
        self._botones_color.clear()
        self._etiquetas_hex.clear()
        self._etiquetas_contraste.clear()
        self._botones_correccion.clear()
        self._check_numeros_igual = None
        self._check_on_acento_auto = None
        self._variable_numeros_igual = None
        self._variable_on_acento_auto = None

    def _agregar_mensaje(self, rol: str, texto: str) -> tk.Label:
        """Añade una fila de mensaje y la registra para compartirla después.

        Args:
            rol: ``user``, ``assistant`` o ``error``.
            texto: Contenido visible del mensaje.

        Returns:
            Etiqueta que muestra el texto y puede actualizarse durante streaming.
        """
        fila = tk.Frame(
            self.contenedor_mensajes, bg=_COLORES["background"]
        )
        fila.pack(fill=tk.X, padx=48, pady=(14, 5))
        ancho_canvas = self.canvas.winfo_width()
        if ancho_canvas < 100:
            ancho_canvas = 930
        ancho_fila = max(1, ancho_canvas - 96)
        ancho = self._ancho_mensaje_disponible(rol, ancho_canvas)

        if rol == "user":
            burbuja = tk.Label(
                fila,
                text=texto,
                justify=tk.LEFT,
                anchor="w",
                wraplength=min(580, ancho),
                bg=_COLORES["surface_alt"],
                fg=_COLORES["text"],
                font=(_FUENTE, 10),
                padx=15,
                pady=11,
            )
            burbuja.pack(side=tk.RIGHT, padx=(ancho_fila // 4, 0))
        else:
            contenido = tk.Frame(fila, bg=_COLORES["background"])
            contenido.pack(side=tk.LEFT, fill=tk.X, expand=True)

            if rol == "error":
                color_insignia = _COLORES["error"]
                etiqueta = "Aviso"
                color_texto = _COLORES["error"]
                tk.Label(
                    contenido,
                    text="!",
                    bg=color_insignia,
                    fg=_COLORES["on_error"],
                    font=(_FUENTE, 9, "bold"),
                    width=2,
                    height=1,
                ).pack(side=tk.LEFT, anchor="n", padx=(0, 10))
            else:
                color_insignia = _COLORES["primary"]
                etiqueta = "THANIA"
                color_texto = _COLORES["text"]
                tk.Label(
                    contenido,
                    image=self._avatar_mensaje,
                    bg=_COLORES["background"],
                    borderwidth=0,
                    highlightthickness=0,
                ).pack(side=tk.LEFT, anchor="n", padx=(0, 10))
            cuerpo = tk.Frame(contenido, bg=_COLORES["background"])
            cuerpo.pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(
                cuerpo,
                text=etiqueta,
                bg=_COLORES["background"],
                fg=_COLORES["primary"] if rol != "error" else color_insignia,
                font=(_FUENTE, 8, "bold"),
                anchor="w",
            ).pack(fill=tk.X, pady=(0, 4))
            burbuja = tk.Label(
                cuerpo,
                text=texto,
                justify=tk.LEFT,
                anchor="w",
                wraplength=ancho,
                bg=_COLORES["background"],
                fg=color_texto,
                font=(_FUENTE, 10),
            )
            burbuja.pack(fill=tk.X, anchor="w")

        self._mensajes_visuales.append((rol, burbuja))
        if rol in ("user", "assistant"):
            self._mensajes.append({"role": rol, "content": texto})
        self._registrar_arbol_tema(fila)
        self.apply_theme()
        self._desplazar_al_final()
        return burbuja

    def _desplazar_al_final(self) -> None:
        """Desplaza el historial para mostrar el mensaje más reciente."""
        self.root.after_idle(
            lambda: self.canvas.yview_moveto(1.0)
        )

    def _actualizar_region_desplazamiento(self, event: tk.Event) -> None:
        """Actualiza el área desplazable cuando cambian los mensajes."""
        if event.widget is not self.contenedor_mensajes:
            return
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _ajustar_ancho_mensajes(self, event: tk.Event) -> None:
        """Mantiene el contenedor de mensajes al ancho visible del canvas."""
        self.canvas.itemconfigure(self._ventana_mensajes, width=event.width)
        ancho_canvas = max(1, event.width)
        ancho_fila = max(1, ancho_canvas - 96)
        for rol, burbuja in self._mensajes_visuales:
            burbuja.configure(
                wraplength=self._ancho_mensaje_disponible(
                    rol, ancho_canvas
                )
            )
            if rol == "user":
                burbuja.pack_configure(padx=(ancho_fila // 4, 0))

    @staticmethod
    def _ancho_mensaje_disponible(rol: str, ancho_canvas: int) -> int:
        """Calcula el ancho máximo de texto según el espacio del chat."""
        ancho_fila = max(1, ancho_canvas - 96)
        if rol == "user":
            return min(580, ancho_fila)
        espacio_insignia = 74 if rol == "assistant" else 0
        return min(780, max(1, ancho_fila - espacio_insignia))

    def _rueda_del_ratón(self, event: tk.Event) -> None:
        """Desplaza el historial con la rueda del ratón en Windows."""
        if self.canvas.winfo_exists():
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _quitar_placeholder(self, event: tk.Event) -> None:
        """Retira el texto de ayuda al enfocar el compositor."""
        if event.widget is not self.entrada:
            return
        if self._placeholder_activo:
            self.entrada.delete("1.0", tk.END)
            self.entrada.configure(fg=self.tema.colors["text"])
            self._placeholder_activo = False

    def _poner_placeholder(self, event: tk.Event | None) -> None:
        """Restaura el texto de ayuda si el compositor queda vacío."""
        if event is not None and event.widget is not self.entrada:
            return
        if not self.entrada.get("1.0", "end-1c").strip():
            self.entrada.delete("1.0", tk.END)
            self.entrada.insert("1.0", "Escribe un mensaje…")
            self.entrada.configure(fg=self.tema.colors["muted"])
            self._placeholder_activo = True

    def _al_presionar_enter(self, event: tk.Event) -> str | None:
        """Envía con Enter y conserva Shift+Enter para insertar saltos de línea."""
        if event.state & 0x0001:
            return None
        self.enviar()
        return "break"

    def enviar(self) -> None:
        """Valida el texto y procesa el mensaje en un hilo de trabajo."""
        if (
            self._cerrando
            or self._iniciando
            or self.ocupado
            or self._placeholder_activo
        ):
            return

        texto = self.entrada.get("1.0", "end-1c").strip()
        if not texto:
            return

        if self.iniciar_generacion is not None:
            self.iniciar_generacion()
        self.entrada.delete("1.0", tk.END)
        self._placeholder_activo = False
        self.entrada.configure(fg=self.tema.colors["text"])
        self.ocupado = True
        self._generacion_cancelada = False
        self._actualizar_estado_botones()
        self._agregar_mensaje("user", texto)
        self._texto_respuesta = ""
        self._etiqueta_respuesta = self._agregar_mensaje("assistant", "")
        self._actualizar_titulo_chat(texto)

        log_process("interface.chat_ui", f"Mensaje recibido; caracteres={len(texto)}", status="RUN")
        self._worker = threading.Thread(
            target=self._ejecutar,
            args=(texto,),
            daemon=True,
        )
        self._worker.start()

    def cerrar(self) -> None:
        """Cancela el trabajo activo y espera antes de destruir la ventana."""
        if self._cerrando:
            return
        pendiente = getattr(self, "_guardado_pendiente", None)
        if pendiente is not None:
            self.root.after_cancel(pendiente)
            self._guardado_pendiente = None
            self._guardar_preferencias()
        self._cerrando = True
        worker = self._worker
        if worker is not None and worker.is_alive():
            if not self._generacion_cancelada:
                self._generacion_cancelada = True
                if self.detener_generacion is not None:
                    try:
                        self.detener_generacion()
                    except Exception as error:
                        log_process(
                            "interface.chat_ui",
                            f"No se pudo solicitar la cancelación al cerrar: {error}",
                            status="ERROR",
                        )
            self.boton_enviar.configure(state=tk.DISABLED)
            self.boton_detener.configure(state=tk.DISABLED)
            self.root.after(50, self._esperar_cierre)
            return
        self.root.destroy()

    def _esperar_cierre(self) -> None:
        worker = self._worker
        if worker is not None and worker.is_alive():
            self.root.after(50, self._esperar_cierre)
        else:
            self.root.destroy()

    def _actualizar_titulo_chat(self, texto: str) -> None:
        """Resume el primer mensaje en el título del chat de la barra lateral."""
        if len(self._mensajes) == 2:
            resumen = " ".join(texto.split())
            if len(resumen) > 25:
                resumen = resumen[:22].rstrip() + "…"
            self.chat_actual.configure(text=f"●   {resumen}")

    def mostrar(self, fragmento: str) -> None:
        """Encola un fragmento de respuesta para actualizar la ventana."""
        if self._generacion_cancelada:
            return
        self.cola.put(("fragmento", fragmento))

    def completar_inicio(self, bienvenida: str) -> None:
        """Publica la bienvenida cuando los servicios terminan de iniciar."""
        if not self._cerrando:
            self.cola.put(("inicio_completado", bienvenida))

    def reportar_error_inicio(self, error: str) -> None:
        """Muestra un fallo de inicialización sin habilitar el chat."""
        if not self._cerrando:
            self.cola.put(("error_inicio", error))

    def mostrar_notificacion(self, mensaje: str) -> None:
        """Encola un estado asíncrono para mostrarlo aparte de la respuesta."""
        self.cola.put(("notificacion", mensaje))

    def detener(self) -> None:
        """Cancela inmediatamente la respuesta activa."""
        if not self.ocupado:
            return

        self._generacion_cancelada = True
        self._actualizar_estado_botones()
        self.cola.put(("cancelando", None))
        if self.detener_generacion is not None:
            try:
                self.detener_generacion()
            except Exception as error:
                self.cola.put(("cancel_error", str(error)))

    def _ejecutar(self, texto: str) -> None:
        """Invoca el callback de conversación desde el hilo de trabajo."""
        log_process("interface.chat_ui", "Hilo de respuesta iniciado", status="RUN")
        try:
            self.al_enviar(texto, self.mostrar)
        except Exception as error:
            if self._generacion_cancelada:
                log_process(
                    "interface.chat_ui",
                    "La operación cancelada terminó con un error durante el cierre",
                    status="WARN",
                )
            else:
                log_process(
                    "interface.chat_ui",
                    f"Error durante la respuesta: {type(error).__name__}: {error}",
                    status="ERROR",
                )
                self.cola.put(("error", str(error)))
        else:
            log_process("interface.chat_ui", "Hilo de respuesta finalizado", status="OK")
        self.cola.put(("fin", None))

    def iniciar_nueva_conversacion(self) -> None:
        """Solicita un contexto nuevo sin bloquear la ventana."""
        if (
            self._cerrando
            or self._iniciando
            or self.ocupado
            or self.nueva_conversacion is None
        ):
            return

        if self.iniciar_generacion is not None:
            self.iniciar_generacion()
        self.ocupado = True
        self._generacion_cancelada = False
        self._actualizar_estado_botones()
        log_process("interface.chat_ui", "Solicitando una conversación nueva", status="RUN")
        self._worker = threading.Thread(
            target=self._crear_nueva_conversacion,
            daemon=True,
        )
        self._worker.start()

    def _crear_nueva_conversacion(self) -> None:
        """Obtiene el saludo inicial de la nueva conversación."""
        try:
            bienvenida = self.nueva_conversacion()
            if not isinstance(bienvenida, str):
                raise TypeError("La nueva conversación debe devolver texto")
        except Exception as error:
            if self._generacion_cancelada:
                log_process(
                    "interface.chat_ui",
                    "La conversación nueva terminó durante la cancelación",
                    status="WARN",
                )
                self.cola.put(("fin", None))
            else:
                log_process(
                    "interface.chat_ui",
                    f"No se pudo crear una conversación: {type(error).__name__}: {error}",
                    status="ERROR",
                )
                self.cola.put(("error_nuevo_chat", str(error)))
        else:
            if self._generacion_cancelada:
                self.cola.put(("fin", None))
            else:
                self.cola.put(("nuevo_chat", bienvenida))

    def _actualizar_estado_botones(self) -> None:
        """Refleja en los controles si hay una operación activa."""
        if not hasattr(self, "boton_enviar"):
            return
        self._actualizar_textos_envio()
        if self._cerrando:
            self.boton_enviar.configure(state=tk.DISABLED)
            self.boton_detener.configure(state=tk.DISABLED)
            if self.nueva_conversacion is not None:
                self.boton_nuevo.configure(state=tk.DISABLED)
            return
        colores = self.tema.colors
        enviar_habilitado = not self.ocupado and not self._iniciando
        color_envio = (
            colores["primary"] if enviar_habilitado else colores["surface_alt"]
        )
        self.boton_enviar.configure(
            state=tk.NORMAL if enviar_habilitado else tk.DISABLED,
            bg=color_envio,
            fg=(
                colores["on_primary"]
                if enviar_habilitado
                else colores["muted"]
            ),
            activebackground=(
                colores["primary_dark"]
                if enviar_habilitado
                else colores["surface_alt"]
            ),
            activeforeground=colores["on_primary"],
            disabledforeground=colores["muted"],
        )
        self.boton_enviar._thania_idle_bg = color_envio
        detener_habilitado = self.ocupado and not self._generacion_cancelada
        self.boton_detener.configure(
            state=tk.NORMAL if detener_habilitado else tk.DISABLED,
            bg=(
                colores["error"]
                if detener_habilitado
                else colores["surface_alt"]
            ),
            fg=(
                colores["on_error"]
                if detener_habilitado
                else colores["muted"]
            ),
            activebackground=(
                colores["error_dark"]
                if detener_habilitado
                else colores["surface_alt"]
            ),
            activeforeground=colores["on_error"],
            disabledforeground=colores["muted"],
        )
        self.boton_detener._thania_idle_bg = (
            colores["error"] if detener_habilitado else colores["surface_alt"]
        )
        estado = (
            tk.DISABLED
            if self.ocupado or self._iniciando
            else tk.NORMAL
        )
        if self.nueva_conversacion is not None:
            self.boton_nuevo.configure(state=estado)

    def compartir_conversacion(self) -> None:
        """Copia el texto de la conversación actual al portapapeles."""
        lineas = []
        for mensaje in self._mensajes:
            autor = "Tú" if mensaje["role"] == "user" else "THANIA"
            lineas.append(f"{autor}: {mensaje['content']}")

        if not lineas:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append("\n\n".join(lineas))
        log_process("interface.chat_ui", "Conversación copiada al portapapeles", status="OK")

    def revisar_cola(self) -> None:
        """Procesa fragmentos y resultados pendientes del hilo de trabajo."""
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "fragmento":
                    if self._generacion_cancelada:
                        continue
                    self._texto_respuesta += str(dato)
                    if self._etiqueta_respuesta is not None:
                        self._etiqueta_respuesta.configure(
                            text=self._texto_respuesta
                        )
                    if self._mensajes and self._mensajes[-1]["role"] == "assistant":
                        self._mensajes[-1]["content"] = self._texto_respuesta
                    self._desplazar_al_final()
                elif tipo == "error":
                    if not self._generacion_cancelada:
                        self._agregar_mensaje("error", str(dato))
                elif tipo == "fin":
                    if self._generacion_cancelada:
                        texto_actual = self._texto_respuesta.rstrip()
                        self._texto_respuesta = (
                            texto_actual + "\n\n■ Operación detenida."
                            if texto_actual
                            else "■ Operación detenida."
                        )
                        if self._etiqueta_respuesta is not None:
                            self._etiqueta_respuesta.configure(
                                text=self._texto_respuesta
                            )
                        if self._mensajes and self._mensajes[-1]["role"] == "assistant":
                            self._mensajes[-1]["content"] = self._texto_respuesta
                    self.ocupado = False
                    self._actualizar_estado_botones()
                    self.entrada.focus_set()
                    self._mostrar_notificaciones_pendientes()
                elif tipo == "notificacion":
                    if self.ocupado:
                        self._notificaciones_pendientes.append(str(dato))
                    else:
                        self._agregar_mensaje("assistant", str(dato))
                elif tipo == "guia_youtube":
                    self.mostrar_ajustes_youtube()
                elif tipo == "inicio_completado":
                    self._iniciando = False
                    self.entrada.configure(state=tk.NORMAL)
                    self._reiniciar_vista(str(dato))
                elif tipo == "error_inicio":
                    self._reiniciar_vista(
                        f"No se pudo iniciar THANIA:\n{dato}"
                    )
                elif tipo == "cancelando":
                    if not self.ocupado:
                        continue
                    if self._etiqueta_respuesta is not None:
                        texto_actual = self._texto_respuesta.rstrip()
                        texto_pendiente = (
                            texto_actual + "\n\n■ Deteniendo operación..."
                            if texto_actual
                            else "■ Deteniendo operación..."
                        )
                        self._etiqueta_respuesta.configure(text=texto_pendiente)
                    self.boton_detener.configure(state=tk.DISABLED)
                elif tipo == "cancel_error":
                    self._agregar_mensaje("error", str(dato))
                elif tipo == "nuevo_chat":
                    self._reiniciar_vista(str(dato))
                elif tipo == "error_nuevo_chat":
                    self._agregar_mensaje("error", str(dato))
                    self.ocupado = False
                    self._actualizar_estado_botones()
        except queue.Empty:
            pass

        self.root.after(40, self.revisar_cola)

    def _mostrar_notificaciones_pendientes(self) -> None:
        """Publica estados recibidos antes de terminar la respuesta actual."""
        for mensaje in self._notificaciones_pendientes:
            self._agregar_mensaje("assistant", mensaje)
        self._notificaciones_pendientes.clear()

    def _reiniciar_vista(self, bienvenida: str) -> None:
        """Reemplaza la conversación visible tras un reinicio exitoso."""
        for widget in self.contenedor_mensajes.winfo_children():
            widget.destroy()
        self._mensajes.clear()
        self._mensajes_visuales.clear()
        self._notificaciones_pendientes.clear()
        self._etiqueta_respuesta = None
        self._texto_respuesta = ""
        self.chat_actual.configure(text="●   Nueva conversación")
        self._agregar_mensaje("assistant", bienvenida)
        self.ocupado = False
        self._actualizar_estado_botones()
        if not self._iniciando:
            self.entrada.focus_set()
