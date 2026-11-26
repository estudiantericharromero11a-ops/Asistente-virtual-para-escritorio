"""Adaptador que expone las operaciones de IA mediante el contrato del Core."""

from core.contracts import EventHandler, ModuleEvent, ModuleRequest, ModuleResponse
from core.process_log import log_process, print_stage

if __package__:
    from .chat_context import ContextoChat
    from .intent_classifier import detectar_intencion_media
    from .ollama_server import detener_ollama, iniciar_ollama
    from .stop_control import ControlGeneracion, es_comando_silencio
else:
    from modules.IA_module.chat_context import ContextoChat
    from modules.IA_module.intent_classifier import detectar_intencion_media
    from modules.IA_module.ollama_server import detener_ollama, iniciar_ollama
    from modules.IA_module.stop_control import ControlGeneracion, es_comando_silencio


class IAModule:
    """Implementa el contrato genérico del Core para las capacidades de IA."""

    module_id = "ia"

    def __init__(self) -> None:
        """Prepara el adaptador sin iniciar todavía recursos externos.

        Returns:
            None.
        """
        self._proceso = None
        self._contexto = None
        self._control_generacion = ControlGeneracion()

    def start(self) -> None:
        """Inicia Ollama y prepara el contexto conversacional.

        Returns:
            None.
        """
        log_process("ia.adapter", "Preparando el módulo de inteligencia artificial", status="RUN")
        self._proceso = iniciar_ollama()
        try:
            self._contexto = ContextoChat(self._control_generacion)
            log_process("ia.adapter", "Contexto de conversación preparado", status="OK")
        except Exception as start_error:
            log_process(
                "ia.adapter",
                f"Falló la preparación del contexto: {type(start_error).__name__}",
                status="ERROR",
            )
            if self._proceso is not None:
                try:
                    detener_ollama(self._proceso)
                except Exception as stop_error:
                    raise ExceptionGroup(
                        "Fallaron la preparación del contexto y el cierre de Ollama",
                        [start_error, stop_error],
                    )
                self._proceso = None
            raise

    def handle(
        self, request: ModuleRequest, emit: EventHandler | None
    ) -> ModuleResponse:
        """Procesa acciones de bienvenida o conversación.

        Args:
            request: Acción y datos recibidos mediante el contrato del Core.
            emit: Callback para publicar eventos genéricos del módulo.

        Raises:
            RuntimeError: Si el módulo todavía no está iniciado.
            ValueError: Si la acción no está soportada o falta texto válido.

        Returns:
            Respuesta genérica con el texto final de la operación.
        """
        if self._contexto is None:
            raise RuntimeError("El módulo de IA no está iniciado")

        if request.action == "welcome":
            log_process("ia.adapter", "Generando mensaje de bienvenida", status="RUN")
            texto = self._contexto.mensaje_inicial()
            log_process(
                "ia.adapter",
                f"Bienvenida generada; caracteres={len(texto)}",
                status="OK",
            )
            return ModuleResponse({"text": texto})

        if request.action == "new_chat":
            log_process("ia.adapter", "Creando una conversación nueva", status="RUN")
            self._control_generacion.reiniciar()
            contexto_nuevo = ContextoChat(self._control_generacion)
            texto = contexto_nuevo.mensaje_inicial()
            self._contexto = contexto_nuevo
            log_process("ia.adapter", "Nueva conversación preparada", status="OK")
            return ModuleResponse({"text": texto})

        if request.action == "stop":
            self._control_generacion.solicitar_detencion()
            log_process("ia.adapter", "Generación detenida por solicitud", status="WARN")
            return ModuleResponse({"text": "Conversación detenida"})

        if request.action == "chat":
            texto = request.payload.get("text")
            if not isinstance(texto, str):
                raise ValueError("La solicitud de chat requiere texto")

            if es_comando_silencio(texto):
                self._control_generacion.solicitar_detencion()
                log_process("ia.adapter", "Comando de silencio reconocido", status="WARN")
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name="chat.chunk",
                            payload={"text": "Conversación detenida."},
                        )
                    )
                return ModuleResponse({"text": "Conversación detenida."})

            self._control_generacion.reiniciar()

            partes = []
            print_stage(1, 3, "Analizando la solicitud")
            log_process(
                "ia.adapter",
                f"Procesando mensaje; caracteres_entrada={len(texto)}",
                status="RUN",
            )

            intencion_media = detectar_intencion_media(texto)
            if intencion_media is not None:
                evento = (
                    "music.play"
                    if intencion_media.action == "play_music"
                    else "youtube.search"
                )
                self._contexto.registrar_accion_externa(
                    texto,
                    intencion_media.action,
                    intencion_media.query,
                )
                print_stage(2, 3, "Ejecutando la acción solicitada")
                log_process(
                    "ia.adapter",
                    f"Intención detectada: {intencion_media.action}",
                    status="OK",
                )
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name=evento,
                            payload={"query": intencion_media.query},
                        )
                    )
                print_stage(3, 3, "Acción enviada al módulo correspondiente")
                return ModuleResponse(
                    {
                        "intent": intencion_media.action,
                        "query": intencion_media.query,
                    }
                )

            print_stage(2, 3, "Generando respuesta con Ollama")

            def emitir_fragmento(fragmento: str) -> None:
                """Acumula el texto final y publica su fragmento al Core.

                Args:
                    fragmento: Parte de la respuesta generada por el modelo.

                Returns:
                    None.
                """
                partes.append(fragmento)
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name="chat.chunk",
                            payload={"text": fragmento},
                        )
                    )

            self._contexto.responder(texto, emitir_fragmento)
            respuesta = "".join(partes)
            print_stage(3, 3, "Respuesta de THANIA completada")
            log_process(
                "ia.adapter",
                f"Respuesta generada; fragmentos={len(partes)}, "
                f"caracteres={len(respuesta)}",
                status="OK",
            )
            return ModuleResponse({"text": respuesta})

        raise ValueError(f"Acción de IA no soportada: {request.action}")

    def stop(self) -> None:
        """Cierra Ollama si este adaptador fue quien lo inició.

        Returns:
            None.
        """
        log_process("ia.adapter", "Cerrando el módulo de inteligencia artificial", status="RUN")
        if self._proceso is not None:
            detener_ollama(self._proceso)
            self._proceso = None
        self._contexto = None
        log_process("ia.adapter", "Módulo de inteligencia artificial cerrado", status="OK")
