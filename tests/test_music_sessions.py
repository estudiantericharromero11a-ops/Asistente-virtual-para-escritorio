"""Pruebas del ciclo de vida de sesiones de escucha musical."""

import threading
import unittest
from unittest.mock import Mock, call, patch

from core.contracts import ModuleRequest
from modules.music_module.desktop_player import Track
from modules.music_module.library import MusicLibrary
from modules.music_module.music_controller import ThaniaMusicController
from modules.music_module.session_manager import MusicSessionManager


class MusicSessionManagerTests(unittest.TestCase):
    def test_session_can_override_default_duration(self) -> None:
        expired = threading.Event()
        manager = MusicSessionManager(lambda _: expired.set())

        manager.start(["ambient"], duration_seconds=0.05)

        self.assertTrue(expired.wait(timeout=1))
        self.assertEqual(manager.status()[0], "awaiting_confirmation")

    def test_expiry_requires_confirmation_and_preserves_seen_tracks(self) -> None:
        expired = threading.Event()
        expired_session_ids: list[int] = []

        def on_expiry(session_id: int) -> None:
            expired_session_ids.append(session_id)
            expired.set()

        manager = MusicSessionManager(
            on_expiry,
            duration_seconds=0.05,
        )

        session_id = manager.start(
            [" jazz  fusion ", "JAZZ FUSION"],
            seen_track_keys={"already-played"},
        )

        self.assertTrue(expired.wait(timeout=1))
        self.assertEqual(expired_session_ids, [session_id])
        self.assertEqual(
            manager.status(),
            ("awaiting_confirmation", session_id, ["jazz fusion"]),
        )
        self.assertFalse(manager.reserve_track(session_id, "already-played"))

        resumed_id, sources = manager.continue_session()

        self.assertEqual(resumed_id, session_id)
        self.assertEqual(sources, ["jazz fusion"])
        self.assertFalse(manager.reserve_track(session_id, "already-played"))
        self.assertTrue(manager.reserve_track(session_id, "new-track"))
        self.assertEqual(manager.cancel(), session_id)
        self.assertEqual(manager.status(), ("idle", None, []))

    def test_cancel_prevents_limit_callback(self) -> None:
        expired = threading.Event()
        expired_session_ids: list[int] = []

        def on_expiry(session_id: int) -> None:
            expired_session_ids.append(session_id)
            expired.set()

        manager = MusicSessionManager(
            on_expiry,
            duration_seconds=0.05,
        )

        session_id = manager.start(["ambient"])
        self.assertEqual(manager.cancel(), session_id)

        self.assertFalse(expired.wait(timeout=0.1))
        self.assertEqual(expired_session_ids, [])


class MusicSessionControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.controller = ThaniaMusicController()
        self.controller._started = True
        self.controller._playback = Mock()
        self.controller._playback.snapshot.return_value = {
            "queued": [],
            "active": False,
        }
        self.controller._playback.is_busy = False

    def tearDown(self) -> None:
        self.controller.stop()

    def test_session_search_deduplicates_and_tags_playback_results(self) -> None:
        session_id, count = self.controller.start_session("jazz")
        job = self.controller._search_jobs.get_nowait()
        repeated = Track(
            "Song A",
            180,
            "https://stream.test/a",
            source_id="source-a",
        )
        distinct = Track(
            "Song B",
            190,
            "https://stream.test/b",
            source_id="source-b",
        )
        self.assertEqual(count, 1)

        with (
            patch(
                "modules.music_module.music_controller.iter_tracks",
                return_value=(
                    track for track in [repeated, repeated, distinct]
                ),
            ),
            patch.object(self.controller._playback, "add_tracks") as add_tracks,
        ):
            self.controller._search_jobs.put(job)
            self.controller._search_jobs.put(None)
            self.controller._search_worker()

        self.assertEqual(
            add_tracks.call_args_list,
            [
                call([repeated], session_id=session_id),
                call([distinct], session_id=session_id),
            ],
        )

    def test_new_playback_order_cancels_active_session(self) -> None:
        session_id, _ = self.controller.start_session("ambient")

        self.controller.enqueue("new song")

        self.assertEqual(self.controller.session_status(), ("idle", None))
        self.controller._playback.end_session.assert_called_once_with(session_id)
        self.assertEqual(self.controller.queue_snapshot(), ["new song"])

    def test_repeat_commands_are_rejected_during_a_session(self) -> None:
        self.controller.start_session("ambient")

        response = self.controller.handle(
            ModuleRequest("repeat_mode", {"mode": "playlist"}),
            emit=None,
        )

        self.assertIn("desactivada durante", response.payload["text"])
        self.controller._playback.send.assert_not_called()

    def test_profile_cannot_change_while_session_waits_for_confirmation(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.create_profile("Ana")
        controller = ThaniaMusicController(music_library=library)
        controller._started = True
        controller._playback = Mock()
        controller._playback.is_busy = False

        try:
            session_id, _ = controller.start_session("ambient")
            controller._session_manager._expire(session_id)

            with self.assertRaisesRegex(ValueError, "cualquier sesión"):
                controller.handle(
                    ModuleRequest("profile_use", {"name": "Ana"}),
                    emit=None,
                )

            self.assertEqual(library.active_profile().name, "Predeterminado")
        finally:
            controller.stop()

    def test_expiry_stops_and_continue_reuses_session_id(self) -> None:
        session_id, _ = self.controller.start_session("ambient")

        self.controller._session_manager._expire(session_id)

        self.assertEqual(
            self.controller.session_status(),
            ("awaiting_confirmation", session_id),
        )
        self.assertTrue(self.controller.is_busy())
        self.controller._playback.end_session.assert_called_once_with(session_id)
        response = self.controller.handle(
            ModuleRequest("session_continue"),
            emit=None,
        )

        self.assertIn("reanudada", response.payload["text"])
        self.assertEqual(
            self.controller.session_status(),
            ("active", session_id),
        )
        self.controller._playback.begin_session.assert_called_once_with(session_id)
        self.controller._playback.continue_session.assert_called_once_with(session_id)
        self.controller.cancel_session()
        self.assertFalse(self.controller.is_busy())

    def test_auto_stop_expiry_ends_session_and_notifies(self) -> None:
        messages: list[str] = []
        controller = ThaniaMusicController(on_status=messages.append)
        controller._started = True
        controller._playback = Mock()
        controller._playback.is_busy = False

        try:
            session_id, _ = controller.start_session(
                "ambient",
                duration_minutes=1,
                auto_stop=True,
            )

            controller._session_manager._expire(session_id)

            self.assertEqual(controller.session_status(), ("idle", None))
            controller._playback.end_session.assert_called_once_with(session_id)
            self.assertEqual(
                messages,
                ["Terminó el temporizador; pausé la música y conservé la cola."],
            )
        finally:
            controller.stop()

    def test_default_session_uses_active_profile_recommendations(self) -> None:
        library = MusicLibrary(":memory:")
        library.open()
        library.create_profile("Ana")
        library.select_profile("Ana")
        library.set_preference("artist", "Björk")
        controller = ThaniaMusicController(music_library=library)
        controller._started = True
        controller._playback = Mock()

        try:
            session = controller.start_session()
            job = controller._search_jobs.get_nowait()

            self.assertIsNotNone(session)
            self.assertEqual(job[2], "Björk")
            self.assertEqual(controller._session_manager.status()[2], ["Björk"])
        finally:
            controller.stop()


if __name__ == "__main__":
    unittest.main()
