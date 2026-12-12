"""Humor bookkeeping and the writer's room; scripted models and temporary stores only."""
import json
import threading
import time
import unittest

from r3x import jokes
from r3x.contracts import ToolCall
from r3x.jokes import JokeRoom, WRITE_EVERY_S, overlaps
from uuid import uuid4
from r3x.contracts import Capture, Transcript
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from tests.test_memory_core import MemoryFixture, observation


class Clock:
    def __init__(self): self.now = 1000.
    def __call__(self): return self.now


class Trace:
    def __init__(self): self.rows = []
    def emit(self, event, **fields): self.rows.append({'event': event, **fields})


class Writer:
    def __init__(self, items=None, gate=None):
        self.items = items if items is not None else [{'premise': 'his salad alibi',
                                                       'line': 'So the salad was just your alibi for the fries.'}]
        self.gate, self.facts = gate, []
    def write(self, facts, cancel):
        self.facts.append(facts)
        if self.gate: self.gate.wait(5)
        return [dict(i) for i in self.items]


def wait_for(room):
    for _ in range(200):
        if room.thread is None or not room.thread.is_alive(): return
        time.sleep(.005)


class JokeRoomRules(unittest.TestCase):
    def test_material_is_paced_fresh_for_its_audience_and_used_once(self):
        clock, trace = Clock(), Trace()
        room = JokeRoom(Writer(), trace, clock)
        self.assertTrue(room.ask('{}', 'person:bret', 1)); wait_for(room)
        self.assertFalse(room.ask('{}', 'person:bret', 2))               # Not again this soon.
        self.assertEqual(room.offer('person:bret', 2)[0]['premise'], 'his salad alibi')
        self.assertIsNone(room.offer('general', 2))                       # Written for someone else.
        self.assertTrue(room.offer('person:bret', 4))                     # A command or two in between: still on offer.
        self.assertIsNone(room.offer('person:bret', 5))                   # Three turns later: stale.
        self.assertEqual(room.about(2), (None, True))                     # A person has spoken since it was written.
        self.assertEqual(room.used('Ha. So the salad was just your alibi for the fries, Bret.')['premise'],
                         'his salad alibi')
        self.assertIsNone(room.offer('person:bret', 2))                   # Used up.
        clock.now += WRITE_EVERY_S + 1
        self.assertTrue(room.ask('{}', 'person:bret', 3))

    def test_one_piece_of_a_batch_is_said_and_the_rest_goes_with_it(self):
        # Owner, December 6 (run 9e1af4dc): after one chair joke, the next reply was another line about the
        # chair while he asked why Rex had turned away from him.
        room = JokeRoom(Writer([{'premise': 'the chair plot', 'line': 'A chair does not just appear.'},
                                {'premise': 'his invisible decor', 'line': 'Your decor is in witness protection.'}]),
                        Trace(), Clock())
        room.ask('{}', 'person:bret', 1); wait_for(room)
        self.assertEqual(len(room.offer('person:bret', 2)), 2)
        self.assertEqual(room.used('Sure, a chair does not just appear.')['premise'], 'the chair plot')
        self.assertIsNone(room.offer('person:bret', 2))

    def test_a_failed_writer_never_reaches_the_conversation(self):
        class Broken:
            def write(self, facts, cancel): raise RuntimeError('boom')
        trace = Trace()
        room = JokeRoom(Broken(), trace, Clock())
        room.ask('{}', 'general', 1); wait_for(room)
        self.assertIsNone(room.offer('general', 1))
        self.assertEqual(trace.rows[-1]['event'], 'joke_writer_failed')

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

    def test_a_used_bit_is_recorded_and_a_landed_one_becomes_a_running_gag(self):
        self.setup_memory()
        room = JokeRoom(Writer(), self.state.trace, self.state.trace.clock)
        brain = self.scripted('Bold order.', 'So the salad was just your alibi for the fries.',
                              ToolCall('n', 'note_bit', {'premise': 'his salad alibi', 'reaction': 'landed',
                                                         'text': 'I will be bringing that up again.'}))
        session = self.session('evening', brain); session.joke_room = room
        self.turn(session, 'I ordered a salad.')
        wait_for(room)
        self.turn(session, 'Then I ate everybody else\'s fries.')
        self.assertEqual(brain.snapshots[1].context['joke_material'][0]['premise'], 'his salad alibi')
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
        room = JokeRoom(writer, self.state.trace, self.state.trace.clock)
        brain = self.scripted(lambda s: ToolCall('r', 'roast', {'say_first': 'Oh, gladly.', 'person_id': None}),
                              'You own forty radios and the only thing they receive is dust.')
        session = self.session('evening', brain); session.joke_room = room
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
        session.joke_room = JokeRoom(writer, self.state.trace, self.state.trace.clock)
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

    def test_a_reply_never_waits_for_the_writer(self):
        self.setup_memory()
        gate = threading.Event()
        room = JokeRoom(Writer(gate=gate), self.state.trace, self.state.trace.clock)
        session = self.session('evening', self.scripted('Bold order.', 'Sure.')); session.joke_room = room
        self.turn(session, 'I ordered a salad.')
        started = time.monotonic()
        result = self.turn(session, 'With extra croutons.')                   # The writer is still busy.
        self.assertLess(time.monotonic() - started, 2.)
        self.assertEqual(result.completed_text, ['Sure.'])
        gate.set(); wait_for(room)

    def test_material_the_reply_names_is_recorded_without_matching_words(self):
        # October 17 review: 44 batches were written since October 15 and one use was detected,
        # by word overlap alone. The reply now says which piece it used.
        self.setup_memory()
        room = JokeRoom(Writer(), self.state.trace, self.state.trace.clock)
        brain = self.scripted('Bold order.', ToolCall('r', 'respond_with_intent', {
            'text': 'Nothing in common with the written line, Alex.', 'intent_update': None,
            'used_material': 'his salad alibi'}))
        session = self.session('evening', brain); session.joke_room = room
        self.turn(session, 'I ordered a salad.')
        wait_for(room)
        self.turn(session, "Then I ate everybody else's fries.")
        told = self.store.rows("SELECT premise,reaction FROM joke_record")
        self.assertEqual([(r['premise'], r['reaction']) for r in told], [('his salad alibi', 'told')])
        self.assertIsNone(room.offer(jokes.audience_key(self.person), session.human_turns))   # Spent.

    def test_material_written_beside_a_turn_that_went_wrong_is_dropped(self):
        # October 17 review: the writer wrote about Rex's own refused moves and corrections.
        self.setup_memory()
        gate = threading.Event()
        room = JokeRoom(Writer(gate=gate), self.state.trace, self.state.trace.clock)
        brain = self.scripted(lambda s: (time.sleep(.05), ToolCall('x', 'retract_claim', {'claim_id': 'no-such-claim', 'text': None,
                                                                         'source_turn_id': s.context['source_turn_id']}))[1],
                              'My mistake.')
        session = self.session('evening', brain); session.joke_room = room
        gate.set()
        result = self.turn(session, 'Forget what I said about the salad.')
        self.assertEqual(result.completed_text, ['My mistake.'])
        self.assertIsNone(room.offer(jokes.audience_key(self.person), session.human_turns))   # Dropped.

    def test_the_writer_starts_on_their_newest_words_before_rex_has_answered(self):
        # November 28: asked after the reply had played, its material was a turn behind (12% of 354 batches used).
        self.setup_memory()
        gate = threading.Event()
        writer = Writer(gate=gate)
        room = JokeRoom(writer, self.state.trace, self.state.trace.clock)
        asked = []
        brain = self.scripted(lambda s: asked.append(list(writer.facts)) or 'Bold order.')
        session = self.session('evening', brain); session.joke_room = room
        self.turn(session, 'I ordered a salad.')
        self.assertEqual(len(asked[0]), 1)                       # Already asked when the reply model was called.
        facts = json.loads(asked[0][0])
        self.assertEqual(facts['they_just_said'], 'I ordered a salad.')
        self.assertNotIn('Bold order.', json.dumps(facts))       # Rex's answer is not something it waited for.
        gate.set(); wait_for(room)
        self.assertEqual(room.offer(jokes.audience_key(self.person), session.human_turns)[0]['premise'], 'his salad alibi')
        self.assertIn('never write the obvious first comeback', jokes.WRITER_INSTRUCTIONS)

    def noting(self, **notes):
        class Noting(Writer):
            def write(inner, facts, cancel):
                inner.facts.append(facts)
                return {'items': [dict(i) for i in inner.items], **notes}
        return Noting()

    def test_the_writers_note_makes_a_landed_line_a_running_gag_and_keeps_the_moment(self):
        # December 4: the reply model noted a landed bit once in 513 lines, so nothing ever came back.
        self.setup_memory()
        writer = self.noting(last_line={'reaction': 'landed', 'premise': 'his salad alibi'},
                             moment='Alex ordered a salad and ate everyone else\'s fries')
        writer.items = []
        room = JokeRoom(writer, self.state.trace, self.state.trace.clock)
        brain = self.scripted('So the salad was your alibi.', 'Careful, laughing encourages me.', 'Noted.')
        session = self.session('evening', brain); session.joke_room = room
        self.turn(session, 'I ordered a salad, then ate the fries.')
        wait_for(room)
        self.assertEqual(self.store.rows('SELECT * FROM joke_record'), [])      # No line of his to judge yet.
        self.clock += 60; room.calls.clear()
        self.turn(session, 'Ha! Okay, that was good.')
        wait_for(room)
        self.assertEqual(json.loads(writer.facts[1])['rex_last_line'], 'So the salad was your alibi.')
        self.turn(session, 'Anyway.')
        kept = self.store.rows('SELECT premise,line,reaction,person_id FROM joke_record')
        self.assertEqual([(r['premise'], r['line'], r['reaction'], r['person_id']) for r in kept],
                         [('his salad alibi', 'So the salad was your alibi.', 'landed', self.person)])
        self.assertEqual([r['moment'] for r in self.store.rows('SELECT moment FROM callback_moments')],
                         ["Alex ordered a salad and ate everyone else's fries"])      # Kept once, not once a turn.
        later = self.scripted('Hello again.')
        self.clock += 86400
        self.turn(self.session('next-day', later), 'Morning, Rex.')
        self.assertEqual(later.snapshots[0].context['humor']['running_gags'], ['his salad alibi'])
        self.assertEqual([m['moment'] for m in later.snapshots[0].context['callbacks']['last_time']],
                         ["Alex ordered a salad and ate everyone else's fries"])

    def test_a_moment_comes_back_once_it_is_earlier_tonight_and_rests_when_used(self):
        self.setup_memory()
        moment = 'Alex called himself a beautiful man, unprompted'
        room = JokeRoom(self.noting(moment=moment), self.state.trace, self.state.trace.clock)
        room.writer.items = []
        brain = self.scripted('And modest.', 'Sure.', ToolCall('r', 'respond_with_intent', {
            'text': 'Says the man who needed no prompting.', 'intent_update': None, 'used_material': moment}), 'Right.')
        session = self.session('evening', brain); session.joke_room = room
        self.turn(session, 'I am a beautiful man.')
        wait_for(room)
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
        piece = {'premise': 'the shopping vow', 'line': 'So the vow lasted until the first sale.',
                 'callback_to': 'Alex swore off late-night online shopping'}
        room = JokeRoom(Writer(items=[piece]), self.state.trace, self.state.trace.clock)
        brain = self.scripted('Of course you did.', 'So the vow lasted until the first sale.')
        session = self.session('evening', brain); session.joke_room = room
        self.turn(session, 'I bought a kayak at two in the morning.')
        wait_for(room)
        self.assertEqual(len(json.loads(room.writer.facts[0])['callbacks']['last_time']), 3)   # The writer sees the bank.
        self.turn(session, 'It was on sale.')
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


if __name__ == '__main__':
    unittest.main()


class WriterSummary(unittest.TestCase):
    def test_the_writer_gets_the_hour_what_is_around_and_what_is_known_about_them(self):
        # October 14 (e1f8b2c6): from the conversation alone it wrote "Brett checking in".
        picture = {'local_time': 'Wednesday evening, 6:24 PM, October 14', 'pet': {'seen': 'just now', 'in_view': True},
                   'things_seen': [{'thing': 'pet', 'seen': 'just now', 'where': 'left'}], 'people_here': [{'name': 'Bret'}]}
        facts = json.loads(jokes.summary([{'role': 'user', 'content': 'Hi.'}], picture, [], {},
                                         ['likes: astrophotography']))
        self.assertEqual(facts['local_time'], picture['local_time'])
        self.assertEqual(facts['known_about_them'], ['likes: astrophotography'])
        self.assertTrue(facts['around_them']['pet']['in_view'])
        self.assertIn('never compliments', jokes.WRITER_INSTRUCTIONS)

    def test_the_writers_answer_keeps_material_and_only_notes_that_say_something(self):
        answer = jokes.writer_result({'items': [{'premise': 'p', 'line': 'l', 'callback_to': ''},
                                                {'premise': 'q', 'line': 'm', 'callback_to': ' the  kayak '}],
                                      'last_line': 'unclear', 'last_line_premise': '', 'moment': ''})
        self.assertEqual(answer, {'items': [{'premise': 'p', 'line': 'l'}, {'premise': 'q', 'line': 'm', 'callback_to': 'the kayak'}],
                                  'last_line': None, 'moment': None})
        self.assertEqual(jokes.writer_result({'items': [], 'last_line': 'landed', 'last_line_premise': 'the kayak',
                                              'moment': 'x y z'})['last_line'], {'reaction': 'landed', 'premise': 'the kayak'})

    def test_his_writers_lines_ride_last_on_the_request_as_a_reply_or_as_his_own_topper(self):
        from r3x.adapters.hosted import OpenAIBrain
        brain = OpenAIBrain('k')
        material = [{'premise': 'the kayak', 'line': 'Two in the morning is when the kayaks find you.'}]
        reply = brain._humor_notes({'joke_material': material, 'joke_material_for': {
            'their_words': 'I bought a kayak.', 'they_have_spoken_since': True}})
        beat = brain._humor_notes({'joke_material': material, 'joke_material_for': {
            'their_words': 'I bought a kayak.', 'they_have_spoken_since': False}})
        for note in (reply, beat):
            self.assertIn('Two in the morning is when the kayaks find you.', note)
            self.assertIn('I bought a kayak.', note)
        self.assertIn('still on that subject', reply)
        self.assertIn('topper', beat)
        # December 12: their new words sit beside the earlier ones, so a new subject is answered as one.
        moved_on = brain._humor_notes({'joke_material': material, 'joke_material_for': {
            'their_words': 'I bought a kayak.', 'they_have_spoken_since': True,
            'their_words_now': 'Lately I have been getting into radios.'}})
        self.assertIn('They have now said "Lately I have been getting into radios."', moved_on)
        self.assertNotIn('They have now said', reply + beat)
        self.assertEqual(brain._humor_notes({}), '')
        self.assertIn('rhymes', brain._humor_notes({'callbacks': {'earlier_tonight': ['x']}}))
        self.assertIn('Not again', brain._humor_notes({'humor': {'spent_shapes': jokes.spent_shapes(
            [{'role': 'assistant', 'content': 'My steering instincts remain a menace.'}])}}))


class WriterServiceTier(unittest.TestCase):
    """December 11: an asked roast, which the reply waits for, goes in the reply's tier; background material stays Standard."""

    def sent(self, tier):
        from r3x.adapters.hosted import OpenAIJokeWriter
        from r3x.contracts import Cancellation
        writer, payloads = OpenAIJokeWriter('test-key', 'gpt-5.6-terra', tier), []
        writer.client = object()   # Started; nothing reaches the network.
        def stream(payload, snapshot, cancel, offered=None):
            payloads.append(payload)
            name = payload['tool_choice']['name']
            arguments = ({'items': [{'premise': 'p', 'line': 'l'}]} if name == 'write_roast' else
                         {'items': [], 'last_line': 'unclear', 'last_line_premise': '', 'moment': ''})
            return [ToolCall('call', name, arguments)]
        writer._stream_response = stream
        writer.roast('{}', Cancellation()); writer.write('{}', Cancellation())
        return {p['tool_choice']['name']: p.get('service_tier') for p in payloads}

    def test_fast_reply_tier_speeds_the_roast_only(self):
        self.assertEqual(self.sent('fast'), {'write_roast': 'fast', 'write_material': None})

    def test_standard_reply_tier_sends_no_tier(self):
        self.assertEqual(self.sent('default'), {'write_roast': None, 'write_material': None})
