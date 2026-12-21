"""Synthetic voices through the same session, microphone preview and output as live turns."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from r3x.capture import Frame
from r3x.contracts import Transcript
from r3x.runtime import VoiceRuntime
from r3x.speakers import VoiceObservation, VoicePreview
from tests import test_voice_core


FIRST = VoiceObservation('test', (1., 0.), voiced_seconds=1.)
OTHER = VoiceObservation('test', (0., 1.), voiced_seconds=.512)


class GroupReplies(unittest.TestCase):
    setup_core = test_voice_core.CoreTests.setup_core

    def ask(self):
        return self.session.process_turn(self.capture, Transcript('Rex, what time is it?', -.01, True),
                                         self.session.revision, observation=FIRST)

    def hear(self, at, voice):
        sample = VoicePreview(at)
        self.session.note_speech(at, preview=sample)
        self.session.finish_preview(sample, voice)
        self.session.note_speech(at+.1, preview=sample)

    def test_queued_request_survives_two_different_voices(self):
        self.setup_core()
        self.hear(100.3, OTHER)
        self.hear(102., replace(OTHER, embedding=(0., -1.)))
        self.assertEqual(self.ask().status, 'completed')
        self.assertEqual(self.brain.calls, 1)
        self.assertEqual(self.session._latest_speech, 102.1)

    def test_same_uncertain_or_late_voice_still_yields(self):
        for at, voice in [(100.3, FIRST), (100.3, None), (100.3, replace(OTHER, namespace='other')),
                          (100.3, replace(OTHER, mixed=True)), (105., OTHER)]:
            with self.subTest(at=at, voice=voice):
                self.setup_core()
                self.hear(at, voice)
                self.assertEqual(self.ask().status, 'interrupted')
                self.assertEqual(self.brain.calls, 0)

    def test_original_voice_returning_or_stop_during_generation_still_wins(self):
        for stop in (False, True):
            self.setup_core()
            def reply(snapshot, cancel):
                self.hear(100.3, OTHER)
                cancel.check()
                if stop:
                    self.session.cancel()
                else:
                    self.hear(102., FIRST)
                yield 'It is noon.'
            self.brain.reply = reply
            result = self.ask()
            self.assertEqual(result.status, 'interrupted')
            self.assertIsNone(result.first_audio_at)

    def test_onset_while_thinking_compares_once_before_playback(self):
        for voice in (FIRST, OTHER):
            self.setup_core()
            seen = []
            def analyze(capture, cancel):
                seen.append((len(capture.pcm), capture.motion_risk))
                return voice
            runtime = VoiceRuntime(None, None, None, self.session, self.trace,
                                   perception=SimpleNamespace(encoder=SimpleNamespace(analyze=analyze)))
            runtime._last_capture_end = self.capture.ended_at
            frames = [Frame(bytes(1024), 100+i*.032, 100+(i+1)*.032, motion_risk=i==3) for i in range(16)]
            for frame in frames[:-1]:
                runtime.endpoint.push(frame, True)
            def reply(snapshot, cancel):
                runtime._preview_onset(frames[-1])
                yield 'It is noon.'
            self.brain.reply = reply
            result = self.ask()
            runtime._preview_worker.join(1)
            self.assertEqual(seen, [(16384, True)])
            self.assertEqual(result.status, 'completed' if voice is OTHER else 'interrupted')

    def test_commit_during_voice_check_releases_the_next_phrase(self):
        self.setup_core()
        def reply(snapshot, cancel):
            sample = VoicePreview(100.3)
            set_pending = cancel.checking_voice.set
            def race():
                cancel.playback_started.set()
                set_pending()
            cancel.checking_voice.set = race
            self.session.note_speech(sample.at, preview=sample)
            self.session.finish_preview(sample, FIRST)
            self.assertFalse(cancel.checking_voice.is_set())
            yield 'It is noon.'
        self.brain.reply = reply
        self.assertEqual(self.ask().completed_text, ['It is noon.'])

    def test_first_pcm_waits_for_voice_even_when_synthesis_has_finished(self):
        import threading
        for voice in (FIRST, OTHER, None):
            with self.subTest(voice=voice):
                sample = VoicePreview(100.3)
                ready, heard = threading.Event(), threading.Event()
                results = []
                class TTS:
                    def synthesize(inner, text, cancel):
                        self.session.note_speech(sample.at, preview=sample)
                        ready.set()
                        yield bytes(64)
                class Sink(test_voice_core.SyntheticSink):
                    def play(inner, chunks, cancel, on_start):
                        def start(at):
                            heard.set()
                            on_start(at)
                        return super().play(chunks, cancel, start)
                self.setup_core(brain=test_voice_core.Brain('It is noon.'), tts=TTS(), sink=Sink())
                thread = threading.Thread(target=lambda: results.append(self.ask()))
                thread.start()
                try:
                    self.assertTrue(ready.wait(2))
                    self.assertFalse(heard.wait(.05))
                finally:
                    self.session.finish_preview(sample, voice)
                    thread.join(2)
                self.assertEqual(heard.is_set(), voice is OTHER)
                self.assertEqual(results[0].status, 'completed' if voice is OTHER else 'interrupted')

    def test_late_full_voice_evidence_keeps_two_peoples_words_separate(self):
        self.setup_core()
        self.hear(100.3, None)
        self.assertEqual(self.ask().status, 'interrupted')
        second = replace(self.capture, capture_id='other', started_at=100., speech_ended_at=101., ended_at=102.)
        self.session.process_turn(second, Transcript('Has anyone seen my coat?', -.01, True),
                                  self.session.revision, observation=OTHER)
        words = [m['content'] for m in self.session.history if m['role'] == 'user']
        self.assertEqual(words, ['Rex, what time is it?', 'Has anyone seen my coat?'])

    def test_live_loop_checks_the_new_burst_before_its_endpoint_while_asr_is_busy(self):
        import threading
        from unittest.mock import patch
        from r3x.perception import Perception

        self.setup_core()
        previewed, finished = threading.Event(), threading.Event()
        samples = []
        labels = [True]*36 + [False]*25 + [True]*20
        frames = [Frame(bytes(1024), 96+i*.032, 96+(i+1)*.032) for i in range(len(labels))]

        class Mic:
            dropped = status_errors = 0
            def read(inner):
                if frames:
                    return frames.pop(0)
                finished.wait(2)
                runtime.stop.set()
            def cancel(inner): pass

        class VAD:
            def reset(inner): pass
            def is_speech(inner, pcm): return labels.pop(0)

        def analyze(capture, cancel):
            samples.append(len(capture.pcm))
            if len(capture.pcm) <= 16*1024:
                previewed.set()
                return OTHER
            return FIRST

        def transcribe(capture, cancel):
            previewed.wait(1)
            return Transcript('Rex, what time is it?', -.01, True)

        emit = self.trace.emit
        def record(event, **details):
            emit(event, **details)
            if event == 'turn_done':
                finished.set()
        self.trace.emit = record
        asr = SimpleNamespace(transcribe=transcribe)
        perception = Perception(asr, SimpleNamespace(analyze=analyze), self.trace)
        runtime = VoiceRuntime(Mic(), VAD(), asr, self.session, self.trace, perception=perception)
        with patch('sys.stdin.isatty', return_value=False):
            runtime.run()
        self.assertTrue(finished.is_set())
        self.assertEqual(sorted(samples), [16*1024, 58*1024])
        self.assertEqual(self.brain.calls, 1)
        self.assertTrue(any(r['event'] == 'reply_kept' for r in self.trace.rows))
        self.assertTrue(any(m['role'] == 'assistant' for m in self.session.history))
