"""Pruebas del sistema biométrico de voz."""

from __future__ import annotations

import tempfile
import unittest
import sqlite3
from types import MappingProxyType
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import tkinter as tk

from core.contracts import ModuleRequest
from modules.voice_module.biometric import (
    IdentityResult,
    SpeakerIdentityService,
    analyze_audio_quality,
    calculate_speaker_metrics,
)
from modules.voice_module.biometric_store import BiometricStore
from modules.voice_module.permissions import verify_pin
from modules.voice_module.adapter import VoiceModule
from modules.voice_module.settings import VoiceSettings
from modules.voice_module.settings import VOICE_ENROLLMENT_PHRASES
from modules.voice_module.speaker_backend import SpeechBrainECAPABackend
from modules.interface.voice_settings_dialog import VoiceSettingsDialog


class MockSpeakerBackend:
    name = "mock"

    def embed(self, audio):
        values = np.asarray(audio, dtype=np.float32).reshape(-1)
        vector = np.asarray(
            [
                float(np.mean(values)),
                float(np.std(values)),
                float(np.max(np.abs(values))),
                1.0,
            ],
            dtype=np.float32,
        )
        return (vector / np.linalg.norm(vector)).tolist()


class CategoricalSpeakerBackend:
    name = "categorical"

    def embed(self, audio):
        mean = float(np.mean(np.asarray(audio, dtype=np.float32)))
        if mean < 0.015:
            vector = np.asarray([1.0, 0.0], dtype=np.float32)
        elif mean > 0.025:
            vector = np.asarray([0.0, 1.0], dtype=np.float32)
        else:
            vector = np.asarray([1.0, 1.0], dtype=np.float32)
        return (vector / np.linalg.norm(vector)).tolist()


def sample(base: float, *, phase: float = 0.0) -> np.ndarray:
    time = np.arange(16000, dtype=np.float32) / 16000
    signal = (
        np.sin(2 * np.pi * 180 * time + phase) * 0.025
        + np.sin(2 * np.pi * 340 * time) * 0.012
        + base
    )
    return signal.astype(np.float32)


class VoiceBiometricTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = BiometricStore(
            database_path=root / "voice.sqlite3",
            key_path=root / "voice.key",
        )
        self.service = SpeakerIdentityService(
            backend=MockSpeakerBackend(),
            store=self.store,
            threshold=0.999,
            min_margin=0.0,
        )

    def tearDown(self) -> None:
        self.service.close()
        self.temp.cleanup()

    def test_owner_enrollment_identifies_and_authorizes_owner(self) -> None:
        owner = self.service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )

        identity = self.service.identify(sample(0.01))

        self.assertEqual(identity.profile_id, owner.profile.profile_id)
        self.assertEqual(identity.role, "owner")
        self.assertTrue(
            self.service.authorize(
                identity,
                "music_play",
            )
        )
        self.assertFalse(
            self.service.authorize(
                identity,
                "manage_users",
            )
        )
        self.assertTrue(
            self.service.authorize(
                identity,
                "manage_users",
                second_factor="1234",
            )
        )

    def test_calibration_phrases_are_visible_and_distinct(self) -> None:
        self.assertEqual(len(VOICE_ENROLLMENT_PHRASES), 5)
        self.assertEqual(len(set(VOICE_ENROLLMENT_PHRASES)), 5)
        self.assertIn("Thania", VOICE_ENROLLMENT_PHRASES[0])
        self.assertIn("Too Sweet", VOICE_ENROLLMENT_PHRASES[3])

    def test_ecapa_backend_uses_copy_strategy_on_windows(self) -> None:
        with patch(
            "speechbrain.inference.speaker.EncoderClassifier.from_hparams"
        ) as from_hparams:
            backend = SpeechBrainECAPABackend(
                savedir=Path(self.temp.name) / "speaker_model"
            )
            backend._load()

        kwargs = from_hparams.call_args.kwargs
        self.assertEqual(
            kwargs["local_strategy"].name,
            "COPY_SKIP_CACHE",
        )

    def test_voice_dialog_refreshes_profiles_after_enrollment(self) -> None:
        dialog = object.__new__(VoiceSettingsDialog)
        dialog.status = Mock()
        dialog.enrollment_phrase = Mock()
        dialog.level_canvas = Mock()
        dialog.level_canvas.winfo_width.return_value = 100
        dialog._level = 0.0
        dialog._colors = {"primary": "black"}
        dialog.refresh_biometric_profiles = Mock()

        dialog.set_voice_status({
            "state": "biometric_enrolled",
            "level": 1,
            "message": "Perfil creado.",
        })

        dialog.refresh_biometric_profiles.assert_called_once_with()

    def test_voice_dialog_reads_core_mapping_payload(self) -> None:
        dialog = object.__new__(VoiceSettingsDialog)
        dialog._biometric_provider = lambda: MappingProxyType({
            "profiles": [
                {
                    "profile_id": "profile-id",
                    "name": "admin",
                    "role": "owner",
                    "suspended": False,
                    "quality": {"score": 0.95},
                    "updated_at": "2026-12-24T00:00:00+00:00",
                }
            ]
        })
        dialog.profile_list = Mock()
        dialog.biometric_status = Mock()
        dialog._profile_ids = []
        dialog._profile_suspended = {}

        dialog.refresh_biometric_profiles()

        dialog.profile_list.delete.assert_called_once_with(0, tk.END)
        dialog.profile_list.insert.assert_called_once()
        dialog.biometric_status.configure.assert_called_once_with(
            text="1 perfiles biométricos."
        )
        self.assertEqual(dialog._profile_ids, ["profile-id"])

    def test_profile_management_uses_dedicated_owner_pin(self) -> None:
        dialog = object.__new__(VoiceSettingsDialog)
        dialog.profile_id = Mock()
        dialog.profile_id.get.return_value = "profile-id"
        dialog.profile_owner_pin = Mock()
        dialog.profile_owner_pin.get.return_value = "1234"
        dialog.permission_music = Mock()
        dialog.permission_music.get.return_value = True
        dialog.permission_volume = Mock()
        dialog.permission_volume.get.return_value = True
        dialog.permission_controls = Mock()
        dialog.permission_controls.get.return_value = True
        dialog.permission_memory = Mock()
        dialog.permission_memory.get.return_value = False
        dialog.permission_admin = Mock()
        dialog.permission_admin.get.return_value = False
        dialog.permission_delete = Mock()
        dialog.permission_delete.get.return_value = False
        dialog.biometric_status = Mock()
        dialog._biometric_action = Mock()

        dialog.save_biometric_permissions()

        dialog._biometric_action.assert_called_once_with(
            "biometric_set_permissions",
            profile_id="profile-id",
            owner_pin="1234",
            permissions={
                "music_play": True,
                "music_volume": True,
                "music_controls": True,
                "personal_memory": False,
                "manage_users": False,
                "delete_information": False,
            },
        )

    def test_authorized_user_requires_owner_pin_and_uses_permissions(self) -> None:
        self.service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )
        with self.assertRaises(PermissionError):
            self.service.enroll_authorized(
                name="Usuario 2",
                samples=[sample(0.03), sample(0.0305), sample(0.0295)],
                owner_pin="wrong",
            )

        enrolled = self.service.enroll_authorized(
            name="Usuario 2",
            samples=[sample(0.03), sample(0.0305), sample(0.0295)],
            owner_pin="1234",
        )
        identity = self.service.identify(sample(0.03))

        self.assertEqual(identity.profile_id, enrolled.profile.profile_id)
        self.assertTrue(self.service.authorize(identity, "music_play"))
        self.assertFalse(self.service.authorize(identity, "personal_memory"))

    def test_unknown_speaker_is_not_authorized(self) -> None:
        self.service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )

        identity = self.service.identify(sample(0.20))

        self.assertFalse(identity.recognized)
        self.assertFalse(self.service.authorize(identity, "music_play"))

    def test_ambiguous_speaker_is_rejected(self) -> None:
        service = SpeakerIdentityService(
            backend=CategoricalSpeakerBackend(),
            store=self.store,
            threshold=0.5,
            min_margin=0.05,
        )
        service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )
        service.enroll_authorized(
            name="Usuario 2",
            samples=[sample(0.03), sample(0.0305), sample(0.0295)],
            owner_pin="1234",
        )

        identity = service.identify(sample(0.02))

        self.assertFalse(identity.recognized)
        self.assertEqual(identity.reason, "Identidad ambigua.")

    def test_profile_embeddings_are_encrypted_and_audio_is_not_stored(self) -> None:
        owner = self.service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )
        connection = sqlite3.connect(Path(self.temp.name) / "voice.sqlite3")
        encrypted_embedding = connection.execute(
            "SELECT embedding FROM voice_profiles LIMIT 1"
        ).fetchone()[0]
        connection.close()

        self.assertNotIn(b"0.01", encrypted_embedding)
        self.assertIsNotNone(self.store.get_profile(owner.profile.profile_id))

    def test_quality_rejects_short_loud_or_silent_audio(self) -> None:
        short = analyze_audio_quality(np.zeros(1000, dtype=np.float32))
        silent = analyze_audio_quality(np.zeros(16000, dtype=np.float32))
        loud = analyze_audio_quality(
            np.ones(16000, dtype=np.float32),
        )

        self.assertFalse(short.acceptable)
        self.assertFalse(silent.acceptable)
        self.assertFalse(loud.acceptable)
        self.assertIn("muestra demasiado corta", short.issues)
        self.assertIn("señal demasiado baja", silent.issues)
        self.assertIn("saturación del micrófono", loud.issues)

    def test_pin_hash_is_not_plain_text(self) -> None:
        owner = self.service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )
        profile = self.store.get_profile(owner.profile.profile_id)

        self.assertIsNotNone(profile)
        self.assertNotEqual(profile.pin_hash, "1234")
        self.assertTrue(verify_pin("1234", profile.pin_hash))
        self.assertFalse(verify_pin("wrong", profile.pin_hash))

    def test_speaker_metrics_calculate_far_frr_and_eer(self) -> None:
        metrics = calculate_speaker_metrics(
            genuine_scores=[0.95, 0.90, 0.85],
            impostor_scores=[0.80, 0.70, 0.60],
        )

        self.assertGreaterEqual(metrics["far"], 0.0)
        self.assertLessEqual(metrics["far"], 1.0)
        self.assertGreaterEqual(metrics["frr"], 0.0)
        self.assertLessEqual(metrics["frr"], 1.0)
        self.assertAlmostEqual(
            metrics["eer"],
            (metrics["far"] + metrics["frr"]) / 2.0,
        )

    def test_owner_can_update_profile_without_replacing_identity_data(
        self,
    ) -> None:
        owner = self.service.enroll_owner(
            name="Richard",
            samples=[sample(0.01), sample(0.0105), sample(0.0095)],
            consent=True,
            admin_pin="1234",
        )

        updated = self.service.update_profile(
            profile_id=owner.profile.profile_id,
            samples=[sample(0.011), sample(0.0108), sample(0.0102)],
            owner_pin="1234",
        )

        self.assertEqual(updated.profile.profile_id, owner.profile.profile_id)
        self.assertEqual(updated.profile.role, "owner")
        self.assertEqual(updated.profile.name, "Richard")
        self.assertEqual(
            self.service.identify(sample(0.01)).profile_id,
            owner.profile.profile_id,
        )

    def test_voice_module_denies_unknown_and_explicit_safe_control(
        self,
    ) -> None:
        commands = []
        biometric = Mock()
        module = VoiceModule(
            biometric_service=biometric,
            command_callback=lambda command, text: commands.append(
                (command.action, text)
            ),
        )
        module._settings = VoiceSettings(
            biometric_enabled=True,
            allow_unknown_conversation=False,
        )
        unknown = IdentityResult(
            None,
            "",
            "unknown",
            0,
            "Desconocido.",
            "unknown",
        )

        module._handle_transcription("Thania, abre la cola", unknown)
        module._handle_transcription("stop", unknown)

        self.assertEqual(commands, [])
        biometric.authorize.assert_not_called()

    def test_voice_module_applies_identity_permission(self) -> None:
        commands = []
        biometric = Mock()
        biometric.authorize.return_value = False
        module = VoiceModule(
            biometric_service=biometric,
            command_callback=lambda command, text: commands.append(
                (command.action, text)
            ),
        )
        module._settings = VoiceSettings(biometric_enabled=True)
        identity = IdentityResult(
            "profile",
            "Usuario",
            "authorized",
            0.95,
            "Reconocido.",
            "unknown",
        )

        module._handle_transcription("Thania, abre la cola", identity)

        self.assertEqual(commands, [])
        biometric.authorize.assert_called_once_with(identity, "queue_open")

    def test_unknown_speaker_never_gets_conversation(self) -> None:
        conversations = []
        commands = []
        biometric = Mock()
        module = VoiceModule(
            biometric_service=biometric,
            utterance_callback=conversations.append,
            command_callback=lambda command, text: commands.append(
                (command.action, text)
            ),
        )
        module._settings = VoiceSettings(
            biometric_enabled=True,
            allow_unknown_conversation=True,
        )
        unknown = IdentityResult(
            None,
            "",
            "unknown",
            0,
            "Desconocido.",
            "unknown",
        )

        module._handle_transcription("Thania, how are you?", unknown)
        module._handle_transcription("Thania, abre la cola", unknown)

        self.assertEqual(conversations, [])
        self.assertEqual(commands, [])

    def test_biometric_status_action_returns_metadata_only(self) -> None:
        biometric = Mock()
        biometric.list_profiles.return_value = [
            {"profile_id": "p", "name": "Richard", "role": "owner"}
        ]
        module = VoiceModule(biometric_service=biometric)

        response = module.handle(
            ModuleRequest("biometric_status"),
            emit=None,
        )

        self.assertEqual(response.payload["profiles"][0]["name"], "Richard")
        self.assertNotIn("embedding", response.payload["profiles"][0])

    def test_recognition_calls_identity_and_asr_independently(self) -> None:
        biometric = Mock()
        identity = IdentityResult(
            "profile",
            "Richard",
            "owner",
            0.95,
            "Reconocido.",
            "unknown",
        )
        biometric.identify.return_value = identity
        module = VoiceModule(biometric_service=biometric)
        module._settings = VoiceSettings(biometric_enabled=True)
        model = Mock()
        segment = Mock(text="Thania, pausa")
        model.transcribe.return_value = ([segment], Mock())

        with (
            patch(
                "modules.voice_module.adapter.human_speech_detected",
                return_value=True,
            ),
            patch.object(module, "_handle_transcription") as handle,
        ):
            module._recognize_frames(
                (model, "es"),
                [np.full(1600, 0.01, dtype=np.float32)],
            )

        biometric.identify.assert_called_once()
        model.transcribe.assert_called_once()
        handle.assert_called_once_with("Thania, pausa", identity)


if __name__ == "__main__":
    unittest.main()
