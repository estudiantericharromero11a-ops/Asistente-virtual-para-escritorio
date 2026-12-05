"""Adaptador que expone las operaciones de IA mediante el contrato del Core."""

from collections.abc import Callable

from core.contracts import EventHandler, ModuleEvent, ModuleRequest, ModuleResponse
from core.process_log import log_process, print_stage
from modules.job_module.intent import (
    detectar_busqueda_empleo,
    parse_job_command,
)
from modules.memory_module import MemoryModule, is_memory_command
from modules.model_settings import (
    ModelPreferences,
    list_local_models,
    load_model_preferences,
    models_for_role,
)

if __package__:
    from .chat_context import ContextoChat
    from .intent_classifier import detectar_intenciones_media
    from .ollama_server import detener_ollama, iniciar_ollama
    from .stop_control import ControlGeneracion, es_comando_silencio
else:
    from modules.IA_module.chat_context import ContextoChat
    from modules.IA_module.intent_classifier import detectar_intenciones_media
    from modules.IA_module.ollama_server import detener_ollama, iniciar_ollama
    from modules.IA_module.stop_control import ControlGeneracion, es_comando_silencio


class IAModule:
    """Implementa el contrato genérico del Core para las capacidades de IA."""

    module_id = "ia"

    def __init__(
        self,
        memoria: MemoryModule | None = None,
        model_preferences: ModelPreferences | None = None,
        memory_dispatcher: Callable[[ModuleRequest], ModuleResponse] | None = None,
    ) -> None:
        """Prepara el adaptador sin iniciar todavía recursos externos.

        Returns:
            None.
        """
        self._proceso = None
        self._contexto = None
        self._control_generacion = ControlGeneracion()
        self._memoria = memoria
        self._model_preferences = model_preferences or load_model_preferences()
        self._memory_dispatcher = memory_dispatcher

    def start(self) -> None:
        """Inicia Ollama y prepara el contexto conversacional.

        Returns:
            None.
        """
        log_process("ia.adapter", "Preparando el módulo de inteligencia artificial", status="RUN")
        self._proceso = iniciar_ollama()
        try:
            self._resolve_installed_models()
            self._contexto = ContextoChat(
                self._control_generacion,
                self._memoria,
                self._model_preferences,
                memory_dispatcher=self._memory_dispatcher,
            )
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

    def _resolve_installed_models(self) -> None:
        """Ajusta preferencias obsoletas a los modelos instalados localmente."""
        try:
            installed = list_local_models()
        except RuntimeError as error:
            log_process(
                "ia.adapter",
                f"No se pudo validar el catálogo de modelos: {error}",
                status="WARN",
            )
            return

        chat_models = models_for_role(installed, "chat")
        if not chat_models:
            raise RuntimeError(
                "Ollama no tiene modelos de conversación instalados. "
                "Instala uno con 'ollama pull <modelo>' y vuelve a iniciar THANIA."
            )
        chat_names = {model.name for model in chat_models}
        if self._model_preferences.chat_model not in chat_names:
            previous = self._model_preferences.chat_model
            self._model_preferences.chat_model = chat_models[0].name
            log_process(
                "ia.adapter",
                f"El modelo '{previous}' no está instalado; se usará "
                f"'{self._model_preferences.chat_model}' en esta sesión",
                status="WARN",
            )

        classification_models = models_for_role(installed, "classification")
        classification_names = {model.name for model in classification_models}
        if self._model_preferences.classification_model not in classification_names:
            self._model_preferences.classification_model = (
                self._model_preferences.chat_model
            )
            log_process(
                "ia.adapter",
                "El modelo de clasificación configurado no está instalado; "
                "se usará el modelo de conversación en esta sesión",
                status="WARN",
            )

        embedding_names = {
            model.name for model in models_for_role(installed, "embedding")
        }
        if (
            self._model_preferences.embedding_model
            and self._model_preferences.embedding_model not in embedding_names
        ):
            log_process(
                "ia.adapter",
                "El modelo de embeddings configurado no está instalado; elige "
                "uno instalado o desactiva la memoria desde Ajustes de IA",
                status="WARN",
            )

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
            contexto_nuevo = ContextoChat(
                self._control_generacion,
                self._memoria,
                self._model_preferences,
                memory_dispatcher=self._memory_dispatcher,
            )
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

            if is_memory_command(texto):
                if self._memory_dispatcher is None and self._memoria is None:
                    raise RuntimeError("El módulo de memoria no está configurado")
                respuesta_memoria = self._dispatch_memory(
                    ModuleRequest("command", {"text": texto})
                )
                respuesta_texto = respuesta_memoria.payload.get("text")
                if not isinstance(respuesta_texto, str):
                    raise TypeError("El módulo de memoria debe devolver texto")
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name="chat.chunk",
                            payload={"text": respuesta_texto},
                        )
                    )
                return ModuleResponse({"text": respuesta_texto})

            comando_empleo = parse_job_command(texto)
            if comando_empleo is not None:
                nombre_evento, payload = comando_empleo
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name=nombre_evento,
                            payload=payload,
                        )
                    )
                return ModuleResponse({"intent": nombre_evento, "query": ""})

            self._control_generacion.reiniciar()

            partes = []
            print_stage(1, 3, "Analizando la solicitud")
            log_process(
                "ia.adapter",
                f"Procesando mensaje; caracteres_entrada={len(texto)}",
                status="RUN",
            )

            consulta_empleo = detectar_busqueda_empleo(
                texto,
                model=self._model_preferences.classification_model,
            )
            if self._control_generacion.esta_detenida():
                return ModuleResponse({"text": "Operación detenida."})
            if consulta_empleo is not None:
                self._contexto.registrar_accion_externa(
                    texto,
                    "job_search",
                    consulta_empleo or "según el perfil guardado",
                )
                print_stage(2, 3, "Buscando ofertas de empleo")
                log_process(
                    "ia.adapter",
                    "Solicitud de búsqueda laboral detectada",
                    status="OK",
                )
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name="jobs.search",
                            payload={"query": consulta_empleo},
                        )
                    )
                print_stage(3, 3, "Búsqueda enviada al módulo de empleo")
                return ModuleResponse(
                    {"intent": "job_search", "query": consulta_empleo}
                )

            intenciones_media = detectar_intenciones_media(
                texto,
                model=self._model_preferences.classification_model,
            )
            if self._control_generacion.esta_detenida():
                return ModuleResponse({"text": "Operación detenida."})
            if intenciones_media:
                eventos_media = {
                    "play_music": "music.enqueue_youtube",
                    "pause_music": "music.pause",
                    "resume_music": "music.resume",
                    "stop_music": "music.stop",
                    "set_volume": "music.volume",
                }
                consulta_media = " y ".join(
                    intencion.query for intencion in intenciones_media
                )
                self._contexto.registrar_accion_externa(
                    texto,
                    intenciones_media[0].action,
                    consulta_media,
                )
                print_stage(2, 3, "Ejecutando la acción solicitada")
                log_process(
                    "ia.adapter",
                    f"Intenciones detectadas: "
                    f"{', '.join(i.action for i in intenciones_media)}",
                    status="OK",
                )
                if emit is not None:
                    for intencion_media in intenciones_media:
                        payload = {}
                        if intencion_media.action == "set_volume":
                            payload = {"level": intencion_media.level}
                        elif intencion_media.action == "play_music":
                            payload = {
                                "query": intencion_media.query,
                                "track": intencion_media.track,
                                "artist": intencion_media.artist,
                            }
                        emit(
                            ModuleEvent(
                                source=self.module_id,
                                name=eventos_media[intencion_media.action],
                                payload=payload,
                            )
                        )
                print_stage(3, 3, "Acción enviada al módulo correspondiente")
                return ModuleResponse(
                    {
                        "intent": intenciones_media[0].action,
                        "query": consulta_media,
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

    def _dispatch_memory(self, request: ModuleRequest) -> ModuleResponse:
        if self._memory_dispatcher is not None:
            return self._memory_dispatcher(request)
        if self._memoria is None:
            raise RuntimeError("El módulo de memoria no está configurado")
        return self._memoria.handle(request, emit=None)

    def stop(self) -> None:
        """Cierra Ollama y elimina su servidor al terminar la aplicación.

        Returns:
            None.
        """
        log_process("ia.adapter", "Cerrando el módulo de inteligencia artificial", status="RUN")
        self._control_generacion.solicitar_detencion()
        detener_ollama(self._proceso)
        self._proceso = None
        self._contexto = None
        log_process("ia.adapter", "Módulo de inteligencia artificial cerrado", status="OK")
