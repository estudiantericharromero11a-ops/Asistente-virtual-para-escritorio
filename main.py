"""Punto de entrada global de THANIA.

Desde este archivo se registra el conjunto de módulos de la aplicación.
Los módulos individuales no son los lanzadores de la aplicación completa.
"""

import tkinter as tk

from core.contracts import ModuleEvent, ModuleRequest, ModuleResponse
from core.core import Core
from core.process_log import log_process, print_banner, print_stage
from modules.interface.chat_ui import ChatUI
from modules.IA_module.adapter import IAModule
from modules.job_module.adapter import JobModule
from modules.memory_module import MemoryModule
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
    job_module = JobModule(
        enabled=False,
        model_preferences=model_preferences,
    )
    memory_module = MemoryModule(model_preferences=model_preferences)
    core.register_module(memory_module)

    def dispatch_memory(request: ModuleRequest) -> ModuleResponse:
        return core.dispatch("memoria", request)

    core.register_module(
        IAModule(
            memory_module,
            model_preferences,
            memory_dispatcher=dispatch_memory,
        )
    )
    core.register_module(MusicModule())
    core.register_module(job_module)

    try:
        core.start()
        print_stage(2, 3, "Preparando la conversación y la interfaz")
        log_process("application", "Módulos preparados", status="OK")
        log_process("application", "Solicitando mensaje de bienvenida", status="RUN")
        respuesta = core.dispatch("ia", ModuleRequest("welcome"))
        bienvenida = respuesta.payload.get("text")
        if not isinstance(bienvenida, str):
            raise TypeError("El modulo de IA debe devolver texto de bienvenida")

        log_process("application", "Creando ventana de chat", status="RUN")
        root = tk.Tk()

        def enviar(texto, mostrar):
            """Enruta un mensaje al Core y muestra los fragmentos de IA.

            Args:
                texto: Mensaje escrito por el usuario.
                mostrar: Callback de la interfaz para dibujar un fragmento.

            Returns:
                Respuesta final del modulo de IA.
            """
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

                if evento.name in ("music.play", "youtube.search"):
                    consulta = evento.payload.get("query")
                    if not isinstance(consulta, str):
                        raise TypeError(
                            "La señal multimedia debe contener una consulta"
                        )
                    respuesta_media = core.dispatch(
                        "musica",
                        ModuleRequest("play", {"query": consulta}),
                    )
                    texto_media = respuesta_media.payload.get("text")
                    if not isinstance(texto_media, str):
                        raise TypeError(
                            "El modulo de musica debe devolver texto"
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

        ChatUI(
            root,
            enviar,
            titulo="Thania",
            mensaje_inicial=bienvenida,
            nueva_conversacion=nueva_conversacion,
            detener_generacion=detener_generacion,
            iniciar_generacion=iniciar_generacion,
            model_preferences=model_preferences,
        )
        print_stage(3, 3, "THANIA está lista")
        log_process(
            "application", "Interfaz lista; esperando actividad del usuario", status="OK"
        )
        root.mainloop()
        log_process("application", "Ventana cerrada por el usuario", status="OK")
    finally:
        log_process("application", "Cerrando módulos", status="RUN")
        core.stop()
        print_banner("THANIA | SESIÓN FINALIZADA")


if __name__ == "__main__":
    main()
