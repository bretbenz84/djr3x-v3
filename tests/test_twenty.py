"""Synthetic game through the normal conversation, SQLite and output owners."""
from uuid import uuid4
import threading

from r3x import parlor, twenty
from r3x.adapters.hosted import ElevenLabsTTS
from r3x.contracts import Capture, ToolCall, Transcript
from r3x.output import OutputOwner
from r3x.runtime import VoiceRuntime
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.semantics import grounded_tools
from r3x.session import Session
from tests.test_adapters import Client, Response
from tests.test_memory_core import MemoryFixture, observation
from tests.test_voice_modes import Scripted


def start(text='Pick an object.'):
    return ToolCall(uuid4().hex, 'parlor_game', dict(action='start', game='twenty_questions',
        premise='Guess their object', secret=None, winner=None, text=text))


def move(text, action='ask', quote=None):
    return ToolCall(uuid4().hex, 'twenty_move', dict(action=action, text=text, exit_quote=quote))


class TwentyTests(MemoryFixture):
    def setUp(self):
        super().setUp()
        self.person = self.enroll()
        self.trace = self.state.trace
        self.trace.at = 150.
        self.brain = Scripted()
        self.session = Session('session', self.brain, OutputOwner(SyntheticTTS(), SyntheticSink(), self.trace),
                               self.trace, self.state)
        self.addCleanup(self.session.close)

    def say(self, text, reply, score=None, confidence=.99, seconds=2.):
        self.trace.at += 4
        now = self.trace.at
        cap = Capture(uuid4().hex,'session', bytes(64000),now-2,now,now,voiced_intervals=((0.,seconds),))
        heard = Transcript(text, None, True)
        if score is not None:
            from r3x.adapters.asr import trust_floor
            class ASR:
                def transcribe(inner, capture, cancel):
                    return Transcript(text, None, confidence >= trust_floor(text), min_confidence=confidence)
            class Check:
                def voice(inner, pcm):
                    return score
            runtime = VoiceRuntime(None, None, ASR(), self.session, self.trace, voice_check=Check())
            runtime.enqueue(runtime.captures, (cap, self.session.revision), 'captures')
            worker = threading.Thread(target=runtime._asr_loop)
            worker.start()
            try:
                _, heard, _, _ = runtime.turns.get(timeout=2)
            finally:
                runtime.stop.set()
                worker.join(2)
            self.assertFalse(heard.trusted)
            self.assertTrue(heard.not_a_voice)
        self.brain.replies = reply if isinstance(reply, list) else [reply]
        faces = [{'track_id':'face', 'identity':self.person, 'at':now, 'face_width_px':100}]
        return self.session.process_turn(cap,heard,self.session.revision,observation(seconds=seconds),faces)

    def board(self):
        return parlor.context(self.store,self.person,'session',1000.)['playing']['board']

    def test_twenty_deliveries_keep_all_clues_then_settle(self):
        self.assertEqual(self.say('Play twenty questions.',start()).status, 'completed')
        for i in range(1,21):
            result = self.say('Ready.' if i==1 else 'No.', move(f'Is it object {i}?','guess'))
            self.assertEqual(result.completed_text,[f'Question {i}. Is it object {i}?'], self.trace.rows[-4:])
            snapshot = self.brain.snapshots[-1]
            self.assertEqual(twenty.active(snapshot.context)['remaining'],21-i)
            names = {tool['name'] for tool in grounded_tools(snapshot.context)}
            self.assertIn('twenty_move', names)
            self.assertFalse({'react','parlor_game'} & names)
        self.assertEqual(self.board()['pending'],20)
        self.assertEqual([q['answer'] for q in self.board()['questions']],['No.']*19+[None])
        self.say('No.',move('You win.', 'lost'))
        self.assertEqual(parlor.context(self.store,self.person,'session',1000.)['score']['them'],1)
        self.assertEqual(len(self.brain.snapshots),22)

    def test_review_is_question_only_and_a_doubtful_sound_can_only_get_a_repeat(self):
        self.say('I have an object. Guess it.',start('Is it alive?'))
        for i,(text,confidence,score,seconds) in enumerate([
                ('No.',.9924,.449,.352), ('Yes.',.9874,.302,.384),
                ('Uh, yes.',.9316,.406,.704), ('No.',.9889,.358,.736)]):
            result = self.say(text,move(f'Is it item {i}?'),score,confidence,seconds)
            self.assertEqual(result.status,'completed',self.trace.rows[-5:])
            self.assertEqual(self.board()['questions'][i]['answer'],text)
        self.say('Yes.',move('Could you repeat that?', 'clarify'),.011,.8881,.288)
        self.assertEqual(self.board()['pending'],5)
        self.assertIsNone(self.board()['questions'][-1]['answer'])
        self.assertEqual(len(self.brain.snapshots),6)
        self.say('Yeah.',move('Is it a car?'),.01,.80,.288)
        self.assertEqual(len(self.brain.snapshots),6)

    def test_cannot_drop_restart_repeat_or_end_early(self):
        self.say('Guess the object.',start('Is it a phone?'))
        self.begin('No.')
        context = {'personal_memory':{'person_id':self.person},
                   'parlor':parlor.context(self.store,self.person,'session',1000.)}
        from r3x.contracts import Cancellation
        for call in [start(),move('Is it a phone?'),move('Bye.', 'leave','No.'),move('You win.', 'lost'),
                     ToolCall('drop','parlor_game',{**start().arguments,'action':'drop'})]:
            result = self.state.execute(call,self.store.revision,Cancellation(),context=context)
            self.assertEqual(result.outcome,'rejected',result)
        self.assertEqual(self.board()['pending'],1)
        self.say('End this game.',move('Game over.', 'leave','End this game'))
        self.assertIsNone(parlor.playing(self.store,self.person,'session'))

    def test_stalled_headers_yield_without_late_audio_or_losing_the_next_turn(self):
        ready, resume, closed = threading.Event(), threading.Event(), threading.Event()
        class Slow(Response):
            def __enter__(inner):
                ready.set()
                resume.wait(6)
                return inner
            def __exit__(inner,*args):
                closed.set()
        tts = ElevenLabsTTS('fake','fake')
        tts.client = Client(Slow(chunks=[b'old!']))
        self.session.output.tts = tts
        replies = []
        thread = threading.Thread(target=lambda: replies.append(self.say('Guess it.',start('Is it alive?'))))
        try:
            thread.start()
            self.assertTrue(ready.wait(2))
            self.session.note_speech(self.trace.at+1)
            thread.join(1)
            self.assertFalse(thread.is_alive())
            self.assertEqual(replies[0].status,'interrupted')
            self.assertFalse(self.session.closed)
            self.assertEqual(self.board()['remaining'],20)
            tts.client = Client(Response(chunks=[b'new!']))
            self.assertEqual(self.say('Go ahead.',move('Is it portable?')).completed_text,['Question 1. Is it portable?'])
        finally:
            resume.set()
            thread.join(2)
        self.assertTrue(closed.wait(2))
        self.assertEqual(len([r for r in self.trace.rows if r['event']=='playback_started']),1)

    def test_hosted_request_requires_a_game_decision_and_includes_the_delivered_question(self):
        import json
        from r3x.adapters.hosted import OpenAIBrain
        from r3x.contracts import Cancellation
        self.say('Guess my object.', start('Is it electronic?'))
        self.say('Yes.', move('Is it a phone?', 'guess'))
        brain = OpenAIBrain('fixture')
        args = {**move('Is it portable?').arguments, 'expression': None}
        brain.client = Client(Response(events=[
            {'type':'response.output_item.done', 'item':{'type':'function_call','call_id':'c',
             'name':'twenty_move','arguments':json.dumps(args)}}, {'type':'response.completed'}]))
        response = list(brain.reply(self.brain.snapshots[-1], Cancellation()))
        self.assertEqual(response[0].name,'twenty_move')
        payload = brain.client.calls[0][1]['json']
        self.assertEqual(payload['tool_choice']['mode'],'required')
        self.assertIn('twenty_move', {t['name'] for t in payload['tools']})
        self.assertTrue(any('"question": "Is it electronic?"' in m.get('content','') for m in payload['input']))
        self.say('Yes, you got it.',move('Got it!', 'won'))
        self.assertEqual(parlor.context(self.store,self.person,'session',1000.)['score']['you'],1)

    def test_stale_echo_motor_and_another_person_do_not_supply_a_game_answer(self):
        from dataclasses import replace
        self.say('Guess my object.', start('Is it electronic?'))
        now = self.trace.at
        cap = Capture('id','session',bytes(16000),now,now+.5,now+.5,voiced_intervals=((0.,.5),))
        transcript = Transcript('No.',None,False,not_a_voice=True,min_confidence=.99,voice_score=.42)
        self.assertIsNone(twenty.review(self.store,'someone else',cap,transcript))
        for bad in [replace(cap,**{name:True}) for name in
                    ('echo_risk','truncated','wheels_risk','overlap','self_noise_risk')]+[
                        replace(cap,speech_ended_at=now-1), replace(cap,speech_ended_at=now+16)]:
            self.assertIsNone(twenty.review(self.store,self.person,bad,transcript))
        self.assertEqual(self.board()['pending'],1)

    def test_cancellation_in_the_middle_of_a_stalled_read(self):
        from r3x.contracts import Cancellation, Cancelled
        paused, finish, exited = threading.Event(), threading.Event(), threading.Event()
        class Stall(Response):
            def iter_bytes(inner, chunk_size):
                yield b'aa'
                paused.set()
                finish.wait(4)
                yield b'bb'
            def __exit__(inner,*args):
                exited.set()
        tts = ElevenLabsTTS('fake','fake')
        tts.client = Client(Stall())
        token = Cancellation()
        received = []
        def consume():
            try:
                for chunk in tts.synthesize('A line.', token):
                    received.append(chunk)
                    token.event.set()
            except Cancelled:
                received.append('cancelled')
        thread = threading.Thread(target=consume)
        thread.start()
        try:
            self.assertTrue(paused.wait(1))
            thread.join(1)
            self.assertFalse(thread.is_alive())
        finally:
            finish.set()
            thread.join(1)
        self.assertTrue(exited.wait(1))
        self.assertEqual(received,[b'aa','cancelled'])

    def test_duplicate_is_repaired_before_delivery_and_restart_keeps_the_board(self):
        self.say('Guess my object.', start('Is it alive?'))
        said = self.say('No.', [move('Is it alive?'), move('Is it portable?')])
        self.assertEqual(said.completed_text, ['Question 2. Is it portable?'])
        self.assertEqual(len(self.brain.snapshots), 3)
        before = self.board()
        self.store.close()
        self.store.start()
        self.assertEqual(self.board(), before)
        self.assertIsNone(parlor.playing(self.store, self.person, 'another visit'))
        self.assertEqual(self.board()['questions'][0]['answer'], 'No.')
        self.assertEqual(self.board()['remaining'], 18)
