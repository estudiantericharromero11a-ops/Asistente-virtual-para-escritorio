"""Interfaz gráfica de THANIA, desacoplada del modelo y del Core."""

import queue
import threading
import tkinter as tk
from collections.abc import Callable

from core.process_log import log_process

_COLORES = {
    "primary": "#5B4AE4",
    "primary_dark": "#4938C9",
    "secondary": "#434C61",
    "tertiary": "#A44800",
    "neutral": "#717A8A",
    "background": "#F4F6FE",
    "sidebar": "#EEF0FF",
    "surface": "#FFFFFF",
    "surface_alt": "#E9EAF8",
    "text": "#202536",
    "muted": "#777F91",
    "border": "#E0E4F0",
    "error": "#B42332",
}

_FUENTE = "Segoe UI"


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

        Returns:
            None.
        """
        self.root = root
        self.al_enviar = al_enviar
        self.nueva_conversacion = nueva_conversacion
        self.detener_generacion = detener_generacion
        self.cola: queue.Queue[tuple[str, object]] = queue.Queue()
        self.ocupado = False
        self._mensajes: list[dict[str, str]] = []
        self._texto_respuesta = ""
        self._etiqueta_respuesta: tk.Label | None = None
        self._placeholder_activo = True
        self._generacion_cancelada = False

        root.title(titulo)
        root.geometry("1180x780")
        root.minsize(940, 620)
        root.configure(bg=_COLORES["background"])

        self._crear_distribucion()
        self._crear_barra_lateral()
        self._crear_encabezado()
        self._crear_area_conversacion()
        self._crear_compositor()

        if mensaje_inicial:
            self._agregar_mensaje("assistant", mensaje_inicial)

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
            text="✦",
            bg=_COLORES["primary"],
            fg="white",
            font=(_FUENTE, 14, "bold"),
            width=2,
            height=1,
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
            fg="white",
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
            bg="#E2E4FA",
            fg=_COLORES["secondary"],
            active_bg="#E2E4FA",
            font=(_FUENTE, 9),
            anchor="w",
            padx=10,
            pady=9,
        )
        self.chat_actual.pack(fill=tk.X, padx=10)

        pie_lateral = tk.Frame(self.lateral, bg=_COLORES["sidebar"])
        pie_lateral.pack(side=tk.BOTTOM, fill=tk.X, padx=18, pady=17)
        tk.Label(
            pie_lateral,
            text="●  Ollama local",
            bg=_COLORES["sidebar"],
            fg=_COLORES["secondary"],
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
            text="Gemma 3 · 4B",
            bg=_COLORES["surface_alt"],
            fg=_COLORES["secondary"],
            font=(_FUENTE, 9, "bold"),
            padx=11,
            pady=7,
        )
        modelo.pack(side=tk.LEFT)
        tk.Label(
            fila,
            text="●  Local",
            bg=_COLORES["surface"],
            fg="#357A58",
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
            fg=_COLORES["secondary"],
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
            fg=_COLORES["secondary"],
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
            activebackground="#C8CEE0",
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
            fg="white",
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
            fg="white",
            active_bg="#8F1C28",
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

    @staticmethod
    def _crear_boton(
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
        if state == tk.NORMAL:
            boton.bind(
                "<Enter>",
                lambda event: event.widget.configure(bg=active_bg),
            )
            boton.bind(
                "<Leave>",
                lambda event: event.widget.configure(bg=bg),
            )
        return boton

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
        ancho_ventana = self.root.winfo_width()
        if ancho_ventana < 100:
            ancho_ventana = 1180
        ancho = max(340, min(780, ancho_ventana - 390))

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
            burbuja.pack(side=tk.RIGHT, padx=(ancho // 4, 0))
        else:
            contenido = tk.Frame(fila, bg=_COLORES["background"])
            contenido.pack(side=tk.LEFT, fill=tk.X, expand=True)

            if rol == "error":
                insignia = "!"
                color_insignia = _COLORES["error"]
                etiqueta = "Aviso"
                color_texto = _COLORES["error"]
            else:
                insignia = "✦"
                color_insignia = _COLORES["primary"]
                etiqueta = "THANIA"
                color_texto = _COLORES["text"]

            tk.Label(
                contenido,
                text=insignia,
                bg=color_insignia,
                fg="white",
                font=(_FUENTE, 9, "bold"),
                width=2,
                height=1,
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

        if rol in ("user", "assistant"):
            self._mensajes.append({"role": rol, "content": texto})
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
            self.entrada.configure(fg=_COLORES["text"])
            self._placeholder_activo = False

    def _poner_placeholder(self, event: tk.Event | None) -> None:
        """Restaura el texto de ayuda si el compositor queda vacío."""
        if event is not None and event.widget is not self.entrada:
            return
        if not self.entrada.get("1.0", "end-1c").strip():
            self.entrada.delete("1.0", tk.END)
            self.entrada.insert("1.0", "Escribe un mensaje…")
            self.entrada.configure(fg=_COLORES["muted"])
            self._placeholder_activo = True

    def _al_presionar_enter(self, event: tk.Event) -> str | None:
        """Envía con Enter y conserva Shift+Enter para insertar saltos de línea."""
        if event.state & 0x0001:
            return None
        self.enviar()
        return "break"

    def enviar(self) -> None:
        """Valida el texto y procesa el mensaje en un hilo de trabajo."""
        if self.ocupado or self._placeholder_activo:
            return

        texto = self.entrada.get("1.0", "end-1c").strip()
        if not texto:
            return

        self.entrada.delete("1.0", tk.END)
        self._placeholder_activo = False
        self.entrada.configure(fg=_COLORES["text"])
        self.ocupado = True
        self._generacion_cancelada = False
        self._actualizar_estado_botones()
        self._agregar_mensaje("user", texto)
        self._texto_respuesta = ""
        self._etiqueta_respuesta = self._agregar_mensaje("assistant", "")
        self._actualizar_titulo_chat(texto)

        log_process("interface.chat_ui", f"Mensaje recibido; caracteres={len(texto)}", status="RUN")
        threading.Thread(
            target=self._ejecutar,
            args=(texto,),
            daemon=True,
        ).start()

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

    def detener(self) -> None:
        """Cancela inmediatamente la respuesta activa."""
        if not self.ocupado:
            return

        self._generacion_cancelada = True
        if self.detener_generacion is not None:
            try:
                self.detener_generacion()
            except Exception as error:
                self.cola.put(("error", str(error)))

        self.cola.put(("detenido", None))

    def _ejecutar(self, texto: str) -> None:
        """Invoca el callback de conversación desde el hilo de trabajo."""
        log_process("interface.chat_ui", "Hilo de respuesta iniciado", status="RUN")
        try:
            self.al_enviar(texto, self.mostrar)
        except Exception as error:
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
        if self.ocupado or self.nueva_conversacion is None:
            return

        self.ocupado = True
        self._actualizar_estado_botones()
        log_process("interface.chat_ui", "Solicitando una conversación nueva", status="RUN")
        threading.Thread(
            target=self._crear_nueva_conversacion,
            daemon=True,
        ).start()

    def _crear_nueva_conversacion(self) -> None:
        """Obtiene el saludo inicial de la nueva conversación."""
        try:
            bienvenida = self.nueva_conversacion()
            if not isinstance(bienvenida, str):
                raise TypeError("La nueva conversación debe devolver texto")
        except Exception as error:
            log_process(
                "interface.chat_ui",
                f"No se pudo crear una conversación: {type(error).__name__}: {error}",
                status="ERROR",
            )
            self.cola.put(("error_nuevo_chat", str(error)))
        else:
            self.cola.put(("nuevo_chat", bienvenida))

    def _actualizar_estado_botones(self) -> None:
        """Refleja en los controles si hay una operación activa."""
        estado = tk.DISABLED if self.ocupado else tk.NORMAL
        self.boton_enviar.configure(state=estado)
        self.boton_detener.configure(
            state=tk.NORMAL if self.ocupado else tk.DISABLED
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
                    self._texto_respuesta += str(dato)
                    if self._etiqueta_respuesta is not None:
                        self._etiqueta_respuesta.configure(
                            text=self._texto_respuesta
                        )
                    if self._mensajes and self._mensajes[-1]["role"] == "assistant":
                        self._mensajes[-1]["content"] = self._texto_respuesta
                    self._desplazar_al_final()
                elif tipo == "error":
                    self._agregar_mensaje("error", str(dato))
                elif tipo == "fin":
                    self.ocupado = False
                    self._actualizar_estado_botones()
                    self.entrada.focus_set()
                elif tipo == "detenido":
                    if self._etiqueta_respuesta is not None:
                        texto_actual = self._texto_respuesta
                        texto_nuevo = (
                            texto_actual.rstrip() + "\n\n■ Respuesta detenida."
                            if texto_actual.strip()
                            else "■ Respuesta detenida."
                        )
                        self._etiqueta_respuesta.configure(text=texto_nuevo)
                        self._texto_respuesta = texto_nuevo
                    if self._mensajes and self._mensajes[-1]["role"] == "assistant":
                        self._mensajes[-1]["content"] = self._texto_respuesta
                    self.ocupado = False
                    self._actualizar_estado_botones()
                    self.entrada.focus_set()
                elif tipo == "nuevo_chat":
                    self._reiniciar_vista(str(dato))
                elif tipo == "error_nuevo_chat":
                    self._agregar_mensaje("error", str(dato))
                    self.ocupado = False
                    self._actualizar_estado_botones()
        except queue.Empty:
            pass

        self.root.after(40, self.revisar_cola)

    def _reiniciar_vista(self, bienvenida: str) -> None:
        """Reemplaza la conversación visible tras un reinicio exitoso."""
        for widget in self.contenedor_mensajes.winfo_children():
            widget.destroy()
        self._mensajes.clear()
        self._etiqueta_respuesta = None
        self._texto_respuesta = ""
        self.chat_actual.configure(text="●   Nueva conversación")
        self._agregar_mensaje("assistant", bienvenida)
        self.ocupado = False
        self._actualizar_estado_botones()
        self.entrada.focus_set()
