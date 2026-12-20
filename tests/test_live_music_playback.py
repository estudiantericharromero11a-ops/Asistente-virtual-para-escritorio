"""Opt-in smoke test for a real provider URL and native VLC playback."""

import os
import threading
import time
import unittest

from modules.music_module.desktop_player import PlaybackController, resolve_track

LIVE_URL = os.environ.get("THANIA_LIVE_MUSIC_URL", "").strip()


@unittest.skipUnless(
    LIVE_URL,
    "Set THANIA_LIVE_MUSIC_URL to run the real-provider playback smoke test.",
)
class LiveMusicPlaybackTests(unittest.TestCase):
    def test_real_stream_starts_and_remains_active(self) -> None:
        track = resolve_track(LIVE_URL)
        statuses: list[str] = []
        failures: list[str] = []
        started = threading.Event()

        def record_event(_track, event: str, _played_seconds: float) -> None:
            if event == "started":
                started.set()
            elif event == "error":
                failures.append(event)

        playback = PlaybackController(
            on_status=statuses.append,
            on_track_event=record_event,
        )
        try:
            playback.add_tracks([track])
            self.assertTrue(
                started.wait(timeout=20),
                "VLC did not report playback start. " + " ".join(statuses),
            )
            time.sleep(3)
            self.assertFalse(failures, "The provider stream failed in VLC.")
            state = playback.snapshot()
            self.assertTrue(state["active"])
            self.assertEqual(state["title"], track.title)
        finally:
            playback.close()
