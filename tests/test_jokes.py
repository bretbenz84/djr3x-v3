"""Humor bookkeeping and the writer's room; scripted models and temporary stores only."""
import json
import unittest

from r3x import jokes
from r3x.contracts import ToolCall
from r3x.jokes import overlaps
from uuid import uuid4
from r3x.contracts import Capture, Transcript
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from tests.test_memory_core import B, MemoryFixture, observation


class Writer:
    def __init__(self):
        self.briefs = []

    def joke(self, brief, cancel):
        self.briefs.append(json.loads(brief))
        return {'premise':'his salad alibi', 'text':'So the salad was just your alibi for the fries.'}


class JokeRules(unittest.TestCase):
    def test_use_is_judged_on_rex_s_own_wording(self):
        self.assertTrue(overlaps('Well, the salad was your alibi all along.', 'So the salad was your alibi for the fries.'))
        self.assertFalse(overlaps('How was the drive home?', 'So the salad was your alibi for the fries.'))


class HumorInConversation(MemoryFixture):
    def setup_memory(self):
        self.person = self.enroll('Alex')
        self.clock = 1800000000.
        self.state.wall_clock = lambda: self.clock

    def session(self, name, brain):
        return Session(name, brain, OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace),
                       self.state.trace, self.state)

    def turn(self, session, text):
        cap = Capture(uuid4().hex, session.session_id, bytes(96000), 96, 99, 100, voiced_intervals=((0., 3.),))
        return session.process_turn(cap, Transcript(text, 0, True), 0, observation(), ())

    def scripted(self, *replies):
        test = self
        class Brain:
            def __init__(self): self.snapshots = []; self.replies = list(replies)
            def reply(self, snapshot, cancel):
                self.snapshots.append(snapshot)
                reply = self.replies.pop(0) if self.replies else 'Fair enough.'
                yield reply(snapshot) if callable(reply) else reply
        return Brain()

    def test_a_shared_invention_can_return_without_a_joke_verdict_or_personal_fact(self):
        self.setup_memory()
        moment = 'The toaster is our union rep'
        brain = self.scripted('I nominate the toaster.', ToolCall('n', 'note_bit',
            {'premise': moment, 'reaction': 'shared', 'text': 'All in favor, pop up.'}))
        session = self.session('evening', brain)
        self.turn(session, 'Who should represent the appliances?')
        result = self.turn(session, 'Seconded. The toaster is our union rep.')
        self.assertEqual(result.completed_text, ['All in favor, pop up.'])
        self.assertEqual(len(brain.snapshots), 2)
        self.assertEqual(self.store.rows('SELECT * FROM joke_record'), [])
        self.assertEqual(self.store.claims(), [])
        later = self.scripted('We have a quorum.')
        self.turn(self.session('tomorrow', later), 'Morning.')
        self.assertEqual(later.snapshots[0].context['callbacks']['last_time'][0]['moment'], moment)
        self.assertNotIn('running_gags', later.snapshots[0].context.get('humor', {}))
        self.assertFalse(jokes.callbacks(self.store, 'evening', None, 'general', self.clock + 500))

    def test_a_shared_premise_needs_a_heard_line_with_this_person_this_visit(self):
        self.setup_memory()
        self.turn(self.session('last-night', self.scripted('I nominate the toaster.')), 'Who should represent us?')
        note = ToolCall('n', 'note_bit', {'premise': 'The toaster is our union rep', 'reaction': 'shared',
                                          'text': 'All in favor, pop up.'})
        result = self.turn(self.session('morning', self.scripted(note)), 'Seconded.')
        self.assertEqual(result.completed_text, ['All in favor, pop up.'])
        self.assertFalse(self.store.rows('SELECT * FROM callback_moments'))

    def test_same_premise_in_one_room_rests_and_retires_only_for_its_owner(self):
        self.setup_memory()
        other = self.enroll('Jo', B)
        moment = 'the secret cheese council'
        audience = jokes.audience_key(self.person)
        with self.store.transaction() as conn:
            for person in (self.person, other):
                jokes.bank(conn, 'evening', person, jokes.audience_key(person), moment, self.clock)
            jokes.record(conn, 'evening', self.person, audience, moment, 'Cheddar wins.', 'landed', self.clock)
            jokes.callback_used(conn, 'evening', audience, self.person, moment, self.clock + 300)
        uses = {r['person_id']: r['uses'] for r in self.store.rows('SELECT * FROM callback_moments')}
        self.assertEqual(uses, {self.person: 1, other: 0})
        with self.store.transaction() as conn:
            jokes.record(conn, 'evening', self.person, audience, moment, 'Cheddar wins.', 'asked_to_stop', self.clock+301)
        self.assertNotIn('running_gags', jokes.context(self.store, self.person, audience, self.clock + 302))
        self.assertEqual([r['person_id'] for r in self.store.rows('SELECT * FROM callback_moments')], [other])

    def test_a_used_bit_is_recorded_and_a_landed_one_becomes_a_running_gag(self):
        self.setup_memory()
        writer = Writer()
        brain = self.scripted('Bold order.', ToolCall('j', 'tell_joke', {'requested':True}),
                              ToolCall('n', 'note_bit', {'premise': 'his salad alibi', 'reaction': 'landed',
                                                         'text': 'I will be bringing that up again.'}))
        session = self.session('evening', brain)
        session.joke_writer = writer
        self.turn(session, 'I ordered a salad.')
        self.assertFalse(writer.briefs)
        result = self.turn(session, 'Tell me a joke about that.')
        self.assertEqual(result.completed_text, ['So the salad was just your alibi for the fries.'])
        self.assertEqual(len(brain.snapshots), 2)  # No rewrite of the punchline.
        self.assertEqual(len(writer.briefs), 1)
        self.assertEqual(writer.briefs[0]['conversation'], [
            {'role':'user','content':'I ordered a salad.'}, {'role':'assistant','content':'Bold order.'}])
        self.assertEqual(writer.briefs[0]['request'], 'Tell me a joke about that.')
        told = self.store.rows("SELECT premise,reaction,person_id FROM joke_record")
        self.assertEqual([(r['premise'], r['reaction'], r['person_id']) for r in told],
                         [('his salad alibi', 'told', self.person)])
        self.turn(session, 'Ha! Okay, you got me.')
        self.assertIn('his salad alibi', brain.snapshots[2].context['humor']['bits_told_lately'])
        # Next visit: the landed bit is a running gag with this person only.
        later = self.scripted('Hello again.')
        self.turn(self.session('next-day', later), 'Morning, Rex.')
        self.assertEqual(later.snapshots[0].context['humor']['running_gags'], ['his salad alibi'])
        self.assertEqual(jokes.context(self.store, None, 'general', self.clock), {})   # Not the general room's.

    def test_an_asked_roast_is_written_from_what_he_knows_and_said_after_a_lead_in(self):
        # December 2 (522663b2): "I'd like you to roast me" got five answers about the last two minutes and
        # about the asking; nothing he knows about Bret was used. The writer now writes it from the record.
        self.setup_memory()
        self.begin('I collect antique radios and I never fix any of them.')
        self.call('record_claim', {'subject_id': self.person, 'subject_reference': None, 'predicate': 'collects',
                                   'value': 'antique radios he never fixes', 'kind': 'self_report',
                                   'source_turn_id': self.state.current[0], 'text': None})
        class Roaster(Writer):
            def roast(self, brief, cancel):
                self.briefs = getattr(self, 'briefs', []) + [json.loads(brief)]
                return [{'premise': 'radios he never fixes', 'line': 'You own forty radios and the only thing they receive is dust.'},
                        {'premise': 'his music taste', 'line': 'Your record shelf is a museum nobody asked to tour.'}]
        writer = Roaster()
        brain = self.scripted(lambda s: ToolCall('r', 'roast', {'say_first': 'Oh, gladly.', 'person_id': None}),
                              'You own forty radios and the only thing they receive is dust.')
        session = self.session('evening', brain); session.joke_writer = writer
        result = self.turn(session, 'Rex, I would like you to roast me.')
        from r3x.semantics import grounded_tools
        self.assertIn('roast', {d['name'] for d in grounded_tools(brain.snapshots[0].context)})
        self.assertEqual(result.completed_text, ['Oh, gladly.', 'You own forty radios and the only thing they receive is dust.'])
        brief = writer.briefs[0]
        self.assertEqual(brief['target'], 'Alex')
        self.assertTrue(any('antique radios' in fact for fact in brief['known_about_them']))
        output = json.loads(brain.snapshots[1].continuation[-1]['output'])
        self.assertEqual((output['outcome'], len(output['data']['jabs'])), ('ok', 2))
        told = self.store.rows('SELECT premise,person_id FROM joke_record')            # The jab he said is on record.
        self.assertEqual([(r['premise'], r['person_id']) for r in told], [('radios he never fixes', self.person)])
        # Writers with nothing: he roasts on his own and never mentions them.
        writer.roast = lambda brief, cancel: []
        brain.replies = [lambda s: ToolCall('r2', 'roast', {'say_first': 'Hmm.', 'person_id': None}), 'You alphabetise dust.']
        again = self.turn(session, 'Do better than that.')
        self.assertEqual(again.completed_text, ['Hmm.', 'You alphabetise dust.'])
        self.assertEqual(json.loads(brain.snapshots[-1].continuation[-1]['output'])['reason'], 'RoastWritersCameUpEmpty')

    def test_a_roast_never_reads_out_an_absent_persons_record(self):
        self.setup_memory()
        class Roaster(Writer):
            def roast(self, brief, cancel):
                self.brief = json.loads(brief)
                return [{'premise': 'x', 'line': 'A jab.'}]
        writer = Roaster()
        session = self.session('evening', self.scripted(
            lambda s: ToolCall('r', 'roast', {'say_first': 'Ooh.', 'person_id': 'nobody-with-this-id'}), 'A jab.'))
        session.joke_writer = writer
        self.turn(session, 'Roast my cousin.')
        self.assertEqual((writer.brief['target'], writer.brief['known_about_them']), ('someone new, name unknown', []))

    def test_no_roast_tool_without_writers_or_on_his_own_lines(self):
        from r3x.semantics import grounded_tools
        self.setup_memory()
        brain = self.scripted('Hello.')
        session = self.session('evening', brain)
        self.turn(session, 'Roast me.')
        self.assertNotIn('roast', {d['name'] for d in grounded_tools(brain.snapshots[0].context)})
        self.assertNotIn('roast', {d['name'] for d in grounded_tools({'roast_available': True, 'trigger': 'conversation_lull'})})

    def test_only_human_requests_can_reach_sol(self):
        from r3x.semantics import grounded_tools
        for extra in ({'trigger':'conversation_lull'}, {'trigger':'visual_arrival'}, {'sentry':True}):
            self.assertNotIn('tell_joke', {t['name'] for t in grounded_tools(dict(joke_available=True, **extra))})
        self.setup_memory()
        brain = self.scripted('No.', 'That was a groaner.', ToolCall('b','tell_joke',{'requested':True}))
        session = self.session('evening', brain)
        self.turn(session, 'Very funny.')
        self.assertNotIn('tell_joke', {t['name'] for t in grounded_tools(brain.snapshots[0].context)})
        session.joke_writer = Writer()
        self.turn(session, 'Want to hear a joke?')
        self.assertFalse(session.joke_writer.briefs)
        self.assertIn('tell_joke', {t['name'] for t in grounded_tools(brain.snapshots[1].context)})
        self.turn(session, 'Actually, you go first.')
        self.assertEqual(len(session.joke_writer.briefs), 1)
        self.assertEqual([r['purpose'] for r in self.state.trace.rows if r['event']=='model_request'
                          and r.get('primary_calls')==0], ['requested_joke'])

    def test_a_requested_joke_can_use_an_eligible_callback_from_an_earlier_visit(self):
        self.setup_memory()
        moment = 'The toaster is our union rep'
        with self.store.transaction() as conn:
            jokes.bank(conn, 'yesterday', self.person, jokes.audience_key(self.person), moment, self.clock - 86400)
        session = self.session('evening', self.scripted(ToolCall('j', 'tell_joke', {'requested':True})))
        session.joke_writer = Writer()
        self.turn(session, 'Tell me a joke.')
        self.assertEqual(session.joke_writer.briefs[0]['shared_moments'], [moment])

    def test_the_joke_writer_can_use_a_failed_return_once_without_the_receipt_or_private_details(self):
        from r3x.output import Delivery
        self.setup_memory()
        brain = self.scripted(*(ToolCall(str(i), 'tell_joke', {'requested':True}) for i in range(2)))
        session = self.session('evening', brain)
        session.joke_writer = Writer()
        actions = self.state.actions
        now = self.state.trace.clock()
        actions.begin('r', 'drive_base', 'secret destination', 't', 'a', now, did='back to secret spot', person=self.person)
        actions.drive_observed(dict(status='partial', reason='turn_sensors_disagree', medium='drive_controller',
                                    steps=[dict(action='return_to_start')]))
        actions.finish(Delivery('completed'), now)
        for i in range(5):
            actions.note_own_move('looked around', 'curious', now, 'completed')
        self.assertIsNone(actions.recent_setback('someone-else', now))
        self.turn(session, 'Tell me something genuinely funny.')
        first = session.joke_writer.briefs[0]
        self.assertIn('starting spot', first['shared_moments'][0])
        self.assertNotIn('secret', str(first))
        self.assertNotIn('turn_sensors_disagree', str(first))
        self.turn(session, 'Another one.')
        self.assertNotIn('starting spot', str(session.joke_writer.briefs[-1]))

    def test_another_one_includes_previous_punchline_and_spent_premise(self):
        self.setup_memory()
        brain = self.scripted(*(ToolCall(str(i),'tell_joke',{'requested':True}) for i in range(2)))
        session = self.session('evening', brain)
        session.joke_writer = Writer()
        self.turn(session,'Tell me a joke about lunch.')
        self.turn(session,'Another one.')
        first, second = session.joke_writer.briefs
        self.assertEqual(second['request'],'Another one.')
        self.assertEqual(second['conversation'][-1]['content'],'So the salad was just your alibi for the fries.')
        self.assertEqual(second['avoid']['bits_told_lately'],['his salad alibi'])

    def test_writer_failure_returns_one_rejection_and_no_joke_record(self):
        self.setup_memory()
        from r3x.contracts import ProviderFailure
        class Broken(Writer):
            def joke(self, brief, cancel):
                self.briefs.append(brief)
                raise ProviderFailure('NetworkUnavailable')
        brain = self.scripted(ToolCall('j','tell_joke',{'requested':True}), 'That one got away from me.')
        session = self.session('evening',brain)
        session.joke_writer = Broken()
        result = self.turn(session, 'Tell me a joke.')
        self.assertEqual(result.completed_text,['That one got away from me.'])
        self.assertEqual(len(session.joke_writer.briefs),1)
        self.assertEqual(json.loads(brain.snapshots[-1].continuation[-1]['output'])['reason'],'JokeUnavailable')
        self.assertFalse(self.store.rows('SELECT * FROM joke_record'))

    def test_cancel_discards_late_joke(self):
        self.setup_memory()
        session = self.session('evening', self.scripted(ToolCall('j','tell_joke',{'requested':True})))
        class Late(Writer):
            def joke(self, brief, cancel):
                session.cancel()
                return super().joke(brief,cancel)
        session.joke_writer = Late()
        result = self.turn(session, 'Another one.')
        self.assertFalse(result.completed_text)
        self.assertFalse(self.store.rows('SELECT * FROM joke_record'))

    def test_brief_stops_at_audience_change_and_excludes_receipts(self):
        from r3x.history import TurnHistory
        history = TurnHistory()
        for scope, line in [('private','old secret'), ('guest','other person'), ('private','current topic'),
                            ('private','tell a joke')]:
            history.begin_turn()
            history.turns[-1].audience = scope
            history.append(dict(role='developer',content='unshared'))
            history.append(dict(role='user',content=line))
            history.append(dict(type='function_call_output',output='unshared'))
        brief = json.loads(jokes.joke_brief('tell a joke',history.turns,{}))
        self.assertEqual(brief['conversation'],[dict(role='user',content='current topic')])

    def test_a_moment_comes_back_once_it_is_earlier_tonight_and_rests_when_used(self):
        self.setup_memory()
        moment = 'Alex called himself a beautiful man, unprompted'
        with self.store.transaction() as conn:
            jokes.bank(conn,'evening',self.person,jokes.audience_key(self.person),moment,self.clock)
        brain = self.scripted('And modest.', 'Sure.', ToolCall('r', 'respond_with_intent', {
            'text': 'Says the man who needed no prompting.', 'intent_update': None, 'used_material': moment}), 'Right.')
        session = self.session('evening', brain)
        self.turn(session, 'I am a beautiful man.')
        self.turn(session, 'Anyway.')
        self.assertNotIn('callbacks', brain.snapshots[1].context)                # Still just the talk.
        self.clock += jokes.CALLBACK_AFTER_S + 1
        self.turn(session, 'I look terrible in this photo.')
        self.assertEqual(brain.snapshots[2].context['callbacks']['earlier_tonight'], [moment])
        self.clock += jokes.CALLBACK_GAP_S + 1
        self.turn(session, 'So.')
        self.assertNotIn('callbacks', brain.snapshots[3].context)                # Brought back once a visit.
        row = self.store.rows('SELECT uses,last_used_session FROM callback_moments')[0]
        self.assertEqual((row['uses'], row['last_used_session']), (1, session.session_id))
        ready = lambda days: jokes.callbacks(self.store, 'another-visit', self.person, jokes.audience_key(self.person),
                                             self.clock + days * 86400)
        self.assertEqual(ready(2), {})                                           # Rests a week after use.
        self.assertEqual(ready(8)['last_time'][0]['moment'], moment)
        self.assertEqual(jokes.callbacks(self.store, 'another-visit', None, 'general', self.clock + 8 * 86400), {})

    def test_a_callback_his_writers_wrote_rests_its_moment_and_callbacks_are_paced(self):
        self.setup_memory()
        audience = jokes.audience_key(self.person)
        with self.store.transaction() as conn:
            for text in ('Alex swore off late-night online shopping', 'Alex drove to the wrong airport in June',
                         'Alex burned the toast while explaining cooking', 'Alex lost his keys in his own pocket'):
                self.assertTrue(jokes.bank(conn, 'earlier-visit', self.person, audience, text, self.clock - 86400))
            self.assertFalse(jokes.bank(conn, 'earlier-visit', self.person, audience,
                                        'Alex swore off late-night online shopping again', self.clock))   # Kept already.
        brain = self.scripted(ToolCall('r', 'respond_with_intent', {
            'text':'So the vow lasted until the first sale.', 'intent_update':None,
            'used_material':'Alex swore off late-night online shopping'}))
        session = self.session('evening',brain)
        self.turn(session,'I bought a kayak at two in the morning.')
        used = self.store.rows('SELECT moment FROM callback_moments WHERE uses=1')
        self.assertEqual([r['moment'] for r in used], ['Alex swore off late-night online shopping'])
        self.assertEqual(jokes.callbacks(self.store, session.session_id, self.person, audience, self.clock + 10), {})
        after_gap = jokes.callbacks(self.store, session.session_id, self.person, audience, self.clock + jokes.CALLBACK_GAP_S + 1)
        self.assertEqual(len(after_gap['last_time']), 3)
        with self.store.transaction() as conn:
            for m in after_gap['last_time'][:2]:
                jokes.callback_used(conn, session.session_id, audience, self.person, m['moment'], self.clock)
        self.assertEqual(jokes.callbacks(self.store, session.session_id, self.person, audience, self.clock + 9999), {})  # Three a visit.

    def test_forgetting_a_person_removes_their_running_gags(self):
        self.setup_memory()
        with self.store.transaction() as conn:
            jokes.record(conn, 's', self.person, jokes.audience_key(self.person), 'his salad alibi', 'x', 'landed', self.clock)
        self.assertTrue(jokes.context(self.store, self.person, jokes.audience_key(self.person), self.clock))
        with self.store.transaction() as conn:
            self.store.forget(conn, self.person)
        self.assertEqual(self.store.rows('SELECT * FROM joke_record'), [])

    def test_forgetting_a_person_removes_their_callback_moments(self):
        self.setup_memory()
        with self.store.transaction() as conn:
            jokes.bank(conn, 's', self.person, jokes.audience_key(self.person), 'Alex drove to the wrong airport', self.clock)
        with self.store.transaction() as conn:
            self.store.forget(conn, self.person)
        self.assertEqual(self.store.rows('SELECT * FROM callback_moments'), [])


class WriterServiceTier(unittest.TestCase):
    def test_sol_fast_for_one_joke_only_roast_keeps_configured_model_and_tier(self):
        from r3x.adapters.hosted import OpenAIJokeWriter
        from r3x.contracts import Cancellation, ProviderFailure
        for tier in ('fast','default'):
            writer = OpenAIJokeWriter('test-key','gpt-5.6-terra',tier)
            writer.client = object()
            payloads = []
            def stream(payload, snapshot, cancel, offered=None):
                payloads.append(payload)
                name = payload['tool_choice']['name']
                args = {'items':[]} if name=='write_roast' else {'premise':'cats','text':'One line.'}
                return [ToolCall('call',name,args)]
            writer._stream_response = stream
            writer.roast('{}',Cancellation())
            self.assertEqual(writer.joke('{}',Cancellation())['text'],'One line.')
            roast, joke = payloads
            self.assertEqual((roast['model'],roast.get('service_tier','default')),('gpt-5.6-terra',tier))
            self.assertEqual((joke['model'],joke['service_tier']),('gpt-6.2-sol','fast'))
            self.assertFalse(joke['store'])
            writer._stream_response = lambda *_:[ToolCall('call','write_joke',dict(premise='cat',text=' '))]
            with self.assertRaises(ProviderFailure):
                writer.joke('{}',Cancellation())
