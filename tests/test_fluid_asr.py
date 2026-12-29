"""Synthetic Fluid output through the production adapter and interruption path."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from r3x.adapters import asr
from r3x.contracts import Cancellation, Cancelled, Capture, ProviderFailure, Transcript
from tests import test_voice_core as core


class FluidTests(unittest.TestCase):
    def setUp(self):
        self.capture = Capture("clip", "session", b"\x01\x00" * 512, 1, 1.032, 1.032)
        self.provider = asr.FluidASR(Path("/fixture"), {"Brett": "Bret"})
        self.addCleanup(self.provider.close)
        self.enterContext(patch.object(asr, "asr_metal", nullcontext))
        with patch.object(asr, "prepared", return_value=True), patch.object(asr, "fluid_decoder", return_value=object()):
            self.provider.start()
        self.decode = self.enterContext(patch.object(asr, "decode_pcm"))

    def hear(self, pairs, truncated=False):
        tokens = [SimpleNamespace(text=t, confidence=s) for t, s in pairs]
        self.decode.return_value = SimpleNamespace(text="".join(t.text for t in tokens), tokens=tokens)
        return self.provider.transcribe(replace(self.capture, truncated=truncated), Cancellation())

    def test_trust_spelling_padding_and_original_evidence(self):
        heard = self.hear([("Hi ", 1.), ("Brett", .935), ("!", .1)])
        self.assertEqual(heard, Transcript("Hi Bret!", None, True, "Hi Brett!", min_confidence=.935))
        self.decode.assert_called_once_with(self.provider.decode, self.capture.pcm + bytes(1024))
        self.assertEqual(len(self.capture.pcm), 1024)
        self.assertFalse(self.hear([("Hi ", 1.), ("Brett", .934)]).trusted)
        self.assertFalse(self.hear([("Brett", 1.)], truncated=True).trusted)
        self.assertFalse(self.hear([("Hi", float("nan"))]).trusted)
        self.assertFalse(self.hear([(".", 1.)]).trusted)
        self.assertFalse(self.hear([]).trusted)

    def test_loading_and_decoding_share_a_worker_even_across_caller_threads(self):
        self.provider.close()
        with patch.object(asr, "prepared", return_value=True), patch.object(
                asr, "fluid_decoder", side_effect=lambda _: threading.current_thread()):
            self.provider.start()
        def native(owner, pcm):
            self.assertIs(owner, threading.current_thread())
            return SimpleNamespace(text="", tokens=[])
        self.decode.side_effect = native
        self.assertIsNot(self.provider.decode, threading.current_thread())
        self.assertFalse(self.provider.transcribe(self.capture, Cancellation()).trusted)
        owner = self.provider.decode
        self.provider.close()
        self.assertFalse(owner.is_alive())

    def test_sentence_floor_keeps_short_noise_and_partial_words_out(self):
        self.assertTrue(self.hear([("The storm ", .90), ("arrives tonight.", .999)]).trusted)
        self.assertFalse(self.hear([("The storm arrives tonight.", .899)]).trusted)
        self.assertFalse(self.hear([("Yeah.", .933)]).trusted)
        self.assertFalse(self.hear([("High ... size.", .919)]).trusted)
        self.assertFalse(self.hear([("The storm arrives tonight.", .926)], truncated=True).trusted)

    def test_cancelled_return_never_reaches_the_session(self):
        cancel = Cancellation()
        self.decode.side_effect = lambda *_: cancel.event.set()
        with self.assertRaises(Cancelled):
            self.provider.transcribe(self.capture, cancel)
        self.provider.cancel()
        with self.assertRaises(Cancelled):
            self.provider.transcribe(self.capture, Cancellation())
        self.provider.close()
        with self.assertRaisesRegex(ProviderFailure, "ASRNotStarted"):
            self.provider.transcribe(self.capture, Cancellation())

    def test_missing_and_modified_loader_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = asr.FluidASR(Path(tmp).resolve())
            with self.assertRaisesRegex(ProviderFailure, "MissingOrLinked"):
                provider.start()
            provider.folder.mkdir(parents=True)
            for name in asr.FILES:
                (provider.folder / name).write_bytes(b"raise AssertionError")
            with self.assertRaisesRegex(ProviderFailure, "DigestMismatch"):
                provider.start()

    run_frames = core.SelfNoiseRuntimeTests.run_frames

    def test_low_confidence_stop_only_interrupts(self):
        stop = self.hear([("Oh, ", .874), ("stop!", .99)])
        self.assertFalse(stop.trusted)
        frames = [(True, 5, True), (False, 50, True)]
        self.run_frames(frames, [stop])
        # Runtime teardown always invalidates once. A real interruption adds one before teardown.
        self.assertEqual(sum(r["event"] == "input_invalidated" for r in self.trace_rows), 2)
        self.assertFalse(any(r["event"] == "turn" for r in self.trace_rows))
        self.assertFalse(self.session.brain.calls)
        for text in ("Whoa!", "Stop by the store.", "Shut down."):
            self.run_frames(frames, [self.hear([(text, .874)])])
            self.assertEqual(sum(r["event"] == "input_invalidated" for r in self.trace_rows), 1)
            self.assertTrue(any(r["event"] == "untrusted_not_answered" for r in self.trace_rows))
            self.assertFalse(any(r["event"] == "shutdown_requested" for r in self.trace_rows))
