"""Synthetic scoring only. No models, devices or private state."""
import unittest

from tools.benchmark_asr import summarize


class BenchmarkTest(unittest.TestCase):
    def test_noise_and_unknowns_do_not_dilute_speech_errors(self):
        rows = [dict(sha256=i, text=text, seconds=1, ms=ms, footprint=2**30,
                     peak_footprint=2**31, peak_rss=2**29)
                for i, (text, ms) in enumerate([
                    ("Turn 5 times!", 10), ("go right please", 20), ("", 30),
                    ("Oh!", 40), ("", 50), ("unknown", 60)])]
        score = summarize(rows, {0: "turn five times", 1: "go left", 2: "stop", 3: "", 4: ""})
        self.assertEqual((score["speech"], score["words"], score["exact"]), (3, 6, 1))
        self.assertEqual(score["wer_pct"], 50)
        self.assertEqual((score["noise"], score["noise_with_words"], score["unscored"]), (2, 1, 1))
        self.assertEqual((score["median_ms"], score["p95_ms"], score["speech_median_ms"]), (35, 60, 20))
        self.assertEqual((score["median_GiB"], score["peak_GiB"]), (1, 2))
        self.assertIsNone(summarize(rows, {})["wer_pct"])

    def test_short_stop_and_name_use_whole_words(self):
        refs = {0: "oh stop", 1: "Rex stop starting conversations until I say so", 2: "Rex"}
        rows = [dict(sha256=i, text=text, seconds=1, ms=10, footprint=123,
                     peak_footprint=456, peak_rss=789)
                for i, text in enumerate(["stopped", "Brex stop", "Rex!"])]
        score = summarize(rows, refs)
        self.assertEqual((score["short_stops"], score["stop_hits"]), (1, 0))
        self.assertEqual((score["rex_clips"], score["rex_hits"]), (2, 1))
