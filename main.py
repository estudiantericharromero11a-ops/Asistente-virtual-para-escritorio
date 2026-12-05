"""Punto de entrada global de THANIA.

Desde este archivo se registra el conjunto de módulos de la aplicación.
Los módulos individuales no son los lanzadores de la aplicación completa.
"""

import threading
import tkinter as tk

from core.contracts import ModuleEvent, ModuleRequest, ModuleResponse
from core.core import Core
from core.process_log import log_process, print_banner, print_stage
from modules.interface.chat_ui import ChatUI
from modules.IA_module.adapter import IAModule
from modules.interface.youtube_settings_dialog import YOUTUBE_API_KEY_GUIDE
from modules.job_module.adapter import JobModule
from modules.memory_module import Memory, MemoryModule
from modules.music_module.adapter import MusicModule
from modules.model_settings import load_model_preferences


def main() -> None:
    """Inicia THANIA desde el lanzador global de la raíz del proyecto.

    Returns:
        None.
    """
    print_banner("THANIA | ASISTENTE PERSONAL LOCAL")
    print_stage(1, 3, "Preparando módulos y servicios")
    log_process("application", "Iniciando THANIA", status="RUN")
    core = Core()
    model_preferences = load_model_preferences()
    music_controller = MusicModule()
    job_module = JobModule(
        enabled=False,
        model_preferences=model_preferences,
    )
    memory_module = MemoryModule(model_preferences=model_preferences)
    core.register_module(memory_module)

    def dispatch_memory(request: ModuleRequest) -> ModuleResponse:
        return core.dispatch("memoria", request)

    def music_preferences() -> list[str]:
        response = dispatch_memory(ModuleRequest("list"))
        memories = response.payload.get("memories")
        if not isinstance(memories, list) or not all(
            isinstance(memory, Memory) for memory in memories
        ):
            raise TypeError("El módulo de memoria devolvió recuerdos inválidos")
        prefix = "Preferencia musical del usuario:"
        return [
            memory.content[len(prefix):].strip()
            for memory in memories
            if memory.content.startswith(prefix)
        ][:3]

    music_controller.set_music_preferences_provider(music_preferences)

    core.register_module(
        IAModule(
            memory_module,
            model_preferences,
            memory_dispatcher=dispatch_memory,
        )
    )
    core.register_module(music_controller)
    core.register_module(job_module)

    startup_cancelled = threading.Event()
    startup_worker: threading.Thread | None = None
    try:
        print_stage(2, 3, "Preparando la conversación y la interfaz")
        log_process("application", "Creando ventana de chat", status="RUN")
        root = tk.Tk()
        last_youtube_query: dict[str, str | None] = {"value": None}
        chat_ui_ref: dict[str, ChatUI | None] = {"value": None}

        def solicitar_guia_youtube(mostrar) -> ModuleResponse:
            chat_ui = chat_ui_ref["value"]
            if chat_ui is None:
                raise RuntimeError(
                    "La interfaz no está lista para mostrar la guía "
                    "de configuración de YouTube."
                )
            chat_ui.solicitar_guia_youtube()
            texto = (
                "Todavía no hay una clave de YouTube configurada. "
                "Te abrí la guía de THANIA:\n\n"
                f"{YOUTUBE_API_KEY_GUIDE}"
            )
            mostrar(texto)
            return ModuleResponse({"text": texto})

        def dispatch_music_command(texto: str, mostrar) -> ModuleResponse | None:
            if not texto.lstrip().startswith("/"):
                return None
            from modules.music_module.music_commands import parse_music_command

            command = parse_music_command(texto)
            if command is None:
                return None
            if command.action == "remember_preference":
                if not command.argument:
                    respuesta = (
                        "Uso: /music prefer <artistas, géneros o estilos que te gustan>"
                    )
                else:
                    dispatch_memory(
                        ModuleRequest(
                            "remember",
                            {
                                "text": (
                                    "Preferencia musical del usuario: "
                                    f"{command.argument}"
                                )
                            },
                        )
                    )
                    respuesta = "Guardé esa preferencia musical en la memoria de THANIA."
            elif command.action == "list_preferences":
                preferences = music_preferences()
                respuesta = (
                    "Aún no hay preferencias musicales guardadas."
                    if not preferences
                    else "Preferencias musicales guardadas:\n"
                    + "\n".join(f"- {item}" for item in preferences)
                )
            elif command.action == "skip":
                response = core.dispatch(
                    "musica",
                    ModuleRequest("skip"),
                )
                respuesta = response.payload.get("text")
                if not isinstance(respuesta, str):
                    raise TypeError("El módulo de música debe devolver texto")
            elif command.action == "queue_list":
                response = core.dispatch(
                    "musica",
                    ModuleRequest("queue_list"),
                )
                respuesta = response.payload.get("text")
                if not isinstance(respuesta, str):
                    raise TypeError("El módulo de música debe devolver texto")
            elif command.action in ("play", "queue"):
                if not command.argument:
                    respuesta = (
                        f"Uso: /{command.action} <nombre, enlace o playlist de YouTube>"
                    )
                else:
                    if not music_controller.youtube_api_key_is_configured():
                        return solicitar_guia_youtube(mostrar)
                    last_youtube_query["value"] = command.argument
                    action = (
                        "play_youtube"
                        if command.action == "play"
                        else "enqueue_youtube"
                    )
                    response = core.dispatch(
                        "musica",
                        ModuleRequest(
                            action,
                            {
                                "query": command.argument,
                                "source": command.argument,
                            },
                        ),
                    )
                    respuesta = response.payload.get("text")
                    if not isinstance(respuesta, str):
                        raise TypeError("El módulo de música debe devolver texto")
            else:
                raise ValueError(f"Comando musical no soportado: {command.action}")
            mostrar(respuesta)
            return ModuleResponse({"text": respuesta})

        def enviar(texto, mostrar):
            """Enruta un mensaje al Core y muestra los fragmentos de IA.

            Args:
                texto: Mensaje escrito por el usuario.
                mostrar: Callback de la interfaz para dibujar un fragmento.

            Returns:
                Respuesta final del modulo de IA.
            """
            respuesta_comando = dispatch_music_command(texto, mostrar)
            if respuesta_comando is not None:
                return respuesta_comando

            def mostrar_evento(evento: ModuleEvent) -> None:
                """Valida un evento de IA y envía su texto a la interfaz.

                Args:
                    evento: Evento genérico emitido durante el despacho.

                Returns:
                    None.
                """
                log_process(
                    "application",
                    f"Evento '{evento.name}' recibido desde '{evento.source}'",
                )
                if evento.source != "ia":
                    raise ValueError("El modulo de IA emitio un evento inesperado")
                if evento.name == "chat.chunk":
                    fragmento = evento.payload.get("text")
                    if not isinstance(fragmento, str):
                        raise TypeError("El evento chat.chunk debe contener texto")
                    mostrar(fragmento)
                    return

                if evento.name in (
                    "music.enqueue_youtube",
                    "music.play_youtube",
                ):
                    consulta = evento.payload.get("query")
                    if not isinstance(consulta, str) or not consulta.strip():
                        raise TypeError(
                            "El evento de música requiere una consulta"
                        )
                    last_youtube_query["value"] = consulta.strip()
                    if not music_controller.youtube_api_key_is_configured():
                        solicitar_guia_youtube(mostrar)
                        return
                    track = evento.payload.get("track")
                    artist = evento.payload.get("artist")
                    is_specific_song = (
                        isinstance(track, str)
                        and bool(track.strip())
                    ) or (
                        isinstance(artist, str)
                        and bool(artist.strip())
                    )
                    respuesta_media = core.dispatch(
                        "musica",
                        ModuleRequest(
                            "enqueue_youtube",
                            {
                                "source": consulta,
                                "use_preferences": not is_specific_song,
                            },
                        ),
                    )
                    texto_media = respuesta_media.payload.get("text")
                    if not isinstance(texto_media, str):
                        raise TypeError(
                            "El módulo de música debe devolver texto"
                        )
                    mostrar(texto_media)
                    return

                music_actions = {
                    "music.pause": "pause",
                    "music.resume": "resume",
                    "music.stop": "stop",
                }
                if evento.name in music_actions:
                    respuesta_media = core.dispatch(
                        "musica",
                        ModuleRequest(music_actions[evento.name]),
                    )
                    texto_media = respuesta_media.payload.get("text")
                    if not isinstance(texto_media, str):
                        raise TypeError(
                            "El modulo de musica debe devolver texto"
                        )
                    mostrar(texto_media)
                    return

                if evento.name == "music.volume":
                    level = evento.payload.get("level")
                    if not isinstance(level, int) or isinstance(level, bool):
                        raise TypeError("El evento music.volume requiere un nivel entero")
                    respuesta_media = core.dispatch(
                        "musica",
                        ModuleRequest("volume", {"level": level}),
                    )
                    texto_media = respuesta_media.payload.get("text")
                    if not isinstance(texto_media, str):
                        raise TypeError(
                            "El módulo de música debe devolver texto"
                        )
                    mostrar(texto_media)
                    return

                if evento.name == "jobs.search":
                    consulta = evento.payload.get("query")
                    if not isinstance(consulta, str):
                        raise TypeError(
                            "El evento jobs.search debe contener una consulta"
                        )
                    respuesta_empleos = core.dispatch(
                        "empleos",
                        ModuleRequest("search", {"query": consulta}),
                    )
                    texto_empleos = respuesta_empleos.payload.get("text")
                    if not isinstance(texto_empleos, str):
                        raise TypeError(
                            "El módulo de empleo debe devolver texto"
                        )
                    mostrar(texto_empleos)
                    return

                job_actions = {
                    "jobs.profile.get": "profile.get",
                    "jobs.profile.update": "profile.update",
                    "jobs.red_flags": "red_flags.list",
                }
                if evento.name in job_actions:
                    respuesta_empleos = core.dispatch(
                        "empleos",
                        ModuleRequest(
                            job_actions[evento.name],
                            dict(evento.payload),
                        ),
                    )
                    texto_empleos = respuesta_empleos.payload.get("text")
                    if not isinstance(texto_empleos, str):
                        raise TypeError(
                            "El módulo de empleo debe devolver texto"
                        )
                    mostrar(texto_empleos)
                    return

                raise ValueError(
                    f"Evento de IA no soportado: {evento.name}"
                )

            return core.dispatch(
                "ia",
                ModuleRequest("chat", {"text": texto}),
                emit=mostrar_evento,
            )

        def nueva_conversacion() -> str:
            """Crea un contexto de conversación nuevo mediante el Core."""
            respuesta_nueva = core.dispatch(
                "ia", ModuleRequest("new_chat")
            )
            texto = respuesta_nueva.payload.get("text")
            if not isinstance(texto, str):
                raise TypeError(
                    "El modulo de IA debe devolver texto de bienvenida"
                )
            return texto

        def detener_generacion() -> object:
            """Solicita que se cancelen la respuesta y la búsqueda laboral."""
            core.dispatch("empleos", ModuleRequest("stop"))
            return core.dispatch(
                "ia",
                ModuleRequest("stop"),
            )

        def iniciar_generacion() -> None:
            """Restablece la cancelación laboral mediante el Core."""
            core.dispatch("empleos", ModuleRequest("search.begin"))

        def open_youtube_search() -> str:
            """Abre resultados para la última canción detectada en el chat."""
            query = last_youtube_query["value"]
            if query is None:
                raise RuntimeError(
                    "Primero pide una canción en el chat para poder buscarla."
                )
            response = core.dispatch(
                "musica",
                ModuleRequest("search_youtube", {"query": query}),
            )
            text = response.payload.get("text")
            if not isinstance(text, str):
                raise TypeError(
                    "El módulo de música debe devolver texto para la búsqueda"
                )
            return text

        def save_youtube_api_key(api_key: str | None) -> None:
            """Guarda la clave de YouTube y actualiza el reproductor activo."""
            music_controller.set_youtube_api_key(api_key)

        def youtube_api_key_is_configured() -> bool:
            """Comprueba si hay una clave local sin devolver su valor."""
            return music_controller.youtube_api_key_is_configured()

        chat_ui = ChatUI(
            root,
            enviar,
            titulo="Thania",
            mensaje_inicial=(
                "THANIA está iniciando sus servicios. "
                "El chat se habilitará cuando esté listo."
            ),
            nueva_conversacion=nueva_conversacion,
            detener_generacion=detener_generacion,
            iniciar_generacion=iniciar_generacion,
            model_preferences=model_preferences,
            save_youtube_api_key=save_youtube_api_key,
            youtube_api_key_is_configured=youtube_api_key_is_configured,
            open_youtube_search=open_youtube_search,
            on_theme_change=music_controller.set_theme_colors,
            inicializando=True,
        )
        chat_ui_ref["value"] = chat_ui
        music_controller.set_status_callback(chat_ui.mostrar_notificacion)

        def cerrar_ventana() -> None:
            startup_cancelled.set()
            chat_ui.cerrar()

        root.protocol("WM_DELETE_WINDOW", cerrar_ventana)

        def preparar_servicios() -> None:
            try:
                log_process(
                    "application",
                    "Iniciando módulos en segundo plano",
                    status="RUN",
                )
                core.start()
                if startup_cancelled.is_set():
                    return
                log_process("application", "Módulos preparados", status="OK")
                log_process(
                    "application",
                    "Solicitando mensaje de bienvenida",
                    status="RUN",
                )
                respuesta = core.dispatch("ia", ModuleRequest("welcome"))
                bienvenida = respuesta.payload.get("text")
                if not isinstance(bienvenida, str):
                    raise TypeError(
                        "El modulo de IA debe devolver texto de bienvenida"
                    )
                if startup_cancelled.is_set():
                    return
                chat_ui.completar_inicio(bienvenida)
                print_stage(3, 3, "THANIA está lista")
                log_process(
                    "application",
                    "Interfaz lista; esperando actividad del usuario",
                    status="OK",
                )
            except Exception as error:
                log_process(
                    "application",
                    f"No se pudo iniciar THANIA: {type(error).__name__}: {error}",
                    status="ERROR",
                )
                chat_ui.reportar_error_inicio(str(error))

        startup_worker = threading.Thread(
            target=preparar_servicios,
            name="thania-startup",
            daemon=True,
        )
        startup_worker.start()
        root.mainloop()
        log_process("application", "Ventana cerrada por el usuario", status="OK")
    finally:
        startup_cancelled.set()
        if startup_worker is not None and startup_worker.is_alive():
            startup_worker.join()
        log_process("application", "Cerrando módulos", status="RUN")
        core.stop()
        print_banner("THANIA | SESIÓN FINALIZADA")


if __name__ == "__main__":
    main()
