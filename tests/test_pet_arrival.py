"""Ordinary pets stay in the background. A requested entrance may get a look."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from r3x.contracts import ToolCall
from r3x.output import OutputOwner, TextOutput
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.photo_memory import PhotoMemory
from r3x.present import Pets
from r3x.runtime import VoiceRuntime
from r3x.semantics import grounded_tools
from r3x.session import Session
from tests.test_memory_core import MemoryFixture
from tests.test_photo_memory import image
from tests.test_proactive_core import face


def dog(at, label='dog', target='object-dog'):
    return {'target_id': target, 'label': label, 'score': .6, 'box': [.4, .4, .2, .2], 'at': at, 'samples': 2}


class PetArrivalRules(unittest.TestCase):
    def test_a_flickering_cat_dog_detection_is_one_settled_arrival(self):
        # October 13: Max in Bret's arms was "cat", "dog" or nothing from one second to the next.
        pets = Pets()
        for at, label in ((100, 'cat'), (101, 'dog'), (103, None), (104, 'cat')):
            pets.observe([dog(at, label)] if label else [], at)
        event = pets.take('session', 104, 0.)
        self.assertEqual((event.kind, event.target_track), ('pet_arrival', 'object-dog'))
        self.assertIsNone(pets.take('session', 105, 0.))           # Once per visit.

    def test_a_glimpse_is_not_an_arrival_and_a_return_after_a_while_is(self):
        pets = Pets()
        pets.observe([dog(100)], 100)
        self.assertIsNone(pets.take('session', 101, 0.))           # Not settled yet.
        for at in (101, 102, 103):
            pets.observe([dog(at)], at)
        self.assertIsNotNone(pets.take('session', 103, 0.))
        for at in (200, 202, 204):                                  # Back within the cooldown.
            pets.observe([dog(at)], at)
        self.assertIsNone(pets.take('session', 204, 0.))
        for at in (700, 702, 704):                                  # Gone a long while, back again.
            pets.observe([dog(at)], at)
        self.assertIsNotNone(pets.take('session', 704, 0.))

    def test_a_remembered_pet_between_detections_does_not_start_an_arrival(self):
        pets = Pets()
        for at in (100, 101, 103):
            pets.observe([{**dog(at), 'recently_seen': True}], at)
        self.assertIsNone(pets.take('session', 103, 0.))


class PetArrivalTurn(MemoryFixture):
    def greet_max(self, provider=None, named_at=None, *, requested=True, unclear=False, missing=False, stray=False, lead='Hang on.'):
        album = PhotoMemory(Path(self.temp.name).resolve() / 'photos'); album.start()
        self.state.photo_memory = album
        album.data['entities']['max-id'] = {'name': 'Max', 'kind': 'pet', 'notes': 'Dark coat, white blaze.',
                                            'references': [], 'history': []}
        if not missing:
            album.references = lambda *args, **kwargs: ((image(),), [{'name': 'Max', 'entity_id': 'max-id', 'kind': 'pet'}])
        if requested:
            from r3x import callouts
            with self.store.transaction() as conn:
                callouts.apply(conn, 'pet', 'max-id', 'Max', {'action': 'add', 'famous_for': 'stealing socks'},
                               said_by=None, turn_id='t', source_text='Announce Max.', now=self.state.wall_clock())
        rows = [dog(0)]
        self.state.objects = SimpleNamespace(snapshot=lambda: tuple(rows),
            inspect=lambda target: (image(), {'target_id': 'object-dog', 'label': 'dog', 'box': [.4, .4, .2, .2]}, image()))
        seen = []
        class Brain:
            if provider is not None:
                _prompt = provider._prompt
            def reply(brain, snapshot, cancel):
                seen.append(snapshot)
                if not snapshot.continuation:
                    assert snapshot.context['trigger'] == 'pet_arrival'
                    assert 'inspect_visual_memory' in {d['name'] for d in grounded_tools(snapshot.context)}
                    yield ToolCall('look', 'inspect_visual_memory', {'intent': 'look', 'target_id': 'object-dog',
                        'entity_ids': ['max-id'], 'question': 'Which saved pet is this?', 'say_first': lead})
                elif stray:
                    yield 'Max, back to steal the socks. '
                    yield 'Is that Max?'
                elif unclear:
                    assert {t['name'] for t in grounded_tools(snapshot.context)} == {'remain_silent'}
                    yield ToolCall('pass', 'remain_silent', {'reason': 'no_response_needed'})
                else:
                    yield "Max, back to steal the socks."
        trace = self.state.trace
        session = Session('session', Brain(), OutputOwner(SyntheticTTS(), SyntheticSink(), trace), trace, self.state)
        self.addCleanup(session.close)
        from tests.test_agency_plan import Planner
        session.agency_planner = Planner()
        runtime = VoiceRuntime(SimpleNamespace(), SimpleNamespace(), None, session, trace,
                               perception=SimpleNamespace(camera=SimpleNamespace()))
        runtime.started_at = 0
        runtime.camera.latest = lambda now: runtime.arrivals.faces
        for at in (197, 198, 199, 200):
            runtime.arrivals.observe([face(at, track='bret')], at)
            rows[:] = [dog(at, 'cat' if at % 2 else 'dog')]
            runtime.session.state.present.saw_things(rows, at)
        runtime.arrivals.seen['bret']['used'] = True   # Bret was already greeted.
        trace.at = runtime.audio_seen_at = 200
        if not requested or named_at is not None:
            if named_at is not None:
                self.state.named_pets['max-id'] = named_at
            before = len(seen)
            runtime.proactive_tick()
            return [s for s in seen[before:] if s.context.get('trigger') == 'pet_arrival']
        result = runtime.proactive_tick()
        self.assertTrue(any('Check quietly with inspect_visual_memory' in str(m) for m in seen[0].messages))
        self.assertFalse(any('Check quietly with inspect_visual_memory' in str(m) for m in session.history_messages()))
        if unclear or missing or stray:
            self.assertEqual(len(seen), 1 if missing else 2)
            self.assertEqual(result.status, 'suppressed')
            self.assertFalse(result.completed_text)
            return
        self.assertEqual(result.completed_text, ["Max, back to steal the socks."])
        self.assertTrue(any(m.get('role') == 'assistant' and m['content'] == result.completed_text[0]
                            for m in session.history_messages()))
        self.assertEqual(seen[0].context['pet_arrival']['saved_pets'], [{'entity_id': 'max-id', 'name': 'Max'}])
        self.assertEqual(len(seen[1].images), 3)          # The view and the dog, compared with Max.
        return [m['content'] for m in seen[1].messages if m.get('role') == 'developer']

    def test_requested_silent_comparison_accepts_empty_spoken_field(self):
        self.greet_max(lead='')
        self.assertFalse(self.state.pet_entrance_due())

    def test_ordinary_pet_does_not_trigger_a_comparison(self):
        self.assertEqual(self.greet_max(requested=False), [])
        self.assertFalse(any(r['event'] == 'photo_inspection' for r in self.state.trace.rows))

    def test_a_requested_entrance_can_compare_without_a_spoken_lead_in(self):
        self.greet_max()
        self.assertFalse(self.state.pet_entrance_due())

    def test_no_comparison_or_explanation_when_a_saved_picture_is_missing(self):
        self.greet_max(missing=True)

    def test_a_streamed_identity_question_is_withheld_before_the_first_phrase(self):
        self.greet_max(stray=True)
        self.assertTrue(self.state.pet_entrance_due())

    def test_an_uncertain_comparison_can_end_quietly(self):
        self.greet_max(unclear=True)

    def test_a_pet_just_talked_about_is_not_announced_when_it_walks_in(self):
        # December 12 (3fb3f1e5): "Toby." got "That's Toby...", and ten seconds later the dog on a lap got
        # "Ooh, hang on. Oh, Toby!" as if he had just been discovered.
        self.assertEqual(self.greet_max(named_at=190), [])
        skipped = [r for r in self.state.trace.rows if r['event'] == 'arrival_skipped']
        self.assertEqual(skipped[-1]['reason'], 'pet_just_talked_about')

    def test_a_pet_named_minutes_ago_is_still_greeted(self):
        self.assertTrue(self.greet_max(named_at=100))   # The look and the greeting after it.

    def test_claude_reads_its_own_note_that_keeps_the_comparison_unsaid(self):
        # November 18 (run afb21eba): after the look Claude said "The scene shows two dogs... The callout
        # says Max is the one to announce". Its own wording of the note keeps the working-out unsaid.
        from r3x.adapters import claude_prompt
        from r3x.adapters.claude import ClaudeBrain
        notes = self.greet_max(ClaudeBrain('c'))
        self.assertIn(claude_prompt.NOTES['pet_arrival_look'], notes)
        self.assertFalse(any(n.startswith('This look is at an animal that just came into view. Greet it') for n in notes))


class AnimalAside(MemoryFixture):
    def test_talking_to_the_dog_quiets_rex_briefly_not_for_two_minutes(self):
        # October 13: "Max, why are you crying? Stop crying, Bubba." was correctly left alone,
        # then held Rex silent for two minutes until Bret said goodnight.
        from r3x.contracts import Transcript
        from tests.test_memory_core import observation
        self.begin('Max, why are you crying? Stop crying, Bubba.')
        brain = SimpleNamespace(reply=lambda snapshot, cancel: iter([ToolCall('q', 'remain_silent', {
            'reason': 'talking_to_animal', 'invitation_update': None, 'intent_update': None, 'next_opportunity': None})]))
        session = Session('session', brain, TextOutput(self.state.trace), self.state.trace, self.state)
        self.addCleanup(session.close)
        self.state.trace.at = self.state.current[1].ended_at   # Their words have just ended.
        receipt = session.process_turn(self.state.current[1], Transcript('Max, why are you crying? Stop crying, Bubba.', -.01, True),
                                       0, observation())
        self.assertEqual(receipt.status, 'suppressed')
        now = self.state.trace.clock()
        self.assertLessEqual(session.proactive_hold_until - now, 20.)
        self.assertFalse(self.state.initiative.floor_held(now + 21))
