"""Messages passed on (owner, November 25): "Rex, when Jeremy gets here, tell him dinner's in the fridge."

Production state owner, Session and tool gating with a fake wall clock, scripted model calls, made-up
people and temporary stores. These prove what is kept, offered and counted as passed on, not how
naturally the reply model words the line."""
from dataclasses import replace
import unittest
from uuid import uuid4

from r3x.contracts import Capture, ToolCall, Transcript
from r3x.output import OutputOwner, TextOutput
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.semantics import grounded_tools
from r3x.session import Session
from tests.test_memory_core import B, C, MemoryFixture, observation
from tests.test_proactive import event
from tests.test_face_identity import face


class Scripted:
    """Answers with one tool call and records what it was shown."""
    def __init__(self, call):
        self.call, self.snapshots = call, []

    def reply(self, snapshot, cancel):
        self.snapshots.append(snapshot)
        yield self.call


class RelayFixture(MemoryFixture):
    def setUp(self):
        super().setUp()
        self.clock = 1800000000.
        self.state.wall_clock = lambda: self.clock

    def leave(self, recipient, message, text="Got it, I'll tell him."):
        return self.call('relay_message', {'action': 'leave', 'recipient': recipient, 'message': message,
                                           'message_id': None, 'source_turn_id': self.state.current[0], 'text': text})

    def person(self, name):
        return self.store.resolve(name)[0]['id']

    def left(self):
        """Bret leaves Jeremy a message; returns (bret, jeremy, message id)."""
        bret = self.enroll('Bret')
        jeremy = self.enroll('Jeremy', B)
        self.state.trace.at += 601   # They met another day: Jeremy is not here now.
        self.begin("When Jeremy gets here, tell him dinner's in the fridge.")
        result = self.leave('Jeremy', "Dinner's in the fridge.")
        self.assertEqual(result.outcome, 'ok', result)
        return bret, jeremy, result.data['message_id']

    def greet(self, person, call, output=None):
        brain = Scripted(call)
        session = Session('later', brain, output or OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace),
                          self.state.trace, self.state)
        self.addCleanup(session.close)
        result = session.process_opportunity(replace(event(person), session_id='later'), 0, lambda: True)
        return brain.snapshots[0].context, result

    def status(self, message_id):
        return self.store.rows('SELECT status FROM relay_messages WHERE id=?', (message_id,))[0]['status']


class RelayStateTests(RelayFixture):
    def test_a_message_is_kept_for_the_recipient_with_who_left_it_and_never_as_a_fact(self):
        bret, jeremy, message_id = self.left()
        row = self.store.rows('SELECT * FROM relay_messages')[0]
        self.assertEqual((row['recipient_id'], row['left_by'], row['message'], row['status']),
                         (jeremy, bret, "Dinner's in the fridge.", 'waiting'))
        self.assertEqual(row['source_text'], "When Jeremy gets here, tell him dinner's in the fridge.")
        self.assertEqual(self.store.claims(include_candidates=True), [])
        # Bret sees what he left, so he can ask about it or take it back.
        shown = self.state.relay_context({'speaker': {'speaker_id': bret}})
        self.assertEqual(shown['left_by_speaker'][0]['for'], 'Jeremy')
        self.assertNotIn('for_someone_here', shown)

    def test_someone_not_met_yet_gets_a_name_only_record_and_the_speaker_cannot_message_himself(self):
        self.enroll('Bret')
        self.begin('Tell my sister Dana I said hi when you meet her.')
        self.assertEqual(self.leave('Dana', 'Bret says hi.').outcome, 'ok')
        self.assertTrue(self.person('Dana'))
        self.begin('Bret, remind yourself... no wait, tell Bret to call mom.')
        refused = self.leave('Bret', 'Call mom.')
        self.assertEqual((refused.outcome, refused.reason), ('rejected', 'MessageForTheSpeakerThemself'))

    def test_only_whoever_left_it_takes_it_back(self):
        bret, jeremy, message_id = self.left()
        self.begin('Never mind about the fridge thing.', C)
        stranger = self.call('relay_message', {'action': 'cancel', 'recipient': None, 'message': None,
                                               'message_id': message_id, 'source_turn_id': self.state.current[0],
                                               'text': None})
        self.assertEqual(stranger.reason, 'OnlyWhoeverLeftItCanTakeItBack')
        self.begin('Never mind, do not tell Jeremy about dinner.')
        taken = self.call('relay_message', {'action': 'cancel', 'recipient': None, 'message': None,
                                            'message_id': message_id, 'source_turn_id': self.state.current[0],
                                            'text': 'Okay, forgotten.'})
        self.assertEqual(taken.outcome, 'ok', taken)
        self.assertEqual(self.status(message_id), 'cancelled')
        self.assertIsNone((self.state.relay_context({'faces': [{'identity': jeremy}]}) or {}).get('for_someone_here'))

    def test_forgetting_either_person_removes_the_message(self):
        bret, jeremy, _ = self.left()
        with self.store.transaction() as conn:
            self.store.forget(conn, jeremy)
        self.assertEqual(self.store.rows('SELECT * FROM relay_messages'), [])
        self.enroll('Jeremy', C)
        self.begin("Tell Jeremy dinner's in the fridge.")   # Bret's voice again.
        self.assertEqual(self.leave('Jeremy', "Dinner's in the fridge.").outcome, 'ok')
        with self.store.transaction() as conn:
            self.store.forget(conn, bret)
        self.assertEqual(self.store.rows('SELECT * FROM relay_messages'), [])


class RelayDeliveryTests(RelayFixture):
    def test_his_arrival_offers_it_and_the_heard_line_passes_it_on_once(self):
        bret, jeremy, message_id = self.left()
        line = "Jeremy! Message from Bret: dinner's in the fridge."
        context, result = self.greet(jeremy, ToolCall('d', 'deliver_message', {'message_id': message_id, 'text': line}))
        self.assertEqual(result.status, 'completed', result)
        offered = context['messages']['for_someone_here'][0]
        self.assertEqual((offered['message_id'], offered['from'], offered['for']), (message_id, 'Bret', 'Jeremy'))
        self.assertEqual(result.completed_text, [line])
        self.assertEqual(self.status(message_id), 'delivered')
        self.assertFalse((self.state.relay_context({'faces': [{'identity': jeremy}]}) or {}).get('for_someone_here'))

    def test_his_voice_alone_is_enough_when_he_talks_to_rex(self):
        bret, jeremy, message_id = self.left()
        line = "Hey Jeremy. Bret says dinner's in the fridge."
        brain = Scripted(ToolCall('d', 'deliver_message', {'message_id': message_id, 'text': line}))
        session = Session('s2', brain, OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace),
                          self.state.trace, self.state)
        self.addCleanup(session.close)
        capture = Capture(uuid4().hex, 's2', bytes(96000), 300., 303., 303., voiced_intervals=((0., 3.),))
        result = session.process_turn(capture, Transcript("Hey Rex, what's up?", -.01, True), 0, observation(B), ())
        self.assertEqual(brain.snapshots[0].context['messages']['for_someone_here'][0]['message_id'], message_id)
        self.assertEqual(result.completed_text, [line])
        self.assertEqual(self.status(message_id), 'delivered')

    def test_a_line_never_heard_leaves_it_waiting(self):
        bret, jeremy, message_id = self.left()
        self.greet(jeremy, ToolCall('d', 'deliver_message', {'message_id': message_id, 'text': 'Message for you!'}),
                   output=TextOutput(self.state.trace))
        self.assertEqual(self.status(message_id), 'waiting')

    def test_it_is_not_passed_to_someone_else(self):
        bret, jeremy, message_id = self.left()
        joy = self.enroll('Joy', C)
        context, result = self.greet(joy, ToolCall('d', 'deliver_message', {'message_id': message_id, 'text': 'Psst.'}))
        self.assertNotIn('for_someone_here', context.get('messages') or {})
        self.assertEqual(self.status(message_id), 'waiting')


class InSequence:
    """Answers each model call with the next scripted tool call and records what it was shown."""
    def __init__(self, *calls):
        self.calls, self.snapshots = list(calls), []

    def reply(self, snapshot, cancel):
        self.snapshots.append(snapshot)
        yield self.calls.pop(0)


class RelayIntroductionTests(RelayFixture):
    """November 29 (run 6871e737): Bret left a message for Jeremy Thomas; "It's JT" at a face Rex did not
    know was not passed it, because Jeremy had no saved face or voice and JT was not one of his names."""

    def jt(self):
        bret = self.enroll('Bret')
        self.begin('Next time you see Jeremy Thomas, tell him that Bret said he loves him.')
        message_id = self.leave('Jeremy Thomas', 'Bret said he loves you.').data['message_id']
        jeremy = self.person('Jeremy Thomas')
        self.begin('My partner J T, which is short for Jeremy Thomas.')
        told = self.call('introduce_person', {'name': 'Jeremy Thomas', 'aliases': ['JT'], 'subject': 'other',
                                              'person_id': jeremy, 'face_track_id': None})
        self.assertEqual(told.outcome, 'ok', told)
        # A nickname told about someone away is not them being here.
        self.assertNotIn('for_someone_here', self.state.relay_context({}) or {})
        return bret, jeremy, message_id

    def its_jt(self, said="It's JT.", introduction=None, session_id='s3'):
        bret, jeremy, message_id = self.jt()
        line = "JT! Bret wanted me to tell you: he loves you."
        stranger = face(self.at, (0., 0., 1.), key='face-jt', sole=True)
        brain = InSequence(
            ToolCall('i', 'introduce_person', introduction(jeremy) if introduction else {
                'name': 'JT', 'aliases': [], 'subject': 'other', 'person_id': None, 'face_track_id': 'face-jt'}),
            ToolCall('d', 'deliver_message', {'message_id': message_id, 'text': line}))
        session = Session(session_id, brain, OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace),
                          self.state.trace, self.state)
        self.addCleanup(session.close)
        capture = Capture(uuid4().hex, session_id, bytes(96000), 400., 402., 402., voiced_intervals=((0., 2.),))
        result = session.process_turn(capture, Transcript(said, -.01, True), 0, observation(C), [stranger])
        return jeremy, message_id, line, brain, result

    def offered_by_openai(self, snapshot):
        """The tools the production OpenAI request offers for this snapshot."""
        from r3x.adapters.hosted import OpenAIBrain
        from r3x.contracts import Cancellation
        from tests.test_adapters import Client, Response
        brain = OpenAIBrain('synthetic')
        brain.client = Client(Response([{'type': 'response.output_text.delta', 'delta': 'Hi.'},
                                        {'type': 'response.completed'}]))
        list(brain.reply(snapshot, Cancellation()))
        choice = brain.client.calls[0][1]['json']['tool_choice']
        return choice if choice == 'none' else [t['name'] for t in choice['tools']]

    def test_its_jt_at_a_face_he_does_not_know_passes_on_jeremys_message(self):
        jeremy, message_id, line, brain, result = self.its_jt()
        self.assertNotIn('for_someone_here', brain.snapshots[0].context.get('messages') or {})
        offered = brain.snapshots[1].context['messages']['for_someone_here'][0]
        self.assertEqual((offered['message_id'], offered['for']), (message_id, 'Jeremy Thomas'))
        # November 29 (6904a69a): the reply after the introduction went out with no tool at all.
        self.assertEqual(self.offered_by_openai(brain.snapshots[1]), ['deliver_message'])
        self.assertEqual(result.completed_text, [line])
        self.assertEqual(self.status(message_id), 'delivered')
        self.assertEqual([p['id'] for p in self.store.people() if p['name'] in {'JT', 'Jeremy Thomas'}], [jeremy])

    def test_my_name_is_j_t_passes_it_on_in_the_reply_to_the_introduction(self):
        # November 29 (6904a69a): his own introduction, under the name with a space, answered with a hello only.
        jeremy, message_id, line, brain, result = self.its_jt(
            'Say one more time. Hi Rex. My name is J T.',
            lambda jeremy: {'name': 'J T', 'aliases': ['JT'], 'subject': 'self', 'person_id': jeremy,
                            'face_track_id': None})
        self.assertEqual(self.offered_by_openai(brain.snapshots[1]), ['deliver_message'])
        self.assertEqual(result.completed_text, [line])
        self.assertEqual(self.status(message_id), 'delivered')

    def test_a_mis_copied_record_id_falls_back_to_the_name_heard(self):
        # November 29 (probe): the model wrote a record id nobody has, and "My name is J T" was refused.
        bret, jeremy, message_id = self.jt()
        self.begin('Hi Rex. My name is J T.', C)
        args = {'name': 'JT', 'aliases': [], 'subject': 'self', 'person_id': 'f' * 32, 'face_track_id': None}
        result = self.call('introduce_person', args)
        self.assertEqual((result.outcome, result.data.get('person_id')), ('ok', jeremy), result)
        self.assertEqual(self.state.relay_context({})['for_someone_here'][0]['message_id'], message_id)
        # A name that fits nobody, or two people, is still refused: no guess.
        self.begin("Hi Rex, I'm Dana.", B)
        refused = self.call('introduce_person', {**args, 'name': 'Dana'})
        self.assertEqual((refused.outcome, refused.reason), ('rejected', 'UnknownPersonId'))
        with self.store.transaction() as conn:
            self.store.add_person(conn, 'Jeremy Benziger', ['Jeremy'], 'fixture')
            conn.execute("UPDATE people SET aliases=? WHERE id=?", ('["JT", "Jeremy"]', jeremy))
        self.begin("Hi Rex, I'm Jeremy.", B)
        refused = self.call('introduce_person', {**args, 'name': 'Jeremy'})
        self.assertEqual((refused.outcome, refused.reason), ('rejected', 'UnknownPersonId'))
        self.assertEqual(len(self.store.people()), 3)   # Bret, Jeremy Thomas, Jeremy Benziger: nobody new.

    def test_an_introduction_with_nothing_waiting_offers_no_tool_after_it(self):
        bret = self.enroll('Bret')
        brain = InSequence(ToolCall('i', 'introduce_person', {'name': 'Casey', 'aliases': [], 'subject': 'self',
                                                              'person_id': None, 'face_track_id': None}))
        brain.calls.append(None)
        session = Session('s4', brain, OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace),
                          self.state.trace, self.state)
        self.addCleanup(session.close)
        brain.reply = lambda snapshot, cancel: (brain.snapshots.append(snapshot) or iter(
            [brain.calls.pop(0)] if len(brain.snapshots) == 1 else ['Nice to meet you, Casey.']))
        capture = Capture(uuid4().hex, 's4', bytes(96000), 400., 402., 402., voiced_intervals=((0., 2.),))
        session.process_turn(capture, Transcript("Hi Rex, I'm Casey.", -.01, True), 0, observation(C), ())
        self.assertNotIn('introduced_with_message', brain.snapshots[1].context)
        self.assertEqual(self.offered_by_openai(brain.snapshots[1]), 'none')

    def test_an_introduction_in_person_counts_for_ten_minutes(self):
        bret, jeremy, message_id = self.jt()
        self.begin("It's JT.", C)
        self.call('introduce_person', {'name': 'JT', 'aliases': [], 'subject': 'other', 'person_id': None,
                                       'face_track_id': None})
        self.assertNotIn('for_someone_here', self.state.relay_context({}) or {})   # No face pointed at.
        self.begin("Hi Rex, I'm JT.", C)
        self.assertEqual(self.call('introduce_person', {'name': 'JT', 'aliases': [], 'subject': 'self',
                                                        'person_id': None, 'face_track_id': None}).outcome, 'ok')
        self.assertEqual(self.state.relay_context({})['for_someone_here'][0]['message_id'], message_id)
        self.state.trace.at += 601
        self.assertNotIn('for_someone_here', self.state.relay_context({}) or {})


class RelayToolTests(unittest.TestCase):
    def names(self, **context):
        return {d['name'] for d in grounded_tools({'event_id': 'e', 'source_turn_id': 't', **context})}

    def test_leaving_one_is_a_persons_request_and_passing_one_on_needs_one_waiting(self):
        self.assertIn('relay_message', self.names())
        self.assertNotIn('relay_message', self.names(trigger='visual_arrival'))
        self.assertNotIn('deliver_message', self.names())
        waiting = {'messages': {'for_someone_here': [{'message_id': 'msg_1'}]}}
        for context in ({}, {'trigger': 'visual_arrival'}, {'trigger': 'conversation_lull'}):
            self.assertIn('deliver_message', self.names(**context, **waiting))
        offered = next(d for d in grounded_tools({'event_id': 'e', 'source_turn_id': 't', **waiting})
                       if d['name'] == 'deliver_message')
        self.assertEqual(offered['parameters']['properties']['message_id']['enum'], ['msg_1'])
