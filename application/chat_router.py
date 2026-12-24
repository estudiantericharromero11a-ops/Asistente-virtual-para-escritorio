"""Enrutamiento de mensajes de chat hacia los módulos de THANIA."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

from core.contracts import ModuleEvent, ModuleRequest, ModuleResponse
from core.core import Core
from core.process_log import log_process
from modules.IA_module.stop_control import es_comando_silencio
from modules.IA_module.conversation_store import ConversationStore

if TYPE_CHECKING:
    from modules.music_module.music_commands import MusicCommand

_LONGFORM_REQUEST = re.compile(
    r"\b(?:mix(?:es)?|mezcla(?:s)?|medley|playlists?|"
    r"listas?\s+de\s+reproducci[oó]n|radio|"
    r"compilaci[oó]n|recopilaci[oó]n|full album|"
    r"(?:[aá]lbum|disco)\s+completo|v[ií]deo(?:\s+completo)?)\b",
    re.IGNORECASE,
)


class ChatRouter:
    """Conecta el chat con IA y coordina las acciones emitidas por IA."""

    def __init__(
        self,
        core: Core,
        conversation_store: ConversationStore | None = None,
    ) -> None:
        self._core = core
        self._conversation_store = conversation_store
        self._active_conversation_id: str | None = None
        self._music_queue_requested: Callable[[], None] | None = None
        self._music_queue_hidden: Callable[[], None] | None = None
        self._music_settings_requested: Callable[[], None] | None = None
        self._music_player_requested: Callable[[], None] | None = None
        self._music_player_hidden: Callable[[], None] | None = None

    def set_music_queue_requested_callback(
        self,
        callback: Callable[[], None] | None,
    ) -> None:
        """Conecta la orden de mostrar la cola con la ventana de música."""
        self._music_queue_requested = callback

    def set_music_player_requested_callback(
        self,
        callback: Callable[[], None] | None,
    ) -> None:
        """Conecta la orden de mostrar el reproductor gráfico."""
        self._music_player_requested = callback

    def set_music_player_hidden_callback(
        self,
        callback: Callable[[], None] | None,
    ) -> None:
        """Conecta la orden de ocultar el reproductor gráfico."""
        self._music_player_hidden = callback

    def set_music_queue_hidden_callback(
        self,
        callback: Callable[[], None] | None,
    ) -> None:
        self._music_queue_hidden = callback

    def set_music_settings_requested_callback(
        self,
        callback: Callable[[], None] | None,
    ) -> None:
        self._music_settings_requested = callback

    def enviar(
        self,
        texto: str,
        mostrar: Callable[[str], None],
        *,
        source: str = "text",
    ) -> ModuleResponse:
        """Resuelve comandos locales o envía el mensaje al módulo de IA."""
        if es_comando_silencio(texto):
            response = self._pause_music_for_silence(mostrar)
            if response is not None:
                return response
            return self._dispatch_ai_chat(texto, mostrar, source)

        respuesta_comando = self._dispatch_music_command(texto, mostrar)
        if respuesta_comando is not None:
            self._registrar_turno_musical(texto, respuesta_comando)
            return respuesta_comando

        return self._dispatch_ai_chat(texto, mostrar, source)

    def enviar_comando_musica(
        self,
        texto: str,
        mostrar: Callable[[str], None],
    ) -> ModuleResponse:
        """Envía órdenes desde los controles musicales sin añadirlas al chat."""
        response = self._dispatch_music_command(texto, mostrar)
        if response is None:
            raise ValueError("El control no generó un comando musical válido")
        return response

    def _dispatch_ai_chat(
        self,
        texto: str,
        mostrar: Callable[[str], None],
        source: str = "text",
    ) -> ModuleResponse:
        return self._core.dispatch(
            "ia",
            ModuleRequest("chat", {"text": texto}),
            emit=lambda evento: self._handle_ai_event(
                evento,
                mostrar,
                requested_text=texto,
            ),
        )

    def _pause_music_for_silence(
        self,
        mostrar: Callable[[str], None],
    ) -> ModuleResponse | None:
        if self._core.is_module_active("musica") is not True:
            return None
        state = self.music_player_state()
        if not state["active"] or state["paused"]:
            return None
        response = self._core.dispatch(
            "musica",
            ModuleRequest("pause"),
        )
        response_text = self._require_text(response, "música")
        mostrar(response_text)
        return ModuleResponse({"text": response_text})

    def nueva_conversacion(self) -> dict[str, object]:
        """Crea una conversación nueva mediante el módulo de IA."""
        response = self._core.dispatch("ia", ModuleRequest("new_chat"))
        text = response.payload.get("text")
        if not isinstance(text, str):
            raise TypeError("El módulo de IA debe devolver texto de bienvenida")
        state = self._require_conversation_state(response)
        self._active_conversation_id = state["id"]
        return {**state, "text": text}

    def conversaciones_guardadas(self) -> list[dict[str, str]]:
        if self._conversation_store is None:
            raise RuntimeError("El almacenamiento de conversaciones no está configurado")
        return [
            {
                "id": conversation.id,
                "title": conversation.title,
                "updated_at": conversation.updated_at,
            }
            for conversation in self._conversation_store.list_conversations()
        ]

    def conversacion_actual(self) -> dict[str, object]:
        response = self._core.dispatch("ia", ModuleRequest("current_chat"))
        state = self._require_conversation_state(response)
        self._active_conversation_id = state["id"]
        return state

    def abrir_conversacion(self, conversation_id: str) -> dict[str, object]:
        response = self._core.dispatch(
            "ia",
            ModuleRequest("open_chat", {"id": conversation_id}),
        )
        state = self._require_conversation_state(response)
        self._active_conversation_id = state["id"]
        return state

    def borrar_conversacion(self, conversation_id: str) -> dict[str, object]:
        response = self._core.dispatch(
            "ia",
            ModuleRequest("delete_chat", {"id": conversation_id}),
        )
        state = self._require_conversation_state(response)
        self._active_conversation_id = state["id"]
        return state

    def _registrar_turno_musical(
        self,
        texto_usuario: str,
        response: ModuleResponse,
    ) -> None:
        conversation_id = self._active_conversation_id
        respuesta = response.payload.get("text")
        if conversation_id is None or not isinstance(respuesta, str):
            return
        if self._core.is_module_active("ia") is True:
            self._core.dispatch(
                "ia",
                ModuleRequest(
                    "record_turn",
                    {"user_text": texto_usuario, "assistant_text": respuesta},
                ),
                log_request=False,
            )
        elif self._conversation_store is not None:
            self._conversation_store.append_turn(
                conversation_id,
                texto_usuario,
                respuesta,
            )

    @staticmethod
    def _require_conversation_state(
        response: ModuleResponse,
    ) -> dict[str, object]:
        conversation_id = response.payload.get("id")
        title = response.payload.get("title")
        messages = response.payload.get("messages")
        if conversation_id is not None and not isinstance(conversation_id, str):
            raise TypeError("La conversación debe devolver un ID válido")
        if not isinstance(title, str):
            raise TypeError("La conversación debe devolver un título")
        if not isinstance(messages, list) or any(
            not isinstance(message, dict)
            or not isinstance(message.get("role"), str)
            or message.get("role") not in {"user", "assistant"}
            or not isinstance(message.get("content"), str)
            for message in messages
        ):
            raise TypeError("La conversación debe devolver mensajes válidos")
        return {
            "id": conversation_id,
            "title": title,
            "messages": messages,
        }

    def music_player_state(self) -> dict[str, object]:
        """Obtiene el estado tipado que consume la interfaz del reproductor."""
        response = self._core.dispatch(
            "musica",
            ModuleRequest("player_state"),
            log_request=False,
        )
        title = response.payload.get("title")
        duration = response.payload.get("duration")
        elapsed = response.payload.get("elapsed")
        paused = response.payload.get("paused")
        queued = response.payload.get("queued")
        active = response.payload.get("active")
        volume = response.payload.get("volume")
        thumbnail_url = response.payload.get("thumbnail_url")
        artist = response.payload.get("artist", "")
        profile_name = response.payload.get("profile_name", "")
        is_favorite = response.payload.get("is_favorite", False)
        repeat_current = response.payload.get("repeat_current")
        repeat_mode = response.payload.get("repeat_mode")
        shuffle = response.payload.get("shuffle")
        can_previous = response.payload.get("can_previous")
        can_replay = response.payload.get("can_replay")
        current_track = response.payload.get("current_track")
        queued_tracks = response.payload.get("queued_tracks", [])
        history_tracks = response.payload.get("history_tracks", [])
        if not isinstance(title, str):
            raise TypeError("El reproductor debe devolver un título")
        if not isinstance(artist, str) or not isinstance(profile_name, str):
            raise TypeError("El reproductor debe devolver artista y perfil válidos")
        if not isinstance(is_favorite, bool):
            raise TypeError("El reproductor debe devolver el estado de favorito")
        if (
            isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or duration < 0
        ):
            raise TypeError("El reproductor debe devolver una duración válida")
        if (
            isinstance(elapsed, bool)
            or not isinstance(elapsed, (int, float))
            or elapsed < 0
        ):
            raise TypeError("El reproductor debe devolver un tiempo válido")
        if not isinstance(paused, bool) or not isinstance(active, bool):
            raise TypeError("El reproductor debe devolver estados booleanos")
        if not all(
            isinstance(value, bool)
            for value in (repeat_current, shuffle, can_previous, can_replay)
        ):
            raise TypeError("El reproductor debe devolver controles booleanos")
        if repeat_mode not in ("off", "track", "playlist"):
            raise TypeError("El reproductor debe devolver un modo de repetición válido")
        if repeat_current != (repeat_mode == "track"):
            raise TypeError("El modo de repetición del reproductor es inconsistente")
        if not isinstance(queued, list) or not all(
            isinstance(item, str) for item in queued
        ):
            raise TypeError("El reproductor debe devolver una cola válida")
        if current_track is not None and not isinstance(current_track, Mapping):
            raise TypeError("El reproductor debe devolver una canción actual válida")
        if not isinstance(queued_tracks, list) or any(
            not isinstance(item, Mapping)
            or not isinstance(item.get("title"), str)
            for item in queued_tracks
        ):
            raise TypeError("El reproductor debe devolver canciones en cola válidas")
        if not isinstance(history_tracks, list) or any(
            not isinstance(item, Mapping)
            or not isinstance(item.get("title"), str)
            for item in history_tracks
        ):
            raise TypeError("El reproductor debe devolver un historial válido")
        if (
            not isinstance(volume, int)
            or isinstance(volume, bool)
            or not 0 <= volume <= 100
        ):
            raise TypeError("El reproductor debe devolver un volumen válido")
        if thumbnail_url is not None:
            if not isinstance(thumbnail_url, str):
                raise TypeError("El reproductor debe devolver una portada válida")
            parsed_thumbnail = urlsplit(thumbnail_url)
            if parsed_thumbnail.scheme != "https" or not parsed_thumbnail.netloc:
                raise TypeError("La portada debe usar una URL HTTPS válida")
        return {
            "title": title,
            "duration": float(duration),
            "elapsed": float(elapsed),
            "paused": paused,
            "queued": queued,
            "active": active,
            "volume": volume,
            "thumbnail_url": thumbnail_url,
            "artist": artist,
            "profile_name": profile_name,
            "is_favorite": is_favorite,
            "repeat_current": repeat_current,
            "repeat_mode": repeat_mode,
            "shuffle": shuffle,
            "can_previous": can_previous,
            "can_replay": can_replay,
            "current_track": current_track,
            "queued_tracks": queued_tracks,
            "history_tracks": history_tracks,
        }

    def music_library_state(
        self,
        playlist_name: str | None = None,
    ) -> Mapping[str, object]:
        """Obtiene los perfiles y elementos de biblioteca de música."""
        payload: dict[str, object] = {}
        if playlist_name is not None:
            payload["playlist_name"] = playlist_name
        response = self._core.dispatch(
            "musica",
            ModuleRequest("music_settings_state", payload),
            log_request=False,
        )
        return response.payload

    def set_music_volume(self, level: int) -> str:
        """Cambia el volumen desde los controles gráficos."""
        response = self._core.dispatch(
            "musica",
            ModuleRequest("volume", {"level": level}),
        )
        return self._require_text(response, "música")

    def music_behavior_settings(self) -> dict[str, object]:
        """Lee reglas musicales activas a través del Core."""
        response = self._core.dispatch(
            "musica",
            ModuleRequest("music_settings_get"),
        )
        settings = response.payload.get("settings")
        if not isinstance(settings, dict):
            raise TypeError("El módulo musical debe devolver sus opciones.")
        return settings

    def update_music_behavior_settings(
        self,
        settings: Mapping[str, object],
    ) -> dict[str, object]:
        """Guarda reglas musicales validadas por el módulo."""
        response = self._core.dispatch(
            "musica",
            ModuleRequest(
                "music_settings_set",
                {"settings": dict(settings)},
            ),
        )
        updated = response.payload.get("settings")
        if not isinstance(updated, dict):
            raise TypeError("El módulo musical debe devolver sus opciones.")
        return updated

    def seek_music(self, position: float) -> str:
        """Cambia la posición de reproducción desde la línea de tiempo."""
        response = self._core.dispatch(
            "musica",
            ModuleRequest("seek", {"position": position}),
        )
        return self._require_text(response, "música")

    def _dispatch_music_command(
        self,
        texto: str | MusicCommand,
        mostrar: Callable[[str], None],
    ) -> ModuleResponse | None:
        from modules.music_module.music_commands import (
            MusicCommand,
            interpret_compound_music_commands,
            interpret_music_text,
            parse_music_command,
        )

        if isinstance(texto, MusicCommand):
            command = texto
        else:
            compound_commands = interpret_compound_music_commands(texto)
            if compound_commands is not None:
                last_response: ModuleResponse | None = None
                playback_requested = False
                for music_command in compound_commands:
                    if (
                        playback_requested
                        and music_command.action == "play"
                    ):
                        music_command = replace(
                            music_command,
                            action="queue",
                        )
                    response = self._dispatch_music_command(
                        music_command,
                        mostrar,
                    )
                    if response is None:
                        response_text = (
                            "No pude completar la orden "
                            f"«{music_command.action}»; detuve las siguientes."
                        )
                        mostrar(response_text)
                        return ModuleResponse({"text": response_text})
                    last_response = response
                    if (
                        response.payload.get("requires_user_input") is True
                        or response.payload.get("confirmation_required") is True
                    ):
                        return response
                    if music_command.action in {
                        "play",
                        "play_personalized",
                        "play_artist",
                        "queue",
                        "play_next",
                        "playlist_play",
                    }:
                        playback_requested = True
                if last_response is None:
                    raise RuntimeError(
                        "La secuencia musical no produjo ninguna respuesta."
                    )
                return last_response
            if texto.lstrip().startswith("/"):
                command = parse_music_command(texto)
            else:
                command = interpret_music_text(texto)
        if command is None:
            return None
        if command.action == "settings_help":
            if self._music_settings_requested is None:
                response_text = (
                    "Los valores de mezcla y sesión se consultan y configuran en "
                    "«Ajustes de música»; el chat no los cambia. No cambié ningún "
                    "valor."
                )
            else:
                self._music_settings_requested()
                response_text = "Ajustes de música abiertos."
            mostrar(response_text)
            return ModuleResponse({"text": response_text})
        if (
            command.action == "favorite_toggle"
            and self._core.is_module_active("musica") is True
        ):
            feedback_response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "music_feedback_reply",
                    {"response": "like"},
                ),
                log_request=False,
            )
            if feedback_response.payload.get("handled") is True:
                response_text = self._require_text(
                    feedback_response,
                    "música",
                )
                mostrar(response_text)
                return ModuleResponse({"text": response_text})
        if command.action == "confirmation_reply":
            if self._core.is_module_active("musica") is not True:
                return None
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "queue_clear_confirm",
                    {"confirmed": command.mode == "yes"},
                ),
                log_request=False,
            )
            if response.payload.get("handled") is True:
                response_text = self._require_text(response, "música")
                mostrar(response_text)
                return ModuleResponse({"text": response_text})
            taste_response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "taste_confirmation",
                    {"response": command.mode},
                ),
                log_request=False,
            )
            if taste_response.payload.get("handled") is True:
                response = taste_response
            else:
                feedback_response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "music_feedback_reply",
                        {
                            "response": (
                                "like"
                                if command.mode == "yes"
                                else "dislike"
                            )
                        },
                    ),
                    log_request=False,
                )
                if feedback_response.payload.get("handled") is not True:
                    return None
                response = feedback_response
            response_text = self._require_text(response, "música")
            mostrar(response_text)
            return ModuleResponse({"text": response_text})
        if command.action == "taste_adjust":
            if command.taste is None:
                return None
            response = self._core.dispatch(
                "musica",
                ModuleRequest("taste_adjust", asdict(command.taste)),
            )
            response_text = self._require_text(response, "música")
            mostrar(response_text)
            return ModuleResponse({"text": response_text})
        if command.action == "feedback_reply":
            if self._core.is_module_active("musica") is not True:
                return None
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "music_feedback_reply",
                    {"response": command.mode},
                ),
                log_request=False,
            )
            if response.payload.get("handled") is not True:
                return None
            response_text = self._require_text(response, "música")
            mostrar(response_text)
            return ModuleResponse({"text": response_text})
        if command.action in ("playlist_add", "playlist_remove") and (
            not command.argument or not command.name
        ):
            operation = (
                "agregar" if command.action == "playlist_add" else "quitar"
            )
            if not command.argument and not command.name:
                details = "qué canción y a cuál playlist"
            elif not command.argument:
                details = "qué canción"
            else:
                details = "de cuál playlist"
            response_text = (
                f"Dime {details} quieres {operation}. "
                "Por ejemplo: «Agrega Yellow a mi playlist Favoritos»."
                if command.action == "playlist_add"
                else f"Dime {details} quieres {operation}."
            )
            mostrar(response_text)
            return ModuleResponse(
                {"text": response_text, "requires_user_input": True}
            )
        response: ModuleResponse | None = None
        if command.action in ("music_block", "music_unblock"):
            action = (
                "block"
                if command.action == "music_block"
                else "unblock"
            )
            payload: dict[str, object] = {
                "action": action,
                "entity_type": command.mode,
                "reference": "name",
                "value": command.argument,
                "scope": "permanent",
                "phrase": (
                    f"Ajustes de música: {action} "
                    f"{command.mode} {command.argument}"
                ),
            }
            if action == "block":
                payload["intensity"] = "strong"
            response = self._core.dispatch(
                "musica",
                ModuleRequest("taste_adjust", payload),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "remember_preference":
            if not command.argument:
                category = {
                    "artist": "artista",
                    "genre": "género",
                    "style": "estilo",
                }.get(command.mode, "estilo")
                response_text = (
                    f"Uso: /music prefer {category} <valor>"
                )
            else:
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "preference_set",
                        {
                            "category": command.mode or "style",
                            "value": command.argument,
                        },
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action == "list_preferences":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("preferences_list"),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "remove_preference":
            if not command.argument:
                category = {
                    "artist": "artista",
                    "genre": "género",
                    "style": "estilo",
                }.get(command.mode, "estilo")
                response_text = f"Uso: /music forget {category} <valor>"
            else:
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "preference_remove",
                        {
                            "category": command.mode,
                            "value": command.argument,
                        },
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action == "skip":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("skip"),
            )
            response_text = self._require_text(response, "música")
        elif command.action in ("previous", "replay"):
            response = self._core.dispatch(
                "musica",
                ModuleRequest(command.action),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "repeat":
            if command.argument in ("on", "off"):
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "repeat",
                        {"enabled": command.argument == "on"},
                    ),
                )
            else:
                mode = (
                    "playlist"
                    if command.argument in ("playlist", "queue")
                    else command.argument
                )
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest("repeat_mode", {"mode": mode}),
                )
            response_text = self._require_text(response, "música")
        elif command.action == "shuffle":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "shuffle",
                    {"enabled": command.argument == "on"},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "volume":
            response_text = self.set_music_volume(int(command.argument))
        elif command.action in ("volume_up", "volume_down"):
            state = self.music_player_state()
            current_level = int(state["volume"])
            delta = 5 if command.action == "volume_up" else -5
            response_text = self.set_music_volume(
                min(100, max(0, current_level + delta))
            )
        elif command.action in ("pause", "resume", "stop"):
            response = self._core.dispatch(
                "musica",
                ModuleRequest(command.action),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "queue_list":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("queue_list"),
            )
            response_text = self._require_text(response, "música")
            if self._music_queue_requested is not None:
                self._music_queue_requested()
        elif command.action == "queue_close":
            if self._music_queue_hidden is None:
                response_text = "El panel de la cola no está conectado."
            else:
                self._music_queue_hidden()
                response_text = "Cola cerrada."
        elif command.action == "player_show":
            if self._music_player_requested is None:
                response_text = (
                    "El reproductor gráfico no está conectado con la aplicación."
                )
            else:
                self._music_player_requested()
                response_text = "Abriendo el reproductor de música."
        elif command.action == "player_hide":
            if self._music_player_hidden is None:
                response_text = (
                    "El reproductor gráfico no está conectado con la aplicación."
                )
            else:
                self._music_player_hidden()
                response_text = "Ocultando el reproductor de música."
        elif command.action == "queue_move":
            positions = command.argument.split()
            if len(positions) != 2 or not all(
                value.isdecimal() and int(value) > 0 for value in positions
            ):
                response_text = "Indica dos posiciones válidas de la cola."
            else:
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "queue_move",
                        {
                            "source_index": int(positions[0]) - 1,
                            "target_index": int(positions[1]) - 1,
                        },
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action == "queue_remove":
            if not command.argument.isdecimal() or int(command.argument) < 1:
                response_text = "Indica una posición válida de la cola."
            else:
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "queue_remove",
                        {"index": int(command.argument) - 1},
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action in ("queue_move_title", "queue_remove_title"):
            action = (
                "queue_move_title"
                if command.action == "queue_move_title"
                else "queue_remove_title"
            )
            response = self._core.dispatch(
                "musica",
                ModuleRequest(action, {"title": command.argument}),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "queue_clear":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "queue_clear",
                    {"confirmed": command.mode == "confirmed"},
                ),
            )
            response_text = self._require_text(response, "música")
            if (
                response.payload.get("confirmation_required") is True
                and self._core.is_module_active("voz")
            ):
                self._core.dispatch(
                    "voz",
                    ModuleRequest("mark_confirmation", {"seconds": 15}),
                    log_request=False,
                )
        elif command.action == "play_next":
            payload: dict[str, object] = {"source": command.argument}
            if command.mode != "taste" or _allows_longform_playback(
                command.argument
            ):
                payload["allow_longform"] = True
            response = self._core.dispatch(
                "musica",
                ModuleRequest("play_next", payload),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "track_feedback":
            details = command.argument.split(" -- ", 2)
            if len(details) != 3 or not details[0].strip():
                response_text = "No pude identificar la canción seleccionada."
            else:
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "track_feedback",
                        {
                            "title": details[0].strip(),
                            "artist": details[1].strip(),
                            "genre": details[2].strip(),
                            "response": command.mode,
                        },
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action == "play_personalized":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("play_personalized"),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "unsupported":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("unsupported_request"),
            )
            response_text = self._require_text(response, "música")
        elif command.action in ("play", "queue"):
            if not command.argument:
                response_text = (
                    f"Uso: /{command.action} <nombre de canción o enlace>"
                )
            else:
                payload: dict[str, object] = {
                    "source": command.argument,
                }
                source_url = urlsplit(command.argument.strip())
                is_direct_video = (
                    source_url.scheme.casefold() in {"http", "https"}
                    and not _is_playlist_url(command.argument)
                )
                if (
                    command.action == "play"
                    and command.mode != "taste"
                    and (
                        _LONGFORM_REQUEST.search(command.argument) is None
                        or is_direct_video
                    )
                ):
                    payload["single_track"] = True
                if command.mode != "taste" or _allows_longform_playback(
                    command.argument
                ):
                    payload["allow_longform"] = True
                if (
                    command.action == "play"
                    and not _is_playlist_url(command.argument)
                ):
                    payload["interrupt_current"] = True
                if command.mode == "taste":
                    payload["use_preferences"] = True
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "enqueue",
                        payload,
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action == "play_artist":
            if not command.argument:
                response_text = "Uso: /artist <nombre del artista>"
            else:
                response = self._core.dispatch(
                    "musica",
                    ModuleRequest(
                        "enqueue",
                        {
                            "source": command.argument,
                            "artist": True,
                            "use_preferences": False,
                        },
                    ),
                )
                response_text = self._require_text(response, "música")
        elif command.action == "playlist_create":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("playlist_create", {"name": command.name}),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "playlist_delete":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("playlist_delete", {"name": command.name}),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "playlist_rename":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "playlist_rename",
                    {
                        "name": command.name,
                        "new_name": command.argument,
                    },
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "playlist_list":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("playlist_list"),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "playlist_show":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "playlist_show",
                    {"name": command.name},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "playlist_import":
            payload: dict[str, object] = {"source": command.argument}
            if command.mode == "favorites":
                payload["save_as_favorites"] = True
                if command.name:
                    payload["profile_name"] = command.name
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "playlist_import",
                    payload,
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action in ("playlist_add", "playlist_remove"):
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    command.action,
                    {"name": command.name, "query": command.argument},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "playlist_play":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "playlist_play",
                    {
                        "name": command.name,
                        "shuffle": command.mode == "shuffle",
                    },
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "recommendations_toggle":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "music_recommendations_set",
                    {"enabled": command.mode == "on"},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action in (
            "profile_list",
            "profile_current",
            "blocked_list",
            "profile_favorites",
            "favorite_toggle",
            "favorite_list",
            "recommendations_list",
        ):
            action = {
                "profile_list": "profile_list",
                "profile_current": "profile_current",
                "blocked_list": "music_blocks_list",
                "profile_favorites": "profile_favorites",
                "favorite_toggle": "favorite_toggle",
                "favorite_list": "favorite_list",
                "recommendations_list": "recommendations_list",
            }[command.action]
            if command.action == "profile_favorites":
                payload = {"name": command.name}
            elif command.action == "blocked_list" and command.mode:
                payload = {"entity_type": command.mode}
            else:
                payload = {}
            response = self._core.dispatch(
                "musica",
                ModuleRequest(action, payload),
            )
            response_text = self._require_text(response, "música")
        elif command.action in (
            "session_start",
            "session_continue",
            "session_stop",
            "session_status",
        ):
            payload: dict[str, object] = {}
            if command.action == "session_start":
                if command.argument:
                    payload["source"] = command.argument
                if command.mode.isdecimal():
                    payload["duration_minutes"] = int(command.mode)
                    payload["auto_stop"] = True
            response = self._core.dispatch(
                "musica",
                ModuleRequest(command.action, payload),
            )
            response_text = self._require_text(response, "música")
        elif command.action in (
            "profile_create",
            "profile_use",
            "profile_delete",
        ):
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    command.action,
                    {"name": command.name},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "favorite_remove":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "favorite_remove",
                    {"query": command.argument},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "history_list":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "history_list",
                    {"limit": int(command.argument)},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "history_clear":
            response = self._core.dispatch(
                "musica",
                ModuleRequest(
                    "history_clear",
                    {"confirmed": command.mode == "confirmed"},
                ),
            )
            response_text = self._require_text(response, "música")
        elif command.action == "listening_metrics":
            response = self._core.dispatch(
                "musica",
                ModuleRequest("listening_metrics"),
            )
            response_text = self._require_text(response, "música")
        else:
            raise ValueError(f"Comando musical no soportado: {command.action}")
        mostrar(response_text)
        response_payload: dict[str, object] = {"text": response_text}
        if response is not None:
            for flag in ("requires_user_input", "confirmation_required"):
                if response.payload.get(flag) is True:
                    response_payload[flag] = True
        return ModuleResponse(response_payload)

    def _handle_ai_event(
        self,
        event: ModuleEvent,
        mostrar: Callable[[str], None],
        *,
        requested_text: str = "",
    ) -> None:
        log_process(
            "application",
            f"Evento '{event.name}' recibido desde '{event.source}'",
        )
        if event.source != "ia":
            raise ValueError("El módulo de IA emitió un evento inesperado")
        if event.name == "chat.chunk":
            fragment = event.payload.get("text")
            if not isinstance(fragment, str):
                raise TypeError("El evento chat.chunk debe contener texto")
            mostrar(fragment)
            return

        if event.name == "music.enqueue":
            query = event.payload.get("query")
            if not isinstance(query, str) or not query.strip():
                raise TypeError("El evento de música requiere una consulta")
            track = event.payload.get("track")
            artist = event.payload.get("artist")
            is_specific_song = (
                isinstance(track, str) and bool(track.strip())
            ) or (
                isinstance(artist, str) and bool(artist.strip())
            )
            artist_search = (
                isinstance(artist, str)
                and bool(artist.strip())
                and not (isinstance(track, str) and bool(track.strip()))
            )
            if not is_specific_song:
                from modules.music_module.music_commands import (
                    interpret_music_text,
                )

                command = interpret_music_text(f"pon {query.strip()}")
                if (
                    command is not None
                    and command.action == "play_personalized"
                ):
                    response = self._core.dispatch(
                        "musica",
                        ModuleRequest("play_personalized"),
                    )
                    response_text = self._require_text(response, "música")
                    mostrar(response_text)
                    return
            enqueue_payload: dict[str, object] = {
                "source": query,
            }
            if is_specific_song:
                enqueue_payload["use_preferences"] = False
            is_single_track = (
                event.payload.get("single_track") is True
                or (is_specific_song and not artist_search)
                or (
                    urlsplit(query.strip()).scheme.casefold()
                    in {"http", "https"}
                    and not _is_playlist_url(query)
                )
            )
            if is_single_track:
                enqueue_payload["single_track"] = True
            if (
                not artist_search
                and not _is_playlist_url(requested_text or query)
            ):
                enqueue_payload["interrupt_current"] = True
            if (
                _allows_longform_playback(requested_text)
                or (isinstance(track, str) and bool(track.strip()))
            ):
                enqueue_payload["allow_longform"] = True
            if artist_search:
                enqueue_payload["artist"] = True
            response = self._core.dispatch(
                "musica",
                ModuleRequest("enqueue", enqueue_payload),
            )
            mostrar(self._require_text(response, "música"))
            return

        music_actions = {
            "music.pause": "pause",
            "music.resume": "resume",
            "music.stop": "stop",
        }
        if event.name in music_actions:
            response = self._core.dispatch(
                "musica",
                ModuleRequest(music_actions[event.name]),
            )
            mostrar(self._require_text(response, "música"))
            return

        if event.name == "music.volume":
            level = event.payload.get("level")
            if not isinstance(level, int) or isinstance(level, bool):
                raise TypeError("El evento music.volume requiere un nivel entero")
            response = self._core.dispatch(
                "musica",
                ModuleRequest("volume", {"level": level}),
            )
            mostrar(self._require_text(response, "música"))
            return

        raise ValueError(f"Evento de IA no soportado: {event.name}")

    def music_preferences(self) -> list[str]:
        from modules.memory_module import Memory

        response = self._core.dispatch("memoria", ModuleRequest("list"))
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
        ]

    @staticmethod
    def _require_text(response: ModuleResponse, module_name: str) -> str:
        text = response.payload.get("text")
        if not isinstance(text, str):
            raise TypeError(f"El módulo de {module_name} debe devolver texto")
        return text


def _allows_longform_playback(source: str) -> bool:
    if (
        urlsplit(source.strip()).scheme.casefold() in {"http", "https"}
        or re.search(r"https?://\S+", source, re.IGNORECASE) is not None
    ):
        return True
    return _LONGFORM_REQUEST.search(source) is not None


def _is_playlist_url(source: str) -> bool:
    match = re.search(r"https?://\S+", source, re.IGNORECASE)
    if match is None:
        return False
    parsed = urlsplit(match.group(0))
    return (
        "playlist" in parsed.path.casefold()
        or bool(parse_qs(parsed.query).get("list"))
    )
