"""Synthetic held-session calibration contracts. No audio or model access."""
import unittest

from tools.check_fluid_confidence import analyze


class FluidConfidenceTest(unittest.TestCase):
    def test_hold_out_every_clip_from_the_same_session(self):
        rows = [
            ("a", "stop", "Stop!", [.81], True),
            ("a", "five", "size", [.8], False),
            ("b", "right", "right", [.95], False),
            ("b", "", "okay", [.79], False),
            ("b", "", "", [], False),
            ("b", None, "left", [1.], False),
        ]
        clips = [dict(session=s, sha256=i, text=t, tokens=scores, stop=halt)
                 for i, (s, _, t, scores, halt) in enumerate(rows)]
        refs = {i: ref for i, (_, ref, *_) in enumerate(rows)}
        result = analyze(clips, refs)
        self.assertEqual(result["unscored"], 1)
        self.assertEqual(result["noise"], 2)
        self.assertEqual(result["noise_with_words"], 1)
        self.assertEqual(result["fixed_minimum"]["live"], dict(exact=1, error=0, noise=0))
        # The correct stop in session A would pass a threshold fit on all clips.
        # With A excluded, B sets .95 and the stop is rejected for trust only.
        self.assertEqual(result["minimum"]["floor_all"], .81)
        self.assertEqual(result["minimum"]["fold_range"], [.81, .95])
        self.assertEqual(result["minimum"]["accepted"], dict(exact=1, error=0, noise=0))
        self.assertEqual(result["minimum"]["accepted_stop_hits"], 0)
        self.assertEqual(result["stop_rule_hits"], 1)

    def test_no_floor_when_a_training_fold_has_no_errors(self):
        clips = [dict(session=s, sha256=s, text="go", tokens=[.99], stop=False) for s in "ab"]
        with self.assertRaisesRegex(ValueError, "incorrect"):
            analyze(clips, {"a": "go", "b": "go"})
