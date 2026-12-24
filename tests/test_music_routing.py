"""Pruebas del enrutamiento de solicitudes musicales."""

import unittest
from unittest.mock import Mock, patch

from application.chat_router import ChatRouter
from core.contracts import ModuleEvent, ModuleRequest, ModuleResponse
from modules.IA_module.adapter import IAModule
from modules.IA_module.intent_classifier import (
    MediaIntent,
    detectar_intencion_media,
    detectar_intenciones_media,
)
from modules.music_module.music_commands import (
    MusicCommand,
    interpret_music_text,
    parse_music_command,
)


class MusicRoutingTests(unittest.TestCase):
    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":""}'}},
    )
    def test_music_settings_requests_do_not_dispatch_music_mutations(
        self,
        _chat_ollama: Mock,
    ) -> None:
        prompts = (
            "cambia el valor de mezcla a 20%",
            "cambia el valor de mezcla a 150%",
            "pon la mezcla en 12",
            "pon la mezcla en 10",
            "configura la sesión a 7 horas",
            "configura la sesión a 5 horas",
            "cambia la duración de la sesión a 4 canciones",
            "cambia la duración de la sesión a 3 canciones",
            "aumenta la mezcla en 2 puntos",
            "aumenta la mezcla en 15 puntos",
            "pon la variedad de la mezcla en 120%",
            "pon la variedad de la mezcla en 100%",
            "abre los ajustes de música",
            "¿dónde cambio la mezcla?",
            "pon la variedad de la mezcla al máximo",
            "desactiva la mezcla",
            "activa la mezcla automática",
            "cambia la proporción de canciones nuevas",
            "cambia los ajustes de música desde aquí",
            "¿puedo cambiar la mezcla desde el chat?",
            "cambia los valores de sesión",
            "restablece los ajustes de música",
            "muéstrame los ajustes de música actuales",
            "¿qué valores de mezcla tengo?",
            "aumenta la cantidad de canciones nuevas en la mezcla",
            "mezcla 50/50 entre favoritas y nuevas",
            "sube la mezcla",
            "baja la mezcla",
            "pon la sesión en modo infinito",
            "limita la sesión a 1 hora",
        )
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                core = Mock()
                messages: list[str] = []

                response = ChatRouter(core).enviar(prompt, messages.append)

                core.dispatch.assert_not_called()
                self.assertIn("Ajustes de música", response.payload["text"])
                self.assertIn("No cambié", response.payload["text"])
                self.assertEqual(messages, [response.payload["text"]])

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"command":"/play música de Shakira y Rosalía"}'
                )
            }
        },
    )
    def test_playback_mix_is_not_redirected_to_music_settings(
        self,
        _chat_ollama: Mock,
    ) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        messages: list[str] = []

        ChatRouter(core).enviar(
            "pon una mezcla de Shakira y Rosalía",
            messages.append,
        )

        self.assertEqual(core.dispatch.call_args.args[0], "musica")
        self.assertEqual(core.dispatch.call_args.args[1].action, "enqueue")
        self.assertEqual(messages, ["Buscando."])

    def test_reproduce_to_sweet_routes_to_music_module(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        messages: list[str] = []

        ChatRouter(core).enviar("reproduce to sweet", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "to sweet",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )
        self.assertEqual(messages, ["Buscando."])

    def test_silence_phrase_pauses_active_music_without_touching_queue(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        core.dispatch.side_effect = [
            ModuleResponse(
                {
                    "title": "Canción actual",
                    "duration": 180.0,
                    "elapsed": 24.0,
                    "paused": False,
                    "queued": ["Siguiente canción"],
                    "active": True,
                    "volume": 45,
                    "thumbnail_url": None,
                    "artist": "Artista",
                    "profile_name": "Perfil",
                    "is_favorite": False,
                    "repeat_current": False,
                    "repeat_mode": "off",
                    "shuffle": False,
                    "can_previous": False,
                    "can_replay": False,
                    "current_track": None,
                    "queued_tracks": [{"title": "Siguiente canción"}],
                    "history_tracks": [],
                }
            ),
            ModuleResponse({"text": "Pausando la música."}),
        ]
        messages: list[str] = []

        ChatRouter(core).enviar("cállate", messages.append)

        self.assertEqual(core.dispatch.call_count, 2)
        self.assertEqual(core.dispatch.call_args_list[0].args[:2], (
            "musica",
            ModuleRequest("player_state"),
        ))
        self.assertEqual(core.dispatch.call_args_list[1].args[:2], (
            "musica",
            ModuleRequest("pause"),
        ))
        self.assertEqual(messages, ["Pausando la música."])

    def test_silence_phrase_does_not_control_inactive_music(self) -> None:
        core = Mock()
        core.is_module_active.return_value = False
        core.dispatch.return_value = ModuleResponse({"text": ""})

        ChatRouter(core).enviar("cállate", Mock())

        self.assertEqual(core.dispatch.call_args.args[0], "ia")
        self.assertEqual(
            core.dispatch.call_args.args[1],
            ModuleRequest("chat", {"text": "cállate"}),
        )

    def test_music_player_explanation_routes_to_chat(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Te explico cómo funciona el reproductor."}
        )
        prompt = "dime en 5 lineas como funciona tu reproductor de musica"
        messages: list[str] = []

        response = ChatRouter(core).enviar(prompt, messages.append)

        self.assertEqual(core.dispatch.call_args.args[0], "ia")
        self.assertEqual(
            core.dispatch.call_args.args[1],
            ModuleRequest("chat", {"text": prompt}),
        )
        self.assertEqual(
            response.payload["text"],
            "Te explico cómo funciona el reproductor.",
        )
        self.assertEqual(messages, [])

    def test_compound_play_and_enqueue_request_dispatches_in_order(self) -> None:
        core = Mock()
        core.dispatch.side_effect = [
            ModuleResponse({"text": "Buscando Coqueta."}),
            ModuleResponse({"text": "Añadida Too Sweet a la cola."}),
        ]
        prompt = "coloca coqueta de bochi de rock y pon en cola to sweet"

        ChatRouter(core).enviar(prompt, Mock())

        self.assertEqual(
            [call.args[1] for call in core.dispatch.call_args_list],
            [
                ModuleRequest(
                    "enqueue",
                    {
                        "source": "coqueta de bochi de rock",
                        "single_track": True,
                        "allow_longform": True,
                        "interrupt_current": True,
                    },
                ),
                ModuleRequest(
                    "enqueue",
                    {"source": "to sweet", "allow_longform": True},
                ),
            ],
        )

    def test_compound_queue_after_play_keeps_the_requested_song_order(self) -> None:
        core = Mock()
        core.dispatch.side_effect = [
            ModuleResponse({"text": "Buscando Too Sweet."}),
            ModuleResponse({"text": "Añadida Coqueta a la cola."}),
        ]

        ChatRouter(core).enviar(
            "reproduce to sweet y añade en cola a coqueta de bochi de rock",
            Mock(),
        )

        self.assertEqual(
            [call.args[1] for call in core.dispatch.call_args_list],
            [
                ModuleRequest(
                    "enqueue",
                    {
                        "source": "to sweet",
                        "single_track": True,
                        "allow_longform": True,
                        "interrupt_current": True,
                    },
                ),
                ModuleRequest(
                    "enqueue",
                    {
                        "source": "coqueta de bochi de rock",
                        "allow_longform": True,
                    },
                ),
            ],
        )

    def test_compound_play_requests_append_after_the_first_track(self) -> None:
        core = Mock()
        core.dispatch.side_effect = [
            ModuleResponse({"text": "Buscando Too Sweet."}),
            ModuleResponse({"text": "Añadida Coqueta a la cola."}),
        ]

        ChatRouter(core).enviar(
            "reproduce Too Sweet y reproduce Coqueta",
            Mock(),
        )

        self.assertEqual(
            [call.args[1] for call in core.dispatch.call_args_list],
            [
                ModuleRequest(
                    "enqueue",
                    {
                        "source": "Too Sweet",
                        "single_track": True,
                        "allow_longform": True,
                        "interrupt_current": True,
                    },
                ),
                ModuleRequest(
                    "enqueue",
                    {"source": "Coqueta", "allow_longform": True},
                ),
            ],
        )

    def test_compound_stops_when_a_command_requires_user_input(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {
                "text": "¿Qué canción o género te gustaría escuchar?",
                "requires_user_input": True,
            }
        )
        messages: list[str] = []

        ChatRouter(core).enviar(
            "pon música y pausa la música",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("play_personalized"),
        )
        self.assertEqual(
            messages,
            ["¿Qué canción o género te gustaría escuchar?"],
        )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"commands":["/music recommendations off",'
                    '"/music profile use Richar"]}'
                )
            }
        },
    )
    def test_compound_music_settings_dispatch_in_order(
        self,
        _chat_ollama: Mock,
    ) -> None:
        core = Mock()
        core.dispatch.side_effect = [
            ModuleResponse({"text": "Recomendaciones desactivadas."}),
            ModuleResponse({"text": "Perfil Richar activo."}),
        ]
        messages: list[str] = []

        response = ChatRouter(core).enviar(
            "desactiva recomendaciones y usa perfil Richar",
            messages.append,
        )

        self.assertEqual(
            [call.args[1] for call in core.dispatch.call_args_list],
            [
                ModuleRequest(
                    "music_recommendations_set",
                    {"enabled": False},
                ),
                ModuleRequest("profile_use", {"name": "Richar"}),
            ],
        )
        self.assertEqual(
            response.payload["text"],
            "Perfil Richar activo.",
        )
        self.assertEqual(
            messages,
            [
                "Recomendaciones desactivadas.",
                "Perfil Richar activo.",
            ],
        )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"commands":["/music recommendations off",'
                    '"/music profile use Richar"]}'
                )
            }
        },
    )
    def test_compound_music_dispatch_stops_after_first_failure(
        self,
        _chat_ollama: Mock,
    ) -> None:
        core = Mock()
        core.dispatch.side_effect = RuntimeError("dispatch failed")

        with self.assertRaisesRegex(RuntimeError, "dispatch failed"):
            ChatRouter(core).enviar(
                "desactiva recomendaciones y usa perfil Richar",
                Mock(),
            )

        core.dispatch.assert_called_once()

    def test_personalized_natural_language_stays_inside_music_module(self) -> None:
        for prompt in (
            "Thania, pon música.",
            "Thania, pon música según mis gustos.",
            "Thania, reproduce muisca.",
        ):
            with self.subTest(prompt=prompt):
                core = Mock()
                core.dispatch.return_value = ModuleResponse(
                    {"text": "Buscando música para ti."}
                )
                messages: list[str] = []

                ChatRouter(core).enviar(prompt, messages.append)

                core.dispatch.assert_called_once_with(
                    "musica",
                    ModuleRequest("play_personalized"),
                )
                self.assertEqual(messages, ["Buscando música para ti."])

    def test_context_music_request_uses_saved_taste_without_chat_routing(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        messages: list[str] = []

        ChatRouter(core).enviar(
            "Thania, pon música para estudiar.",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "para estudiar",
                    "interrupt_current": True,
                    "use_preferences": True,
                },
            ),
        )
        self.assertEqual(messages, ["Buscando."])

    def test_unavailable_music_scheduling_is_reported_by_music_module(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "El reproductor controla música en este equipo."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar(
            "Thania, pon música en todos los dispositivos.",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("unsupported_request"),
        )
        self.assertIn("este equipo", messages[0])

    def test_player_snapshot_is_validated_and_routed_to_music_module(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {
                "title": "Canción actual",
                "duration": 180.0,
                "elapsed": 24.0,
                "paused": False,
                "queued": ["Siguiente canción"],
                "active": True,
                "volume": 45,
                "thumbnail_url": "https://img.example/cover.jpg",
                "repeat_current": False,
                "repeat_mode": "off",
                "shuffle": False,
                "can_previous": False,
                "can_replay": False,
            }
        )

        state = ChatRouter(core).music_player_state()

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("player_state"),
            log_request=False,
        )
        self.assertEqual(state["title"], "Canción actual")
        self.assertEqual(state["queued"], ["Siguiente canción"])
        self.assertEqual(state["volume"], 45)
        self.assertEqual(
            state["thumbnail_url"],
            "https://img.example/cover.jpg",
        )

    def test_invalid_player_thumbnail_url_is_rejected(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {
                "title": "Canción actual",
                "duration": 180.0,
                "elapsed": 24.0,
                "paused": False,
                "queued": [],
                "active": True,
                "volume": 45,
                "thumbnail_url": "http://img.example/cover.jpg",
                "repeat_current": False,
                "repeat_mode": "off",
                "shuffle": False,
                "can_previous": False,
                "can_replay": False,
            }
        )

        with self.assertRaisesRegex(TypeError, "HTTPS"):
            ChatRouter(core).music_player_state()

    def test_invalid_player_snapshot_is_rejected(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {
                "title": "Canción actual",
                "duration": 180.0,
                "elapsed": 24.0,
                "paused": False,
                "queued": ["Siguiente canción"],
                "active": True,
                "volume": True,
                "repeat_current": False,
                "repeat_mode": "off",
                "shuffle": False,
                "can_previous": False,
                "can_replay": False,
            }
        )

        with self.assertRaisesRegex(TypeError, "volumen válido"):
            ChatRouter(core).music_player_state()

    def test_player_volume_is_dispatched_through_core(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Volumen ajustado."})

        result = ChatRouter(core).set_music_volume(35)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("volume", {"level": 35}),
        )
        self.assertEqual(result, "Volumen ajustado.")

    def test_player_seek_is_dispatched_through_core(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Posición de reproducción actualizada."}
        )

        result = ChatRouter(core).seek_music(42.5)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("seek", {"position": 42.5}),
        )
        self.assertEqual(result, "Posición de reproducción actualizada.")

    def test_feedback_reply_is_saved_only_when_music_has_a_pending_prompt(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        core.dispatch.return_value = ModuleResponse(
            {"handled": True, "text": "Listo, anotado."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("me encanta", messages.append)

        self.assertEqual(
            core.dispatch.call_args_list[0],
            unittest.mock.call(
                "musica",
                ModuleRequest(
                    "music_feedback_reply",
                    {"response": "like_strong"},
                ),
                log_request=False,
            ),
        )
        self.assertEqual(
            core.dispatch.call_count,
            1,
        )
        core.dispatch.assert_any_call(
            "musica",
            ModuleRequest(
                "music_feedback_reply",
                {"response": "like_strong"},
            ),
            log_request=False,
        )
        self.assertEqual(messages, ["Listo, anotado."])

    def test_positive_comment_about_current_song_cannot_control_playback(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        core.dispatch.return_value = ModuleResponse(
            {"handled": True, "text": "Anotado."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("me gustaba la canción", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "music_feedback_reply",
                {"response": "like"},
            ),
            log_request=False,
        )
        self.assertEqual(messages, ["Anotado."])

    def test_confirmed_feedback_reply_is_saved_when_an_ordinary_yes_is_used(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        core.dispatch.side_effect = [
            ModuleResponse({"handled": False}),
            ModuleResponse({"handled": False}),
            ModuleResponse({"handled": True, "text": "Listo, anotado."}),
        ]
        messages: list[str] = []

        ChatRouter(core).enviar("sí", messages.append)

        self.assertEqual(core.dispatch.call_count, 3)
        core.dispatch.assert_any_call(
            "musica",
            ModuleRequest(
                "taste_confirmation",
                {"response": "yes"},
            ),
            log_request=False,
        )
        core.dispatch.assert_any_call(
            "musica",
            ModuleRequest(
                "music_feedback_reply",
                {"response": "like"},
            ),
            log_request=False,
        )
        self.assertEqual(messages, ["Listo, anotado."])

    def test_taste_confirmation_is_handled_before_feedback_fallback(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        core.dispatch.side_effect = [
            ModuleResponse({"handled": False}),
            ModuleResponse(
                {"handled": True, "text": "Entendido, queda fuera de esta lista."}
            ),
        ]
        messages: list[str] = []

        ChatRouter(core).enviar("sí", messages.append)

        self.assertEqual(core.dispatch.call_count, 2)
        core.dispatch.assert_any_call(
            "musica",
            ModuleRequest(
                "taste_confirmation",
                {"response": "yes"},
            ),
            log_request=False,
        )
        self.assertEqual(
            messages,
            ["Entendido, queda fuera de esta lista."],
        )

    def test_unmatched_feedback_answer_continues_to_normal_chat(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        core.dispatch.side_effect = [
            ModuleResponse({"handled": False}),
            ModuleResponse({"handled": False}),
            ModuleResponse({"handled": False}),
            ModuleResponse({"text": "Conversación normal."}),
        ]
        messages: list[str] = []

        ChatRouter(core).enviar("sí", messages.append)

        self.assertEqual(
            core.dispatch.call_args_list[0],
            unittest.mock.call(
                "musica",
                ModuleRequest(
                    "queue_clear_confirm",
                    {"confirmed": True},
                ),
                log_request=False,
            ),
        )
        self.assertEqual(
            core.dispatch.call_args_list[1],
            unittest.mock.call(
                "musica",
                ModuleRequest(
                    "taste_confirmation",
                    {"response": "yes"},
                ),
                log_request=False,
            ),
        )
        self.assertEqual(
            core.dispatch.call_args_list[2],
            unittest.mock.call(
                "musica",
                ModuleRequest(
                    "music_feedback_reply",
                    {"response": "like"},
                ),
                log_request=False,
            ),
        )
        self.assertEqual(
            core.dispatch.call_args_list[3],
            unittest.mock.call(
                "ia",
                ModuleRequest("chat", {"text": "sí"}),
                emit=unittest.mock.ANY,
            ),
        )
        self.assertEqual(messages, [])

    def test_chat_music_control_confirms_the_action_in_chat(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Pausando."})
        router = ChatRouter(core)
        messages: list[str] = []

        response = router.enviar("/pause", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("pause"),
        )
        self.assertEqual(response.payload["text"], "Pausando.")
        self.assertEqual(messages, ["Pausando."])

    def test_current_song_favorite_phrase_uses_the_music_module(self) -> None:
        core = Mock()
        core.is_module_active.return_value = True
        favorite_response = "«Penthouse» añadida a favoritos."
        core.dispatch.side_effect = [
            ModuleResponse({"handled": False}),
            ModuleResponse({"text": favorite_response}),
        ]
        messages: list[str] = []

        response = ChatRouter(core).enviar(
            "me gusta la cancion que esta sonando",
            messages.append,
        )

        self.assertEqual(
            [call.args[1] for call in core.dispatch.call_args_list],
            [
                ModuleRequest(
                    "music_feedback_reply",
                    {"response": "like"},
                ),
                ModuleRequest("favorite_toggle"),
            ],
        )
        self.assertEqual(response.payload["text"], favorite_response)
        self.assertEqual(messages, [favorite_response])

    def test_chat_repeat_command_routes_requested_mode(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Repetición de la canción activada."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("/repeat on", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("repeat", {"enabled": True}),
        )
        self.assertEqual(messages, ["Repetición de la canción activada."])

    def test_chat_music_session_commands_route_to_music_module(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Sesión iniciada."})
        router = ChatRouter(core)
        messages: list[str] = []

        router.enviar("/music session start synth pop", messages.append)
        router.enviar("continúa la sesión musical", messages.append)
        router.enviar("pon música por 30 minutos", messages.append)

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "session_start",
                        {"source": "synth pop"},
                    ),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest("session_continue", {}),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "session_start",
                        {
                            "duration_minutes": 30,
                            "auto_stop": True,
                        },
                    ),
                ),
            ],
        )
        self.assertEqual(
            messages,
            ["Sesión iniciada.", "Sesión iniciada.", "Sesión iniciada."],
        )

    def test_natural_history_request_uses_saved_playback_history(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Historial de reproducciones:\n- Canción"}
        )
        messages: list[str] = []

        response = ChatRouter(core).enviar(
            "muéstrame el historial de canciones",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("history_list", {"limit": 20}),
        )
        self.assertEqual(
            response.payload["text"],
            "Historial de reproducciones:\n- Canción",
        )
        self.assertEqual(messages, ["Historial de reproducciones:\n- Canción"])

    def test_history_clear_and_listening_metrics_route_to_music(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Operación musical."})
        router = ChatRouter(core)

        router.enviar("/music history clear", Mock())
        router.enviar("/music history clear confirm", Mock())
        router.enviar("/music metrics", Mock())

        self.assertEqual(
            [call.args[1] for call in core.dispatch.call_args_list],
            [
                ModuleRequest("history_clear", {"confirmed": False}),
                ModuleRequest("history_clear", {"confirmed": True}),
                ModuleRequest("listening_metrics"),
            ],
        )

    def test_chat_repeat_playlist_routes_the_extended_repeat_mode(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Repetición activa."})
        messages: list[str] = []

        ChatRouter(core).enviar("Repite la playlist", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("repeat_mode", {"mode": "playlist"}),
        )
        self.assertEqual(messages, ["Repetición activa."])

    def test_natural_language_artist_request_uses_music_module_directly(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        messages: list[str] = []

        ChatRouter(core).enviar("Pon música de Coldplay", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Coldplay",
                    "artist": True,
                    "use_preferences": False,
                },
            ),
        )
        self.assertEqual(messages, ["Buscando."])

    def test_reproduce_title_request_does_not_fall_through_to_chat_ai(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        router = ChatRouter(core)
        messages: list[str] = []

        router.enviar("reproduce back to friend", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "back to friend",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )
        self.assertEqual(messages, ["Buscando."])

    def test_search_title_request_is_sent_to_music_for_autoplay(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        router = ChatRouter(core)

        router.enviar("Thania, busca canción Too Sweet", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Too Sweet",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )

    def test_natural_queue_request_does_not_interrupt_or_ignore_tastes(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        router = ChatRouter(core)

        router.enviar("coloca en cola la canción Too Sweet", Mock())
        router.enviar("coloca en cola música que me guste", Mock())

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "enqueue",
                        {
                            "source": "Too Sweet",
                            "allow_longform": True,
                        },
                    ),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "enqueue",
                        {
                            "source": "música que me guste",
                            "use_preferences": True,
                        },
                    ),
                ),
            ],
        )

    def test_colocame_en_cola_is_acknowledged_and_never_replaces_current(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        show_message = Mock()

        ChatRouter(core).enviar(
            "colocame en cola venezia de los hombres g",
            show_message,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "venezia de los hombres g",
                    "allow_longform": True,
                },
            ),
        )
        show_message.assert_called_once_with("Buscando.")

    def test_natural_language_shuffle_and_playlist_commands_are_routed(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Listo."})
        router = ChatRouter(core)

        router.enviar("Mezcla la cola", Mock())
        router.enviar(
            "Reproduce mi playlist Favoritos en aleatorio",
            Mock(),
        )

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call(
                    "musica",
                    ModuleRequest("shuffle", {"enabled": True}),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "playlist_play",
                        {"name": "Favoritos", "shuffle": True},
                    ),
                ),
            ],
        )

    def test_common_saved_playlist_phrases_are_routed_to_playlist_actions(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Listo."})
        router = ChatRouter(core)

        router.enviar("Reproduce la playlist Música", Mock())
        router.enviar("Reproduce Playrich", Mock())
        router.enviar("Muéstrame las playlists", Mock())

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "playlist_play",
                        {"name": "Música", "shuffle": False},
                    ),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "enqueue",
                        {
                            "source": "Playrich",
                            "single_track": True,
                            "allow_longform": True,
                            "interrupt_current": True,
                        },
                    ),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest("playlist_list"),
                ),
            ],
        )

    def test_natural_language_playlist_removal_is_routed(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Quitada."})

        ChatRouter(core).enviar(
            "Quita Yellow de mi playlist Favoritos",
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "playlist_remove",
                {"name": "Favoritos", "query": "Yellow"},
            ),
        )

    def test_playlist_delete_command_is_routed(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Eliminada."})

        ChatRouter(core).enviar("/playlist delete Música Favorita", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "playlist_delete",
                {"name": "Música Favorita"},
            ),
        )

    def test_playlist_rename_command_is_routed(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Renombrada."})

        ChatRouter(core).enviar(
            "/playlist rename Música -- Música Favorita",
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "playlist_rename",
                {"name": "Música", "new_name": "Música Favorita"},
            ),
        )

    def test_natural_language_playlist_contents_are_routed(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Canciones en la playlist."}
        )

        ChatRouter(core).enviar(
            "Muestra la lista de canciones en la playlist",
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("playlist_show", {"name": ""}),
        )

    def test_youtube_playlist_import_is_routed_without_playback(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Importación iniciada."}
        )

        ChatRouter(core).enviar(
            "Coloca las canciones de esta playlist en la base de datos de "
            "música para mi perfil "
            "https://www.youtube.com/playlist?list=PL123",
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "playlist_import",
                {"source": "https://www.youtube.com/playlist?list=PL123"},
            ),
        )

    def test_playlist_taste_import_routes_profile_and_favorites_mode(self) -> None:
        requests = (
            "Coloca las canciones de esta playlist en los gustos "
            "del perfil de Richar https://www.youtube.com/playlist?list=PL123",
            "Agrega estas canciones a los gustos del perfil de Richar "
            "https://www.youtube.com/playlist?list=PL123",
            "Agrega las canciones de esta playlist "
            "https://www.youtube.com/playlist?list=PL123 "
            "en el perfil de Richar",
            "Coloca estas canciones para el perfil de Richar "
            "https://www.youtube.com/playlist?list=PL123",
            "oloca estas canciones para el perfil de Richar "
            "https://www.youtube.com/playlist?list=PL123",
        )
        for request in requests:
            with self.subTest(request=request):
                core = Mock()
                core.dispatch.return_value = ModuleResponse(
                    {"text": "Importación iniciada."}
                )

                ChatRouter(core).enviar(request, Mock())

                core.dispatch.assert_called_once_with(
                    "musica",
                    ModuleRequest(
                        "playlist_import",
                        {
                            "source": (
                                "https://www.youtube.com/playlist?list=PL123"
                            ),
                            "save_as_favorites": True,
                            "profile_name": "Richar",
                        },
                    ),
                )

    def test_chat_previous_and_replay_commands_route_to_music(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Listo."})
        router = ChatRouter(core)

        router.enviar("/previous", Mock())
        router.enviar("/replay", Mock())

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call("musica", ModuleRequest("previous")),
                unittest.mock.call("musica", ModuleRequest("replay")),
            ],
        )

    def test_chat_music_enqueue_confirms_the_action_in_chat(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        router = ChatRouter(core)
        messages: list[str] = []

        response = router.enviar("/play Odoriko", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Odoriko",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )
        self.assertEqual(response.payload["text"], "Buscando.")
        self.assertEqual(messages, ["Buscando."])

    def test_incomplete_playlist_add_prompts_for_missing_song_and_playlist(self) -> None:
        core = Mock()
        messages: list[str] = []

        response = ChatRouter(core).enviar(
            "agrega musica a la playlist",
            messages.append,
        )

        self.assertEqual(core.dispatch.call_count, 0)
        self.assertEqual(
            response.payload["text"],
            "Dime qué canción y a cuál playlist quieres agregar. "
            "Por ejemplo: «Agrega Yellow a mi playlist Favoritos».",
        )
        self.assertEqual(messages, [response.payload["text"]])

    def test_colocame_la_cancion_routes_only_the_named_song(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core).enviar("colocame la cancion Too Sweet", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Too Sweet",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )

    def test_named_song_request_authorizes_longform_playback(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {
                    "query": "Canción solicitada",
                    "track": "Canción solicitada",
                    "artist": "Artista",
                },
            ),
            Mock(),
            requested_text="Thania, pon la canción Canción solicitada",
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Canción solicitada",
                    "use_preferences": False,
                    "single_track": True,
                    "interrupt_current": True,
                    "allow_longform": True,
                },
            ),
        )

    def test_explicit_mix_request_authorizes_longform_playback(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core).enviar("/play Mix Colombiano", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Mix Colombiano",
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )

    def test_direct_video_link_authorizes_longform_playback(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core).enviar(
            "/play https://youtu.be/video-id",
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "https://youtu.be/video-id",
                    "single_track": True,
                    "interrupt_current": True,
                    "allow_longform": True,
                },
            ),
        )

    def test_explicit_link_in_ai_request_authorizes_longform_playback(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {
                    "query": "https://youtube.com/watch?v=video-id",
                    "track": "",
                    "artist": "",
                },
            ),
            Mock(),
            requested_text=(
                "Thania, reproduce este enlace "
                "https://youtube.com/watch?v=video-id"
            ),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "https://youtube.com/watch?v=video-id",
                    "single_track": True,
                    "interrupt_current": True,
                    "allow_longform": True,
                },
            ),
        )

    def test_ai_generated_mix_query_does_not_authorize_longform_playback(
        self,
    ) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {"query": "Salsa Colombiana Mix", "track": "", "artist": ""},
            ),
            Mock(),
            requested_text="pon música de salsa",
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Salsa Colombiana Mix",
                    "interrupt_current": True,
                },
            ),
        )

    def test_profile_and_typed_preference_commands_route_to_music_store(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Guardado."})
        router = ChatRouter(core)

        router.enviar("/music prefer género jazz", Mock())
        router.enviar("/music profile use Ana", Mock())
        router.enviar("/music profile delete Ana Doe", Mock())

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "preference_set",
                        {"category": "genre", "value": "jazz"},
                    ),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest("profile_use", {"name": "Ana"}),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "profile_delete",
                        {"name": "Ana Doe"},
                    ),
                ),
            ],
        )

    def test_typed_music_block_command_preserves_entity_type(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Actualizado."})
        router = ChatRouter(core)

        router.enviar("/music unblock song -- One More Time", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "taste_adjust",
                {
                    "action": "unblock",
                    "entity_type": "song",
                    "reference": "name",
                    "value": "One More Time",
                    "scope": "permanent",
                    "phrase": (
                        "Ajustes de música: unblock song One More Time"
                    ),
                },
            ),
        )

    def test_music_library_state_provider_returns_structured_data(self) -> None:
        state = {"profiles": [{"name": "Rock", "active": True}]}
        core = Mock()
        core.dispatch.return_value = ModuleResponse(state)

        result = ChatRouter(core).music_library_state("Favoritas")

        self.assertEqual(result, state)
        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "music_settings_state",
                {"playlist_name": "Favoritas"},
            ),
            log_request=False,
        )

    def test_profile_favorite_question_and_slash_command_route_to_named_profile(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Canciones guardadas."})
        router = ChatRouter(core)

        router.enviar(
            "Cuáles son las canciones guardadas en el perfil de Richar",
            Mock(),
        )
        router.enviar("/music profile list richar", Mock())

        self.assertEqual(
            core.dispatch.call_args_list,
            [
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "profile_favorites",
                        {"name": "Richar"},
                    ),
                ),
                unittest.mock.call(
                    "musica",
                    ModuleRequest(
                        "profile_favorites",
                        {"name": "richar"},
                    ),
                ),
            ],
        )

    def test_natural_profile_activation_routes_to_profile_use(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Perfil musical cambiado a «richar»."}
        )

        ChatRouter(core).enviar("activa el perfil de richar", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("profile_use", {"name": "richar"}),
        )

    def test_natural_profile_list_request_routes_to_music(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Perfiles musicales:\n- perfil richar"}
        )

        ChatRouter(core).enviar("muéstrame los perfiles existente", Mock())

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("profile_list"),
        )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":"/favorites"}'}},
    )
    def test_misspelled_natural_music_command_routes_to_its_feature(
        self,
        chat_ollama: Mock,
    ) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Canciones favoritas."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar(
            "porfa muestrame mis favorittos",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("favorite_list"),
        )
        self.assertEqual(messages, ["Canciones favoritas."])
        chat_ollama.assert_called_once()

    def test_natural_music_taste_question_routes_to_saved_preferences(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {
                "text": (
                    "¡Claro! Por lo que tengo guardado, te gustan géneros "
                    "como jazz."
                )
            }
        )
        messages: list[str] = []

        ChatRouter(core).enviar(
            "Háblame un poco de mis gustos musicales",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("preferences_list"),
        )
        self.assertEqual(
            messages,
            [
                "¡Claro! Por lo que tengo guardado, te gustan géneros "
                "como jazz."
            ],
        )

    def test_natural_blocked_artist_list_routes_to_music(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Artistas bloqueados:\n- Bad Bunny"}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("¿qué artistas tengo bloqueados?", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "music_blocks_list",
                {"entity_type": "artist"},
            ),
        )
        self.assertEqual(messages, ["Artistas bloqueados:\n- Bad Bunny"])

    def test_generic_music_request_starts_a_personalized_mix(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Preparando una mezcla personalizada para ti."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("pon música", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("play_personalized"),
        )
        self.assertEqual(
            messages,
            ["Preparando una mezcla personalizada para ti."],
        )

    def test_queue_command_opens_queue_and_confirms_it_in_chat(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Cola de música:\n- Canción"}
        )
        open_queue = Mock()
        router = ChatRouter(core)
        router.set_music_queue_requested_callback(open_queue)
        messages: list[str] = []

        router.enviar("/queue", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("queue_list"),
        )
        open_queue.assert_called_once_with()
        self.assertEqual(messages, ["Cola de música:\n- Canción"])

    def test_natural_queue_open_request_opens_queue_and_confirms_it(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Cola de música:\n- Canción"}
        )
        open_queue = Mock()
        router = ChatRouter(core)
        router.set_music_queue_requested_callback(open_queue)
        messages: list[str] = []

        router.enviar("abre la cola de canciones", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("queue_list"),
        )
        open_queue.assert_called_once_with()
        self.assertEqual(messages, ["Cola de música:\n- Canción"])

    def test_compound_personalized_play_then_open_player(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Preparando una mezcla personalizada para ti."}
        )
        open_player = Mock()
        router = ChatRouter(core)
        router.set_music_player_requested_callback(open_player)
        messages: list[str] = []

        router.enviar(
            "reproduce música y abre el reproductor de música",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("play_personalized"),
        )
        open_player.assert_called_once_with()
        self.assertEqual(
            messages,
            [
                "Preparando una mezcla personalizada para ti.",
                "Abriendo el reproductor de música.",
            ],
        )

    def test_compound_resume_without_article_then_open_player(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Continuando la música."}
        )
        open_player = Mock()
        router = ChatRouter(core)
        router.set_music_player_requested_callback(open_player)
        messages: list[str] = []

        router.enviar(
            "sigue reproduciendo musica y abre el reproductor",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("resume"),
        )
        open_player.assert_called_once_with()
        self.assertEqual(
            messages,
            [
                "Continuando la música.",
                "Abriendo el reproductor de música.",
            ],
        )

    def test_slash_play_then_hide_player_dispatches_in_order(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando pop."})
        hide_player = Mock()
        router = ChatRouter(core)
        router.set_music_player_hidden_callback(hide_player)
        messages: list[str] = []

        router.enviar("/play pop; /player hide", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "pop",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )
        hide_player.assert_called_once_with()
        self.assertEqual(
            messages,
            ["Buscando pop.", "Ocultando el reproductor de música."],
        )

    def test_natural_song_request_then_hide_player_runs_both_actions(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Buscando Ofelia de Taylor Sweet."}
        )
        hide_player = Mock()
        router = ChatRouter(core)
        router.set_music_player_hidden_callback(hide_player)
        messages: list[str] = []

        router.enviar(
            "reproduce ofelia de taylor sweet y cierra el reproductor de musica",
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "ofelia de taylor sweet",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                },
            ),
        )
        hide_player.assert_called_once_with()
        self.assertEqual(
            messages,
            [
                "Buscando Ofelia de Taylor Sweet.",
                "Ocultando el reproductor de música.",
            ],
        )

    def test_recommendations_command_uses_music_module_without_autoplay(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Sugerencias basadas en el perfil."}
        )
        messages: list[str] = []

        response = ChatRouter(core).enviar("/recommend", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("recommendations_list"),
        )
        self.assertEqual(response.payload["text"], "Sugerencias basadas en el perfil.")
        self.assertEqual(messages, ["Sugerencias basadas en el perfil."])

    def test_chat_can_disable_recommendations_for_the_active_profile(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "No recomendaré música en este perfil."}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("no me recomiendes música", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "music_recommendations_set",
                {"enabled": False},
            ),
        )
        self.assertEqual(
            messages,
            ["No recomendaré música en este perfil."],
        )

    def test_chat_stores_a_negative_artist_recommendation_as_profile_block(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Hecho, no pondré más Carlos Vives."}
        )

        ChatRouter(core).enviar(
            "no me recomiendes música de Carlos Vives",
            Mock(),
        )

        request = core.dispatch.call_args.args[1]
        self.assertEqual(request.action, "taste_adjust")
        self.assertEqual(request.payload["action"], "block")
        self.assertEqual(request.payload["entity_type"], "artist")
        self.assertEqual(request.payload["value"], "Carlos Vives")
        self.assertEqual(request.payload["scope"], "permanent")

    def test_chat_stores_mexican_corridos_dislike_as_profile_genre_block(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse(
            {"text": "Hecho, evitaré los corridos de México."}
        )

        ChatRouter(core).enviar(
            "y los corridos de mexico tampoco me gustan",
            Mock(),
        )

        request = core.dispatch.call_args.args[1]
        self.assertEqual(request.action, "taste_adjust")
        self.assertEqual(request.payload["action"], "block")
        self.assertEqual(request.payload["entity_type"], "genre")
        self.assertEqual(request.payload["value"], "corridos de mexico")
        self.assertEqual(request.payload["scope"], "permanent")
        self.assertEqual(request.payload["intensity"], "strong")

    def test_ai_music_events_confirm_the_action_in_chat(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Pausando."})
        router = ChatRouter(core)
        messages: list[str] = []

        router._handle_ai_event(
            ModuleEvent("ia", "music.pause"),
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("pause"),
        )
        self.assertEqual(messages, ["Pausando."])

    def test_ai_music_enqueue_confirms_the_action_in_chat(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        router = ChatRouter(core)
        messages: list[str] = []

        router._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {
                    "query": "Odoriko Vaundy",
                    "track": "Odoriko",
                    "artist": "Vaundy",
                },
            ),
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Odoriko Vaundy",
                    "use_preferences": False,
                    "single_track": True,
                    "interrupt_current": True,
                    "allow_longform": True,
                },
            ),
        )
        self.assertEqual(messages, ["Buscando."])

    def test_ai_lyric_music_search_does_not_force_profile_preferences(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {"query": "y si te quedas esta noche canción"},
            ),
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "y si te quedas esta noche canción",
                    "interrupt_current": True,
                },
            ),
        )

    def test_ai_generic_music_request_starts_personalized_mix(self) -> None:
        core = Mock()
        question = "Claro. ¿Qué canción o género te gustaría escuchar?"
        core.dispatch.return_value = ModuleResponse(
            {"text": question, "requires_user_input": True}
        )
        messages: list[str] = []

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {"query": "música", "track": "", "artist": ""},
            ),
            messages.append,
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("play_personalized"),
        )
        self.assertEqual(messages, [question])

    def test_personalized_command_displays_question_when_profile_is_empty(
        self,
    ) -> None:
        core = Mock()
        question = "¿Qué canción o género te gustaría escuchar?"
        core.dispatch.return_value = ModuleResponse(
            {"text": question, "requires_user_input": True}
        )
        messages: list[str] = []

        ChatRouter(core).enviar("pon música", messages.append)

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest("play_personalized"),
        )
        self.assertEqual(messages, [question])

    def test_ai_artist_only_event_requests_multiple_tracks(self) -> None:
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {
                    "query": "Coldplay",
                    "track": "",
                    "artist": "Coldplay",
                },
            ),
            Mock(),
        )

        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Coldplay",
                    "use_preferences": False,
                    "artist": True,
                },
            ),
        )

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"Staring Tipling Rock",'
                    '"track":"Staring","artist":"Tipling Rock"}'
                )
            }
        },
    )
    def test_classifier_extracts_track_and_artist_for_music_search(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "coloca staring de tipling rock",
            model="classifier-model",
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "Staring Tipling Rock",
                track="Staring",
                artist="Tipling Rock",
                single_track=True,
            ),
        )
        chat_ollama.assert_called_once()

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        side_effect=[
            {
                "message": {
                    "content": (
                        '{"intent":"play_music","query":"Ricardo Arjona",'
                        '"track":"",'
                        '"artist":"Ricardo Arjona"}'
                    )
                }
            },
            {
                "message": {
                    "content": (
                        '{"intent":"play_music","query":"Ricardo Arjona",'
                        '"track":"",'
                        '"artist":"Ricardo Arjona"}'
                    )
                }
            },
        ],
    )
    def test_classifier_extracts_each_song_from_two_explicit_orders(
        self,
        chat_ollama: Mock,
    ) -> None:
        intents = detectar_intenciones_media(
            "coloca no cambia nada de ricardo arjona y coloca en cola "
            "el amor que me tenia de ricardo arjona",
            model="classifier-model",
        )

        self.assertEqual(
            intents,
            (
                MediaIntent(
                    "play_music",
                    "no cambia nada de ricardo arjona",
                    artist="Ricardo Arjona",
                ),
                MediaIntent(
                    "play_music",
                    "el amor que me tenia de ricardo arjona",
                    artist="Ricardo Arjona",
                ),
            ),
        )
        self.assertEqual(
            [
                call.kwargs["messages"][1]["content"]
                for call in chat_ollama.call_args_list
            ],
            [
                "no cambia nada de ricardo arjona",
                "el amor que me tenia de ricardo arjona",
            ],
        )

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"Chop Chop Slide letra '
                    'tambien coloca en la cola Staring Tipling Rock",'
                    '"track":"Staring","artist":"Tipling Rock"}'
                )
            }
        },
    )
    def test_classifier_extracts_enqueued_song_from_mixed_request(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "Chop Chop Slide letra tambien coloca en la cola "
            "staring de tipiling rock",
            model="classifier-model",
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "Staring Tipling Rock",
                track="Staring",
                artist="Tipling Rock",
                single_track=True,
            ),
        )
        self.assertEqual(
            chat_ollama.call_args.kwargs["messages"][1]["content"],
            "staring de tipiling rock",
        )

    @patch(
        "modules.IA_module.intent_classifier.chat_ollama",
        return_value={
            "message": {
                "content": (
                    '{"intent":"play_music","query":"Too Sweet Hozier",'
                    '"track":"Too Sweet","artist":"Hozier"}'
                )
            }
        },
    )
    def test_ollama_paraphrase_routes_to_music_module(
        self,
        chat_ollama: Mock,
    ) -> None:
        prompt = "pon esa canción de Hozier que suena dulce"
        intent = detectar_intencion_media(prompt, model="classifier-model")
        core = Mock()
        core.dispatch.return_value = ModuleResponse({"text": "Buscando."})
        messages: list[str] = []

        ChatRouter(core)._handle_ai_event(
            ModuleEvent(
                "ia",
                "music.enqueue",
                {
                    "query": intent.query,
                    "track": intent.track,
                    "artist": intent.artist,
                    "single_track": intent.single_track,
                },
            ),
            messages.append,
            requested_text=prompt,
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "Too Sweet Hozier",
                track="Too Sweet",
                artist="Hozier",
                single_track=True,
            ),
        )
        core.dispatch.assert_called_once_with(
            "musica",
            ModuleRequest(
                "enqueue",
                {
                    "source": "Too Sweet Hozier",
                    "single_track": True,
                    "allow_longform": True,
                    "interrupt_current": True,
                    "use_preferences": False,
                },
            ),
        )
        self.assertEqual(messages, ["Buscando."])
        chat_ollama.assert_called_once()

    @patch("modules.IA_module.intent_classifier.chat_ollama")
    def test_music_how_to_question_is_left_for_chat(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "¿Cómo coloco música en la cola?",
            model="classifier-model",
        )

        self.assertIsNone(intent)
        chat_ollama.assert_not_called()

    @patch("modules.IA_module.intent_classifier.chat_ollama")
    def test_classifier_routes_a_music_link_without_calling_the_model(
        self,
        chat_ollama: Mock,
    ) -> None:
        intent = detectar_intencion_media(
            "https://media.example/audio?id=1",
        )

        self.assertEqual(
            intent,
            MediaIntent(
                "play_music",
                "https://media.example/audio?id=1",
                single_track=True,
            ),
        )
        chat_ollama.assert_not_called()
        bare_link_intent = detectar_intencion_media(
            "media.example/audio?id=1",
        )
        self.assertEqual(
            bare_link_intent,
            MediaIntent(
                "play_music",
                "media.example/audio?id=1",
                single_track=True,
            ),
        )

    def test_music_slash_commands_are_parsed(self) -> None:
        self.assertEqual(
            parse_music_command("/play Staring de Tipling Rock"),
            MusicCommand(
                "play",
                "Staring de Tipling Rock",
            ),
        )
        self.assertEqual(
            parse_music_command("/queue"),
            MusicCommand("queue_list"),
        )
        self.assertEqual(
            parse_music_command("/skip"),
            MusicCommand("skip"),
        )
        self.assertEqual(parse_music_command("/pause"), MusicCommand("pause"))
        self.assertEqual(parse_music_command("/resume"), MusicCommand("resume"))
        self.assertEqual(parse_music_command("/stop"), MusicCommand("stop"))
        self.assertEqual(
            parse_music_command("/previous"),
            MusicCommand("previous"),
        )
        self.assertEqual(parse_music_command("/prev"), MusicCommand("previous"))
        self.assertEqual(parse_music_command("/replay"), MusicCommand("replay"))
        self.assertEqual(
            parse_music_command("/repeat on"),
            MusicCommand("repeat", "on"),
        )
        self.assertEqual(
            parse_music_command("/repeat off"),
            MusicCommand("repeat", "off"),
        )
        self.assertEqual(
            parse_music_command("/playlist play Favoritos"),
            MusicCommand("playlist_play", name="Favoritos"),
        )
        self.assertEqual(
            interpret_music_text("Pon música de Café Tacvba"),
            MusicCommand("play_artist", "Café Tacvba"),
        )
        self.assertEqual(
            parse_music_command("/music prefer me gusta el lo-fi"),
            MusicCommand(
                "remember_preference",
                "me gusta el lo-fi",
            ),
        )

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(
            MediaIntent(
                "play_music",
                "Staring Tipling Rock",
                track="Staring",
                artist="Tipling Rock",
            ),
        ),
    )
    def test_ai_adapter_emits_music_search_with_track_and_artist(
        self,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest(
                "chat",
                {"text": "coloca staring de tipling rock"},
            ),
            emit=events.append,
        )

        self.assertEqual(response.payload["intent"], "play_music")
        self.assertEqual(events[0].name, "music.enqueue")
        self.assertEqual(
            dict(events[0].payload),
            {
                "query": "Staring Tipling Rock",
                "track": "Staring",
                "artist": "Tipling Rock",
            },
        )

    @patch(
        "modules.IA_module.adapter.detectar_intenciones_media",
        return_value=(
            MediaIntent(
                "play_music",
                "No cambia nada Ricardo Arjona",
                track="No cambia nada",
                artist="Ricardo Arjona",
            ),
            MediaIntent(
                "play_music",
                "El amor que me tenía Ricardo Arjona",
                track="El amor que me tenía",
                artist="Ricardo Arjona",
            ),
        ),
    )
    def test_ai_adapter_emits_each_separate_music_order(
        self,
        _detect_media: Mock,
    ) -> None:
        module = IAModule()
        module._contexto = Mock()
        events = []

        response = module.handle(
            ModuleRequest(
                "chat",
                {
                    "text": (
                        "coloca no cambia nada de ricardo arjona y coloca en "
                        "cola el amor que me tenia de ricardo arjona"
                    )
                },
            ),
            emit=events.append,
        )

        self.assertEqual(response.payload["intent"], "play_music")
        self.assertEqual(
            [event.name for event in events],
            ["music.enqueue", "music.enqueue"],
        )
        self.assertEqual(
            [event.payload["query"] for event in events],
            [
                "No cambia nada Ricardo Arjona",
                "El amor que me tenía Ricardo Arjona",
            ],
        )


if __name__ == "__main__":
    unittest.main()
