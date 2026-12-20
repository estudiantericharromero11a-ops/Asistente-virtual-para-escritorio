"""Pruebas del parser y el intérprete musical independiente."""

import unittest
from unittest.mock import Mock, patch

from modules.music_module.music_commands import (
    MusicCommand,
    interpret_compound_music_commands,
    interpret_music_text,
    parse_music_command,
)
from modules.music_module.music_commands.models import MusicTasteAdjustment


class MusicCommandTests(unittest.TestCase):
    def test_history_management_and_metrics_commands_are_recognized(self) -> None:
        self.assertEqual(
            parse_music_command("/music history clear"),
            MusicCommand("history_clear"),
        )
        self.assertEqual(
            parse_music_command("/music history clear confirm"),
            MusicCommand("history_clear", mode="confirmed"),
        )
        self.assertEqual(
            parse_music_command("/music metrics"),
            MusicCommand("listening_metrics"),
        )
        self.assertEqual(
            interpret_music_text("borra el historial de música"),
            MusicCommand("history_clear"),
        )
        self.assertEqual(
            interpret_music_text("muéstrame las métricas de escucha"),
            MusicCommand("listening_metrics"),
        )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":"/favorites"}'}},
    )
    def test_fuzzy_music_request_is_translated_to_a_supported_command(
        self,
        chat_ollama: Mock,
    ) -> None:
        command = interpret_music_text("porfa muestrame mis favorittos")

        self.assertEqual(command, MusicCommand("favorite_list"))
        chat_ollama.assert_called_once()
        self.assertEqual(
            chat_ollama.call_args.kwargs["messages"][1]["content"],
            "porfa muestrame mis favorittos",
        )
        command_instructions = chat_ollama.call_args.kwargs["messages"][0]["content"]
        self.assertIn("/playlist rename", command_instructions)
        self.assertIn("/music metrics", command_instructions)

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":"/play música"}'}},
    )
    def test_short_typo_in_generic_play_request_starts_personalized_music(
        self,
        chat_ollama: Mock,
    ) -> None:
        command = interpret_music_text("pom musica")

        self.assertEqual(command, MusicCommand("play_personalized"))
        chat_ollama.assert_called_once()

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":""}'}},
    )
    def test_how_to_question_is_not_executed_as_a_music_command(
        self,
        chat_ollama: Mock,
    ) -> None:
        self.assertIsNone(
            interpret_music_text("¿Cómo agrego música a una playlist?")
        )
        chat_ollama.assert_not_called()

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":""}'}},
    )
    def test_music_player_explanation_is_left_for_chat(
        self,
        chat_ollama: Mock,
    ) -> None:
        self.assertIsNone(
            interpret_music_text(
                "dime en 5 lineas como funciona tu reproductor de musica"
            )
        )
        chat_ollama.assert_not_called()

    def test_compound_play_and_queue_are_parsed_in_original_order(self) -> None:
        self.assertEqual(
            interpret_compound_music_commands(
                "coloca coqueta de bochi de rock y pon en cola to sweet"
            ),
            (
                MusicCommand("play", "coqueta de bochi de rock"),
                MusicCommand("queue", "to sweet"),
            ),
        )
        self.assertEqual(
            interpret_compound_music_commands(
                "reproduce to sweet y añade en cola a coqueta de bochi de rock"
            ),
            (
                MusicCommand("play", "to sweet"),
                MusicCommand("queue", "coqueta de bochi de rock"),
            ),
        )

    def test_compound_play_and_open_player_are_parsed_in_original_order(self) -> None:
        self.assertEqual(
            interpret_compound_music_commands(
                "reproduce música y abre el reproductor de música"
            ),
            (
                MusicCommand("play_personalized"),
                MusicCommand("player_show"),
            ),
        )
        self.assertEqual(
            interpret_music_text("abre el reproductor de música"),
            MusicCommand("player_show"),
        )
        self.assertEqual(
            interpret_music_text("cierra el reproductor de música"),
            MusicCommand("player_hide"),
        )

    def test_compound_mixes_natural_and_slash_commands_in_order(self) -> None:
        self.assertEqual(
            interpret_compound_music_commands(
                "pon música; /volume down; pausa la música; /player hide"
            ),
            (
                MusicCommand("play_personalized"),
                MusicCommand("volume_down"),
                MusicCommand("pause"),
                MusicCommand("player_hide"),
            ),
        )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":"/favorites"}'}},
    )
    def test_compound_uses_model_only_for_unresolved_clause(
        self,
        chat_ollama: Mock,
    ) -> None:
        self.assertEqual(
            interpret_compound_music_commands(
                "pon música y muestrame mis favorittos"
            ),
            (
                MusicCommand("play_personalized"),
                MusicCommand("favorite_list"),
            ),
        )
        self.assertEqual(
            chat_ollama.call_args.kwargs["messages"][1]["content"],
            "muestrame mis favorittos",
        )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"commands":["/play rock"]}'}},
    )
    def test_music_query_with_conjunction_is_not_split_into_commands(
        self,
        chat_ollama: Mock,
    ) -> None:
        self.assertIsNone(
            interpret_compound_music_commands("reproduce rock y pop")
        )
        chat_ollama.assert_not_called()

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":"/not-a-command"}'}},
    )
    def test_compound_rejects_unknown_clause_before_dispatch(
        self,
        _chat_ollama: Mock,
    ) -> None:
        with self.assertRaisesRegex(ValueError, "No se pudo identificar"):
            interpret_compound_music_commands(
                "pon música y muestrame mis favorittos"
            )

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":""}'}},
    )
    def test_unrelated_chat_does_not_call_music_translator(
        self,
        chat_ollama: Mock,
    ) -> None:
        self.assertIsNone(interpret_music_text("Hola, ¿cómo estás?"))
        chat_ollama.assert_not_called()

    @patch(
        "modules.IA_module.ollama_server.chat_ollama",
        return_value={"message": {"content": '{"command":"not a slash command"}'}},
    )
    def test_invalid_model_command_falls_back_to_chat(
        self,
        _chat_ollama: Mock,
    ) -> None:
        self.assertIsNone(
            interpret_music_text("porfa muestrame mis favorittos")
        )

    def test_taste_adjustments_are_parsed_without_consuming_chat(self) -> None:
        examples = {
            "Thania, quita esta canción.": MusicTasteAdjustment(
                "remove",
                "song",
                reference="current",
                scope="queue",
                intensity="soft",
                ask_scope=True,
                phrase="quita esta canción.",
            ),
            "quita la siguiente": MusicTasteAdjustment(
                "remove",
                "song",
                reference="next",
                scope="queue",
                intensity="soft",
                phrase="quita la siguiente",
            ),
            "no pongas más a Carlos Vives": MusicTasteAdjustment(
                "block",
                "artist",
                reference="name",
                value="Carlos Vives",
                scope="permanent",
                intensity="strong",
                phrase="no pongas más a Carlos Vives",
            ),
            "no recomiendes esta canción": MusicTasteAdjustment(
                "block",
                "song",
                reference="current",
                value="",
                scope="permanent",
                intensity="strong",
                phrase="no recomiendes esta canción",
            ),
            "hoy no quiero reguetón": MusicTasteAdjustment(
                "block",
                "genre",
                reference="name",
                value="reguetón",
                scope="temporary",
                duration_hours=24,
                intensity="medium",
                phrase="hoy no quiero reguetón",
            ),
            "quita la música": MusicTasteAdjustment(
                "pause",
                "",
                scope="queue",
                intensity="soft",
                phrase="quita la música",
            ),
            "quita eso": MusicTasteAdjustment(
                "clarify",
                "",
                phrase="quita eso",
            ),
            "quítala de mis favoritas": MusicTasteAdjustment(
                "remove_favorite",
                "song",
                reference="current",
                scope="queue",
                phrase="quítala de mis favoritas",
            ),
        }
        for phrase, adjustment in examples.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand(
                        "taste_adjust",
                        argument=adjustment.phrase,
                        taste=adjustment,
                    ),
                )

    def test_combined_genre_and_artist_dislike_is_blocked(self) -> None:
        for phrase in (
            "anota esto, no me gusta la música trap y menos Bad Bunny",
            "anota esto, no me gusta la música de trap y menos Bad Bunny",
        ):
            with self.subTest(phrase=phrase):
                command = interpret_music_text(phrase)
                self.assertEqual(command.action, "taste_adjust")
                self.assertIsNotNone(command.taste)
                assert command.taste is not None
                self.assertEqual(command.taste.action, "block_many")
                self.assertEqual(
                    command.taste.targets,
                    [
                        {"entity_type": "genre", "value": "trap"},
                        {"entity_type": "artist", "value": "Bad Bunny"},
                    ],
                )
        self.assertEqual(
            interpret_music_text("quita el volumen"),
            MusicCommand("volume", "0"),
        )
        self.assertEqual(
            interpret_music_text("limpia la lista"),
            MusicCommand("queue_clear"),
        )

    def test_mexican_corridos_dislikes_create_permanent_genre_blocks(self) -> None:
        for phrase in (
            "y los corridos de México tampoco me gustan",
            "no me gustan los corridos de México",
            "tampoco me gustan los corridos de México",
        ):
            with self.subTest(phrase=phrase):
                command = interpret_music_text(phrase)

                self.assertEqual(command.action, "taste_adjust")
                self.assertIsNotNone(command.taste)
                assert command.taste is not None
                self.assertEqual(command.taste.action, "block")
                self.assertEqual(command.taste.entity_type, "genre")
                self.assertEqual(command.taste.value, "corridos de México")
                self.assertEqual(command.taste.scope, "permanent")
                self.assertEqual(command.taste.intensity, "strong")

    def test_recommendation_opt_out_and_named_music_blocks_are_recognized(self) -> None:
        self.assertEqual(
            interpret_music_text("no me recomiendes música"),
            MusicCommand("recommendations_toggle", mode="off"),
        )
        self.assertEqual(
            interpret_music_text("no me recomiendes más música"),
            MusicCommand("recommendations_toggle", mode="off"),
        )
        self.assertEqual(
            interpret_music_text("vuelve a recomendar música"),
            MusicCommand("recommendations_toggle", mode="on"),
        )
        for phrase, entity_type, value in (
            ("no me recomiendes a Bad Bunny", "artist", "Bad Bunny"),
            (
                "no me recomiendes el artista Carlos Vives",
                "artist",
                "Carlos Vives",
            ),
            (
                "no me recomiendes música de Carlos Vives",
                "artist",
                "Carlos Vives",
            ),
            ("bloquea canciones de maluma", "artist", "maluma"),
            ("no pongas más a Maluma", "artist", "Maluma"),
            ("tampoco me recomiendes regueton", "genre", "regueton"),
            ("ni me recomiendes reguetón", "genre", "reguetón"),
            ("no me sugieras regueton", "genre", "regueton"),
            ("no quiero recomendaciones de regueton", "genre", "regueton"),
            ("deja de recomendarme regueton", "genre", "regueton"),
            ("no pongas regueton", "genre", "regueton"),
            ("no me recomiendes música pop", "genre", "pop"),
            ("no me recomiendes música de trap", "genre", "trap"),
            ("no me recomiendes el género salsa", "genre", "salsa"),
            ("no me recomiendes la canción Yellow", "song", "Yellow"),
        ):
            with self.subTest(phrase=phrase):
                command = interpret_music_text(phrase)
                self.assertEqual(command.action, "taste_adjust")
                self.assertEqual(command.taste.action, "block")
                self.assertEqual(command.taste.entity_type, entity_type)
                self.assertEqual(command.taste.value, value)

    def test_slash_commands_cover_artist_shuffle_and_playlist_management(self) -> None:
        self.assertEqual(
            parse_music_command("/artist Café Tacvba"),
            MusicCommand("play_artist", "Café Tacvba"),
        )
        self.assertEqual(
            parse_music_command("/shuffle off"),
            MusicCommand("shuffle", "off"),
        )
        self.assertEqual(
            parse_music_command("/repeat playlist"),
            MusicCommand("repeat", "playlist"),
        )
        self.assertEqual(
            parse_music_command("/playlist show Favoritos"),
            MusicCommand("playlist_show", name="Favoritos"),
        )
        self.assertEqual(
            parse_music_command("/playlist delete Música Favorita"),
            MusicCommand("playlist_delete", name="Música Favorita"),
        )
        self.assertEqual(
            parse_music_command(
                "/playlist rename Música -- Música Favorita"
            ),
            MusicCommand(
                "playlist_rename",
                "Música Favorita",
                name="Música",
            ),
        )
        self.assertEqual(
            parse_music_command(
                "/playlist add Favoritos -- Soda Stereo - De música ligera"
            ),
            MusicCommand(
                "playlist_add",
                "Soda Stereo - De música ligera",
                name="Favoritos",
            ),
        )
        self.assertEqual(
            parse_music_command(
                "/playlist remove Favoritos -- De música ligera"
            ),
            MusicCommand(
                "playlist_remove",
                "De música ligera",
                name="Favoritos",
            ),
        )
        self.assertEqual(
            parse_music_command(
                "/playlist import https://www.youtube.com/playlist?list=PL123"
            ),
            MusicCommand(
                "playlist_import",
                "https://www.youtube.com/playlist?list=PL123",
            ),
        )
        self.assertEqual(
            parse_music_command("/music profile create Ana"),
            MusicCommand("profile_create", name="Ana"),
        )
        self.assertEqual(
            parse_music_command("/music profile use Ana"),
            MusicCommand("profile_use", name="Ana"),
        )
        self.assertEqual(
            parse_music_command("/music profile delete Ana Doe"),
            MusicCommand("profile_delete", name="Ana Doe"),
        )
        self.assertEqual(
            parse_music_command("/music profile list richar"),
            MusicCommand("profile_favorites", name="richar"),
        )
        self.assertEqual(
            parse_music_command("/music profile list --richar"),
            MusicCommand("profile_favorites", name="richar"),
        )

    def test_natural_language_playlist_listing_and_playback_are_recognized(self) -> None:
        for phrase in (
            "muéstrame las playlists",
            "muestrame las playlist",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("playlist_list"),
                )

        for phrase in (
            "reproduce la playlist Música",
            "reproduce playlist Música",
            "pon mi playlist Música en modo aleatorio",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand(
                        "playlist_play",
                        name="Música",
                        mode=(
                            "shuffle"
                            if "aleatorio" in phrase
                            else ""
                        ),
                    ),
                )
        self.assertEqual(
            parse_music_command("/music profile favorites Richar"),
            MusicCommand("profile_favorites", name="Richar"),
        )
        self.assertEqual(
            parse_music_command("/music prefer género jazz"),
            MusicCommand("remember_preference", "jazz", mode="genre"),
        )
        self.assertEqual(
            parse_music_command("/music forget artista Coldplay"),
            MusicCommand("remove_preference", "Coldplay", mode="artist"),
        )
        self.assertEqual(
            parse_music_command("/music block artist -- Daft Punk"),
            MusicCommand("music_block", "Daft Punk", mode="artist"),
        )
        self.assertEqual(
            parse_music_command("/music unblock canción -- One More Time"),
            MusicCommand("music_unblock", "One More Time", mode="song"),
        )
        self.assertEqual(
            parse_music_command("/music history 12"),
            MusicCommand("history_list", "12"),
        )
        self.assertEqual(
            parse_music_command("/favorite"),
            MusicCommand("favorite_toggle"),
        )
        self.assertEqual(
            parse_music_command("/favorites"),
            MusicCommand("favorite_list"),
        )
        self.assertEqual(
            parse_music_command("/music recommend"),
            MusicCommand("recommendations_list"),
        )
        self.assertEqual(
            parse_music_command("/music recommendations off"),
            MusicCommand("recommendations_toggle", mode="off"),
        )
        self.assertEqual(
            parse_music_command("/music recommend on"),
            MusicCommand("recommendations_toggle", mode="on"),
        )
        self.assertEqual(
            parse_music_command("/music session start synth pop"),
            MusicCommand("session_start", "synth pop"),
        )
        self.assertEqual(
            parse_music_command("/music session continue"),
            MusicCommand("session_continue"),
        )
        self.assertEqual(
            parse_music_command("/music session stop"),
            MusicCommand("session_stop"),
        )
        self.assertEqual(
            parse_music_command("/music session status"),
            MusicCommand("session_status"),
        )

    def test_natural_language_controls_do_not_require_the_chat_model(self) -> None:
        examples = {
            "pausa la música": MusicCommand("pause"),
            "continúa la música": MusicCommand("resume"),
            "sigue reproduciendo música": MusicCommand("resume"),
            "sigue reproduciendo la música": MusicCommand("resume"),
            "canción anterior": MusicCommand("previous"),
            "otra canción": MusicCommand("skip"),
            "repite la playlist": MusicCommand("repeat", "playlist"),
            "desactiva la repetición": MusicCommand("repeat", "off"),
            "mezcla la cola": MusicCommand("shuffle", "on"),
            "baja el volumen": MusicCommand("volume_down"),
            "reproduce back to friend": MusicCommand(
                "play",
                "back to friend",
            ),
            "me gusta esta canción": MusicCommand("favorite_toggle"),
            "me gusta la canción": MusicCommand("favorite_toggle"),
            "me gusta la canción que está sonando": MusicCommand(
                "favorite_toggle"
            ),
            "me gusta la cancion que esta sonando": MusicCommand(
                "favorite_toggle"
            ),
            "me gustaba la canción": MusicCommand("favorite_toggle"),
            "me gustó la canción": MusicCommand("favorite_toggle"),
            "me encantó la canción": MusicCommand("favorite_toggle"),
            "muestra mis favoritas": MusicCommand("favorite_list"),
            "cuáles son las canciones guardadas en el perfil de Richar":
                MusicCommand("profile_favorites", name="Richar"),
            "muestra las canciones favoritas del perfil Richar":
                MusicCommand("profile_favorites", name="Richar"),
            "muéstrame el historial de canciones": MusicCommand(
                "history_list",
                "20",
            ),
            "lista mi historial de reproducción 5": MusicCommand(
                "history_list",
                "5",
            ),
            "quita Yellow de favoritos": MusicCommand(
                "favorite_remove",
                "Yellow",
            ),
            "recomiéndame música": MusicCommand("recommendations_list"),
            "háblame un poco de mis gustos musicales": MusicCommand(
                "list_preferences"
            ),
            "¿Cuáles son mis preferencias musicales?": MusicCommand(
                "list_preferences"
            ),
            "Thania, cuéntame algo de mis gustos musicales": MusicCommand(
                "list_preferences"
            ),
            "inicia una sesión musical de jazz": MusicCommand(
                "session_start",
                "jazz",
            ),
            "continúa la sesión musical": MusicCommand("session_continue"),
            "detén la sesión": MusicCommand("session_stop"),
            "estado de la sesión musical": MusicCommand("session_status"),
            "Qué me recomiendas escuchar": MusicCommand(
                "recommendations_list"
            ),
        }
        for phrase, expected in examples.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(interpret_music_text(phrase), expected)

    def test_blocked_music_lists_are_recognized_in_natural_language(self) -> None:
        examples = {
            "que artistas tengo bloqueados": MusicCommand(
                "blocked_list",
                mode="artist",
            ),
            "¿qué artistas tengo bloqueados?": MusicCommand(
                "blocked_list",
                mode="artist",
            ),
            "muestra mis canciones bloqueadas": MusicCommand(
                "blocked_list",
                mode="song",
            ),
            "qué géneros están bloqueados": MusicCommand(
                "blocked_list",
                mode="genre",
            ),
            "¿qué tengo bloqueado?": MusicCommand("blocked_list"),
        }
        for phrase, expected in examples.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(interpret_music_text(phrase), expected)
        self.assertEqual(
            parse_music_command("/music blocks artists"),
            MusicCommand("blocked_list", mode="artist"),
        )

    def test_natural_language_extracts_artist_and_local_playlist_entities(self) -> None:
        self.assertEqual(
            interpret_music_text("Pon música de Café Tacvba"),
            MusicCommand("play_artist", "Café Tacvba"),
        )
        self.assertEqual(
            interpret_music_text(
                "Quita De música ligera de mi playlist Favoritos"
            ),
            MusicCommand(
                "playlist_remove",
                "De música ligera",
                name="Favoritos",
            ),
        )
        self.assertEqual(
            interpret_music_text("Reproduce mi playlist Favoritos en aleatorio"),
            MusicCommand(
                "playlist_play",
                name="Favoritos",
                mode="shuffle",
            ),
        )
        self.assertEqual(
            interpret_music_text("Crea una playlist llamada Favoritos"),
            MusicCommand("playlist_create", name="Favoritos"),
        )
        self.assertEqual(
            interpret_music_text("Agrega Yellow a mi playlist Favoritos"),
            MusicCommand(
                "playlist_add",
                "Yellow",
                name="Favoritos",
            ),
        )
        self.assertEqual(
            interpret_music_text("Agrega música a la playlist"),
            MusicCommand("playlist_add"),
        )
        self.assertEqual(
            interpret_music_text("Muestra mis playlists"),
            MusicCommand("playlist_list"),
        )
        for phrase in (
            "Muéstrame la playlist de canciones",
            "Muestra la lista de canciones en la playlist",
            "Muestra las canciones de la playlist",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("playlist_show"),
                )
        self.assertEqual(
            interpret_music_text(
                "Muestra las canciones de la playlist Favoritos"
            ),
            MusicCommand("playlist_show", name="Favoritos"),
        )
        self.assertEqual(
            interpret_music_text(
                "Coloca las canciones de esta playlist en la base de datos "
                "de música para mi perfil "
                "https://www.youtube.com/playlist?list=PL123"
            ),
            MusicCommand(
                "playlist_import",
                "https://www.youtube.com/playlist?list=PL123",
            ),
        )
        self.assertEqual(
            interpret_music_text(
                "Coloca las canciones de esta playlist en los gustos "
                "del perfil de Richar "
                "https://www.youtube.com/playlist?list=PL123"
            ),
            MusicCommand(
                "playlist_import",
                "https://www.youtube.com/playlist?list=PL123",
                mode="favorites",
                name="Richar",
            ),
        )
        for request in (
            "Agrega estas canciones a los gustos del perfil de Ana "
            "https://www.youtube.com/playlist?list=PL123",
            "Agrega estas canciones a los gustos de Ana "
            "https://www.youtube.com/playlist?list=PL123",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    interpret_music_text(request),
                    MusicCommand(
                        "playlist_import",
                        "https://www.youtube.com/playlist?list=PL123",
                        mode="favorites",
                        name="Ana",
                    ),
                )

    def test_natural_profile_activation_is_not_parsed_as_a_music_search(self) -> None:
        for request in (
            "Activa el perfil de Richar",
            "Thania, cambia al perfil de Richar.",
            "Usa el perfil Richar",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    interpret_music_text(request),
                    MusicCommand("profile_use", name="Richar"),
                )

    def test_playlist_url_before_target_profile_is_imported_as_taste(self) -> None:
        playlist_url = (
            "https://www.youtube.com/playlist?"
            "list=PLWIF9UBJr918&si=1DrwqKS1R3h2Aw98"
        )

        command = interpret_music_text(
            "Agrega las canciones de esta playlist "
            f"{playlist_url} en el perfil de richar"
        )

        self.assertEqual(
            command,
            MusicCommand(
                "playlist_import",
                playlist_url,
                mode="favorites",
                name="richar",
            ),
        )

    def test_songs_for_profile_without_explicit_taste_word_are_imported(self) -> None:
        playlist_url = "https://www.youtube.com/playlist?list=PL123"

        for verb in ("Coloca", "oloca"):
            with self.subTest(verb=verb):
                command = interpret_music_text(
                    f"{verb} estas canciones para el perfil de Richar "
                    f"{playlist_url}"
                )

                self.assertEqual(
                    command,
                    MusicCommand(
                        "playlist_import",
                        playlist_url,
                        mode="favorites",
                        name="Richar",
                    ),
                )

    def test_natural_profile_list_request_is_routed_to_music(self) -> None:
        for request in (
            "muéstrame los perfiles existentes",
            "muestrame los perfiles existente",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    interpret_music_text(request),
                    MusicCommand("profile_list"),
                )

    def test_personalized_music_requests_are_routed_as_music_commands(self) -> None:
        personalized = (
            "Thania, pon música",
            "Thania, coloca música.",
            "Thania, ponme música.",
            "Thania, reproduce música.",
            "Thania, toca música.",
            "Thania, pon algo de música.",
            "Thania, dale play a la música.",
            "Thania, quiero escuchar música.",
            "Thania, ponme una canción.",
            "Thania, activa la música.",
            "Thania, pon mi música favorita.",
            "Thania, sorpréndeme con una canción.",
            "Thania, pon lo que sea.",
            "Thania, pon música aleatoria.",
            "Thania, pon algo que me guste.",
            "Thania, pon música según mis gustos.",
            "Thania, reproduce muisca.",
        )
        for phrase in personalized:
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("play_personalized"),
                )

    def test_incomplete_play_and_search_phrases_start_personalized_music(self) -> None:
        for phrase in (
            "Thania, reproduce",
            "Thania, pon",
            "Thania, coloca",
            "Thania, busca canción",
            "Thania, buscar música",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("play_personalized"),
                )

    def test_search_song_phrases_play_the_requested_title(self) -> None:
        for phrase in (
            "Thania, busca canción Too Sweet",
            "Thania, busca una canción llamada Too Sweet",
            "Thania, buscar Too Sweet",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("play", "Too Sweet"),
                )

    def test_colloquial_place_song_requests_extract_only_the_song_title(self) -> None:
        for phrase in (
            "colócame la canción Too Sweet",
            "colocame la cancion Too Sweet",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("play", "Too Sweet"),
                )

    def test_queue_requests_are_recognized_without_consuming_chat_text(self) -> None:
        examples = {
            "muéstrame la cola": MusicCommand("queue_list"),
            "abre la cola de canciones": MusicCommand("queue_list"),
            "abre cola de canciones": MusicCommand("queue_list"),
            "abre el listado de canciones": MusicCommand("queue_list"),
            "abre el listado de las canciones": MusicCommand("queue_list"),
            "abre las canciones que están sonando": MusicCommand("queue_list"),
            "abre las canciones que se están reproduciendo": MusicCommand(
                "queue_list"
            ),
            "muéstrame las canciones que están sonando": MusicCommand(
                "queue_list"
            ),
            "abre las canciones en reproducción": MusicCommand("queue_list"),
            "abre la playlist": MusicCommand("queue_list"),
            "coloca en cola la canción 'Too Sweet'": MusicCommand(
                "queue",
                "Too Sweet",
            ),
            "colocame en cola venezia de los hombres g": MusicCommand(
                "queue",
                "venezia de los hombres g",
            ),
            "colócame en cola venezia de los hombres g": MusicCommand(
                "queue",
                "venezia de los hombres g",
            ),
            "añade en cola a Coqueta de Bochi de Rock": MusicCommand(
                "queue",
                "Coqueta de Bochi de Rock",
            ),
            "pon Too Sweet en la cola": MusicCommand(
                "queue",
                "Too Sweet",
            ),
            "coloca en cola música que me guste": MusicCommand(
                "queue",
                "música que me guste",
                mode="taste",
            ),
            "pon Despacito de primera": MusicCommand(
                "queue_move_title",
                "Despacito",
            ),
            "quita Tusa de la cola": MusicCommand(
                "queue_remove_title",
                "Tusa",
            ),
            "reproduce La Bicicleta a continuación": MusicCommand(
                "play_next",
                "La Bicicleta",
            ),
            "limpia la cola": MusicCommand("queue_clear"),
            "sí": MusicCommand("confirmation_reply", mode="yes"),
        }
        for phrase, expected in examples.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(interpret_music_text(phrase), expected)

        self.assertEqual(
            parse_music_command("/queue move 2 1"),
            MusicCommand("queue_move", "2 1"),
        )
        self.assertEqual(
            parse_music_command("/volume 65"),
            MusicCommand("volume", "65"),
        )
        self.assertEqual(
            parse_music_command("/volume down"),
            MusicCommand("volume_down"),
        )
        self.assertEqual(
            parse_music_command("/queue remove 3"),
            MusicCommand("queue_remove", "3"),
        )
        self.assertEqual(
            parse_music_command(
                "/music feedback dislike -- Despacito -- Luis Fonsi -- Pop"
            ),
            MusicCommand(
                "track_feedback",
                "Despacito -- Luis Fonsi -- Pop",
                mode="dislike",
            ),
        )

    def test_context_and_genre_requests_keep_their_search_terms(self) -> None:
        examples = {
            "Thania, pon música para estudiar": ("para estudiar", "taste"),
            "Thania, pon música de fondo": ("música de fondo", "taste"),
            "Thania, pon música de los 80": ("música de los 80", "taste"),
            "Thania, pon música de mi infancia": (
                "música de mi infancia",
                "taste",
            ),
            "Thania, pon canciones infantiles para los niños": (
                "infantiles para los niños",
                "taste",
            ),
            "Thania, pon música para meditar": ("para meditar", "taste"),
            "Thania, pon champeta": ("champeta", "taste"),
            "Thania, pon rock en español": ("rock en español", "taste"),
            "Thania, pon al artista Carlos Vives": ("Carlos Vives", ""),
            "Thania, toca canciones del artista Carlos Vives": (
                "Carlos Vives",
                "",
            ),
            "Thania, pon la canción Despacito": ("Despacito", ""),
        }
        for phrase, (query, mode) in examples.items():
            with self.subTest(phrase=phrase):
                command = interpret_music_text(phrase)
                expected_action = "play_artist" if not mode and "artista" in phrase else "play"
                self.assertEqual(command.argument, query)
                self.assertEqual(command.mode, mode)
                self.assertEqual(command.action, expected_action)

    def test_scheduling_and_remote_device_requests_are_not_searched_as_songs(self) -> None:
        unsupported = (
            "Thania, despiértame con música.",
            "Thania, pon música a las 6 de la mañana todos los días.",
            "Thania, pon música en la sala.",
            "Thania, pon música en todos los dispositivos.",
        )
        for phrase in unsupported:
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("unsupported"),
                )

    def test_sleep_timer_requests_start_music_session_with_duration(self) -> None:
        examples = {
            "Thania, pon música por 30 minutos.": "30",
            "Thania, pon música y apágala en una hora.": "60",
            "pon música para estudiar por 2 horas": "120",
            "reproduce música por media hora": "30",
        }
        for phrase, duration in examples.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    interpret_music_text(phrase),
                    MusicCommand("session_start", mode=duration),
                )

        self.assertEqual(
            interpret_music_text("pon música por 13 horas"),
            MusicCommand("unsupported"),
        )

    def test_non_music_messages_are_not_consumed(self) -> None:
        self.assertIsNone(interpret_music_text("¿Qué opinas de esta canción?"))
        self.assertIsNone(interpret_music_text("Thania, ¿qué es la música?"))
        self.assertIsNone(interpret_music_text("Hola, ¿cómo estás?"))


if __name__ == "__main__":
    unittest.main()
