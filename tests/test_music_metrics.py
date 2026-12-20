"""Pruebas de métricas locales de escucha."""

import unittest
from datetime import datetime, timezone

from modules.music_module.library import PlaybackHistoryEntry
from modules.music_module.music_metrics import calculate_listening_metrics


class MusicMetricsTests(unittest.TestCase):
    def test_metrics_count_non_accidental_completions_skips_and_diversity(self) -> None:
        history = [
            PlaybackHistoryEntry(
                title="A",
                artist="Artist One",
                genre="pop",
                duration=100,
                played_seconds=95,
                outcome="completed",
                started_at="2026-02-01T10:00:00+00:00",
                finished_at="2026-02-01T10:02:00+00:00",
                playback_origin="manual",
            ),
            PlaybackHistoryEntry(
                title="B",
                artist="Artist Two",
                genre="rock",
                duration=100,
                played_seconds=10,
                outcome="skipped",
                started_at="2026-02-02T10:00:00+00:00",
                finished_at="2026-02-02T10:01:00+00:00",
                playback_origin="autoplay",
            ),
            PlaybackHistoryEntry(
                title="C",
                artist="Artist Three",
                genre="jazz",
                duration=100,
                played_seconds=2,
                outcome="skipped",
                started_at="2026-02-02T10:00:00+00:00",
                finished_at="2026-02-02T10:01:00+00:00",
                skip_accidental=True,
                playback_origin="playlist",
            ),
        ]
        metrics = calculate_listening_metrics(
            history,
            ["2026-02-03T10:00:00+00:00"],
            start=datetime(2026, 2, 1, tzinfo=timezone.utc),
            end=datetime(2026, 3, 1, tzinfo=timezone.utc),
        )

        self.assertEqual(metrics.plays, 2)
        self.assertEqual(metrics.completed, 1)
        self.assertEqual(metrics.skipped, 1)
        self.assertEqual(metrics.completion_rate, 0.5)
        self.assertEqual(metrics.favorites_added, 1)
        self.assertEqual(metrics.unique_artists, 2)
        self.assertEqual(metrics.outcomes_by_origin["manual"], (1, 0))
        self.assertEqual(metrics.outcomes_by_origin["autoplay"], (0, 1))


if __name__ == "__main__":
    unittest.main()
