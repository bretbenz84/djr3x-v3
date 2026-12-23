"""Private dreams through the real shutdown review, conversation owner and delivery record."""
import json
from types import SimpleNamespace
from unittest.mock import patch

from r3x import dreams, reflection
from r3x.conversation_memory import record
from tests.directors import plan_first
from tests import test_agency_plan as plans, test_memory_core as memory
from tests.test_curiosity import say
from tests import test_claude_replies as wire
from tests.test_proactive import event, face
from tests.test_pet_arrival import dog
from tests.test_rex_tastes import TasteFixture, no_change

STORY = 'I dreamed my turntables had roller skates. I had to chase the bass down the hall!'


def proposal(facts):
    return {**no_change(facts), 'dream': [{
        'inspiration': facts['experiences'][0]['id'], 'detail': 'roller skates', 'reminder': 'pet',
        'scene': 'The dog lends my turntables roller skates. The bass escapes down the hall.'}]}


def another(facts):
    result = proposal(facts)
    result['dream'][0].update(detail='singing toaster', scene='A singing toaster runs the cantina.')
    return result


class DreamTests(TasteFixture):
    def setUp(self):
        super().setUp()
        self.person = self.enroll('Sam')
        self.source = self.exchange(self.person, 'The dog knocked over the record player.')

    def rows(self):
        return self.store.rows('SELECT * FROM rex_dreams')

    def make(self, early=True, scary=False):
        with patch('r3x.dreams.random.random', return_value=0 if scary else .8), \
                patch('r3x.dreams.random.randrange', return_value=0 if early else 1):
            result = self.reflect(proposal)
        self.assertEqual(result.get('dream'), 'saved', result)
        self.assertEqual(len(self.reflector.calls), 1)
        self.assertEqual(self.rows()[0]['inspiration'], self.source)
        self.state.dreams.boundary(waking=False)

    def wake(self, after=dreams.SLEEP):
        self.store.close()
        self.store.start()
        self.wall += after
        self.state = plan_first(memory.CoreState(self.store, memory.SpeakerTracker(memory.NS), self.trace))
        self.state.wall_clock = lambda: self.wall
        self.state.dreams.boundary(waking=True)

    def hello(self, text, audience=None):
        self.start(say(text))
        at = self.trace.at
        person = audience or self.person
        self.state.present.saw_faces([face(at, person)], at)
        result = self.session.process_opportunity(event(person, at), self.session.revision, lambda: True)
        self.assertEqual(result.status, 'completed', self.trace.rows[-4:])
        return self.brain.snapshots[0].context

    def test_dream_question_without_a_story_still_reaches_both_providers(self):
        self.start(say('Sometimes! Nothing I can remember from last night.'))
        self.hear('Did you have any dreams last night?')
        self.assertEqual(len(self.brain.snapshots), 1)
        view = self.brain.snapshots[0].context
        self.assertNotIn('private_dream', view)
        self.assertNotIn('dreams_recalled', view)
        for brain in (wire.OpenAIBrain('key'), wire.ClaudeBrain('key')):
            payload = wire.PromptCopyTests().payload(brain, view)
            self.assertIn('You sometimes dream', payload)
            self.assertIn('Never invent one', payload)
        self.assertFalse(self.rows())

    def test_hello_spends_one_story_only_on_completed_audio_and_recall_is_on_request(self):
        self.make()
        self.wake()
        context = self.hello(STORY)
        self.assertIn('private_dream', context)
        self.assertEqual(len(self.brain.snapshots), 1)
        row = self.rows()[0]
        self.assertIsNotNone(row['shared_turn'])
        self.assertEqual(self.store.rows('SELECT heard_text FROM conversation_exchanges WHERE id=?',
                                         (row['shared_turn'],))[0]['heard_text'], STORY)
        self.assertFalse(self.store.claims())
        self.wake(20)
        self.assertIsNone(self.state.dreams.waiting)
        self.start(say('Hello.'), say('That was a wild dream.'))
        self.hear('Good morning.')
        self.assertNotIn('private_dream', self.brain.snapshots[0].context)
        self.assertNotIn('dreams_recalled', self.brain.snapshots[0].context)
        self.hear('What was the dream you told me about?')
        view = self.brain.snapshots[-1].context
        self.assertEqual(view['dreams_recalled']['shared'][0]['heard_text'], STORY)
        self.assertNotIn('private_dream', view)
        self.assertEqual(self.rows()[0], row)
        self.assertTrue(all('dream' not in x['rex_said'] for x in
                            reflection.batch(self.store, self.person, self.wall)['exchanges']))


    def test_a_shared_story_drops_out_of_automatic_history_when_the_audience_changes(self):
        from r3x.conversation_memory import context, recall
        self.make()
        self.wake()
        hello = self.hello(STORY)
        self.assertIn('roller skates', str(self.session.history_messages()))
        self.assertNotIn('roller skates', str(context(self.store, hello, 'later', self.wall)))
        self.assertIn('roller skates', str(recall(self.store, self.person, 'later', query='skates', now=self.wall)))
        other = self.enroll('Lee', memory.B)
        self.brain.lines.append(say('Good morning.'))
        self.trace.at += 20
        self.state.present.saw_faces([face(self.trace.at, other)], self.trace.at)
        self.session.process_opportunity(event(other, self.trace.at), self.session.revision, lambda: True)
        self.assertEqual(len(self.brain.snapshots), 2)
        self.assertNotIn('roller skates', str(self.brain.snapshots[1].messages))
        self.assertNotIn('private_dream', self.brain.snapshots[1].context)

    def test_short_reboots_and_time_awake_do_not_qualify_but_ready_story_survives(self):
        self.make(scary=True)
        self.wake(15)
        self.wall += dreams.SLEEP * 2
        self.assertNotIn('private_dream', self.hello('Morning.'))
        self.state.dreams.boundary(waking=False)
        self.wake(15)
        self.assertIsNone(self.state.dreams.waiting)
        self.state.dreams.boundary(waking=False)
        self.wake()
        self.assertEqual(self.rows()[0]['feeling'], 'nightmare')
        self.assertTrue(self.state.dreams.waiting)
        self.wake(20)
        self.start(say('I had a nightmare about roller skates. Can you sit with me?'))
        self.hear('Did you dream last night?')
        self.assertIn('reassurance', self.brain.snapshots[0].context['private_dream']['meaning'])
        self.assertIsNotNone(self.rows()[0]['shared_at'])

    def test_a_pass_leaves_it_until_the_next_dream_and_an_unused_story_expires(self):
        self.make()
        self.wake()
        self.assertIn('private_dream', self.hello('I had a dream.'))
        self.assertIsNone(self.rows()[0]['shared_turn'])
        self.tomorrow()
        newer = self.exchange(self.person, 'I fixed the turntable.')
        self.assertEqual(self.reflect(another)['dream'], 'saved')
        self.assertEqual([r['inspiration'] for r in self.rows()], [newer])   # The newest night's dream.
        self.wake(dreams.EXPIRES)
        self.assertFalse(self.rows())

    def test_wrong_person_company_and_forgetting(self):
        self.make()
        self.wake()
        other = self.enroll('Lee', memory.B)
        self.assertNotIn('private_dream', self.hello('Hi Lee.', other))
        self.assertNotIn('private_dream', self.hello('You two are here.'))
        self.assertIsNone(self.rows()[0]['shared_at'])
        with self.store.transaction() as conn:
            self.store.forget(conn, self.person)
        self.assertFalse(self.rows())

    def test_every_daily_review_dreams_even_the_day_after_one_was_told(self):
        self.make()
        self.wake()
        self.hello(STORY)
        self.assertIsNotNone(self.rows()[0]['shared_at'])
        self.tomorrow()
        self.exchange(self.person, 'I fixed the turntable.')
        self.assertEqual(self.reflect(another)['dream'], 'saved')
        self.assertEqual(len(self.rows()), 2)

    def test_only_an_exchange_can_be_cited_and_a_refusal_says_why(self):
        def lived(facts):
            result = proposal(facts)
            result['dream'][0]['inspiration'] = 'lived:1'
            return result
        result = self.reflect(lived)
        self.assertEqual((result['dream'], result['dream_reason']), ('rejected', 'source_not_an_exchange'))
        cite = reflection.schema_for(json.dumps(self.reflector.calls[0]))['properties']['dream']['items']['properties']
        self.assertEqual(cite['inspiration']['enum'], [self.source])

    def test_a_phrase_that_rewords_the_scene_joins_it(self):
        def reworded(facts):
            result = proposal(facts)
            result['dream'][0]['detail'] = 'The moon clicks into a pink ring.'
            return result
        self.assertEqual(self.reflect(reworded)['dream'], 'saved')
        self.assertTrue(self.rows()[0]['scene'].endswith('The moon clicks into a pink ring.'))

    def test_punctuation_in_the_phrase_does_not_lose_a_dream(self):
        def hyphen(facts):
            result = proposal(facts)
            result['dream'][0]['detail'] = 'Roller-skates.'
            return result
        self.assertEqual(self.reflect(hyphen)['dream'], 'saved')

    def test_a_dream_does_not_take_shape_during_provider_startup_or_on_a_crash(self):
        self.make()
        self.wall += dreams.SLEEP + 10
        self.state.dreams.boundary(waking=True, woke_at=self.wall-15)
        self.assertIsNone(self.state.dreams.waiting)
        self.wake(after=dreams.SLEEP + 1)  # No successful shutdown to establish time off.
        self.assertIsNone(self.state.dreams.waiting)
        self.state.dreams.boundary(waking=False)
        self.wake()
        self.assertTrue(self.state.dreams.waiting)

    def test_wrong_inspiration_cannot_save_and_old_schema_stays_small(self):
        def bogus(facts):
            result = proposal(facts)
            result['dream'][0]['inspiration'] = 'not-in-review'
            return result
        with patch('r3x.dreams.random.random', return_value=0):
            self.assertEqual(self.reflect(bogus)['dream'], 'rejected')
        self.assertFalse(self.rows())
        self.assertIn('dream', reflection.schema_for(json.dumps(self.reflector.calls[0]))['required'])
        self.assertNotIn('dream', reflection.schema_for('{}')['properties'])

    def test_dream_yields_to_the_existing_budget(self):
        model = 'gpt-5.6-terra'
        planned = reflection.plan(self.store, self.wall, model, 2.5)
        budget = reflection.estimate(model, planned['payload'])
        with patch('r3x.dreams.random.random', return_value=0):
            self.reflect(proposal, monthly=budget)
        self.assertEqual(len(self.reflector.calls), 1)
        self.assertNotIn('dream_request', self.reflector.calls[0])
        self.assertFalse(self.rows())

    def test_cancelled_audio_text_visual_actions_and_unrelated_dreams_leave_it_waiting(self):
        self.make()
        self.wake()
        pending = self.state.dreams.waiting
        view = {'people': self.store.people(), 'faces': [face(100, self.person)], 'trigger': 'visual_arrival'}
        for medium, status, text in [('audio', 'interrupted', STORY), ('text', 'completed', STORY),
                                     ('none', 'completed', ''), ('audio', 'completed', 'I dreamed of frogs.')]:
            receipt = record(self.store, medium + status, 'session', view, None, None,
                             SimpleNamespace(medium=medium, status=status, completed_text=[text]),
                             self.wall, dream_id=pending)
            self.assertFalse(receipt.get('dream_shared'))
            self.assertIsNone(self.rows()[0]['shared_at'])
        self.wake(30)
        self.assertEqual(self.state.dreams.waiting, pending)

    def test_provider_requests_carry_the_optional_scene_only_when_selected(self):
        from r3x.adapters.hosted import OpenAIReflector
        from r3x.adapters.claude import ClaudeReflector
        from r3x.contracts import Cancellation, ToolCall
        self.make()
        facts = self.reflector.calls[0]
        expected = proposal(facts)
        openai, payloads = OpenAIReflector('test-key', 'gpt-5.6-terra'), []
        openai.client = object()
        def capture(payload, snapshot, cancel, offered=None):
            payloads.append(payload)
            return [ToolCall('call', 'propose_changes', expected)]
        openai._stream_response = capture
        claude = ClaudeReflector('fixture')
        claude.client = wire.Client(wire.stream(('text', json.dumps(expected))))
        for adapter in (openai, claude):
            self.assertEqual(adapter.reflect(json.dumps(facts), Cancellation()), expected)
        for schema in (payloads[0]['tools'][0]['parameters'], wire.sent(claude)['output_config']['format']['schema']):
            self.assertIn('dream', schema['required'])
            self.assertIn('inspiration', schema['properties']['dream']['items']['required'])
        self.wake()
        view = self.hello(STORY)
        for brain in (wire.OpenAIBrain('key'), wire.ClaudeBrain('key')):
            payload = wire.PromptCopyTests().payload(brain, view)
            self.assertIn('roller skates', payload)
            self.assertIn('detail verbatim', payload)
            self.assertNotIn('detail verbatim', wire.PromptCopyTests().payload(brain, {'source_turn_id': 'turn'}))

    def test_a_pass_waits_for_next_visit_even_when_another_early_opening_occurs(self):
        self.make()
        self.wake()
        self.assertIn('private_dream', self.hello('Morning.'))
        self.assertTrue(self.state.dreams.offered)
        self.assertIsNone(self.state.dreams.offer(self.person, self.brain.snapshots[0].context))
        self.assertIsNone(self.rows()[0]['shared_at'])
        self.wake(45)
        self.assertIn('private_dream', self.hello(STORY))
        self.assertIsNotNone(self.rows()[0]['shared_at'])

    setup_owner = plans.PlanTests.setup_owner
    tick = plans.PlanTests.tick
    visible = plans.GoalTests.visible

    def test_quiet_lull_needs_no_camera_object_but_spares_a_followup_or_public_beat(self):
        self.make(early=False)
        self.wake()
        view = self.hello('Good morning.')
        self.assertNotIn('private_dream', view)
        view['trigger'] = 'reconsideration'
        step = {**plans.draft()['steps'][0], 'scope': 'audience'}
        def offer(**overrides):
            self.state.present.saw_faces([face(self.trace.at, self.person)], self.trace.at)
            return self.state.dreams.offer(self.person, view, step={**step, **overrides})
        self.assertIsNone(offer())
        self.trace.at += 125
        self.assertIsNone(offer(follows_previous=True))
        self.assertIsNone(offer(scope='general'))
        self.assertIsNone(offer(unanswered_lines=1))
        self.assertTrue(offer())
        self.assertIn('came back', view['private_dream']['meaning'])
        self.assertIsNone(offer())

    def test_a_reminder_at_a_private_lull_uses_the_already_scheduled_turn(self):
        self.make(early=False)
        self.wake()
        self.setup_owner()
        self.visible(self.person, 'sam', 100)
        self.planner.choose = lambda facts, cancel: {**plans.draft(), 'scope': 'audience'}
        self.executor.choose = lambda snapshot, cancel: iter([say(STORY if snapshot.context.get('private_dream')
                                                                  else 'Good morning.')])
        self.tick(100)
        self.assertNotIn('private_dream', self.executor.snapshots[0].context)
        self.state.agency.human_spoke(self.person, self.trace.at)
        self.state.objects = SimpleNamespace(snapshot=lambda: [
            {**dog(self.trace.at), 'samples': 4, 'score': .9}])
        self.visible(self.person, 'sam', self.trace.at + 9)
        self.tick(self.trace.at + 9)
        self.assertEqual(len(self.planner.requests), 1)
        self.assertEqual(len(self.executor.snapshots), 2)
        view = self.executor.snapshots[1].context
        self.assertIn('glimpse', view['private_dream']['meaning'])
        self.assertIsNotNone(self.rows()[0]['shared_at'])
