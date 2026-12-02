""""Impersonate me" through ElevenLabs (owner, November 19): a repeat-after-me recording of about
15 voiced seconds, joined into one upload, the clone kept for the run and deleted at shutdown.
Blocked I/O: a fake clone owner stands in for ElevenLabs in the session tests, and a fake HTTP
client for the provider tests. Synthetic audio only; nothing here shows how a real clone sounds."""
import io
import threading
import unittest
import wave
from uuid import uuid4

from r3x import impersonation
from r3x.contracts import Cancellation, ProviderFailure, ToolCall, Transcript
from r3x.output import OutputOwner
from r3x.scenario import SyntheticTTS, SyntheticSink
from r3x.semantics import grounded_tools, validate
from r3x.session import Session
from tests.test_memory_core import MemoryFixture, observation, A, B, C
from tests.test_impersonation import FakeTake, Brain

SCRIPT = 'Hello, I am exactly this charming before my second coffee, and twice as loud after it.'
INTRO = 'Fine. I need your vocal signature first. Repeat after me.'
LINES = ['Rex is the finest droid in the galaxy.', 'I pledge my loyalty to the DJ booth.',
         'Bring me a bigger speaker, please.', 'The cantina opens at sundown sharp.',
         'Every droid deserves a dance floor.', 'I promise to tip the band.',
         'Rex never misses a beat.']


class FakeClones:
    """The clone owner's surface: has, prepare (uploading on a voice's first take), forget."""
    def __init__(self, fail=None):
        self.voices, self.uploads, self.takes, self.forgotten, self.fail = {}, [], [], [], fail
        self.held = {}

    def has(self, key):
        return key in self.voices or key in self.held

    def hold(self, key, audio):
        self.held[key] = audio

    def prepare(self, text, reference):
        take = FakeTake(text, reference, fail=bool(self.fail))
        if not self.fail and reference.key not in self.voices:
            self.uploads.append((reference.key, reference.audio or self.held.pop(reference.key, None)))
            self.voices[reference.key] = 'voice-' + uuid4().hex[:6]
        self.takes.append(take)
        return take

    def ensure(self, key, audio):
        if self.fail:
            raise ProviderFailure(self.fail if isinstance(self.fail, str) else 'ElevenLabsCloneHTTP500')
        if key not in self.voices:
            self.uploads.append((key, audio or self.held.pop(key, None)))
            self.voices[key] = 'voice-' + uuid4().hex[:6]
        return self.voices[key]

    def voice_id(self, key):
        return self.voices.get(key)

    def forget(self, key):
        self.forgotten.append(key)
        self.voices.pop(key, None)
        self.held.pop(key, None)


def call(snapshot, lines=LINES, requested=True, script=SCRIPT):
    return ToolCall(uuid4().hex, 'impersonate', {'target': 'self', 'script': script, 'intro': INTRO,
        'outro': 'Uncanny. I scare myself sometimes.', 'lines': lines, 'requested': requested,
        'source_turn_id': snapshot.context['source_turn_id']})


def wav_seconds(audio):
    with wave.open(io.BytesIO(audio)) as clip:
        return clip.getnframes() / clip.getframerate()


class SittingRules(unittest.TestCase):
    def test_lines_are_checked_for_shape_only(self):
        self.assertEqual(impersonation.sitting_lines(LINES), LINES)
        for bad in (LINES[:3], LINES + LINES, LINES[:6] + ['one two three four five six seven eight nine ten eleven'],
                    LINES[:6] + [''], 'Repeat after me.', None):
            with self.assertRaises(ValueError):
                impersonation.sitting_lines(bad)
        with self.assertRaises(ValueError):
            validate('impersonate', {'target': 'self', 'script': SCRIPT, 'intro': None, 'outro': None,
                                     'lines': LINES[:3], 'requested': True, 'source_turn_id': 'x'})

    def test_a_repeat_is_the_share_of_the_line_said_back(self):
        self.assertEqual(impersonation.repeated_share('Rex is the finest droid in the galaxy!', LINES[0]), 1.)
        self.assertEqual(impersonation.repeated_share('Rex is the fines droid in the galaxy', LINES[0]), 7 / 8)
        self.assertLess(impersonation.repeated_share('What is the weather like tomorrow?', LINES[0]), .3)


class SessionFlow(MemoryFixture):
    def setup(self, choose, clones=None):
        self.clones = clones or FakeClones()
        self.state.voice_clones = self.clones
        self.brain = Brain(choose)
        self.output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace)
        self.output.voice_clones = self.clones
        self.session = Session('session', self.brain, self.output, self.state.trace, self.state)
        self.addCleanup(self.session.close)

    def turn(self, text, vector=B, seconds=3.):
        self.begin(text, vector, seconds)
        return self.session.process_turn(self.state.current[1], Transcript(text, -.01, True), self.session.revision,
                                         observation(vector, seconds))

    def start(self, vector=B):
        self.setup(lambda s: call(s))
        first = self.turn('Rex, do an impression of me!', vector)
        self.assertEqual(first.completed_text, [INTRO, LINES[0]])
        return first

    def test_lines_are_said_one_by_one_and_the_clone_plays_after_fifteen_seconds(self):
        self.start()
        self.assertEqual(self.clones.uploads, [])     # Nothing performed or uploaded until the recording is in.
        self.assertIn('recording', impersonation.context(self.state, 100.))
        for index in range(4):
            said = self.turn(LINES[index])
            self.assertEqual(said.completed_text, [LINES[index + 1]], index)
        last = self.turn(LINES[4])
        self.assertEqual(last.status, 'completed', last)
        self.assertEqual(last.completed_text, [SCRIPT, 'Uncanny. I scare myself sometimes.'])
        self.assertEqual(len(self.brain.requests), 1)   # One generation; code said every line.
        key, audio = self.clones.uploads[0]
        self.assertTrue(key.startswith('track:'))
        self.assertGreaterEqual(wav_seconds(audio), 15.)   # Five 3 s repeats, joined into one upload.
        self.assertIsNone(self.state.sitting)
        done = next(r for r in self.state.trace.rows if r['event'] == 'impression_done')
        self.assertTrue(done['performed'])
        self.assertTrue(self.clones.has(key))           # The slot is kept for the run.
        notes = [m['content'] for m in self.session.history_messages() if m.get('role') == 'developer']
        self.assertTrue(any('repeated 5 lines' in n for n in notes))
        self.assertTrue(any('Impression performed' in n for n in notes))
        self.assertFalse(self.store.claims(include_candidates=True))
        # Asked again this run: the clone plays at once, no recording and no second upload.
        self.brain.choose = lambda s: call(s, lines=None, script='Again? Fine, I am still this charming.')
        again = self.turn('Do me again!')
        self.assertEqual(again.completed_text, [INTRO, 'Again? Fine, I am still this charming.', 'Uncanny. I scare myself sometimes.'])
        self.assertEqual(len(self.clones.uploads), 1)
        self.assertIsNone(self.state.sitting)

    def test_a_known_persons_clone_is_theirs_across_voice_tracks(self):
        bret = self.enroll('Bret', A)
        self.start(A)
        self.assertEqual(self.state.sitting.key, 'person:' + bret)

    def test_a_known_persons_recording_is_kept_for_later_runs_until_forgotten(self):
        # Owner, November 19 evening: an identified person reads the lines once, ever.
        bret = self.enroll('Bret', A)
        self.start(A)
        for index in range(5):
            self.turn(LINES[index], A)
        uploaded = self.clones.uploads[0][1]
        self.assertEqual(impersonation.saved_recording(self.store, bret), uploaded)
        # A later run: no clone exists yet, but the saved recording makes the voice ready.
        self.clones.voices.clear()
        self.begin('Do me!', A)
        self.assertTrue(impersonation.context(self.state, 100.)['speaker']['ready'])
        self.brain.choose = lambda s: call(s, lines=None, script='Back again, and still this charming.')
        again = self.turn('Do me!', A)
        self.assertEqual(again.completed_text, [INTRO, 'Back again, and still this charming.', 'Uncanny. I scare myself sometimes.'])
        self.assertIsNone(self.state.sitting)
        self.assertEqual(self.clones.uploads[1], ('person:' + bret, uploaded))
        # A stranger's recording is never kept.
        self.assertEqual(len(self.store.rows('SELECT person_id FROM clone_recordings')), 1)
        self.begin('Please forget me.', A)
        self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
        self.assertEqual(self.store.rows('SELECT person_id FROM clone_recordings'), [])

    def test_a_strangers_recording_stays_in_memory_only(self):
        self.start()
        for index in range(5):
            self.turn(LINES[index])
        self.assertEqual(len(self.clones.uploads), 1)
        self.assertEqual(self.store.rows('SELECT person_id FROM clone_recordings'), [])

    def test_saying_something_else_ends_the_recording_and_is_answered(self):
        self.start()
        self.assertEqual(self.turn(LINES[0]).completed_text, [LINES[1]])
        self.brain.choose = lambda s: 'It is about half past nine.'
        answer = self.turn('Actually, what time is it?')
        self.assertEqual(answer.completed_text, ['It is about half past nine.'])   # The model answered.
        self.assertIsNone(self.state.sitting)
        self.assertEqual(self.clones.uploads, [])
        self.assertTrue(any('recording for the impression of them has stopped' in m.get('content', '')
                            for m in self.session.history_messages() if m.get('role') == 'developer'))

    def test_someone_elses_voice_is_not_recorded(self):
        self.enroll('Jeff', C)
        self.start()
        key = self.state.sitting.key
        self.brain.choose = lambda s: 'Nice try, Jeff.'
        other = self.turn(LINES[0], C)                  # Jeff says the line: not their recording.
        self.assertEqual(other.completed_text, ['Nice try, Jeff.'])
        self.assertEqual((self.state.sitting.key, self.state.sitting.clips), (key, []))
        self.assertEqual(self.turn(LINES[0]).completed_text, [LINES[1]])   # Theirs still counts.

    def test_stop_ends_the_recording(self):
        self.start()
        self.session.cancel()
        self.assertIsNone(self.state.sitting)
        self.assertEqual(next(r for r in self.state.trace.rows if r['event'] == 'voice_recording'
                              and r['status'] == 'ended')['reason'], 'explicit_stop')

    def test_a_line_nobody_repeats_lets_the_recording_go(self):
        self.start()
        self.state.trace.at += impersonation.SITTING_WAIT_SECONDS + 1
        self.brain.choose = lambda s: 'Oh, you are back.'
        self.assertEqual(self.turn(LINES[0]).completed_text, ['Oh, you are back.'])
        self.assertIsNone(self.state.sitting)
        self.assertEqual(next(r for r in self.state.trace.rows if r['event'] == 'voice_recording'
                              and r['status'] == 'ended')['reason'], 'no_repeat_in_time')
        self.assertEqual(self.clones.uploads, [])

    def test_a_failed_clone_gets_the_cover_line(self):
        self.setup(lambda s: call(s), FakeClones(fail=True))
        self.turn('Do me!')
        for index in range(4):
            self.turn(LINES[index])
        last = self.turn(LINES[4])
        self.assertEqual(len(last.completed_text), 1)
        self.assertIn('blew a fuse', last.completed_text[0])
        self.assertEqual(self.state.impressions.recent(), [])

    def test_cameo_in_their_voice_needs_a_clone_and_forgetting_deletes_it(self):
        bret = self.enroll('Bret', A)
        self.setup(lambda s: call(s, lines=None, requested=False))
        self.begin('I spent all day on the telescope mount.', A)
        context = self.state.context()
        context['impersonation'] = impersonation.context(self.state, 100.)
        self.assertTrue(context['impersonation']['speaker']['recording_needed'])
        self.assertIn('self', {t['name']: t for t in grounded_tools(context)}['impersonate']['parameters']['properties']['target']['enum'])
        args = {'target': 'self', 'script': SCRIPT, 'intro': None, 'outro': None, 'lines': None, 'requested': False,
                'source_turn_id': context['source_turn_id']}
        result = self.state.execute(ToolCall(uuid4().hex, 'impersonate', args), self.store.revision, Cancellation(), context=context)
        self.assertEqual(result.reason, 'SpeakerVoiceNotReady')
        self.clones.voices['person:' + bret] = 'voice-x'
        result = self.state.execute(ToolCall(uuid4().hex, 'impersonate', args), self.store.revision, Cancellation(), context=context)
        self.assertEqual(result.outcome, 'ok', result)
        self.assertEqual(result.data['engine'], 'elevenlabs')
        self.begin('Please forget me.', A)
        self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
        self.assertEqual(self.clones.forgotten, ['person:' + bret])


    def test_named_by_their_record_a_person_with_a_copy_still_gets_the_quick_voice(self):
        # December 1 (522663b2): "say what time it was in my voice" while his voice was unconfirmed; the model
        # named him by his record, and the take went to the on-device voice and timed out after a minute.
        bret = self.enroll('Bret', A)
        self.setup(lambda s: call(s, lines=None))
        self.begin('I wanted you to say what time it was in my voice.', A)
        self.state.voice_references = self.state.voice_references or object()   # Never reached with a copy.
        context = self.state.context()
        context['impersonation'] = {'available': True, 'people': [{'target_id': bret}], 'famous': []}
        args = {'target': bret, 'script': SCRIPT, 'intro': None, 'outro': None, 'lines': None, 'requested': True,
                'source_turn_id': context['source_turn_id']}
        self.clones.voices['person:' + bret] = 'voice-x'
        result = self.state.execute(ToolCall(uuid4().hex, 'impersonate', args), self.store.revision, Cancellation(), context=context)
        self.assertEqual((result.outcome, result.data['engine'], result.data['voice']), ('ok', 'elevenlabs', 'person:' + bret))
        # A later run with only the saved recording: it is held for upload, still the quick voice.
        self.clones.voices.clear()
        impersonation.save_recording(self.store, bret, b'RIFFsaved', 15., 5, 0.)
        result = self.state.execute(ToolCall(uuid4().hex, 'impersonate', args), self.store.revision, Cancellation(), context=context)
        self.assertEqual(result.data['engine'], 'elevenlabs')
        self.assertEqual(self.clones.held['person:' + bret], b'RIFFsaved')


def keep_voice(snapshot, whose, on=True, text='There. Yours, on me.'):
    return ToolCall(uuid4().hex, 'voice_mode', {'mode': 'person_voice', 'switch': 'on' if on else 'off',
        'requested': True, 'voice_of': whose, 'source_turn_id': snapshot.context['source_turn_id'], 'text': text})


class BorrowedVoice(SessionFlow):
    """Owner, December 2 (run 522663b2): "Can you speak in Bret's voice from now on?" got one more parody take."""
    def rex_voice(self):
        from r3x.adapters.hosted import ElevenLabsTTS
        from tests.test_adapters import Client, Response as Stream
        tts = ElevenLabsTTS('key', 'rex-voice', {'german': 'german-voice'})
        tts.borrowed = self.state.borrowed_voice
        tts.modes = lambda: self.state.voice_modes.active(self.state.trace.clock())
        def said_in(mode=None, own=False):
            tts.client = Client(Stream(chunks=[b'\x00\x01' * 64]))
            list(tts.synthesize_own('Line.', Cancellation()) if own else tts.synthesize('Line.', Cancellation(), mode=mode))
            return tts.client.calls[0][0][1].split('/text-to-speech/')[1].split('/')[0]
        return said_in

    def test_from_now_on_every_line_is_in_their_copy_until_told_to_stop(self):
        bret = self.enroll('Bret', A)
        impersonation.save_recording(self.store, bret, b'RIFFsaved', 15., 5, 0.)
        self.setup(lambda s: keep_voice(s, 'self'))
        said_in = self.rex_voice()
        self.assertEqual(said_in(), 'rex-voice')
        result = self.turn("Can you speak in Bret's voice from now on?", A)
        self.assertEqual(result.completed_text, ['There. Yours, on me.'])
        self.assertEqual(self.clones.uploads, [('person:' + bret, b'RIFFsaved')])     # Made from the kept recording.
        copy = self.clones.voices['person:' + bret]
        self.assertEqual(said_in(), copy)                                             # His own lines, their voice.
        self.assertEqual(said_in('german'), 'german-voice')                           # A line asked for in an accent.
        self.assertEqual(said_in(own=True), 'rex-voice')                              # Saved lines stay his.
        self.assertEqual(self.state.context()['voice_mode'], {'person_voice': {'until': 'turned off', 'voice_of': 'Bret'}})
        from r3x.voice_modes import directive
        note = directive(self.state.context()['voice_mode'])
        self.assertIn("Bret's voice", note); self.assertIn('still Rex', note)
        self.state.trace.at += 3600                                                   # "From now on": no ten minutes.
        self.assertEqual(said_in(), copy)
        self.brain.choose = lambda s: keep_voice(s, None, on=False, text='Back to me.')
        self.turn('Use your own voice again.', A)
        self.assertEqual(said_in(), 'rex-voice')
        self.assertNotIn('voice_mode', self.state.context())

    def test_named_by_their_record_and_another_mode_ends_it(self):
        bret = self.enroll('Bret', A)
        self.setup(lambda s: keep_voice(s, bret))
        self.clones.voices['person:' + bret] = 'voice-bret'
        said_in = self.rex_voice()
        self.turn("Speak in Bret's voice from now on.", A)
        self.assertEqual(said_in(), 'voice-bret')
        self.assertEqual(self.clones.uploads, [])                                     # The copy from this run is reused.
        self.brain.choose = lambda s: ToolCall(uuid4().hex, 'voice_mode', {'mode': 'german', 'switch': 'on',
            'requested': True, 'voice_of': None, 'source_turn_id': s.context['source_turn_id'], 'text': 'Ja.'})
        self.turn('Now a German accent.', A)
        self.assertEqual(said_in(), 'german-voice')
        self.assertIsNone(self.state.voice_modes.borrowed)

    def test_nobody_without_a_copy_and_a_failed_upload_keeps_his_voice(self):
        bret = self.enroll('Bret', A)
        self.setup(lambda s: keep_voice(s, 'self'))
        self.begin('Speak in my voice from now on.', A)
        def ask(whose):
            return self.state.execute(keep_voice(type('S', (), {'context': self.state.context()}), whose),
                                      self.store.revision, Cancellation(), context=self.state.context())
        self.assertEqual((ask('self').outcome, ask('self').reason), ('rejected', 'VoiceCopyNeeded'))
        self.assertEqual(ask(None).reason, 'PersonVoiceNeedsWhose')
        self.assertEqual(ask('no-such-person').reason, 'UnknownPersonId')
        impersonation.save_recording(self.store, bret, b'RIFFsaved', 15., 5, 0.)
        self.clones.fail = 'ElevenLabsCloneHTTP401:missing_permissions'
        self.assertEqual(ask('self').reason, 'VoiceCopyFailed')
        self.assertIsNone(self.state.borrowed_voice())
        self.assertNotIn('voice_mode', self.state.context())

    def test_a_copy_that_is_gone_ends_it(self):
        bret = self.enroll('Bret', A)
        self.setup(lambda s: keep_voice(s, 'self'))
        self.clones.voices['person:' + bret] = 'voice-bret'
        self.turn('Speak in my voice from now on.', A)
        self.assertEqual(self.state.borrowed_voice(), 'voice-bret')
        self.clones.forget('person:' + bret)                                          # Forgotten, or its slot was needed.
        self.assertIsNone(self.state.borrowed_voice())
        self.assertNotIn('voice_mode', self.state.context())
        self.assertEqual(self.state.voice_modes.active(self.state.trace.clock()), ())

    def test_there_is_no_single_line_of_it_and_no_guard_in_it(self):
        bret = self.enroll('Bret', A)
        self.setup(lambda s: keep_voice(s, 'self'))
        self.clones.voices['person:' + bret] = 'voice-bret'
        self.begin('Say that in my voice.', A)
        line = ToolCall(uuid4().hex, 'voice_mode', {'mode': 'person_voice', 'switch': 'line', 'requested': True,
            'voice_of': 'self', 'source_turn_id': self.state.current[0], 'text': 'Hello.'})
        result = self.state.execute(line, self.store.revision, Cancellation(), context=self.state.context())
        self.assertEqual((result.outcome, result.reason), ('rejected', 'LineIsForAnAccent'))


class RepeatAfterMe(SessionFlow):
    """Owner, December 2 (run 522663b2): "Repeat after me." was for Rex to wait for his next words and say them
    back in Rex's own voice, "even if there's a pause"; he got an impression of himself instead."""
    def repeat(self, text):
        return lambda s: ToolCall(uuid4().hex, 'repeat_after_me', {'text': text})

    def test_he_waits_then_says_their_next_words_back_with_no_model_call(self):
        self.enroll('Bret', A)
        self.setup(self.repeat(None))
        waiting = self.turn('Repeat after me.', A)
        self.assertEqual((waiting.completed_text, waiting.status), ([], 'suppressed'))
        self.state.trace.at += 40                                                 # A long pause.
        asked = len(self.brain.requests)
        line = self.turn('I am the best droid ever.', A)
        self.assertEqual(line.completed_text, ['I am the best droid ever.'])
        self.assertEqual(len(self.brain.requests), asked)                         # Code said it; nothing improvised.
        self.assertEqual(self.clones.takes, [])                                   # His own voice: no copy, no recording.
        self.assertIsNone(self.state.sitting)
        self.brain.choose = lambda s: 'Obviously.'
        self.assertEqual(self.turn('See? That was easy.', A).completed_text, ['Obviously.'])   # One line only.
        said = [m.get('content') for m in self.session.history_messages() if m.get('role') == 'assistant']
        self.assertIn('I am the best droid ever.', said)

    def test_the_words_in_the_same_breath_are_said_back_at_once(self):
        self.enroll('Bret', A)
        self.setup(self.repeat('I am the best droid ever.'))
        result = self.turn('Repeat after me: I am the best droid ever.', A)
        self.assertEqual(result.completed_text, ['I am the best droid ever.'])
        self.assertEqual(len(self.brain.requests), 1)
        self.assertEqual(self.state.repeat_line_until, float('-inf'))

    def test_the_wait_ends_and_is_only_for_a_person(self):
        from r3x.state import REPEAT_LINE_SECONDS
        self.enroll('Bret', A)
        self.setup(self.repeat(None))
        self.turn('Repeat after me.', A)
        self.state.trace.at += REPEAT_LINE_SECONDS + 1
        self.brain.choose = lambda s: 'Evening.'
        self.assertEqual(self.turn('Anyway, good evening.', A).completed_text, ['Evening.'])
        self.assertNotIn('repeat_after_me', {d['name'] for d in grounded_tools({'trigger': 'conversation_lull'})})


class ProviderVoiceId(unittest.TestCase):
    def test_the_voice_he_speaks_in_is_the_last_to_give_way(self):
        from r3x.adapters.eleven_voices import VoiceClones
        clones = VoiceClones('key', client=object())
        clones.voices = {'person:a': {'voice_id': 'va', 'created_at': 1., 'used_at': 1.},
                         'person:b': {'voice_id': 'vb', 'created_at': 2., 'used_at': 2.}}
        self.assertIsNone(clones.voice_id('person:c'))
        self.assertEqual(clones.voice_id('person:a'), 'va')
        self.assertGreater(clones.voices['person:a']['used_at'], clones.voices['person:b']['used_at'])


class Response:
    def __init__(self, status, body=None, content=b''):
        self.status_code, self._body, self.content = status, body or {}, content
        self.text = str(body)
    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, voices=(), add=None):
        self.calls, self.voices, self.add = [], list(voices), list(add or [])
        self.lock = threading.Lock()
    def get(self, url, headers=None, params=None):
        self.calls.append(('GET', url))
        return Response(200, {'voices': self.voices})
    def delete(self, url, headers=None):
        self.calls.append(('DELETE', url.rsplit('/', 1)[1]))
        return Response(200, {'status': 'ok'})
    def post(self, url, headers=None, data=None, files=None, params=None, json=None):
        with self.lock:
            self.calls.append(('POST', url.rsplit('/v1/', 1)[1]))
            if url.endswith('/voices/add'):
                assert data['name'].startswith('R3X impression ') and files[0][1][2] == 'audio/wav'
                return self.add.pop(0) if self.add else Response(200, {'voice_id': 'new-' + str(len(self.calls)), 'requires_verification': False})
            return Response(200, content=b'\1\0' * 22050)


class ProviderTests(unittest.TestCase):
    def provider(self, http):
        from r3x.adapters.eleven_voices import VoiceClones
        from tests.test_voice_core import Trace
        clones = VoiceClones('synthetic-key', client=http)
        clones.trace = Trace()
        return clones

    def take(self, clones, key, audio=b'RIFF-recording'):
        take = clones.prepare('Hello in your own voice.', impersonation.CloneReference(key, 'you', audio))
        take.ready.wait(2)
        return take

    def test_start_deletes_only_voices_an_earlier_run_left(self):
        http = FakeHTTP([{'voice_id': 'old', 'name': 'R3X impression 1a2b3c4d'}, {'voice_id': 'rex', 'name': 'DJ R3X'},
                         {'voice_id': 'pirate', 'name': 'Pirate accent'}])
        self.provider(http).start()
        self.assertEqual([c for c in http.calls if c[0] == 'DELETE'], [('DELETE', 'old')])

    def test_a_voice_is_made_once_kept_for_the_run_and_deleted_at_close(self):
        http = FakeHTTP()
        clones = self.provider(http)
        first = self.take(clones, 'track:t1')
        self.assertIsNone(first.error)
        self.assertTrue(first.stats['new_voice'])
        made = clones.voices['track:t1']['voice_id']
        second = self.take(clones, 'track:t1', audio=None)
        self.assertIsNone(second.error)
        self.assertFalse(second.stats['new_voice'])
        self.assertEqual([c[1] for c in http.calls if c[0] == 'POST'].count('voices/add'), 1)
        self.assertEqual(len(first.pcm), 2 * 22050)
        clones.close()
        self.assertEqual([c for c in http.calls if c[0] == 'DELETE'], [('DELETE', made)])
        self.assertFalse(clones.has('track:t1'))

    def test_full_slots_give_up_this_runs_oldest_other_clone(self):
        http = FakeHTTP(add=[Response(200, {'voice_id': 'a', 'requires_verification': False}),
                             Response(400, {'detail': {'status': 'voice_limit_reached'}}),
                             Response(200, {'voice_id': 'b', 'requires_verification': False})])
        clones = self.provider(http)
        self.assertIsNone(self.take(clones, 'track:one').error)
        self.assertIsNone(self.take(clones, 'track:two').error)
        self.assertEqual([c for c in http.calls if c[0] == 'DELETE'], [('DELETE', 'a')])
        self.assertTrue(clones.has('track:two'))
        self.assertFalse(clones.has('track:one'))

    def test_a_voice_needing_verification_is_deleted_and_the_take_fails(self):
        http = FakeHTTP(add=[Response(200, {'voice_id': 'v', 'requires_verification': True})])
        clones = self.provider(http)
        take = self.take(clones, 'track:t')
        self.assertEqual(take.error, 'ElevenLabsCloneNeedsVerification')
        self.assertIn(('DELETE', 'v'), http.calls)
        self.assertFalse(clones.has('track:t'))

    def test_a_refused_upload_keeps_the_recording_for_a_retry(self):
        # Live, November 19: a key without voices_write got 401 after all fourteen lines were repeated.
        refused = Response(401, {'detail': {'status': 'missing_permissions', 'message': 'missing voices_write'}})
        http = FakeHTTP(add=[refused])
        clones = self.provider(http)
        take = self.take(clones, 'person:p1')
        self.assertEqual(take.error, 'ElevenLabsCloneHTTP401:missing_permissions')
        self.assertTrue(clones.has('person:p1'))   # Asking again goes straight to the upload.
        retry = self.take(clones, 'person:p1', audio=None)
        self.assertIsNone(retry.error)
        self.assertTrue(retry.stats['new_voice'])
        self.assertEqual([c[1] for c in http.calls if c[0] == 'POST'].count('voices/add'), 2)
        clones.forget('person:p1')
        self.assertFalse(clones.has('person:p1'))

    def test_no_key_means_no_start(self):
        from r3x.adapters.eleven_voices import VoiceClones
        with self.assertRaises(ProviderFailure):
            VoiceClones('', client=FakeHTTP()).start()


if __name__ == '__main__':
    unittest.main()
