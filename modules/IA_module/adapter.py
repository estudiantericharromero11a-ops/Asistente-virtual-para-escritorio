"""Adaptador que expone las operaciones de IA mediante el contrato del Core."""

from collections.abc import Callable

from core.contracts import EventHandler, ModuleEvent, ModuleRequest, ModuleResponse
from core.process_log import log_process, print_stage
from modules.memory_module import MemoryModule, is_memory_command
from modules.model_settings import (
    ModelPreferences,
    list_local_models,
    load_model_preferences,
    models_for_role,
    resolve_installed_model_name,
)
from .conversation_store import ConversationStore

if __package__:
    from .chat_context import ContextoChat
    from .intent_classifier import (
        MediaIntent,
        clasificar_solicitudes_compuestas,
        detectar_intenciones_media,
        es_inicio_orden_musical,
        separar_solicitudes_compuestas,
    )
    from .ollama_server import detener_ollama, iniciar_ollama
    from .stop_control import ControlGeneracion, es_comando_silencio
else:
    from modules.IA_module.chat_context import ContextoChat
    from modules.IA_module.intent_classifier import (
        MediaIntent,
        clasificar_solicitudes_compuestas,
        detectar_intenciones_media,
        es_inicio_orden_musical,
        separar_solicitudes_compuestas,
    )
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
        conversation_store: ConversationStore | None = None,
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
        self._conversation_store = conversation_store

    def start(self) -> None:
        """Inicia Ollama y prepara el contexto conversacional.

        Returns:
            None.
        """
        log_process("ia.adapter", "Preparando el módulo de inteligencia artificial", status="RUN")
        self._proceso = iniciar_ollama()
        try:
            self._resolve_installed_models()
            if self._contexto is None:
                self._contexto = ContextoChat(
                    self._control_generacion,
                    self._memoria,
                    self._model_preferences,
                    memory_dispatcher=self._memory_dispatcher,
                    conversation_store=self._conversation_store,
                    restore_latest=True,
                )
            else:
                self._contexto.recargar_historial()
            self._control_generacion.reiniciar()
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

        resolved_chat = resolve_installed_model_name(
            self._model_preferences.chat_model,
            installed,
            "chat",
        )
        if resolved_chat is None:
            chat_models = models_for_role(installed, "chat")
            if not chat_models:
                raise RuntimeError(
                    "Ollama no tiene modelos de conversación instalados. "
                    "Instala uno con 'ollama pull <modelo>' y vuelve a iniciar THANIA."
                )
            previous = self._model_preferences.chat_model
            self._model_preferences.chat_model = chat_models[0].name
            log_process(
                "ia.adapter",
                f"El modelo '{previous}' no está instalado; se usará "
                f"'{self._model_preferences.chat_model}' en esta sesión",
                status="WARN",
            )
        resolved_classification = resolve_installed_model_name(
            self._model_preferences.classification_model,
            installed,
            "classification",
        )
        if resolved_classification is None:
            self._model_preferences.classification_model = (
                self._model_preferences.chat_model
            )
            log_process(
                "ia.adapter",
                "El modelo de clasificación configurado no está instalado; "
                "se usará el modelo de conversación en esta sesión",
                status="WARN",
            )

        resolved_embedding = resolve_installed_model_name(
            self._model_preferences.embedding_model,
            installed,
            "embedding",
        ) if self._model_preferences.embedding_model else None
        if self._model_preferences.embedding_model and resolved_embedding is None:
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
                conversation_store=self._conversation_store,
            )
            texto = contexto_nuevo.mensaje_inicial()
            self._contexto = contexto_nuevo
            log_process("ia.adapter", "Nueva conversación preparada", status="OK")
            return ModuleResponse(
                {
                    "text": texto,
                    **self._conversation_state(contexto_nuevo),
                }
            )

        if request.action == "current_chat":
            return ModuleResponse(self._conversation_state(self._contexto))

        if request.action == "open_chat":
            conversation_id = request.payload.get("id")
            if not isinstance(conversation_id, str):
                raise ValueError("La solicitud requiere el ID de una conversación")
            contexto = ContextoChat(
                self._control_generacion,
                self._memoria,
                self._model_preferences,
                memory_dispatcher=self._memory_dispatcher,
                conversation_store=self._conversation_store,
                conversation_id=conversation_id,
            )
            self._contexto = contexto
            return ModuleResponse(self._conversation_state(contexto))

        if request.action == "delete_chat":
            conversation_id = request.payload.get("id")
            if not isinstance(conversation_id, str):
                raise ValueError("La solicitud requiere el ID de una conversación")
            if self._conversation_store is None:
                raise RuntimeError("El almacenamiento de conversaciones no está configurado")
            if not self._conversation_store.delete(conversation_id):
                raise ValueError("La conversación que intentas borrar ya no existe")
            if self._contexto.conversation_id == conversation_id:
                latest = self._conversation_store.latest()
                if latest is not None:
                    self._contexto = ContextoChat(
                        self._control_generacion,
                        self._memoria,
                        self._model_preferences,
                        memory_dispatcher=self._memory_dispatcher,
                        conversation_store=self._conversation_store,
                        conversation_id=latest.id,
                    )
                else:
                    self._contexto = ContextoChat(
                        self._control_generacion,
                        self._memoria,
                        self._model_preferences,
                        memory_dispatcher=self._memory_dispatcher,
                        conversation_store=self._conversation_store,
                    )
            return ModuleResponse(self._conversation_state(self._contexto))

        if request.action == "record_turn":
            user_text = request.payload.get("user_text")
            assistant_text = request.payload.get("assistant_text")
            if not isinstance(user_text, str) or not isinstance(assistant_text, str):
                raise ValueError("El turno requiere texto de usuario y de THANIA")
            self._contexto.registrar_turno(user_text, assistant_text)
            return ModuleResponse({"saved": True})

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
                self._contexto.registrar_turno(texto, respuesta_texto)
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name="chat.chunk",
                            payload={"text": respuesta_texto},
                        )
                    )
                return ModuleResponse({"text": respuesta_texto})

            self._control_generacion.reiniciar()

            partes = []

            def emitir_fragmento(fragmento: str) -> None:
                partes.append(fragmento)
                if emit is not None:
                    emit(
                        ModuleEvent(
                            source=self.module_id,
                            name="chat.chunk",
                            payload={"text": fragmento},
                        )
                    )

            print_stage(1, 3, "Analizando la solicitud")
            log_process(
                "ia.adapter",
                f"Procesando mensaje; caracteres_entrada={len(texto)}",
                status="RUN",
            )

            solicitudes = separar_solicitudes_compuestas(texto)
            es_mixto = len(solicitudes) > 1 and any(
                not es_inicio_orden_musical(solicitud)
                for solicitud in solicitudes
            )
            if es_mixto:
                tareas_compuestas = clasificar_solicitudes_compuestas(
                    texto,
                    model=self._model_preferences.classification_model,
                )
                intenciones_media = tuple(
                    intencion
                    for _solicitud, intencion in tareas_compuestas
                    if intencion is not None
                )
            else:
                tareas_compuestas = ()
                intenciones_media = detectar_intenciones_media(
                    texto,
                    model=self._model_preferences.classification_model,
                )
            if self._control_generacion.esta_detenida():
                return ModuleResponse({"text": "Operación detenida."})
            if intenciones_media:
                eventos_media = {
                    "play_music": "music.enqueue",
                    "pause_music": "music.pause",
                    "resume_music": "music.resume",
                    "stop_music": "music.stop",
                    "set_volume": "music.volume",
                }
                consulta_media = " y ".join(
                    intencion.query for intencion in intenciones_media
                )
                es_mensaje_compuesto = (
                    len(tareas_compuestas) > 1
                    and any(
                        intencion is None
                        for _solicitud, intencion in tareas_compuestas
                    )
                )
                if not es_mensaje_compuesto:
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
                if es_mensaje_compuesto:
                    for solicitud, intencion_media in tareas_compuestas:
                        if intencion_media is None:
                            self._contexto.responder(
                                solicitud,
                                emitir_fragmento,
                            )
                            continue
                        if emit is not None:
                            emit(
                                ModuleEvent(
                                    source=self.module_id,
                                    name=eventos_media[intencion_media.action],
                                    payload=self._payload_intencion_media(
                                        intencion_media
                                    ),
                                )
                            )
                    print_stage(
                        3,
                        3,
                        "Tareas completadas en el orden solicitado",
                    )
                    return ModuleResponse(
                        {
                            "intent": "compound",
                            "query": consulta_media,
                            "text": "".join(partes),
                        }
                    )
                if emit is not None:
                    for intencion_media in intenciones_media:
                        emit(
                            ModuleEvent(
                                source=self.module_id,
                                name=eventos_media[intencion_media.action],
                                payload=self._payload_intencion_media(
                                    intencion_media
                                ),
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

    @staticmethod
    def _payload_intencion_media(
        intencion: MediaIntent,
    ) -> dict[str, object]:
        if intencion.action == "set_volume":
            return {"level": intencion.level}
        if intencion.action == "play_music":
            payload: dict[str, object] = {
                "query": intencion.query,
                "track": intencion.track,
                "artist": intencion.artist,
            }
            if intencion.single_track:
                payload["single_track"] = True
            return payload
        return {}

    def _dispatch_memory(self, request: ModuleRequest) -> ModuleResponse:
        if self._memory_dispatcher is not None:
            return self._memory_dispatcher(request)
        if self._memoria is None:
            raise RuntimeError("El módulo de memoria no está configurado")
        return self._memoria.handle(request, emit=None)

    @staticmethod
    def _conversation_state(contexto: ContextoChat) -> dict[str, object]:
        return {
            "id": contexto.conversation_id,
            "title": contexto.conversation_title,
            "messages": list(contexto.conversation_messages),
        }

    def stop(self) -> None:
        """Descarga el adaptador sin cerrar Ollama durante la sesión.

        Returns:
            None.
        """
        log_process("ia.adapter", "Cerrando el módulo de inteligencia artificial", status="RUN")
        self._control_generacion.solicitar_detencion()
        # Ollama y keep_alive=-1 mantienen el modelo cargado. detener_ollama
        # se ejecuta una sola vez al cerrar THANIA desde application.bootstrap.
        log_process("ia.adapter", "Módulo de inteligencia artificial cerrado", status="OK")
