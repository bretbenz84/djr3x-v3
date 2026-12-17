"""Real state, planner and output paths, synthetic local days and detector samples."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from r3x import household
from r3x.contracts import ToolCall
from r3x.places import Places
from r3x.speakers import SpeakerTracker
from r3x.state import CoreState
from tests.test_memory_core import MemoryFixture, NS
from tests import test_agency_plan as plans, test_jokes as humor
from tests.test_voice_core import Trace


def wall(day, hour=9):
    return (datetime(2026, 4, 2, hour) + timedelta(days=day)).timestamp()


def row(label, at, **extra):
    return dict({'label': label, 'target_id': 'object-' + label, 'score': .9, 'samples': 5,
                 'box': [.2, .3, .3, .4], 'at': at}, **extra)


class HouseholdTests(MemoryFixture):
    setup_owner = plans.PlanTests.setup_owner
    tick = plans.PlanTests.tick

    def setUp(self):
        super().setUp()
        with self.store.transaction() as conn:
            conn.execute("INSERT INTO buildings(id,name,created_at) VALUES('home','Home',0)")
            for room in ('kitchen', 'study'):
                conn.execute("INSERT INTO places(id,name,created_at,building_id) VALUES(?,?,0,'home')", (room, room))
        self.now = 100.
        self.restart()

    def restart(self):
        self.store.close()
        self.store.start()
        self.state = CoreState(self.store, SpeakerTracker(NS), Trace())
        self.state.wall_clock = lambda: self.wall
        self.state.places = SimpleNamespace(household_area=lambda now: ('home', self.room),
                                           context=lambda: {'status': 'recognized'})
        self.state.objects = SimpleNamespace(snapshot=lambda: tuple(self.rows))
        self.habits = self.state.household

    def visit(self, day, *labels, room='study', hour=9, faces=1, frames=8, moving=False, **extra):
        self.wall = wall(day, hour)
        self.room = room
        self.now += 15
        for i in range(frames):
            self.now += 1.5
            self.rows = [row('chair', self.now)]
            for label in labels:
                name = ('dog' if i%2 else 'cat') if label == 'animal' else label
                self.rows.append(row(name, self.now, **extra))
            self.state.trace.at = self.now
            self.state.observe_household(self.rows, self.now, faces, moving)
            self.state.present.saw_things(self.rows, self.now, routine=self.habits.background)

    def suggest(self, avoid=()):
        return self.habits.suggestion(self.now, self.wall, set(avoid))

    def test_one_day_votes_once_only_fresh_stable_observations_survive_restart(self):
        rev = self.store.revision
        self.visit(0, 'animal', frames=200)
        for _ in range(100):
            self.state.observe_household(self.rows, self.now, 1)
        self.restart()
        self.visit(0, 'animal')
        self.assertEqual(len(self.store.rows("SELECT * FROM household_days WHERE room_id='study'")), 1)
        self.assertNotIn('pet', self.habits.background)
        for day in (1, 2, 3):
            self.visit(day, 'animal')
        self.restart()
        self.visit(4, 'animal')
        self.assertIn('pet', self.habits.background)
        self.assertEqual(self.store.revision, rev)
        self.assertEqual(self.store.claims(), [])
        self.assertEqual(self.store.people(), [])
        self.assertNotIn('object-', str(self.store.rows('SELECT * FROM household_days')))
        self.assertFalse(self.suggest())

    def test_unreliable_or_stale_observations_never_establish_a_pattern(self):
        self.visit(0, 'suitcase', moving=True)
        self.state.frozen = True
        self.visit(1, 'suitcase')
        self.state.frozen = False
        self.state.objects.scene = SimpleNamespace(frame_allowed=lambda at: False)
        self.visit(2, 'suitcase')
        self.state.objects.scene = None
        self.visit(3, 'suitcase', frames=4)
        for _ in range(100):
            self.state.observe_household(self.rows, self.now + 9, 1)
        self.assertFalse(self.store.rows('SELECT * FROM household_days'))
        for day in range(4, 10):
            self.visit(day, 'suitcase', score=.35)
            self.visit(day, 'dog', recently_seen=True)
            self.visit(day, 'book', label_samples=1)
        self.assertEqual(self.habits.background, {'chair'})
        self.assertFalse(self.suggest())

    def test_routine_in_one_room_is_interesting_elsewhere_after_days_of_coverage(self):
        for day in range(5):
            self.visit(day, 'suitcase', room='study')
            self.visit(day, room='kitchen')
        self.visit(5, 'suitcase')
        self.assertIn('suitcase', self.habits.background)
        self.assertIsNone(self.suggest())
        self.visit(5, 'suitcase', room=None)
        self.assertIsNone(self.suggest())
        self.visit(5, 'suitcase', room='kitchen')
        self.assertNotIn('suitcase', self.habits.background)
        self.assertIsNone(self.suggest(['suitcase']))
        self.assertIn('familiar elsewhere', self.suggest()['pattern'])
        self.assertIsNone(self.suggest())
        self.restart()
        self.visit(5, 'suitcase', room='kitchen')
        self.assertIsNone(self.suggest())
        self.assertNotIn('suitcase', self.habits.normal)
        self.assertIn('suitcase', self.habits.background)
        with self.store.transaction() as conn:
            conn.execute("DELETE FROM places WHERE id='kitchen'")
        self.assertFalse(self.store.rows("SELECT * FROM household_days WHERE room_id='kitchen'"))

    def test_gap_means_observed_days_not_calendar_days_and_never_claims_absence(self):
        for day in range(5):
            self.visit(day, 'book')
        self.visit(15, 'book')
        self.assertFalse(self.suggest())
        for day in range(16, 20):
            self.visit(day)
            self.assertFalse(self.suggest())
        self.visit(20, 'book')
        self.assertIn('gap', self.suggest()['pattern'])
        self.visit(55, 'book')
        self.assertNotIn('book', self.habits.background)
        self.assertFalse(self.suggest())
        self.assertEqual(len(self.store.rows('SELECT * FROM household_days')), 2)

    def test_time_and_company_are_separate_weak_reasons_for_quiet(self):
        for day in range(3):
            self.visit(day, 'cup', hour=8, faces=0)
            self.visit(day, 'vase', hour=15, faces=2)
        for day in range(3, 9):
            self.visit(day, hour=15, faces=1)
        self.visit(9, hour=8, faces=1)
        self.assertIn('cup', self.habits.background)
        self.assertNotIn('vase', self.habits.background)
        self.visit(9, hour=15, faces=2)
        self.assertNotIn('cup', self.habits.background)
        self.assertIn('vase', self.habits.background)
        self.visit(9, hour=15, faces=0)
        self.assertNotIn('vase', self.habits.background)

    def test_unsteady_company_does_not_erase_the_room_or_credit_a_face_count(self):
        self.room = 'study'
        for day in range(5):
            self.wall = wall(day)
            for i in range(8):
                self.now += 1.5
                self.state.observe_household([row('book', self.now)], self.now, i % 2)
        self.assertIn('book', self.habits.normal)
        self.assertTrue(all(r['watched'] == 2 for r in self.store.rows('SELECT watched FROM household_days')))

    def test_continuous_sighting_does_not_reappear_when_context_changes(self):
        for day in range(3):
            self.visit(day, 'book', hour=8, faces=0)
        for day in range(3, 8):
            self.visit(day, hour=15, faces=0)
        self.visit(8, 'book', hour=8, faces=0)
        self.assertIn('book', self.habits.background)
        self.visit(8, 'book', hour=15, faces=0)
        self.assertNotIn('book', self.habits.background)
        self.assertFalse(self.state.present.changes_since(self.now-12, self.now))

    def test_no_detector_suggestion_from_a_flicker_or_stale_view(self):
        for day in range(6):
            self.visit(day)
        self.visit(6, 'backpack', frames=2)
        self.assertFalse(self.suggest())
        self.visit(6, 'backpack')
        self.now += 10
        self.assertFalse(self.suggest())

    def test_existing_runtime_learns_across_dates_without_requesting_a_turn(self):
        self.setup_owner()
        self.addCleanup(self.session.close)
        self.room = None
        for day in range(5):
            self.wall = wall(day)
            for i in range(8):
                self.now += 1.5
                self.rows = [row('dog' if i % 2 else 'cat', self.now)]
                self.state.present.heard(None, self.now-2)
                self.session.last_trusted_speech_at = self.now-2
                self.tick(self.now)
        self.assertIn('pet', self.habits.background)
        self.assertEqual(len(self.store.rows('SELECT * FROM household_days')), 5)
        self.assertEqual([r['goal_trigger'] for r in self.planner.requests], ['startup'])
        self.assertEqual(len(self.executor.snapshots), 0)

    def test_real_plan_filters_routine_things_without_blinding_a_direct_question(self):
        for day in range(6):
            self.visit(day, 'book', 'animal')
        self.visit(6, 'animal', 'book', 'backpack')
        changed = [r['label'] for r in self.state.present.changes_since(0, self.now)]
        self.assertNotIn('book', changed)
        self.assertIn('backpack', changed)
        self.setup_owner()
        self.addCleanup(self.session.close)
        self.state.present.heard(None, self.now-30)
        result = self.tick(self.now)
        self.assertEqual(result.status, 'completed')
        self.assertEqual(len(self.planner.requests), 1)
        self.assertEqual(len(self.executor.snapshots), 1)
        plan = self.planner.requests[0]
        self.assertEqual(plan['room']['unusual']['possible'], 'backpack')
        self.assertNotIn('pet', plan['right_now'])
        self.assertNotIn('book', [r['thing'] for r in plan['right_now']['things_seen']])
        # The next poll after offering it rests it, even if the detector still sees it.
        self.runtime.proactive_tick()
        self.assertFalse(self.state.present.changes_since(0, self.trace.at))
        self.begin('What is on the table?')
        _, cap, transcript, obs, _ = self.state.current
        self.session.process_turn(cap, transcript, self.session.revision, obs)
        direct = self.executor.snapshots[-1].context['right_now']
        self.assertTrue(direct['pet']['usual'])
        self.assertNotIn('usual', next(r for r in direct['things_seen'] if r['thing'] == 'backpack'))
        self.assertTrue(next(r['usual'] for r in direct['things_seen'] if r['thing'] == 'book'))

    def test_confirmed_room_change_takes_priority_and_motion_targets_are_untouched(self):
        for day in range(6):
            self.visit(day, 'book')
        self.visit(6, 'book', 'backpack')
        self.state.places.view_context = lambda: {'new_here': ['tree']}
        self.setup_owner()
        self.addCleanup(self.session.close)
        self.state.present.heard(None, self.now-30)
        targets = [dict(r, kind='object') for r in self.rows]
        self.session.output.drive = SimpleNamespace(context=lambda *a, **kw: {'targets': targets, 'available': True},
                                                    cancel=lambda: None)
        self.tick(self.now)
        plan = self.planner.requests[0]
        self.assertNotIn('unusual', plan['room'])
        self.assertEqual(plan['right_now']['familiar']['view']['new_here'], ['tree'])
        self.assertNotIn('book', [t['label'] for t in plan['room']['objects']])
        self.assertIn('object-book', plan['evidence'])
        self.assertEqual(plan['capability_contract']['drive']['targets'], targets)

    def test_area_requires_recent_confident_recognition_and_a_settled_view(self):
        area = SimpleNamespace(lock=self.store.lock, started=True, failure=None, motion=lambda: False,
                               dark_at=None, view_settled=lambda now: True, building_id='home',
                               current={'place_id': 'study', 'since': 1, 'sure': False}, last_query={'at': 98})
        self.assertEqual(Places.household_area(area, 100), ('home', None))
        area.current['sure'] = True
        self.assertEqual(Places.household_area(area, 100), ('home', 'study'))
        self.assertEqual(Places.household_area(area, 140), ('home', None))
        area.dark_at = 99
        self.assertIsNone(Places.household_area(area, 100))


class SharedTopics(MemoryFixture):
    setup_memory = humor.HumorInConversation.setup_memory
    scripted = humor.HumorInConversation.scripted
    session = humor.HumorInConversation.session
    turn = humor.HumorInConversation.turn

    def play(self, day, reaction='landed', line="That suitcase is judging me."):
        self.clock = wall(day)
        brain = self.scripted(line, ToolCall(uuid4().hex, 'note_bit',
            {'premise': 'the suitcase judge', 'reaction': reaction, 'text': 'Order in the court.'}))
        session = self.session(uuid4().hex, brain)
        self.addCleanup(session.close)
        self.turn(session, 'How do I look?')
        self.turn(session, 'The suitcase finds you guilty.' if reaction == 'landed' else 'Drop it.')
        self.assertEqual(len(brain.snapshots), 2)

    def test_repeated_explicit_play_guides_only_the_same_private_planner(self):
        self.setup_memory()
        self.play(1)
        self.play(1)
        self.assertEqual(household.feedback(self.store, self.person, self.clock), ([], set()))
        self.play(2)
        self.assertEqual(household.feedback(self.store, self.person, self.clock), (['suitcase'], set()))
        session = self.session('next', self.scripted())
        self.addCleanup(session.close)
        self.state.present.heard(self.person, 100.)
        def subject():
            facts = {'subject': {'meaning': ''}, 'boundaries': {}, 'room': {'objects': []}}
            session._household_plan(facts, {'person_id': self.person}, self.person, 100.)
            return facts['subject']
        self.state.present.company_at = 99.
        self.assertNotIn('engaged_on_separate_days', subject())
        self.state.present.company_at = float('-inf')
        self.assertEqual(subject()['engaged_on_separate_days'], ['suitcase'])
        self.assertNotIn('engaged_on_separate_days', subject())
        self.assertEqual(household.feedback(self.store, self.person, wall(9)), ([], set()))
        self.play(3, 'asked_to_stop')
        self.assertEqual(household.feedback(self.store, self.person, self.clock), ([], {'suitcase'}))
        self.assertEqual(household.feedback(self.store, self.person, wall(33)), ([], set()))
        self.begin('Forget me.')
        self.assertEqual(self.call('forget_person', {'person_id': self.person}).outcome, 'ok')
        self.assertEqual(self.store.rows('SELECT * FROM household_responses'), [])

    def test_rapport_reset_forgets_participation_and_refusals(self):
        from r3x import rapport
        self.setup_memory()
        self.play(1)
        self.play(2, 'flopped')
        self.assertTrue(self.store.rows('SELECT * FROM household_responses'))
        with self.store.transaction() as conn:
            self.assertTrue(rapport.owner_reset(conn, self.person))
        self.assertFalse(self.store.rows('SELECT * FROM household_responses'))

    def test_ordinary_answers_and_ambiguous_jokes_are_not_preference_evidence(self):
        self.setup_memory()
        self.play(0, line='The suitcase and the backpack both object.')
        session = self.session('today', self.scripted('Is that a suitcase?', 'Very nice.'))
        self.addCleanup(session.close)
        self.turn(session, 'Good morning.')
        self.turn(session, 'It is.')
        self.assertEqual(self.store.rows('SELECT * FROM household_responses'), [])

    def test_explicit_decline_is_linked_to_the_exact_utterance_and_can_be_retracted(self):
        from tests.test_proactive import event
        from r3x.contracts import Cancellation
        self.setup_memory()
        brain = self.scripted('How did the suitcase repair go?')
        session = self.session('session', brain)
        self.addCleanup(session.close)
        moment = event(self.person, at=self.state.trace.clock())
        result = session.process_opportunity(moment, session.revision, lambda: True)
        self.assertEqual(result.status, 'completed')
        def feedback(action, reference):
            source = self.begin('No, thanks.' if action == 'invitation_declined' else 'I take that back.')
            context = self.state.context()
            context['personal_memory'] = {'person_id': self.person}
            call = ToolCall(uuid4().hex, 'conversation_feedback', dict(source_turn_id=source, action=action,
                            reference_id=reference, topic=None, text=None))
            reply = self.state.execute(call, self.store.revision, Cancellation(), context=context)
            self.assertEqual(reply.outcome, 'ok', reply)
            return reply.data
        note = feedback('invitation_declined', moment.event_id)
        self.assertEqual(household.feedback(self.store, self.person, self.clock), ([], {'suitcase'}))
        self.state.present.heard(self.person, 100.)
        facts = {'room': {'objects': [{'label': 'suitcase'}]}, 'boundaries': {},
                 'right_now': {'things_seen': [{'thing': 'suitcase'}], 'newly_in_view': [{'label': 'suitcase'}]}}
        session._household_plan(facts, {'person_id': self.person}, self.person, 100.)
        self.assertFalse(facts['room']['objects'])
        self.assertFalse(facts['right_now']['things_seen'])
        self.assertFalse(facts['right_now']['newly_in_view'])
        feedback('retract', note['id'])
        self.assertFalse(self.store.rows('SELECT * FROM household_responses'))
