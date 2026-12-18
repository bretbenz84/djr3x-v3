"""No live providers. Exercise the real turn, ASR, state and output paths."""
from collections import deque
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

from r3x.app import App
from r3x.capture import Frame
from r3x.contracts import Capture, Playback, ProviderFailure, ToolCall, ToolText, Transcript
from r3x.laughter import LaughExchange, Reading
from r3x.output import OutputOwner
from r3x.runtime import VoiceRuntime
from r3x.scenario import SyntheticTTS
from r3x.semantics import grounded_tools, reply_tools, validate
from r3x.session import Session
from r3x.settings import Settings
from r3x.startup_audio import StartupAudio
from tests.test_memory_core import MemoryFixture, observation


class Match(MemoryFixture):
    def setUp(self):
        super().setUp()
        self.trace = self.state.trace
        self.detector = SimpleNamespace(results=deque(), failure=None, skipped=0)
        self.exchange = self.state.laughter = LaughExchange(self.detector, self.trace)
        self.tts = SyntheticTTS()
        self.library = StartupAudio(self.tts, self, self.path.parent)
        self.session = Session('live', self, OutputOwner(self.tts, self, self.trace), self.trace, self.state)
        self.session.ranked_laugh = self.library.ranked_laugh
        self.session.reviewed_laughs = self.library.reviewed_laughs
        self.session.saved_reaction = self.library.reaction
        self.runtime = VoiceRuntime(None, None, self, self.session, self.trace)
        self.requests, self.played = [], []
        self.choice = 'laugh_along'
        self.interrupt = False

    def reply(self, snapshot, cancel):
        self.requests.append(snapshot)
        yield ToolCall('j', 'respond_with_intent', {'text': 'The salad was just your alibi.',
                        'intent_update': None, 'if_they_laugh': self.choice})

    def play(self, chunks, cancel, on_start):
        pcm = b''.join(chunks)
        cancel.check()
        self.played.append(pcm)
        began = self.trace.clock()
        on_start(began)
        self.trace.at += len(pcm)/44100
        if self.interrupt:
            self.session.cancel()
        return Playback(len(pcm)//2, began, self.trace.clock(), 0)

    def cancel(self):
        pass

    def turn(self, text='Tell me a joke.'):
        at = self.trace.at
        cap = Capture(uuid4().hex, 'live', bytes(96000), at-3, at, at, voiced_intervals=((0., 3.),))
        return self.session.process_turn(cap, Transcript(text, 0., True), self.session.revision, observation())

    def burst(self, level=-40.):
        epoch, after, _ = self.exchange.window
        self.trace.at = after+1.
        self.detector.results.append(Reading(epoch, self.trace.at, (.999,)*4+(0.,)*3,
                                             (level,)*12+(-80.,)*8, .05))
        return Capture(uuid4().hex, 'live', bytes(32000), after-.2, after+.6, after+.8,
                       voiced_intervals=((.25,.8),))

    def test_streamed_punchline_arms_at_delivery_and_plain_reply_never_arms(self):
        def streaming(snapshot, cancel):
            line = 'That salad was your alibi. The croutons saw everything.'
            yield ToolText('j', 'respond_with_intent', line, True)
            yield ToolCall('j', 'respond_with_intent', {'text': line, 'intent_update': None,
                                                       'if_they_laugh': 'laugh_along'})
        self.session.brain = SimpleNamespace(reply=streaming)
        result = self.turn()
        self.assertEqual(result.status, 'completed')
        self.assertEqual(self.exchange.window[1], result.completed_at)
        self.session.brain = SimpleNamespace(reply=lambda *args: iter(['Ha ha, that was good.']))
        self.turn('And then?')
        self.assertIsNone(self.exchange.window)

    def test_requested_joke_opens_shared_laughter_only_after_complete_playback(self):
        self.session.brain = SimpleNamespace(reply=lambda *_: iter([
            ToolCall('j', 'tell_joke', {'requested':True})]))
        self.session.joke_writer = SimpleNamespace(joke=lambda brief, cancel: {
            'premise':'doorbell', 'text':'The parrot trained you to fetch the door.'})
        self.interrupt = True
        self.turn('Tell me a joke.')
        self.assertIsNone(self.exchange.window)
        self.assertFalse(self.store.rows('SELECT * FROM joke_record'))
        self.interrupt = False
        result = self.turn('Tell me that joke again.')
        self.assertEqual(result.completed_text, ['The parrot trained you to fetch the door.'])
        self.assertEqual(self.exchange.window[1], result.completed_at)
        self.assertEqual(len(self.store.rows('SELECT * FROM joke_record')), 1)
        self.burst(-25.)
        self.assertTrue(self.runtime.laugh_tick())
        self.assertEqual(self.exchange.history[-1][1], 'laughs hard')

    def test_laughing_back_at_a_wordless_laugh_can_escalate(self):
        self.session.brain = SimpleNamespace(reply=lambda *_: iter([
            ToolCall('r', 'react', {'phrase': '[laughs]'})]))
        self.assertEqual(self.turn('Hahaha.').status, 'completed')
        self.assertTrue(self.exchange.window)
        self.recognize(self.burst(-25.), 'Ha ha ha.')
        self.assertTrue(self.runtime.turns.empty())
        self.assertTrue(self.runtime.laugh_tick())
        self.assertEqual(self.exchange.history[-1][1], 'laughs hard')
        self.burst(-48.)
        self.assertTrue(self.runtime.laugh_tick())
        self.assertEqual(self.exchange.history[-1][1], 'chuckles')
        self.assertEqual(len(self.played), 3)

    def test_snicker_and_snort_invite_a_real_returning_laugh(self):
        for sound in ('snickers', 'snort laughs'):
            with self.subTest(sound=sound):
                self.session.brain = SimpleNamespace(reply=lambda *_: iter([
                    ToolCall('r', 'react', {'phrase': f'[{sound}]'})]))
                result = self.turn('Just kidding.')
                self.assertEqual(result.completed_reaction, sound)
                self.assertEqual(self.exchange.window[1], result.completed_at)
                self.recognize(self.burst(-25.), 'Ha ha ha!')
                self.assertTrue(self.runtime.turns.empty())
                self.assertTrue(self.runtime.laugh_tick())
                self.assertEqual(self.exchange.history[-1][1], 'laughs hard')

    def test_other_or_interrupted_reactions_do_not_invite_a_laugh(self):
        for phrase in ('[sighs]', '[laughs nervously]', '[laughs with relief]', '[snickers]', '[laughs]'):
            self.interrupt = phrase in ('[snickers]', '[laughs]')
            self.session.brain = SimpleNamespace(reply=lambda *_: iter([
                ToolCall('r', 'react', {'phrase': phrase})]))
            self.turn('Oh.')
            self.assertIsNone(self.exchange.window)

    def test_completed_line_then_acoustic_only_replies_and_next_turn(self):
        self.assertEqual(self.turn().status, 'completed')
        self.assertTrue(self.requests[0].context['shared_laughter'])
        self.assertTrue(self.exchange.window)
        before = self.store.revision
        for level in (-48., -35., -25., -38.):
            self.burst(level)
            self.assertTrue(self.runtime.laugh_tick())
            self.assertTrue(self.exchange.history, self.trace.rows[-7:])
            self.assertFalse(self.runtime.laugh_tick())
        self.assertIsNone(self.exchange.window)
        self.assertEqual((len(self.requests),len(self.tts.modes),len(self.played)), (1,1,5))
        self.assertEqual(self.store.revision, before)
        self.assertEqual([r['tag'] for r in self.trace.rows if r['event']=='laugh_delivered'],
                         ['chuckles','laughs','laughs hard','laughs'])
        self.choice = None
        self.turn('That reminds me of something.')
        self.assertEqual(len(self.requests[-1].context['recent_laughter']['room_laughter']),4)
        self.assertFalse(self.exchange.window)
        self.turn('Ready?')
        self.assertNotIn('recent_laughter', self.requests[-1].context)

    def test_shared_laughs_build_a_mood_beyond_the_detection_window(self):
        self.turn('The hat was there all along.')
        strengths = []
        for level in (-48., -35., -25.):
            self.burst(level)
            self.assertTrue(self.runtime.laugh_tick())
            strengths.append(self.state.mood.posture().strength)
        self.assertTrue(0 < strengths[0] < strengths[1] < strengths[2])
        self.trace.at += 60
        self.turn('How are you feeling?')
        view = self.requests[-1].context
        self.assertNotIn('recent_laughter', view)
        self.assertEqual(view['right_now']['rex']['mood'],
                         {'feeling': 'happy', 'how_much': 'very', 'from': 'shared laughter'})
        self.assertEqual(len(self.requests), 2)

    def test_markers_need_acoustic_coverage_and_words_win(self):
        self.turn()
        part = self.burst()
        self.assertTrue(self.exchange.duplicate(part, Transcript('Ha, ha!',0,True)))
        for text in ('Ha ha no', 'stop', 'ha', 'Wait', 'No.'):
            self.assertFalse(self.exchange.duplicate(part, Transcript(text,0,True)))
        for other in (replace(part, overlap=True), replace(part, started_at=80),
                      replace(part, voiced_intervals=((0,.1),(.4,.7)))):
            self.assertFalse(self.exchange.duplicate(other, Transcript('ha ha',0,True)))
        self.runtime.laugh_tick()
        self.assertTrue(self.exchange.duplicate(part, Transcript('[laughter]',0,True)))
        self.session.cancel()
        self.assertFalse(self.exchange.duplicate(part, Transcript('ha ha',0,True)))

    def recognize(self, capture, text, logprob=0.):
        from unittest.mock import patch
        runtime = self.runtime
        runtime.asr = SimpleNamespace(transcribe=lambda part, cancel: Transcript(text, logprob, True))
        runtime.enqueue(runtime.captures, (capture, self.session.revision), 'captures')
        with patch.object(runtime.stop, 'wait', side_effect=lambda timeout: runtime.stop.set()):
            runtime._asr_loop()
        runtime.stop.clear()
        self.assertFalse(any(r['event']=='provider_failed' for r in self.trace.rows))

    def test_rejected_okay_does_not_close_the_window_before_a_real_laugh(self):
        self.turn()
        window = self.exchange.window
        at = window[1]
        self.trace.at = at + .5
        noise = Capture('noise', 'live', bytes(12800), at+.01, at+.2, at+.41)
        result = self.session.process_turn(noise, Transcript('Okay.', -.4, False, not_a_voice=True),
                                           self.session.revision)
        self.assertEqual(result.status, 'suppressed')
        self.assertEqual(self.exchange.window, window)
        self.burst()
        self.assertTrue(self.runtime.laugh_tick())
        self.assertEqual(len(self.played), 2)
        self.assertEqual(len(self.requests), 1)

    def captured_laugh(self, confidence=.99):
        self.trace.at += 8.
        at = self.trace.at
        def analyze(epoch, end, pcm):
            self.assertEqual(len(pcm), 72000)  # 2.24 s padded to 2.25, not just the last second.
            return Reading(epoch, end, (.01,)*4+(confidence,)*8+(.01,)*3,
                           (-85.,)*13+(-28.,)*25+(-85.,)*7, .2)
        self.detector.analyze = analyze
        return Capture(uuid4().hex, 'live', bytes(71680), at-2.24, at-.224, at,
                       voiced_intervals=((.8,1.7),), motion_risk=True)

    def test_long_laugh_rejected_as_speech_can_start_a_shared_laugh_without_identity(self):
        def reply(snapshot, cancel):
            self.requests.append(snapshot)
            yield ToolCall('share', 'react', {'phrase':'[laughs hard]'})
        self.session.brain = SimpleNamespace(reply=reply)
        part = self.captured_laugh()
        self.runtime.voice_check = SimpleNamespace(voice=lambda pcm: .01)
        self.recognize(part, 'Ha ha ha ha ha.', -.25)
        capture, text, revision, _ = self.runtime.turns.get_nowait()
        self.runtime.words_settled(capture.capture_id)
        self.assertFalse(text.trusted)
        self.assertTrue(self.runtime.review_laugh(capture, text, revision))
        self.assertEqual(len(self.requests), 1)
        request = self.requests[0]
        self.assertEqual(request.speaker, 'unresolved')
        self.assertEqual(request.context['trigger'], 'room_laughter')
        self.assertEqual({t['name'] for t in grounded_tools(request.context)}, {'react', 'remain_silent'})
        self.assertFalse(self.session.history_messages())
        self.assertEqual(len(self.played), 1)
        self.assertEqual(self.exchange.history[0][1], 'laughs hard')
        self.burst()
        self.runtime.laugh_tick()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(self.played), 2)

    def test_only_acoustic_evidence_can_offer_a_laugh_and_silence_is_final(self):
        def quiet(snapshot, cancel):
            self.requests.append(snapshot)
            yield ToolCall('skip', 'remain_silent', {'reason':'no_response_needed'})
        self.session.brain = SimpleNamespace(reply=quiet)
        text = Transcript('Haha.', -.4, False, not_a_voice=True)
        check = lambda part, line=text: self.runtime.review_laugh(part, line, self.session.revision)
        self.assertFalse(check(self.captured_laugh(.09)))
        part = self.captured_laugh()
        for flagged in ('echo_risk', 'overlap', 'truncated', 'wheels_risk'):
            self.assertFalse(check(replace(part, **{flagged:True})))
        self.assertFalse(check(part, replace(text, text='Ha ha, stop')))
        self.assertFalse(check(part, replace(text, heard_as='wait')))
        self.state.initiative.quiet = True
        self.assertFalse(check(part))
        self.state.initiative.quiet = False
        self.assertFalse(self.requests)
        self.assertTrue(check(part))
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(self.exchange.window)
        self.assertFalse(self.played)

    def test_a_new_capture_can_rescue_a_missed_window_but_never_swallow_words(self):
        self.turn()
        original = self.exchange.window
        text = Transcript('Ha ha.', -.2, True)
        part = self.captured_laugh()
        self.trace.at = original[1] + 3.
        part = replace(part, started_at=self.trace.at-2.24, speech_ended_at=self.trace.at-.224,
                       ended_at=self.trace.at)
        self.assertTrue(self.runtime.review_laugh(part, text, self.session.revision))
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(self.played), 2)
        self.exchange.end('words')
        extra = replace(self.captured_laugh(), voiced_intervals=((.1,.4),(.8,1.7)))
        self.assertFalse(self.runtime.review_laugh(extra, text, self.session.revision))
        self.assertEqual(len(self.played), 2)

    def test_expired_invitation_needs_a_new_decision_and_cannot_speak_words(self):
        self.turn()
        part = self.captured_laugh()
        def words(snapshot, cancel):
            self.requests.append(snapshot)
            yield ToolCall('not-a-laugh', 'react', {'phrase':'Excellent!'})
        self.session.brain = SimpleNamespace(reply=words)
        self.assertTrue(self.runtime.review_laugh(part, Transcript('Haha.', -.5, False), self.session.revision))
        self.assertEqual(self.requests[-1].context['trigger'], 'room_laughter')
        self.assertEqual(len(self.played), 1)
        self.assertFalse(self.exchange.window)
        self.assertTrue(any(r.get('reason') == 'decision_failed' for r in self.trace.rows))

    def test_echo_tail_and_capture_gap_cannot_start_a_laugh(self):
        part = self.captured_laugh()
        text = Transcript('Ha ha.', -.3, False)
        self.session.output.echo_until = part.started_at + .1
        self.assertFalse(self.runtime.review_laugh(part, text, self.session.revision))
        part = self.captured_laugh()
        analyze = self.detector.analyze
        def gap(*args):
            self.exchange.end('gap')
            return analyze(*args)
        self.detector.analyze = gap
        self.assertFalse(self.runtime.review_laugh(part, text, self.session.revision))
        self.assertFalse(self.played or self.requests or self.exchange.window)

    def test_late_decision_or_new_speech_cannot_play_a_clip(self):
        for delay in (True, False):
            part = self.captured_laugh()
            def late(snapshot, cancel):
                if delay:
                    self.trace.at += 5.
                else:
                    self.runtime.words_arriving('words')
                yield ToolCall('share', 'react', {'phrase':'[laughs]'})
            self.session.brain = SimpleNamespace(reply=late)
            self.assertTrue(self.runtime.review_laugh(part, Transcript('Ha ha.', -.3, False), self.session.revision))
            self.assertFalse(self.played)
            self.assertFalse(self.exchange.window)

    def test_asr_before_and_after_playback_no_second_turn(self):
        self.turn()
        self.recognize(self.burst(), 'Ha, ha!')
        self.assertTrue(self.runtime.turns.empty())
        self.assertTrue(self.runtime.laugh_tick())
        part = self.burst()
        self.runtime.laugh_tick()
        self.recognize(part, '[laughter]')
        self.assertTrue(self.runtime.turns.empty())
        self.assertEqual(len(self.exchange.history), 2)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(sum(r['event']=='laugh_duplicate' for r in self.trace.rows), 2)

    def test_asr_takes_mixed_words_and_stop_first(self):
        self.turn()
        self.recognize(self.burst(), 'Ha ha, wait!')
        self.assertEqual(self.runtime.turns.get_nowait()[1].text, 'Ha ha, wait!')
        self.assertFalse(self.exchange.window)
        self.turn()
        revision = self.session.revision
        self.recognize(self.burst(), 'stop')
        self.assertGreater(self.session.revision, revision)
        self.assertFalse(self.exchange.window)
        self.assertFalse(self.runtime.laugh_tick())
        self.assertTrue(self.runtime.turns.empty())

    def test_unavailable_take_and_independent_speech_abstain(self):
        self.turn()
        part = self.burst()
        self.runtime.endpoint.intervals = [(part.started_at, part.ended_at)]
        self.runtime.laugh_tick()
        self.assertEqual(len(self.played), 1)
        self.runtime.endpoint.intervals = []
        self.session.ranked_laugh = lambda rank: None
        self.runtime.laugh_tick()
        self.assertIsNone(self.exchange.window)
        self.assertEqual(len(self.played), 1)
        self.assertFalse(self.exchange.summary)

    def test_partial_joke_and_partial_reaction_never_rearm(self):
        self.interrupt = True
        self.turn()
        self.assertFalse(self.exchange.window)
        self.interrupt = False
        self.turn()
        self.burst()
        self.interrupt = True
        self.runtime.laugh_tick()
        self.assertFalse(self.exchange.window)
        self.assertFalse(self.exchange.summary)
        self.assertIsNone(self.state.mood.describe())

    def test_expired_burst_does_not_steal_the_remaining_onset_window(self):
        self.turn()
        part = self.burst(-25.)
        original = self.exchange.window
        self.runtime.endpoint.intervals = [(part.started_at, part.ended_at)]
        self.runtime.laugh_tick()
        self.trace.at += 1.5
        self.assertFalse(self.runtime.laugh_tick())
        self.assertEqual(self.exchange.window, original)
        self.assertEqual(len(self.played), 1)
        self.runtime.endpoint.intervals = []
        self.trace.at += 1.
        self.detector.results.append(Reading(original[0], self.trace.at, (.999,)*4+(0.,)*3,
                                             (-48.,)*12+(-80.,)*8, .05))
        self.assertTrue(self.runtime.laugh_tick())
        self.assertEqual(self.exchange.history[-1][1], 'chuckles')

    def test_stale_detector_work_expiry_gap_and_failure(self):
        self.turn()
        self.burst()
        self.exchange.end('gap')
        self.turn()
        self.assertFalse(self.runtime.laugh_tick())
        self.trace.at += 5
        self.assertFalse(self.runtime.laugh_tick())
        self.assertIsNone(self.exchange.window)
        self.turn()
        self.detector.failure = 'ModelError'
        self.assertFalse(self.runtime.laugh_tick())
        self.assertEqual(self.turn().status, 'completed')
        self.assertNotIn('shared_laughter', self.requests[-1].context)

    def test_once_limits_strength_and_quiet_withdraws(self):
        self.choice = 'chuckle_once'
        self.turn()
        self.burst(-14.)
        self.runtime.laugh_tick()
        self.assertFalse(self.exchange.window)
        self.assertEqual(self.exchange.history[-1][1], 'chuckles')
        self.turn()
        self.burst()
        self.state.initiative.quiet = True
        self.assertFalse(self.runtime.laugh_tick())
        self.assertFalse(self.exchange.window)

    def test_only_enabled_reply_tools_offer_valid_choices(self):
        for flag in (False,True):
            ctx = {'source_turn_id':'t','shared_laughter':flag, 'conversation_intent':{'revision':0}}
            for definitions in (reply_tools(ctx), grounded_tools(ctx)):
                tool = next(t for t in definitions if t['name']=='respond_with_intent')
                self.assertEqual('if_they_laugh' in tool['parameters']['required'],flag)
        with self.assertRaises(ValueError):
            validate('respond_with_intent', {'text':'Hi', 'intent_update':None,'if_they_laugh':'forever'})

    def test_low_probability_or_silence_and_stale_revisions_never_play(self):
        self.turn()
        epoch, after, _ = self.exchange.window
        self.trace.at = after + 1.
        self.detector.results.extend([Reading(epoch, after+.5, (.5,)*7, (-20.,)*20, .05),
                                      Reading(epoch, after+1., (.999,)*7, (-100.,)*20, .05)])
        self.assertFalse(self.runtime.laugh_tick())
        self.assertFalse(self.exchange.observed)
        self.turn()
        self.burst()
        self.session.revision += 1
        self.runtime.laugh_tick()
        self.assertFalse(self.exchange.history)
        self.assertEqual(len(self.played), 2)

    def test_confidence_is_not_intensity_and_windows_do_not_double_count(self):
        self.turn()
        self.burst(-35.)
        first = self.exchange.candidate(self.trace.at)
        self.trace.at += .05
        self.detector.results.append(Reading(first.epoch, self.trace.at, (.88,)*4+(0.,)*3,
                                             (-35.,)*11+(-80.,)*9, .05))
        repeated = self.exchange.candidate(self.trace.at)
        self.assertEqual((first.duration, first.score), (repeated.duration, repeated.score))
        self.turn()
        self.burst(-35.)
        self.detector.results[0] = replace(self.detector.results[0], scores=(.86,)*4+(0.,)*3)
        weaker = self.exchange.candidate(self.trace.at)
        self.assertLess(weaker.confidence, first.confidence)
        self.assertEqual(weaker.rank, first.rank)

    def test_bad_weights_never_reach_runtime_or_load_a_device(self):
        from r3x.adapters.laughter import LaughDetector
        path = self.path.parent / 'not_a_model.onnx'
        detector = LaughDetector(path)
        with self.assertRaisesRegex(ProviderFailure, 'Missing'):
            detector.start()
        path.write_bytes(b'incomplete')
        with self.assertRaisesRegex(ProviderFailure, 'DigestMismatch'):
            detector.start()
        detector.close()

    def test_worker_keeps_only_latest_window_and_masks_playback(self):
        from r3x.adapters.laughter import LaughDetector
        detector = LaughDetector(self.path)
        readings = []
        def analyze(epoch, end, pcm):
            readings.append((epoch, end, pcm))
            detector.cancel()
            return Reading(epoch, end, (0.,)*7, (-100.,)*20, 0.)
        detector.analyze = analyze
        for i in range(40):
            detector.feed(Frame(b'x'*1024, i*.032, (i+1)*.032, echo_risk=i==25),
                          None if i < 20 else (2, .64, 4.))
        self.assertEqual(detector.skipped, 1)
        detector._run()
        detector.close()
        self.assertEqual(len(readings), 1)
        epoch, end, pcm = readings[0]
        self.assertEqual(epoch, 2)
        self.assertAlmostEqual(end, 36*.032)
        self.assertEqual(pcm, bytes(15616)+b'x'*5120+bytes(1024)+b'x'*10240)

    def test_optional_model_is_declared_before_capture(self):
        with self.assertRaises(ValueError):
            Settings(spontaneous_laughter_enabled=1)
        app = App(Settings(spontaneous_laughter_enabled=True), self.path.parent)
        app.configure_live()
        names = [p.capability.name for p in app.owner.providers]
        self.assertLess(names.index('laughter'), names.index('capture'))
        self.assertIn('laughter_model_file', app.readiness())
