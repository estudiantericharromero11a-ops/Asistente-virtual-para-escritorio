"""Arranque de la interfaz y coordinación de servicios de THANIA."""

from __future__ import annotations

import tkinter as tk
from subprocess import Popen
from threading import Event, Thread

from application.chat_router import ChatRouter
from application.module_factories import (
    register_lazy_modules,
)
from core.contracts import ModuleRequest, ModuleResponse
from core.core import Core
from core.process_log import log_process, print_banner, print_stage
from modules.interface.chat_ui import ChatUI
from modules.IA_module.conversation_store import ConversationStore
from modules.model_settings import load_model_preferences

IDLE_TIMEOUT_SECONDS = 120
WELCOME_MESSAGE = (
    "Hola, soy THANIA, tu asistente personal local. "
    "Puedo conversar contigo, ayudarte con tus recuerdos y buscar música. "
    "¿Qué te gustaría hacer?"
)


def main() -> None:
    """Prepara la interfaz y deja que Core active los módulos bajo demanda."""
    print_banner("THANIA | ASISTENTE PERSONAL LOCAL")
    print_stage(1, 3, "Preparando la aplicación")
    log_process("application", "Iniciando THANIA", status="RUN")
    core = Core(idle_timeout=IDLE_TIMEOUT_SECONDS)
    model_preferences = load_model_preferences()
    ollama_shutdown = Event()
    ollama_process: Popen | None = None
    ollama_startup_thread: Thread | None = None
    chat_ui_ref: dict[str, ChatUI | None] = {"value": None}
    conversation_store = ConversationStore()
    router = ChatRouter(core, conversation_store)

    def music_status(message: str) -> None:
        chat_ui = chat_ui_ref["value"]
        if chat_ui is not None:
            chat_ui.mostrar_estado_musica(message)

    register_lazy_modules(
        core,
        model_preferences,
        music_status_callback=music_status,
        music_preferences_provider=router.music_preferences,
        conversation_store=conversation_store,
        voice_utterance_callback=lambda text: (
            chat_ui_ref["value"].solicitar_entrada_voz(text)
            if chat_ui_ref["value"] is not None
            else None
        ),
        voice_status_callback=lambda status: (
            chat_ui_ref["value"].actualizar_estado_voz(status)
            if chat_ui_ref["value"] is not None
            else None
        ),
        voice_command_callback=lambda command, text: (
            chat_ui_ref["value"].solicitar_orden_voz(
                {
                    "kind": command.kind,
                    "action": command.action,
                    "argument": command.argument,
                    "clarification": command.clarification,
                    "confidence": command.confidence,
                },
                text,
            )
            if chat_ui_ref["value"] is not None
            else None
        ),
    )

    def detener_generacion() -> ModuleResponse:
        return core.dispatch("ia", ModuleRequest("stop"))

    def iniciar_ollama_para_sesion() -> None:
        nonlocal ollama_process
        try:
            from modules.IA_module.ollama_server import (
                iniciar_ollama,
                precargar_modelo,
            )

            ollama_process = iniciar_ollama(cancel_event=ollama_shutdown)
            if ollama_shutdown.is_set():
                return

            for model_name in dict.fromkeys(
                (
                    model_preferences.chat_model,
                    model_preferences.classification_model,
                )
            ):
                if not model_name:
                    continue
                try:
                    precargar_modelo(model_name)
                except RuntimeError as error:
                    log_process(
                        "ollama.model",
                        f"No se pudo precargar '{model_name}': {error}",
                        status="WARN",
                    )
        except Exception as error:
            if ollama_shutdown.is_set():
                return
            log_process(
                "application",
                f"No se pudo iniciar Ollama para esta sesión: "
                f"{type(error).__name__}: {error}",
                status="ERROR",
            )
            chat_ui = chat_ui_ref["value"]
            if chat_ui is not None:
                chat_ui.reportar_error_inicio(str(error))
            return
        if ollama_shutdown.is_set():
            return
        log_process(
            "application",
            "Ollama permanecerá activo hasta cerrar THANIA",
            status="OK",
        )
        chat_ui = chat_ui_ref["value"]
        if chat_ui is not None:
            try:
                state = router.conversacion_actual()
                state["welcome"] = WELCOME_MESSAGE
                chat_ui.completar_inicio(state)
            except Exception as error:
                log_process(
                    "application",
                    f"No se pudo restaurar la conversación: "
                    f"{type(error).__name__}: {error}",
                    status="ERROR",
                )
                chat_ui.reportar_error_inicio(str(error))

    try:
        core.start()
        print_stage(2, 3, "Creando la interfaz de conversación")
        log_process("application", "Creando ventana de chat", status="RUN")
        root = tk.Tk()
        chat_ui = ChatUI(
            root,
            router.enviar,
            titulo="Thania",
            mensaje_inicial="Preparando Ollama para esta sesión...",
            nueva_conversacion=router.nueva_conversacion,
            lista_conversaciones=router.conversaciones_guardadas,
            abrir_conversacion=router.abrir_conversacion,
            borrar_conversacion=router.borrar_conversacion,
            enviar_comando_musica=router.enviar_comando_musica,
            detener_generacion=detener_generacion,
            model_preferences=model_preferences,
            inicializando=True,
            music_state_provider=router.music_player_state,
            music_volume_setter=router.set_music_volume,
            music_seek_setter=router.seek_music,
            music_settings_provider=router.music_behavior_settings,
            music_settings_setter=router.update_music_behavior_settings,
            music_library_provider=router.music_library_state,
            voice_settings_setter=lambda settings: core.dispatch(
                "voz",
                ModuleRequest(
                    "set_settings",
                    {"settings": dict(settings)},
                ),
            ),
            voice_test_provider=lambda: core.dispatch(
                "voz",
                ModuleRequest("test_microphone"),
            ),
            voice_biometric_provider=lambda: core.dispatch(
                "voz",
                ModuleRequest("biometric_status"),
            ).payload,
            voice_biometric_setter=lambda payload: core.dispatch(
                "voz",
                ModuleRequest(
                    str(payload.get("action", "")),
                    payload,
                ),
            ),
        )
        chat_ui_ref["value"] = chat_ui
        router.set_music_queue_requested_callback(
            chat_ui.solicitar_mostrar_cola_musica
        )
        router.set_music_player_requested_callback(
            chat_ui.solicitar_mostrar_reproductor_musica
        )
        router.set_music_player_hidden_callback(
            chat_ui.solicitar_ocultar_reproductor_musica
        )
        router.set_music_queue_hidden_callback(
            chat_ui.solicitar_ocultar_cola_musica
        )
        router.set_music_settings_requested_callback(
            chat_ui.solicitar_mostrar_ajustes_musica
        )
        core.dispatch("voz", ModuleRequest("get_settings"))
        print_stage(3, 3, "THANIA está lista")
        log_process(
            "application",
            "Interfaz lista; iniciando Ollama en segundo plano",
            status="OK",
        )
        ollama_startup_thread = Thread(
            target=iniciar_ollama_para_sesion,
            name="thania-ollama-startup",
        )
        ollama_startup_thread.start()
        root.mainloop()
        log_process(
            "application",
            "Ventana cerrada por el usuario",
            status="OK",
        )
    finally:
        ollama_shutdown.set()
        if ollama_startup_thread is not None:
            ollama_startup_thread.join()
        log_process("application", "Cerrando módulos activos", status="RUN")
        try:
            core.stop()
        finally:
            try:
                if ollama_process is not None:
                    from modules.IA_module.ollama_server import detener_ollama

                    detener_ollama(ollama_process)
            finally:
                conversation_store.close()
        print_banner("THANIA | SESIÓN FINALIZADA")


__all__ = ["main"]
