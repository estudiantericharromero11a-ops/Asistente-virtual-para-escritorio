import tempfile
import unittest
from types import ModuleType
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from modules.voice_module.audio_filter import (
    is_loopback_device,
    resolve_physical_input_devices,
)
from modules.voice_module.parser import (
    normalize_voice_text,
    parse_voice_command,
    strip_wake_word,
)
from modules.voice_module.settings import (
    VoiceSettings,
    load_voice_settings,
    save_voice_settings,
)
from modules.voice_module.adapter import VoiceModule


class VoiceModuleTests(unittest.TestCase):
    def test_loopback_devices_are_rejected_and_physical_mic_is_kept(self) -> None:
        class FakeSoundDevice:
            def query_devices(self, kind=None):
                devices = [
                    {"name": "Stereo Mix", "max_input_channels": 2},
                    {"name": "Micrófono físico", "max_input_channels": 2},
                    {"name": "CABLE Output", "max_input_channels": 2},
                ]
                if kind == "input":
                    return devices[1]
                return devices

        resolved = resolve_physical_input_devices(
            FakeSoundDevice(),
            ("0", "1", "2"),
        )
        self.assertEqual(resolved, [1])
        self.assertTrue(is_loopback_device("Mezcla estéreo"))
        self.assertTrue(is_loopback_device("VB-Audio Virtual Cable"))

    def test_vad_discards_non_voice_before_transcription(self) -> None:
        model = Mock()
        module = VoiceModule(
            music_state_provider=lambda: {
                "active": True,
                "paused": False,
            },
        )
        module._settings = VoiceSettings(vad_threshold=0.35)
        audio = np.full(1600, 0.01, dtype=np.float32)

        with patch(
            "modules.voice_module.adapter.human_speech_detected",
            return_value=False,
        ) as vad:
            module._recognize_frames((model, "es"), [audio])

        model.transcribe.assert_not_called()
        vad.assert_called_once()
        self.assertEqual(vad.call_args.kwargs["threshold"], 0.50)
        self.assertAlmostEqual(
            float(np.max(np.abs(vad.call_args.args[0]))),
            1.0,
        )

    def test_live_monitor_uses_configured_volume(self) -> None:
        output_writes = []

        class FakeInputStream:
            def __init__(self, **_kwargs: object) -> None:
                return

            def start(self) -> None:
                return

            def read(self, _frames: int) -> tuple[np.ndarray, bool]:
                module._stop_event.set()
                return (
                    np.full((1600, 1), 32767, dtype=np.int16),
                    False,
                )

            def stop(self) -> None:
                return

            def close(self) -> None:
                return

        class FakeOutputStream:
            def __init__(self, **_kwargs: object) -> None:
                return

            def start(self) -> None:
                return

            def write(self, data: np.ndarray) -> None:
                output_writes.append(data.copy())

            def stop(self) -> None:
                return

            def close(self) -> None:
                return

        fake_sd = ModuleType("sounddevice")
        fake_sd.InputStream = FakeInputStream
        fake_sd.OutputStream = FakeOutputStream
        module = VoiceModule()
        module._settings = VoiceSettings(
            monitor_enabled=True,
            monitor_volume=25,
        )
        module._create_recognizer = lambda: (Mock(), "es")

        with (
            patch.dict("sys.modules", {"sounddevice": fake_sd}),
            patch(
                "modules.voice_module.adapter.resolve_physical_input_devices",
                return_value=[None],
            ),
        ):
            module._listen_loop()

        self.assertEqual(len(output_writes), 1)
        self.assertAlmostEqual(
            float(np.max(output_writes[0])),
            0.25,
            places=2,
        )

    def test_active_music_echo_is_discarded_but_explicit_controls_pass(
        self,
    ) -> None:
        commands = []
        module = VoiceModule(
            command_callback=lambda command, text: commands.append(
                (command.action, text)
            ),
            music_state_provider=lambda: {
                "active": True,
                "paused": False,
                "title": "Too Sweet",
                "artist": "Hozier",
            },
        )

        module._handle_transcription("Thania Too Sweet")
        module._handle_transcription("Thania pausa")
        module._handle_transcription("stop")

        self.assertEqual(
            commands,
            [
                ("pause", "pausa"),
                ("stop", "stop"),
            ],
        )

    def test_wake_word_variants(self) -> None:
        variants = (
            "Thania, abre la cola",
            "tania abre la cola",
            "Taniah abre la cola",
            "Dania abre la cola",
            "than ia abre la cola",
            "tan ia abre la cola",
            "tánia: abre la cola",
            "tanya abre la cola",
            "oye Thania abre la cola",
            "hey Thania abre la cola",
        )
        for text in variants:
            with self.subTest(text=text):
                remainder = strip_wake_word(text)
                self.assertIsNotNone(remainder)
                self.assertNotIn("thania", normalize_voice_text(remainder))

    def test_text_without_wake_word_is_ignored(self) -> None:
        self.assertIsNone(strip_wake_word("abre la cola"))
        for phrase in ("you", "You.", "what is it that um...", "abre la cola"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(strip_wake_word(phrase))

    def test_outro_or_hallucinated_next_does_not_trigger_skip(self) -> None:
        for phrase in (
            "Thanks for watching, see you next time!",
            "see you next time",
            "Juno dos",
        ):
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertNotEqual(command.action, "next")

    def test_standalone_next_commands_still_work(self) -> None:
        for phrase in ("next", "next song", "siguiente", "siguiente canción"):
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.action, "next")

    def test_reserved_aliases_are_not_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice.json"
            save_voice_settings(
                VoiceSettings(aliases=("Thania", "You", "Nova")),
                path,
            )
            loaded = load_voice_settings(path)
            self.assertIn("Nova", loaded.aliases)
            self.assertNotIn("You", loaded.aliases)

    def test_misheard_wake_only_does_not_become_conversation(self) -> None:
        for phrase in ("Hania.", "Hania", "Haniah.", "Hanya"):
            with self.subTest(phrase=phrase):
                remainder = strip_wake_word(phrase)
                self.assertIn(remainder, ("", None))

    def test_volume_words_and_limits(self) -> None:
        command = parse_voice_command("volumen al ochenta")
        self.assertEqual(command.kind, "order")
        self.assertEqual(command.action, "volume")
        self.assertEqual(command.argument, "80")

        command = parse_voice_command("volumen al treinta y cinco")
        self.assertEqual(command.action, "volume")
        self.assertEqual(command.argument, "35")

        command = parse_voice_command("volumen al ciento veinte")
        self.assertEqual(command.kind, "clarification")

    def test_music_settings_and_queue_actions(self) -> None:
        self.assertEqual(
            parse_voice_command("abre los ajustes de música").action,
            "music_settings",
        )
        self.assertEqual(
            parse_voice_command("abre la cola de canciones").action,
            "queue_open",
        )
        self.assertEqual(
            parse_voice_command("cierra la cola de canciones").action,
            "queue_close",
        )
        self.assertEqual(
            parse_voice_command("vacía la cola").action,
            "queue_clear",
        )

    def test_fuzzy_hide_player_and_incomplete_queue(self) -> None:
        self.assertEqual(
            parse_voice_command("sierra reproductor de música").action,
            "player_hide",
        )
        command = parse_voice_command("abre la cola de que")
        self.assertEqual(command.kind, "clarification")
        self.assertIn("abrir", command.clarification)

    def test_misheard_player_commands_are_corrected(self) -> None:
        cases = {
            "Cierra, Reulctor de música": "player_hide",
            "Sierra, El Reproductor de música": "player_hide",
            "Áveri, El Reproductor de música": "player_show",
            "Áveri, el reproductor de música": "player_show",
        }
        for phrase, action in cases.items():
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.kind, "order")
                self.assertEqual(command.action, action)

    def test_titles_are_not_converted_to_numbers(self) -> None:
        command = parse_voice_command(
            "agrega setenta porciento de ricardo arjona"
        )
        self.assertEqual(command.action, "music_queue")
        self.assertIn("setenta porciento", command.argument.lower())

    def test_english_title_is_preserved(self) -> None:
        command = parse_voice_command("play Blinding Lights")
        self.assertEqual(command.action, "music_play")
        self.assertEqual(command.argument, "Blinding Lights")

    def test_misheard_i_cant_handle_change_title_is_corrected(self) -> None:
        for phrase in (
            "reproduce icon handle change",
            "reproduce icon handled chains",
            "play I can't handle change",
            "I can't handle change",
        ):
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.action, "music_play")
                self.assertEqual(command.argument, "I Can't Handle Change")

    def test_common_english_mishearings_are_corrected(self) -> None:
        for phrase, expected in (
            ("reproduce Too Sweet", "Too Sweet"),
            ("reproduce tus huites", "Too Sweet"),
            ("reproduce to sweet", "Too Sweet"),
            ("play Too Sweet", "Too Sweet"),
            ("play Blinding Lights", "Blinding Lights"),
        ):
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.action, "music_play")
                self.assertEqual(command.argument, expected)

    def test_misheard_staring_tipling_rock_variants_are_corrected(self) -> None:
        for phrase in (
            "reproduce starin de tipilin rock",
            "y a reproduce estaring de opinion rock",
            "reproduce staring de tipiling rock",
        ):
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.action, "music_play")
                self.assertEqual(command.argument, "Staring - Tipling Rock")

    def test_staring_tipling_rock_lyric_suffix_is_removed(self) -> None:
        command = parse_voice_command(
            "reproduce staring de tipiling rock letra"
        )
        self.assertEqual(command.action, "music_play")
        self.assertEqual(command.argument, "Staring - Tipling Rock")

    def test_generic_reproduce_music_is_personalized_not_search(self) -> None:
        for phrase in (
            "reproduce música",
            "reproduce music",
            "pon música",
            "play music",
        ):
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.action, "music_personalized")

    def test_english_and_mixed_language_commands_are_deterministic(self) -> None:
        cases = {
            "open music settings": "music_settings",
            "cierra the music player": "player_hide",
            "sube volume al thirty": "volume",
            "play canción Shape of You": "music_play",
            "add Blinding Lights a la cola": "music_queue",
        }
        for phrase, action in cases.items():
            with self.subTest(phrase=phrase):
                command = parse_voice_command(phrase)
                self.assertEqual(command.kind, "order")
                self.assertEqual(command.action, action)

    def test_combined_language_setting_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice.json"
            settings = VoiceSettings(language="es-en")
            save_voice_settings(settings, path)
            self.assertEqual(load_voice_settings(path).language, "es-en")

    def test_aliases_round_trip_and_thania_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice.json"
            save_voice_settings(
                VoiceSettings(
                    aliases=("Thania", "Nova", "Asistente"),
                ),
                path,
            )
            loaded = load_voice_settings(path)
            self.assertEqual(
                loaded.aliases,
                ("Thania", "Nova", "Asistente"),
            )

    def test_noise_suppression_settings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice.json"
            save_voice_settings(
                VoiceSettings(
                    noise_suppression=True,
                    noise_strength=82,
                ),
                path,
            )
            loaded = load_voice_settings(path)
            self.assertTrue(loaded.noise_suppression)
            self.assertEqual(loaded.noise_strength, 82)

    def test_vad_settings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice.json"
            save_voice_settings(
                VoiceSettings(
                    vad_threshold=0.72,
                    vad_min_speech_ms=400,
                ),
                path,
            )
            loaded = load_voice_settings(path)
            self.assertEqual(loaded.vad_threshold, 0.72)
            self.assertEqual(loaded.vad_min_speech_ms, 400)

    def test_voice_commands_use_fast_callback_and_conversation_falls_back(self) -> None:
        commands = []
        conversations = []
        module = VoiceModule(
            utterance_callback=conversations.append,
            command_callback=lambda command, text: commands.append(
                (command.action, command.argument, text)
            ),
        )

        module._handle_transcription("Thania, sube volume al thirty")
        module._handle_transcription("Thania, how are you?")

        self.assertEqual(commands[0][0:2], ("volume", "30"))
        self.assertEqual(conversations, ["how are you?"])

    def test_empty_or_unknown_requires_clarification(self) -> None:
        command = parse_voice_command("agrega")
        self.assertEqual(command.kind, "clarification")
        self.assertTrue(command.clarification)

    def test_voice_settings_round_trip_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice.json"
            save_voice_settings(
                VoiceSettings(
                    microphone="2",
                    listening=True,
                    tts=True,
                    language="auto",
                    noise_suppression=True,
                    noise_strength=70,
                ),
                path,
            )
            loaded = load_voice_settings(path)
            self.assertEqual(loaded.microphone, "2")
            self.assertTrue(loaded.listening)
            self.assertTrue(loaded.tts)
            self.assertEqual(loaded.language, "auto")

            path.write_text("{corrupt", encoding="utf-8")
            fallback = load_voice_settings(path)
            self.assertEqual(fallback, VoiceSettings())


if __name__ == "__main__":
    unittest.main()
