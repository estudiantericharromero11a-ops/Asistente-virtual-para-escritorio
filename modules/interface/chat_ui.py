"""Interfaz gráfica de THANIA, desacoplada del modelo y del Core."""

from __future__ import annotations

import queue
import re
import threading
import tkinter as tk
import unicodedata
from collections.abc import Callable, Mapping
from difflib import SequenceMatcher
from pathlib import Path
from tkinter import colorchooser, font as tkfont, messagebox, ttk
from typing import TYPE_CHECKING

from core.process_log import log_process
from modules.interface.settings import (
    default_settings,
    load_settings,
    save_settings,
)
from modules.interface.window_geometry import WindowGeometryManager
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
from modules.model_settings import (
    ModelPreferences,
    load_model_preferences,
    update_model_preferences,
)

if TYPE_CHECKING:
    from modules.interface.model_settings_dialog import ModelSettingsDialog
    from modules.interface.music_player_dialog import MusicPlayerDialog
    from modules.interface.music_settings_dialog import MusicSettingsDialog

_COLORES = DEFAULT_COLORS

_FUENTE = "Segoe UI"
_ETIQUETAS_ESCALA_ESQUINAS = (
    "Cuadrado",
    "Redondeo pequeño",
    "Redondeo estándar",
)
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


def _accion_visibilidad_reproductor(texto: str) -> str | None:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    normalizado = "".join(
        caracter
        for caracter in descompuesto
        if not unicodedata.combining(caracter)
    )
    palabras = re.findall(r"[a-z0-9]+", normalizado)
    if not 2 <= len(palabras) <= 5:
        return None

    abrir = {"abre", "abrir", "muestra", "mostrar", "ensename"}
    cerrar = {"cierra", "cerrar", "oculta", "ocultar", "esconde", "esconder"}
    verbo = palabras[0]
    if _coincide_orden(verbo, abrir):
        accion = "show"
    elif _coincide_orden(verbo, cerrar):
        accion = "hide"
    else:
        accion = None
    if accion is None:
        return None

    indice = 1
    if indice < len(palabras) and palabras[indice] == "el":
        indice += 1
    if indice >= len(palabras) or not _coincide_orden(
        palabras[indice],
        {"reproductor"},
    ):
        return None
    indice += 1
    resto = palabras[indice:]
    if not resto or resto == ["musica"]:
        return accion
    if len(resto) == 2 and resto[0] == "de" and _coincide_orden(
        resto[1],
        {"musica"},
    ):
        return accion
    return None


def _coincide_orden(palabra: str, opciones: set[str]) -> bool:
    return palabra in opciones or (
        len(palabra) >= 4
        and any(
            SequenceMatcher(None, palabra, opcion).ratio() >= 0.8
            for opcion in opciones
        )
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
        nueva_conversacion: Callable[[], Mapping[str, object]] | None = None,
        detener_generacion: Callable[[], object] | None = None,
        iniciar_generacion: Callable[[], object] | None = None,
        model_preferences: ModelPreferences | None = None,
        inicializando: bool = False,
        music_state_provider: Callable[[], Mapping[str, object]] | None = None,
        music_volume_setter: Callable[[int], object] | None = None,
        music_seek_setter: Callable[[float], object] | None = None,
        music_settings_provider: Callable[[], Mapping[str, object]] | None = None,
        music_settings_setter: (
            Callable[[Mapping[str, object]], Mapping[str, object]] | None
        ) = None,
        music_library_provider: (
            Callable[[str | None], Mapping[str, object]] | None
        ) = None,
        lista_conversaciones: Callable[[], list[dict[str, str]]] | None = None,
        abrir_conversacion: (
            Callable[[str], Mapping[str, object]] | None
        ) = None,
        borrar_conversacion: (
            Callable[[str], Mapping[str, object]] | None
        ) = None,
        enviar_comando_musica: (
            Callable[[str, Callable[[str], None]], object] | None
        ) = None,
        voice_settings_setter: (
            Callable[[Mapping[str, object]], object] | None
        ) = None,
        voice_test_provider: Callable[[], object] | None = None,
        voice_biometric_provider: Callable[[], object] | None = None,
        voice_biometric_setter: (
            Callable[[Mapping[str, object]], object] | None
        ) = None,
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
            inicializando: Deshabilita el chat mientras se preparan los servicios.
            music_state_provider: Consulta el estado del reproductor mediante
                la capa de aplicación.
            music_volume_setter: Cambia el volumen mediante el enrutador musical.
            music_seek_setter: Cambia la posición mediante el enrutador musical.
            music_library_provider: Consulta los elementos para la biblioteca
                musical del panel de ajustes.
            lista_conversaciones: Devuelve el historial local para la barra lateral.
            abrir_conversacion: Activa una conversación guardada por su ID.
            borrar_conversacion: Elimina una conversación y devuelve el chat activo.
            enviar_comando_musica: Envía órdenes de controles sin añadirlas al chat.

        Returns:
            None.
        """
        self.root = root
        self.al_enviar = al_enviar
        self.nueva_conversacion = nueva_conversacion
        self.lista_conversaciones = lista_conversaciones
        self.abrir_conversacion = abrir_conversacion
        self.borrar_conversacion = borrar_conversacion
        self.enviar_comando_musica = enviar_comando_musica
        self.voice_settings_setter = voice_settings_setter
        self.voice_test_provider = voice_test_provider
        self.voice_biometric_provider = voice_biometric_provider
        self.voice_biometric_setter = voice_biometric_setter
        self.detener_generacion = detener_generacion
        self.iniciar_generacion = iniciar_generacion
        self.music_state_provider = music_state_provider
        self.music_volume_setter = music_volume_setter
        self.music_seek_setter = music_seek_setter
        self.music_settings_provider = music_settings_provider
        self.music_settings_setter = music_settings_setter
        self.music_library_provider = music_library_provider
        self.model_preferences = model_preferences or load_model_preferences()
        self._active_chat_model = self.model_preferences.chat_model
        self._model_label: tk.Label | None = None
        self.cola: queue.Queue[tuple[str, object]] = queue.Queue()
        self.ocupado = False
        self._notificaciones_pendientes: list[str] = []
        self._music_activity_messages: list[str] = []
        self._mensajes: list[dict[str, str]] = []
        self._mensajes_visuales: list[tuple[str, tk.Label]] = []
        self._conversation_id: str | None = None
        self._conversation_ids: list[str] = []
        self._conversation_titles: list[str] = []
        self._texto_respuesta = ""
        self._etiqueta_respuesta: tk.Label | None = None
        self._rueda_pendiente = 0
        self._desplazamiento_pendiente: str | None = None
        self._rueda_ajustes_pendiente = 0
        self._placeholder_activo = True
        self._generacion_cancelada = False
        self._cerrando = False
        self._iniciando = inicializando
        self._worker: threading.Thread | None = None
        self.preferencias = load_settings()
        self._window_geometry_manager = WindowGeometryManager(
            self.preferencias,
            self._programar_guardado,
        )
        self.tema = Theme(self.preferencias)
        self._tema_aplicado = False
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
        self._dialogo_musica: MusicPlayerDialog | None = None
        self._dialogo_ajustes_musica: MusicSettingsDialog | None = None
        self._dialogo_ajustes_voz = None
        self._muestras_color: dict[str, tk.Frame] = {}
        self._selector_paleta: tk.Menubutton | None = None
        self._selector_fuente: ttk.Combobox | None = None
        self._selector_estilo: tk.Menubutton | None = None
        self._escala_fuente: tk.Scale | None = None
        self._escala_radio_musica: tk.Scale | None = None
        self._variable_reproductor_siempre_encima: tk.BooleanVar | None = None
        self._texto_escala: tk.Label | None = None
        self._variable_numeros_igual: tk.BooleanVar | None = None
        self._variable_on_acento_auto: tk.BooleanVar | None = None
        self._variable_scroll_usuario: tk.BooleanVar | None = None
        self._variable_scroll_thania: tk.BooleanVar | None = None
        self._canvas_colores: tk.Canvas | None = None
        self._barra_colores: tk.Scrollbar | None = None
        self._canvas_ajustes: tk.Canvas | None = None
        self._barra_ajustes: tk.Scrollbar | None = None
        self._paneles_ajustes: tk.Frame | None = None
        self._ventana_paneles_ajustes: int | None = None
        self._panel_ajustes_izquierdo: tk.Frame | None = None
        self._panel_ajustes_derecho: tk.Frame | None = None
        self._modo_apilado_ajustes: bool | None = None
        self._check_numeros_igual: tk.Checkbutton | None = None
        self._check_on_acento_auto: tk.Checkbutton | None = None
        self._botones_color: dict[str, tk.Button] = {}
        self._etiquetas_hex: dict[str, tk.Label] = {}
        self._etiquetas_contraste: dict[str, tk.Label] = {}
        self._botones_correccion: dict[str, tk.Button] = {}

        root.title(titulo)
        root.iconphoto(True, self._avatar)
        root.minsize(780, 560)
        root.configure(bg=_COLORES["background"])
        root.protocol("WM_DELETE_WINDOW", self.cerrar)
        root.bind("<Configure>", self._ajustar_botones_compactos)
        self._window_geometry_manager.attach(root, "main")

        self._crear_distribucion()
        self._crear_barra_lateral()
        self._refrescar_lista_conversaciones()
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
        self.boton_nuevo.pack(fill=tk.X, padx=14, pady=(0, 16))
        if self.nueva_conversacion is None:
            self.boton_nuevo.configure(state=tk.DISABLED)

        tk.Label(
            self.lateral,
            text="CONVERSACIONES",
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=19, pady=(0, 7))

        contenedor_chats = tk.Frame(
            self.lateral,
            bg=_COLORES["sidebar"],
        )
        contenedor_chats.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
        )
        self.lista_chats = tk.Listbox(
            contenedor_chats,
            height=8,
            activestyle="none",
            exportselection=False,
            relief=tk.FLAT,
            borderwidth=0,
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
            selectborderwidth=0,
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            selectbackground=_COLORES["primary"],
            selectforeground=_COLORES["on_primary"],
            font=(_FUENTE, 10),
        )
        barra_chats = tk.Scrollbar(
            contenedor_chats,
            orient=tk.VERTICAL,
            command=self.lista_chats.yview,
            width=10,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            bg=_COLORES["scrollbar"],
            troughcolor=_COLORES["sidebar"],
            activebackground=_COLORES["primary"],
        )
        self.lista_chats.configure(yscrollcommand=barra_chats.set)
        self.lista_chats.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        barra_chats.pack(side=tk.RIGHT, fill=tk.Y)
        self.lista_chats.bind(
            "<Double-Button-1>",
            self._abrir_conversacion_seleccionada,
        )
        self.lista_chats.bind(
            "<Return>",
            self._abrir_conversacion_seleccionada,
        )
        self.boton_eliminar_chat = self._crear_boton(
            self.lateral,
            "Eliminar chat seleccionado",
            self.eliminar_conversacion,
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 8),
            anchor="w",
            padx=10,
            pady=7,
        )
        self.boton_eliminar_chat.pack(fill=tk.X, padx=10, pady=(2, 8))
        if self.borrar_conversacion is None:
            self.boton_eliminar_chat.configure(state=tk.DISABLED)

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
            pady=6,
        )
        self.boton_modelos.pack(
            side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 0)
        )

        self.boton_ajustes_musica = self._crear_boton(
            self.lateral,
            "♫   Ajustes de música",
            self.mostrar_ajustes_musica,
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=6,
        )
        self.boton_ajustes_musica.pack(
            side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 0)
        )

        self.boton_ajustes_voz = self._crear_boton(
            self.lateral,
            "🎙   Ajustes de voz",
            self.mostrar_ajustes_voz,
            bg=_COLORES["sidebar"],
            fg=_COLORES["muted"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=6,
        )
        self.boton_ajustes_voz.pack(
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
            pady=6,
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
        self._model_label = modelo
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
        self.barra_desplazamiento = tk.Scrollbar(
            contenedor,
            orient=tk.VERTICAL,
            command=self.canvas.yview,
            width=16,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            bg=_COLORES["scrollbar"],
            troughcolor=_COLORES["background"],
            activebackground=_COLORES["primary"],
        )
        self.canvas.configure(yscrollcommand=self.barra_desplazamiento.set)
        self.barra_desplazamiento.pack(side=tk.RIGHT, fill=tk.Y)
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
        self.canvas.bind_all("<Button-4>", self._rueda_del_ratón)
        self.canvas.bind_all("<Button-5>", self._rueda_del_ratón)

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
        for secuencia in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.entrada.bind(
                secuencia, self._rueda_del_ratón, add="+"
            )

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
        roles_color.update(
            {
                color.casefold(): role
                for role, color in self.tema.colors.items()
            }
        )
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
        if self._tema_aplicado:
            self._configurar_fuente(clave, fuente)
        try:
            widget.configure(font=fuente)
        except tk.TclError:
            return

    def apply_theme(self) -> None:
        """Aplica los tokens actuales a widgets, mensajes y ajustes."""
        self.tema = Theme(self.preferencias)
        self._aplicar_estilos_color()
        self._aplicar_fuentes()
        self._actualizar_estilo_ttk()
        self._actualizar_menus_ajustes()
        if self._dialogo_musica is not None:
            self._dialogo_musica.apply_theme(
                self.tema.colors,
                font_family=self.preferencias["font_family"],
                font_scale=self.preferencias["font_scale"],
                font_style=self.preferencias["font_style"],
            )
        if self._dialogo_ajustes_musica is not None:
            self._dialogo_ajustes_musica.apply_theme(
                self.tema.colors,
                font_family=self.preferencias["font_family"],
                font_scale=self.preferencias["font_scale"],
                font_style=self.preferencias["font_style"],
            )
        if getattr(self, "_dialogo_ajustes_voz", None) is not None:
            voice_dialog = self._dialogo_ajustes_voz
            if voice_dialog.window.winfo_exists():
                voice_dialog.apply_theme(
                    self.tema.colors,
                    font_family=self.preferencias["font_family"],
                    font_scale=self.preferencias["font_scale"],
                )
        if hasattr(self, "entrada"):
            color_entrada = (
                "muted" if self._placeholder_activo else "text"
            )
            self.entrada.configure(fg=self.tema.colors[color_entrada])
        if hasattr(self, "boton_enviar"):
            self._actualizar_estado_botones()
        self._tema_aplicado = True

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
        for clave, fuente in self._fuentes.items():
            self._configurar_fuente(clave, fuente)

    def _configurar_fuente(
        self,
        clave: tuple[int, str, str, bool, bool],
        fuente: tkfont.Font,
    ) -> None:
        tamaño, peso_base, inclinacion_base, subrayado, tachado = clave
        peso = (
            "bold"
            if self.preferencias["font_style"] == "Negrita"
            or peso_base == "bold"
            else "normal"
        )
        inclinacion = (
            "italic"
            if self.preferencias["font_style"] == "Cursiva"
            else inclinacion_base
        )
        fuente.configure(
            family=self.preferencias["font_family"],
            size=max(
                6,
                round(tamaño * self.preferencias["font_scale"]),
            ),
            weight=peso,
            slant=inclinacion,
            underline=subrayado,
            overstrike=tachado,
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
        from modules.interface.model_settings_dialog import ModelSettingsDialog

        self._dialogo_modelos = ModelSettingsDialog(
            self.root,
            self.model_preferences,
            self._actualizar_preferencias_modelo,
            self._cerrar_ajustes_modelos,
            window_geometry_manager=getattr(
                self,
                "_window_geometry_manager",
                None,
            ),
        )

    def _actualizar_preferencias_modelo(
        self,
        preferences: ModelPreferences,
    ) -> None:
        update_model_preferences(self.model_preferences, preferences)
        self._active_chat_model = self.model_preferences.chat_model
        model_label = getattr(self, "_model_label", None)
        if model_label is not None:
            model_label.configure(text=self._active_chat_model)

    def _cerrar_ajustes_modelos(self) -> None:
        self._dialogo_modelos = None

    def mostrar_ajustes_musica(self) -> None:
        """Abre el panel completo de control del módulo musical."""
        dialog = getattr(self, "_dialogo_ajustes_musica", None)
        if dialog is not None and dialog.window.winfo_exists():
            dialog.window.lift()
            dialog.window.focus_force()
            return
        from modules.interface.music_settings_dialog import MusicSettingsDialog

        self._dialogo_ajustes_musica = MusicSettingsDialog(
            self.root,
            get_state=self.music_state_provider,
            execute_command=self._enviar_comando_musica_ajustes,
            set_volume=self.music_volume_setter,
            get_settings=self.music_settings_provider,
            save_settings=self.music_settings_setter,
            get_library_state=self.music_library_provider,
            open_player=self.mostrar_reproductor_musica,
            is_player_visible=self._reproductor_musica_visible,
            colors=self.tema.colors,
            font_family=self.preferencias["font_family"],
            font_scale=self.preferencias["font_scale"],
            font_style=self.preferencias["font_style"],
            on_close=self._cerrar_ajustes_musica,
            window_geometry_manager=getattr(
                self,
                "_window_geometry_manager",
                None,
            ),
        )
        for message in getattr(self, "_music_activity_messages", []):
            self._dialogo_ajustes_musica.add_activity(message)

    def mostrar_cola_musica(self) -> None:
        """Abre el panel musical directamente en la cola y el historial."""
        self.mostrar_ajustes_musica()
        dialog = getattr(self, "_dialogo_ajustes_musica", None)
        if dialog is not None:
            dialog.show_queue()

    def solicitar_mostrar_cola_musica(self) -> None:
        """Encola la apertura de la cola para ejecutarla en el hilo de Tk."""
        self.cola.put(("open_music_queue", None))

    def solicitar_entrada_voz(self, text: str) -> None:
        """Entrega una transcripción aceptada al hilo de Tk."""
        self.cola.put(("voice_input", text))

    def _iniciar_mensaje_voz(self, texto: str) -> None:
        """Inicia una conversación de voz usando el mismo streaming que texto."""
        if self._cerrando or self._iniciando:
            return
        if self.ocupado:
            self.mostrar_notificacion(
                "Todavía estoy terminando una respuesta. Repite la frase."
            )
            return
        if self.iniciar_generacion is not None:
            self.iniciar_generacion()
        self.ocupado = True
        self._generacion_cancelada = False
        self._actualizar_estado_botones()
        self._agregar_mensaje(
            "user",
            f"🎙 {texto}",
            auto_scroll=self.preferencias["scroll_on_user_message"],
        )
        self._texto_respuesta = ""
        self._etiqueta_respuesta = self._agregar_mensaje(
            "assistant",
            "",
            auto_scroll=False,
        )
        self._worker = threading.Thread(
            target=self._ejecutar,
            args=(texto, "voice"),
            daemon=True,
        )
        self._worker.start()

    def solicitar_orden_voz(self, command: Mapping[str, object], text: str) -> None:
        self.cola.put(("voice_command", (command, text)))

    def _ejecutar_orden_voz(self, command: Mapping[str, object]) -> None:
        try:
            from modules.music_module.music_commands.models import MusicCommand

            if not isinstance(command, Mapping):
                raise TypeError("La orden de voz no tiene un formato válido")
            kind = command.get("kind")
            action = command.get("action")
            argument = command.get("argument", "")
            if kind != "order" or not isinstance(action, str) or not isinstance(argument, str):
                raise ValueError("La orden de voz no es ejecutable")
            mapping = {
                "volume": ("volume", argument),
                "volume_up": ("volume_up", ""),
                "volume_down": ("volume_down", ""),
                "pause": ("pause", ""),
                "resume": ("resume", ""),
                "next": ("skip", ""),
                "previous": ("previous", ""),
                "stop": ("stop", ""),
                "queue_open": ("queue_list", ""),
                "queue_close": ("queue_close", ""),
                "queue_clear": ("queue_clear", ""),
                "player_show": ("player_show", ""),
                "player_hide": ("player_hide", ""),
                "music_settings": ("settings_help", ""),
                "music_play": ("play", argument),
                "music_queue": ("queue", argument),
                "music_personalized": ("play_personalized", ""),
            }
            selected = mapping.get(action)
            if selected is None:
                raise ValueError(f"Orden de voz no soportada: {action}")
            music_command = MusicCommand(selected[0], selected[1])
            sender = self.enviar_comando_musica or self.al_enviar
            sender(music_command, self.mostrar_notificacion)
        except Exception as error:
            log_process(
                "interface.chat_ui",
                f"No se pudo ejecutar la orden de voz: "
                f"{type(error).__name__}: {error}",
                status="ERROR",
            )
            self.mostrar_notificacion(f"No pude ejecutar la orden: {error}")

    def solicitar_ocultar_cola_musica(self) -> None:
        """Oculta el panel completo de ajustes desde el hilo de Tk."""
        self.cola.put(("close_music_queue", None))

    def solicitar_mostrar_ajustes_musica(self) -> None:
        self.cola.put(("open_music_settings", None))

    def actualizar_estado_voz(self, status: Mapping[str, object]) -> None:
        self.cola.put(("voice_status", dict(status)))

    def solicitar_mostrar_reproductor_musica(self) -> None:
        """Encola la apertura del reproductor para ejecutarla en el hilo de Tk."""
        self.cola.put(("open_music_player", None))

    def solicitar_ocultar_reproductor_musica(self) -> None:
        """Encola el ocultamiento del reproductor en el hilo de Tk."""
        self.cola.put(("hide_music_player", None))

    def _cerrar_ajustes_musica(self) -> None:
        self._dialogo_ajustes_musica = None

    def mostrar_ajustes_voz(self) -> None:
        dialog = getattr(self, "_dialogo_ajustes_voz", None)
        if dialog is not None and dialog.window.winfo_exists():
            dialog.window.lift()
            dialog.window.focus_force()
            return
        from modules.interface.voice_settings_dialog import VoiceSettingsDialog

        self._dialogo_ajustes_voz = VoiceSettingsDialog(
            self.root,
            colors=self.tema.colors,
            font_family=self.preferencias["font_family"],
            font_scale=self.preferencias["font_scale"],
            on_close=lambda: setattr(self, "_dialogo_ajustes_voz", None),
            settings_setter=self.voice_settings_setter,
            test_provider=self.voice_test_provider,
            biometric_provider=self.voice_biometric_provider,
            biometric_setter=self.voice_biometric_setter,
        )

    def _enviar_comando_musica_ajustes(
        self,
        command: str,
        report: Callable[[str], None],
    ) -> object | None:
        """Envía órdenes musicales y muestra sus avisos en ambos paneles."""
        def notificar(message: str) -> None:
            report(message)

        try:
            return self.al_enviar(command, notificar)
        except Exception as error:
            message = f"No pude controlar la música: {error}"
            log_process(
                "interface.chat_ui",
                message,
                status="ERROR",
            )
            notificar(message)
            self.mostrar_notificacion(message)
            return None

    def _enviar_comando_musica(self, command: str) -> None:
        """Envía un control musical sin registrarlo como mensaje del chat."""
        def ejecutar() -> None:
            try:
                sender = getattr(self, "enviar_comando_musica", None)
                if sender is None:
                    sender = self.al_enviar
                sender(command, self.mostrar_notificacion)
            except (RuntimeError, TypeError, ValueError) as error:
                self.mostrar_notificacion(
                    f"No pude controlar la música: {error}"
                )

        threading.Thread(
            target=ejecutar,
            name="thania-music-command",
            daemon=True,
        ).start()

    def mostrar_reproductor_musica(self) -> None:
        """Muestra u oculta el reproductor compacto de THANIA."""
        if (
            self._dialogo_musica is not None
            and self._dialogo_musica.window.winfo_exists()
        ):
            self._dialogo_musica.toggle_visibility()
            return
        if (
            self.music_state_provider is None
            or self.music_volume_setter is None
            or self.music_seek_setter is None
        ):
            self.mostrar_notificacion(
                "El reproductor gráfico no está conectado con la aplicación."
            )
            return
        from modules.interface.music_player_dialog import MusicPlayerDialog

        self._dialogo_musica = MusicPlayerDialog(
            self.root,
            get_state=self.music_state_provider,
            send_command=self._enviar_comando_musica,
            set_volume=self._ajustar_volumen_musica,
            seek_to=self._buscar_posicion_musica,
            colors=self.tema.colors,
            on_close=self._cerrar_reproductor_musica,
            font_family=self.preferencias["font_family"],
            font_scale=self.preferencias["font_scale"],
            font_style=self.preferencias["font_style"],
            corner_scale=self.preferencias["music_player_corner_scale"],
            always_on_top=self.preferencias["music_player_always_on_top"],
            locked=self.preferencias.get("music_player_locked", False),
            position=self._posicion_guardada_reproductor_musica(),
            on_position_change=self._guardar_posicion_reproductor_musica,
            on_locked_change=self._guardar_bloqueo_reproductor_musica,
            window_geometry_manager=getattr(
                self,
                "_window_geometry_manager",
                None,
            ),
        )

    def _guardar_bloqueo_reproductor_musica(self, locked: bool) -> None:
        self.preferencias["music_player_locked"] = locked
        self._programar_guardado()

    def _reproductor_musica_visible(self) -> bool:
        player = self._dialogo_musica
        return (
            player is not None
            and player.window.winfo_exists()
            and player.window.winfo_viewable()
        )

    def _posicion_guardada_reproductor_musica(
        self,
    ) -> tuple[int, int] | None:
        saved_position = self.preferencias["music_player_position"]
        if saved_position is None:
            return None
        return saved_position["x"], saved_position["y"]

    def _guardar_posicion_reproductor_musica(
        self,
        position: tuple[int, int],
    ) -> None:
        self.preferencias["music_player_position"] = {
            "x": position[0],
            "y": position[1],
        }
        self._programar_guardado()

    def _manejar_comando_reproductor(self, texto: str) -> bool:
        """Ejecuta comandos locales de visibilidad del reproductor."""
        comando = " ".join(texto.casefold().split())
        accion = _accion_visibilidad_reproductor(texto)
        if comando == "/player hide" or accion == "hide":
            dialog = self._dialogo_musica
            if dialog is None or not dialog.window.winfo_exists():
                self.mostrar_notificacion(
                    "El reproductor de música no está abierto."
                )
            else:
                dialog.hide()
                self.mostrar_notificacion(
                    "Reproductor oculto."
                )
            return True

        if comando == "/player show" or accion == "show":
            dialog = self._dialogo_musica
            if dialog is not None and dialog.window.winfo_exists():
                dialog.show()
                dialog.window.lift()
            else:
                self.mostrar_reproductor_musica()
            return True

        return False

    def _ajustar_volumen_musica(self, level: int) -> None:
        if self.music_volume_setter is None:
            raise RuntimeError("El control de volumen no está conectado.")
        try:
            self.music_volume_setter(level)
        except (RuntimeError, TypeError, ValueError) as error:
            self.mostrar_notificacion(
                f"No pude cambiar el volumen: {error}"
            )

    def _buscar_posicion_musica(self, position: float) -> None:
        if self.music_seek_setter is None:
            raise RuntimeError("El control de posición no está conectado.")
        try:
            self.music_seek_setter(position)
        except (RuntimeError, TypeError, ValueError) as error:
            self.mostrar_notificacion(
                f"No pude cambiar la posición de la canción: {error}"
            )

    def _cerrar_reproductor_musica(self) -> None:
        self._dialogo_musica = None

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
        ventana.minsize(720, 500)
        ventana.configure(bg=_COLORES["background"])
        ventana.transient(self.root)
        ventana.protocol("WM_DELETE_WINDOW", self._guardar_y_cerrar_ajustes)
        self._window_geometry_manager.attach(
            ventana,
            "interface_settings",
        )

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
            text=(
                "Personaliza la apariencia y el tamaño de las ventanas. "
                "Sus tamaños y posiciones se recuerdan automáticamente."
            ),
            bg=_COLORES["background"],
            fg=_COLORES["muted"],
            font=(_FUENTE, 9),
            anchor="w",
        ).pack(fill=tk.X, pady=(3, 14))

        cuerpo = tk.Frame(contenedor, bg=_COLORES["background"])
        cuerpo.pack(fill=tk.BOTH, expand=True)
        canvas_ajustes = tk.Canvas(
            cuerpo,
            bg=_COLORES["background"],
            highlightthickness=0,
            borderwidth=0,
        )
        self._canvas_ajustes = canvas_ajustes
        barra_ajustes = tk.Scrollbar(
            cuerpo,
            orient=tk.VERTICAL,
            command=canvas_ajustes.yview,
            width=14,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            bg=_COLORES["background"],
            troughcolor=_COLORES["background"],
            activebackground=_COLORES["primary"],
        )
        self._barra_ajustes = barra_ajustes
        canvas_ajustes.configure(yscrollcommand=barra_ajustes.set)
        canvas_ajustes.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        barra_ajustes.pack(side=tk.RIGHT, fill=tk.Y)

        paneles = tk.Frame(canvas_ajustes, bg=_COLORES["background"])
        self._paneles_ajustes = paneles
        self._ventana_paneles_ajustes = canvas_ajustes.create_window(
            (0, 0),
            window=paneles,
            anchor=tk.NW,
        )
        paneles.bind(
            "<Configure>",
            lambda event: canvas_ajustes.configure(
                scrollregion=canvas_ajustes.bbox("all")
            ),
        )
        canvas_ajustes.bind("<Configure>", self._adaptar_paneles_ajustes)
        panel_izquierdo = tk.Frame(
            paneles, bg=_COLORES["background"], width=410
        )
        self._panel_ajustes_izquierdo = panel_izquierdo
        panel_derecho = tk.Frame(paneles, bg=_COLORES["background"])
        self._panel_ajustes_derecho = panel_derecho

        bloque_fuentes = tk.Frame(
            panel_izquierdo,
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

        bloque_desplazamiento = tk.Frame(
            panel_izquierdo,
            bg=_COLORES["surface"],
            highlightbackground=_COLORES["border"],
            highlightthickness=1,
        )
        bloque_desplazamiento.pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            bloque_desplazamiento,
            text="Desplazamiento del chat",
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            font=(_FUENTE, 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(8, 2))
        self._variable_scroll_usuario = tk.BooleanVar(
            value=self.preferencias["scroll_on_user_message"]
        )
        tk.Checkbutton(
            bloque_desplazamiento,
            text="Bajar al enviar un mensaje",
            variable=self._variable_scroll_usuario,
            command=self._cambiar_desplazamiento_chat,
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            activebackground=_COLORES["surface"],
            activeforeground=_COLORES["text"],
            selectcolor=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
        ).pack(fill=tk.X, padx=12)
        self._variable_scroll_thania = tk.BooleanVar(
            value=self.preferencias["scroll_during_thania_response"]
        )
        tk.Checkbutton(
            bloque_desplazamiento,
            text="Seguir a THANIA mientras escribe (si no, al terminar)",
            variable=self._variable_scroll_thania,
            command=self._cambiar_desplazamiento_chat,
            bg=_COLORES["surface"],
            fg=_COLORES["text"],
            activebackground=_COLORES["surface"],
            activeforeground=_COLORES["text"],
            selectcolor=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        vista_previa = tk.Frame(
            panel_izquierdo,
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

        tk.Label(
            panel_derecho,
            text="Colores personalizables",
            bg=_COLORES["background"],
            fg=_COLORES["text"],
            font=(_FUENTE, 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        marco_colores = tk.Frame(
            panel_derecho,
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

        canvas_colores = tk.Canvas(
            marco_colores,
            bg=_COLORES["surface"],
            highlightthickness=0,
            borderwidth=0,
        )
        self._canvas_colores = canvas_colores
        barra_colores = tk.Scrollbar(
            marco_colores,
            orient=tk.VERTICAL,
            command=canvas_colores.yview,
            width=14,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            bg=_COLORES["surface"],
            troughcolor=_COLORES["surface"],
            activebackground=_COLORES["primary"],
        )
        self._barra_colores = barra_colores
        filas_colores = tk.Frame(canvas_colores, bg=_COLORES["surface"])
        ventana_filas = canvas_colores.create_window(
            (0, 0), window=filas_colores, anchor="nw"
        )
        filas_colores.bind(
            "<Configure>",
            lambda event: canvas_colores.configure(
                scrollregion=canvas_colores.bbox("all")
            ),
        )
        canvas_colores.bind(
            "<Configure>",
            lambda event: canvas_colores.itemconfigure(
                ventana_filas, width=event.width
            ),
        )
        canvas_colores.configure(yscrollcommand=barra_colores.set)
        canvas_colores.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        barra_colores.pack(side=tk.RIGHT, fill=tk.Y)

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
            "Restablecer ventanas",
            self._restablecer_tamano_ventanas,
            bg=_COLORES["surface"],
            fg=_COLORES["secondary"],
            active_bg=_COLORES["surface_alt"],
            font=(_FUENTE, 9),
            padx=10,
            pady=7,
        ).pack(side=tk.LEFT, padx=(8, 0))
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

    def _adaptar_paneles_ajustes(self, event: tk.Event) -> None:
        """Ajusta las columnas o apila los paneles según el ancho disponible."""
        canvas = self._canvas_ajustes
        paneles = self._paneles_ajustes
        panel_izquierdo = self._panel_ajustes_izquierdo
        panel_derecho = self._panel_ajustes_derecho
        ventana_paneles = self._ventana_paneles_ajustes
        if (
            event.widget is not canvas
            or canvas is None
            or paneles is None
            or panel_izquierdo is None
            or panel_derecho is None
            or ventana_paneles is None
        ):
            return

        ancho = max(1, event.width)
        canvas.itemconfigure(ventana_paneles, width=ancho)
        apilado = ancho < 960
        if apilado != self._modo_apilado_ajustes:
            panel_izquierdo.pack_forget()
            panel_derecho.pack_forget()
            if apilado:
                panel_izquierdo.pack_propagate(True)
                panel_izquierdo.pack(fill=tk.X, pady=(0, 14))
                panel_derecho.pack(fill=tk.BOTH, expand=True)
            else:
                panel_izquierdo.pack_propagate(False)
                panel_izquierdo.pack(
                    side=tk.LEFT,
                    fill=tk.Y,
                    padx=(0, 14),
                )
                panel_derecho.pack(
                    side=tk.LEFT,
                    fill=tk.BOTH,
                    expand=True,
                )
            self._modo_apilado_ajustes = apilado

        if apilado:
            panel_izquierdo.configure(width=ancho)
        else:
            panel_izquierdo.configure(
                width=max(360, min(500, round(ancho * 0.38)))
            )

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

    def _cambiar_desplazamiento_chat(self) -> None:
        """Guarda el comportamiento automático de desplazamiento del chat."""
        if (
            self._variable_scroll_usuario is None
            or self._variable_scroll_thania is None
        ):
            return
        self.preferencias["scroll_on_user_message"] = bool(
            self._variable_scroll_usuario.get()
        )
        self.preferencias["scroll_during_thania_response"] = bool(
            self._variable_scroll_thania.get()
        )
        self._programar_guardado()

    def _cambiar_radio_reproductor_musica(self, value: str) -> None:
        """Cambia y guarda la escala de esquinas nativas."""
        scale = int(float(value))
        self.preferencias["music_player_corner_scale"] = scale
        if hasattr(self, "_texto_radio_musica"):
            self._texto_radio_musica.configure(
                text=_ETIQUETAS_ESCALA_ESQUINAS[scale]
            )
        if self._dialogo_musica is not None:
            self._dialogo_musica.set_corner_scale(scale)
        self._programar_guardado()

    def _cambiar_reproductor_siempre_encima(self) -> None:
        """Guarda el ajuste y actualiza la ventana musical abierta."""
        if self._variable_reproductor_siempre_encima is None:
            return
        enabled = bool(self._variable_reproductor_siempre_encima.get())
        self.preferencias["music_player_always_on_top"] = enabled
        if self._dialogo_musica is not None:
            self._dialogo_musica.set_always_on_top(enabled)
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
        """Restaura la paleta, tipografía y preferencias del chat."""
        self.preferencias = default_settings()
        geometry_manager = getattr(
            self,
            "_window_geometry_manager",
            None,
        )
        if geometry_manager is not None:
            geometry_manager.update_preferences(self.preferencias)
            geometry_manager.reset_all()
        if self._variable_paleta is not None:
            self._variable_paleta.set(self.preferencias["palette"])
            self._variable_estilo.set(self.preferencias["font_style"])
            self._variable_numeros_igual.set(
                self.preferencias["numbers_same_as_primary"]
            )
            self._variable_on_acento_auto.set(
                self.preferencias["on_primary_auto"]
            )
            self._variable_scroll_usuario.set(
                self.preferencias["scroll_on_user_message"]
            )
            self._variable_scroll_thania.set(
                self.preferencias["scroll_during_thania_response"]
            )
        if self._escala_radio_musica is not None:
            self._escala_radio_musica.set(
                self.preferencias["music_player_corner_scale"]
            )
        if self._variable_reproductor_siempre_encima is not None:
            self._variable_reproductor_siempre_encima.set(
                self.preferencias["music_player_always_on_top"]
            )
        if self._dialogo_musica is not None:
            self._dialogo_musica.set_corner_scale(
                self.preferencias["music_player_corner_scale"]
            )
            self._dialogo_musica.set_always_on_top(
                self.preferencias["music_player_always_on_top"]
            )
            self._dialogo_musica.set_position(
                self._posicion_guardada_reproductor_musica()
            )
        if hasattr(self, "_texto_radio_musica"):
            self._texto_radio_musica.configure(
                text=_ETIQUETAS_ESCALA_ESQUINAS[
                    self.preferencias["music_player_corner_scale"]
                ]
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

    def _restablecer_tamano_ventanas(self) -> None:
        """Restaura tamaño y posición predeterminados en cada ventana."""
        self.preferencias["music_player_position"] = None
        self._window_geometry_manager.reset_all()
        if self._dialogo_musica is not None:
            self._dialogo_musica.set_position(None)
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
        self._escala_radio_musica = None
        self._variable_reproductor_siempre_encima = None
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
        self._variable_scroll_usuario = None
        self._variable_scroll_thania = None
        self._canvas_colores = None
        self._barra_colores = None
        self._canvas_ajustes = None
        self._barra_ajustes = None
        self._paneles_ajustes = None
        self._ventana_paneles_ajustes = None
        self._panel_ajustes_izquierdo = None
        self._panel_ajustes_derecho = None
        self._modo_apilado_ajustes = None
        self._rueda_ajustes_pendiente = 0

    def _agregar_mensaje(
        self, rol: str, texto: str, auto_scroll: bool = True
    ) -> tk.Label:
        """Añade una fila de mensaje y la registra para compartirla después.

        Args:
            rol: ``user``, ``assistant`` o ``error``.
            texto: Contenido visible del mensaje.
            auto_scroll: Si se debe desplazar al final al añadirlo.

        Returns:
            Etiqueta que muestra el texto y puede actualizarse durante streaming.
        """
        fila = tk.Frame(
            self.contenedor_mensajes,
            bg=self.tema.colors["background"],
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
                bg=self.tema.colors["surface_alt"],
                fg=self.tema.colors["text"],
                font=(_FUENTE, 10),
                padx=15,
                pady=11,
            )
            burbuja.pack(side=tk.RIGHT, padx=(ancho_fila // 4, 0))
        else:
            contenido = tk.Frame(
                fila,
                bg=self.tema.colors["background"],
            )
            contenido.pack(side=tk.LEFT, fill=tk.X, expand=True)

            if rol == "error":
                color_insignia = self.tema.colors["error"]
                etiqueta = "Aviso"
                color_texto = self.tema.colors["error"]
                tk.Label(
                    contenido,
                    text="!",
                    bg=color_insignia,
                    fg=self.tema.colors["on_error"],
                    font=(_FUENTE, 9, "bold"),
                    width=2,
                    height=1,
                ).pack(side=tk.LEFT, anchor="n", padx=(0, 10))
            else:
                color_insignia = self.tema.colors["primary"]
                etiqueta = "THANIA"
                color_texto = self.tema.colors["text"]
                tk.Label(
                    contenido,
                    image=self._avatar_mensaje,
                    bg=self.tema.colors["background"],
                    borderwidth=0,
                    highlightthickness=0,
                ).pack(side=tk.LEFT, anchor="n", padx=(0, 10))
            cuerpo = tk.Frame(
                contenido,
                bg=self.tema.colors["background"],
            )
            cuerpo.pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(
                cuerpo,
                text=etiqueta,
                bg=self.tema.colors["background"],
                fg=(
                    self.tema.colors["primary"]
                    if rol != "error"
                    else color_insignia
                ),
                font=(_FUENTE, 8, "bold"),
                anchor="w",
            ).pack(fill=tk.X, pady=(0, 4))
            burbuja = tk.Label(
                cuerpo,
                text=texto,
                justify=tk.LEFT,
                anchor="w",
                wraplength=ancho,
                bg=self.tema.colors["background"],
                fg=color_texto,
                font=(_FUENTE, 10),
            )
            burbuja.pack(fill=tk.X, anchor="w")

        self._mensajes_visuales.append((rol, burbuja))
        if rol in ("user", "assistant"):
            self._mensajes.append({"role": rol, "content": texto})
        self._registrar_arbol_tema(fila)
        if auto_scroll:
            self._desplazar_al_final()
        return burbuja

    def _desplazar_al_final(self) -> None:
        """Desplaza el historial para mostrar el mensaje más reciente."""
        if getattr(self, "_desplazamiento_pendiente", None) is not None:
            return
        self._desplazamiento_pendiente = self.root.after(
            10,
            self._completar_desplazamiento,
        )

    def _completar_desplazamiento(self) -> None:
        """Ajusta el scroll cuando Tk ya procesó los cambios de geometría."""
        self._desplazamiento_pendiente = None
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(1.0)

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

    def _rueda_del_ratón(self, event: tk.Event) -> str | None:
        """Desplaza el chat o el panel de colores según dónde esté el cursor."""
        canvas = self._canvas_para_rueda(event)
        if canvas is None or not canvas.winfo_exists():
            return None

        canvas_colores = getattr(self, "_canvas_colores", None)
        canvas_ajustes = getattr(self, "_canvas_ajustes", None)
        if canvas is canvas_colores:
            atributo_pendiente = "_rueda_colores_pendiente"
        elif canvas is canvas_ajustes:
            atributo_pendiente = "_rueda_ajustes_pendiente"
        else:
            atributo_pendiente = "_rueda_pendiente"
        delta = getattr(event, "delta", 0)
        if delta:
            pendiente = getattr(self, atributo_pendiente, 0) + delta
            pasos = int(pendiente / 120)
            setattr(self, atributo_pendiente, pendiente - pasos * 120)
        elif getattr(event, "num", None) == 4:
            pasos = 1
        elif getattr(event, "num", None) == 5:
            pasos = -1
        else:
            pasos = 0
        if pasos:
            canvas.yview_scroll(-pasos * 3, "units")
        return "break"

    def _canvas_para_rueda(self, event: tk.Event) -> tk.Canvas | None:
        """Resuelve el área desplazable asociada al widget bajo el cursor."""
        widget = getattr(event, "widget", None)
        canvas_colores = getattr(self, "_canvas_colores", None)
        canvas_ajustes = getattr(self, "_canvas_ajustes", None)
        while widget is not None:
            if widget in (
                self.canvas,
                getattr(self, "barra_desplazamiento", None),
            ):
                return self.canvas
            if canvas_colores is not None and widget in (
                canvas_colores,
                getattr(self, "_barra_colores", None),
            ):
                return canvas_colores
            if canvas_ajustes is not None and widget in (
                canvas_ajustes,
                getattr(self, "_barra_ajustes", None),
            ):
                return canvas_ajustes
            if widget is getattr(self, "principal", None):
                return self.canvas
            widget = getattr(widget, "master", None)
        return None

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

        if self._manejar_comando_reproductor(texto):
            self.entrada.delete("1.0", tk.END)
            self.entrada.configure(fg=self.tema.colors["text"])
            self._placeholder_activo = False
            return

        if self.iniciar_generacion is not None:
            self.iniciar_generacion()
        self.entrada.delete("1.0", tk.END)
        self._placeholder_activo = False
        self.entrada.configure(fg=self.tema.colors["text"])
        self.ocupado = True
        self._generacion_cancelada = False
        self._actualizar_estado_botones()
        self._agregar_mensaje(
            "user",
            texto,
            auto_scroll=self.preferencias["scroll_on_user_message"],
        )
        self._texto_respuesta = ""
        self._etiqueta_respuesta = self._agregar_mensaje(
            "assistant",
            "",
            auto_scroll=False,
        )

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
        self._cerrar_ventana_reproductor()
        self.root.destroy()

    def _esperar_cierre(self) -> None:
        worker = self._worker
        if worker is not None and worker.is_alive():
            self.root.after(50, self._esperar_cierre)
        else:
            self._cerrar_ventana_reproductor()
            self.root.destroy()

    def _cerrar_ventana_reproductor(self) -> None:
        dialog = getattr(self, "_dialogo_musica", None)
        if dialog is not None:
            dialog.close()
        settings_dialog = getattr(self, "_dialogo_ajustes_musica", None)
        if settings_dialog is not None:
            settings_dialog.close()
        voice_dialog = getattr(self, "_dialogo_ajustes_voz", None)
        if voice_dialog is not None:
            voice_dialog.close()

    def mostrar(self, fragmento: str) -> None:
        """Encola un fragmento de respuesta para actualizar la ventana."""
        if self._generacion_cancelada:
            return
        self.cola.put(("fragmento", fragmento))

    def completar_inicio(self, state: Mapping[str, object] | str) -> None:
        """Publica el chat restaurado cuando los servicios terminan de iniciar."""
        if not self._cerrando:
            self.cola.put(("inicio_completado", state))

    def reportar_error_inicio(self, error: str) -> None:
        """Muestra un fallo de inicialización sin habilitar el chat."""
        if not self._cerrando:
            self.cola.put(("error_inicio", error))

    def mostrar_notificacion(self, mensaje: str) -> None:
        """Encola un estado asíncrono para mostrarlo aparte de la respuesta."""
        self.cola.put(("notificacion", mensaje))

    def mostrar_estado_musica(self, mensaje: str) -> None:
        """Encola estados del reproductor para el panel de actividad musical."""
        self.cola.put(("music_status", mensaje))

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

    def _ejecutar(self, texto: str, source: str = "text") -> None:
        """Invoca el callback de conversación desde el hilo de trabajo."""
        log_process("interface.chat_ui", "Hilo de respuesta iniciado", status="RUN")
        try:
            callback = (
                self.mostrar
                if source != "voice"
                else self.mostrar
            )
            self.al_enviar(texto, callback, source=source)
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

    def _refrescar_lista_conversaciones(
        self,
        seleccionar_id: str | None = None,
    ) -> None:
        provider = getattr(self, "lista_conversaciones", None)
        if provider is None:
            return
        conversaciones = provider()
        if not isinstance(conversaciones, list):
            raise TypeError("El historial debe devolver una lista de conversaciones")
        conversacion_activa = (
            seleccionar_id
            if seleccionar_id is not None
            else getattr(self, "_conversation_id", None)
        )
        self.lista_chats.delete(0, tk.END)
        self._conversation_ids.clear()
        self._conversation_titles.clear()
        for conversacion in conversaciones:
            if (
                not isinstance(conversacion, dict)
                or not isinstance(conversacion.get("id"), str)
                or not isinstance(conversacion.get("title"), str)
            ):
                raise TypeError("El historial devolvió una conversación inválida")
            conversation_id = conversacion["id"]
            title = " ".join(conversacion["title"].split())
            if len(title) > 28:
                title = title[:27].rstrip() + "…"
            self._conversation_ids.append(conversation_id)
            display_title = title or "Nueva conversación"
            self._conversation_titles.append(display_title)
            self.lista_chats.insert(tk.END, f"  {display_title}")
            if conversation_id == conversacion_activa:
                index = len(self._conversation_ids) - 1
                self.lista_chats.selection_set(index)
                self.lista_chats.see(index)

    def _abrir_conversacion_seleccionada(
        self,
        _event: tk.Event | None = None,
    ) -> str | None:
        if (
            self.ocupado
            or self._iniciando
            or self.abrir_conversacion is None
        ):
            return "break" if _event is not None else None
        seleccion = self.lista_chats.curselection()
        if not seleccion:
            return "break" if _event is not None else None
        index = seleccion[0]
        if not 0 <= index < len(self._conversation_ids):
            return "break" if _event is not None else None
        conversation_id = self._conversation_ids[index]
        if conversation_id == self._conversation_id:
            return "break" if _event is not None else None
        self.ocupado = True
        self._actualizar_estado_botones()
        self._worker = threading.Thread(
            target=self._abrir_conversacion_guardada,
            args=(conversation_id,),
            daemon=True,
        )
        self._worker.start()
        return "break" if _event is not None else None

    def _abrir_conversacion_guardada(self, conversation_id: str) -> None:
        try:
            if self.abrir_conversacion is None:
                raise RuntimeError("No está conectado el historial de conversaciones")
            state = self.abrir_conversacion(conversation_id)
        except Exception as error:
            self.cola.put(("error_conversacion", str(error)))
        else:
            self.cola.put(("conversacion_abierta", state))

    def eliminar_conversacion(self) -> None:
        if (
            self._cerrando
            or self._iniciando
            or self.ocupado
            or self.borrar_conversacion is None
        ):
            return
        seleccion = self.lista_chats.curselection()
        if seleccion:
            index = seleccion[0]
            if not 0 <= index < len(self._conversation_ids):
                return
            conversation_id = self._conversation_ids[index]
            title = self._conversation_titles[index]
        else:
            conversation_id = getattr(self, "_conversation_id", None)
            if not isinstance(conversation_id, str):
                return
            active_index = (
                self._conversation_ids.index(conversation_id)
                if conversation_id in self._conversation_ids
                else None
            )
            title = (
                self._conversation_titles[active_index]
                if active_index is not None
                else "conversación activa"
            )
        if not messagebox.askyesno(
            "Eliminar conversación",
            f"Se borrará «{title}» de este dispositivo. "
            "Esta acción no se puede deshacer.",
            parent=self.root,
        ):
            return
        try:
            if self.borrar_conversacion is None:
                raise RuntimeError("No está conectado el historial de conversaciones")
            state = self.borrar_conversacion(conversation_id)
        except Exception as error:
            self.cola.put(("error_conversacion", str(error)))
        else:
            self.cola.put(("conversacion_borrada", state))

    def _mostrar_conversacion(self, state: Mapping[str, object]) -> None:
        conversation_id = state.get("id")
        title = state.get("title")
        messages = state.get("messages")
        if conversation_id is not None and not isinstance(conversation_id, str):
            raise TypeError("La conversación debe incluir un ID válido")
        if not isinstance(title, str):
            raise TypeError("La conversación debe incluir un título")
        if not isinstance(messages, list):
            raise TypeError("La conversación debe incluir una lista de mensajes")
        for message in messages:
            if (
                not isinstance(message, dict)
                or not isinstance(message.get("role"), str)
                or message.get("role") not in {"user", "assistant"}
                or not isinstance(message.get("content"), str)
            ):
                raise TypeError("La conversación contiene un mensaje inválido")

        for widget in self.contenedor_mensajes.winfo_children():
            widget.destroy()
        self._mensajes.clear()
        self._mensajes_visuales.clear()
        self._notificaciones_pendientes.clear()
        self._etiqueta_respuesta = None
        self._texto_respuesta = ""
        self._conversation_id = conversation_id
        if messages:
            for message in messages:
                self._agregar_mensaje(
                    message["role"],
                    message["content"],
                    auto_scroll=False,
                )
        else:
            welcome = state.get("welcome", state.get("text"))
            if not isinstance(welcome, str) or not welcome:
                welcome = (
                    "Hola, soy THANIA, tu asistente personal local. "
                    "¿Qué te gustaría hacer?"
                )
            self._agregar_mensaje("assistant", welcome, auto_scroll=False)
        self._refrescar_lista_conversaciones(seleccionar_id=conversation_id)
        self.ocupado = False
        self._actualizar_estado_botones()
        self._desplazar_al_final()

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
            state = self.nueva_conversacion()
            if not isinstance(state, Mapping):
                raise TypeError("La nueva conversación debe devolver su contexto")
            if not isinstance(state.get("text"), str):
                raise TypeError("La nueva conversación debe devolver una bienvenida")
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
                self.cola.put(("nuevo_chat", state))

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
        if hasattr(self, "lista_chats"):
            self.lista_chats.configure(
                state=tk.DISABLED if estado == tk.DISABLED else tk.NORMAL
            )
        if hasattr(self, "boton_eliminar_chat"):
            puede_borrar = getattr(self, "borrar_conversacion", None) is not None
            self.boton_eliminar_chat.configure(
                state=(
                    tk.NORMAL
                    if estado == tk.NORMAL
                    and puede_borrar
                    else tk.DISABLED
                )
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
                    if self.preferencias["scroll_during_thania_response"]:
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
                    self._refrescar_lista_conversaciones(
                        seleccionar_id=getattr(
                            self,
                            "_conversation_id",
                            None,
                        )
                    )
                    self._desplazar_al_final()
                elif tipo == "notificacion":
                    if self.ocupado:
                        self._notificaciones_pendientes.append(str(dato))
                    else:
                        self._agregar_mensaje("assistant", str(dato))
                elif tipo == "music_status":
                    message = str(dato)
                    if not hasattr(self, "_music_activity_messages"):
                        self._music_activity_messages = []
                    self._music_activity_messages.append(message)
                    del self._music_activity_messages[:-50]
                    dialog = getattr(self, "_dialogo_ajustes_musica", None)
                    if (
                        dialog is not None
                        and dialog.window.winfo_exists()
                    ):
                        dialog.add_activity(message)
                        dialog.refresh_state()
                    if message.startswith(("No pude ", "No se pudo ")):
                        if self.ocupado:
                            self._notificaciones_pendientes.append(message)
                        else:
                            self._agregar_mensaje("assistant", message)
                elif tipo == "open_music_queue":
                    self.mostrar_cola_musica()
                elif tipo == "voice_input":
                    texto = str(dato).strip()
                    if texto:
                        self._iniciar_mensaje_voz(texto)
                elif tipo == "voice_command":
                    if not isinstance(dato, tuple) or len(dato) != 2:
                        raise TypeError("El evento de orden de voz no es válido")
                    command, texto = dato
                    if not isinstance(command, Mapping) or not isinstance(texto, str):
                        raise TypeError("El contenido de la orden de voz no es válido")
                    self._agregar_mensaje(
                        "user",
                        f"🎙 {texto}",
                        auto_scroll=self.preferencias["scroll_on_user_message"],
                    )
                    if command.get("kind") == "clarification":
                        clarification = command.get("clarification")
                        if not isinstance(clarification, str) or not clarification:
                            raise ValueError("La aclaración de voz está vacía")
                        self._agregar_mensaje("assistant", clarification)
                    else:
                        threading.Thread(
                            target=self._ejecutar_orden_voz,
                            args=(command,),
                            name="thania-voice-command",
                            daemon=True,
                        ).start()
                elif tipo == "close_music_queue":
                    dialog = getattr(self, "_dialogo_ajustes_musica", None)
                    if dialog is not None and dialog.window.winfo_exists():
                        dialog.window.withdraw()
                elif tipo == "open_music_settings":
                    self.mostrar_ajustes_musica()
                elif tipo == "voice_status":
                    dialog = getattr(self, "_dialogo_ajustes_voz", None)
                    button = getattr(self, "boton_ajustes_voz", None)
                    state = str(dato.get("state", "")) if isinstance(dato, Mapping) else ""
                    labels = {
                        "listening": "🎙  Voz: escuchando",
                        "processing": "🎙  Voz: procesando",
                        "loading": "🎙  Voz: cargando modelo",
                        "testing": "🎙  Voz: probando",
                        "no_microphone": "🎙  Voz: sin micrófono",
                        "error": "🎙  Voz: error",
                        "no_activation": "🎙  Voz: sin activación",
                        "paused": "🎙  Ajustes de voz",
                    }
                    if button is not None:
                        button.configure(text=labels.get(state, "🎙  Ajustes de voz"))
                    if (
                        dialog is not None
                        and dialog.window.winfo_exists()
                        and isinstance(dato, Mapping)
                    ):
                        dialog.set_voice_status(dato)
                elif tipo == "open_music_player":
                    self._manejar_comando_reproductor("/player show")
                elif tipo == "hide_music_player":
                    dialog = getattr(self, "_dialogo_musica", None)
                    if dialog is not None and dialog.window.winfo_exists():
                        dialog.hide()
                elif tipo == "inicio_completado":
                    self._iniciando = False
                    self.entrada.configure(state=tk.NORMAL)
                    if isinstance(dato, Mapping):
                        self._mostrar_conversacion(dato)
                    else:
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
                    if isinstance(dato, Mapping):
                        self._mostrar_conversacion(dato)
                    else:
                        self._reiniciar_vista(str(dato))
                elif tipo == "error_nuevo_chat":
                    self._agregar_mensaje("error", str(dato))
                    self.ocupado = False
                    self._actualizar_estado_botones()
                elif tipo in {"conversacion_abierta", "conversacion_borrada"}:
                    if not isinstance(dato, Mapping):
                        raise TypeError("El módulo de IA devolvió un chat inválido")
                    self._mostrar_conversacion(dato)
                elif tipo == "error_conversacion":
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
        self._agregar_mensaje("assistant", bienvenida)
        self.ocupado = False
        self._actualizar_estado_botones()
        if not self._iniciando:
            self.entrada.focus_set()
