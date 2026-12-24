"""December 23 (run 2439f5c1): "come over here" went to the nearer person, and JT, just introduced, was barely
spoken to. Synthetic voices, faces, clocks and a simulated base only."""
import random
from types import SimpleNamespace
import unittest
from uuid import uuid4

from r3x import acquaintance, moves
from r3x.contracts import Cancellation, Capture, ToolCall, Transcript
from r3x.director import PICK_UP_AFTER, PICK_UP_WITHIN, Director, Move
from r3x.drive import DrivePlan, DriveStep
from r3x.present import Present
from r3x.speakers import Attribution
from tests import test_memory_core as memory_tests
from tests.test_addressee import silent
from tests.test_curiosity import CuriosityFixture, say
from tests.test_drive import base_setup, settle
from tests.test_drive_session import drive_call, step
from tests.test_speaker_presence import vec
from r3x.speakers import VoiceObservation

NS = memory_tests.NS
QUIET = SimpleNamespace(emit=lambda *a, **k: None)


def blurred(vector):
    """Two directions at once: whose voice it most resembles survives, the speaker does not."""
    return VoiceObservation(NS, vector, ((0., 2., vector),), 1.4, 1., False, 'synthetic', direction_conflict=True)


class WhoAskedTests(memory_tests.MemoryFixture):
    """Bret asks from across the room; JT, unknown, is nearer."""
    def setUp(self):
        super().setUp()
        self.bret = self.enroll('Bret')
        self.clock, self.fake, self.drive, self.world = base_setup(self)
        self.state.trace.clock = self.clock
        self.drive.start()
        self.addCleanup(self.drive.close)
        self.looks = {'far': {'resembles': self.bret, 'similarity': .5}, 'near': {'similarity': .3}}
        self.world.people[:] = [('near', None, 1.6, .8), ('far', None, 3.2, -1.)]
        rows = self.world.faces
        self.drive.faces = lambda now: [{**r, 'face_width_px': 960 * r['box'][2], 'embedding_available': True,
                                         **self.looks[r['track_id']]} for r in rows(now)]
        settle()

    def say(self, vector, make=blurred, text='Can you come over here?'):
        self.at += 10
        capture = Capture(uuid4().hex, 'session', uuid4().bytes * 3000, self.at, self.at + 1.5, self.at + 1.5,
                          voiced_intervals=((0., 1.4),))
        self.state.begin(uuid4().hex, capture, Transcript(text, -.01, True), make(vector))

    def context(self):
        attribution = self.state.current[4]
        self.assertIsNone(attribution.speaker_id)          # Nobody was named, before or after.
        return self.drive.context('requested', speaker_person=None, speaker_likely=self.state.likely_asker())

    def plan(self, context, *steps):
        return self.state.propose_drive(drive_call(*steps), {'source_turn_id': 't', 'state_revision': self.store.revision,
                                                             'drive': context}, Cancellation())

    def test_come_here_goes_to_the_person_whose_voice_it_was_and_not_the_nearest(self):
        self.say(vec(.6, .8, 0))
        context = self.context()
        speaker = next(t for t in context['targets'] if t['target_id'] == 'speaker')
        self.assertEqual((speaker['person_id'], speaker['basis']), (self.bret, 'voice_and_face_resemblance'))
        self.assertNotIn('asker_unclear', context)
        plan = self.plan(context, step('approach', target='nearest_person'))
        self.assertEqual(plan.steps[0].target, 'speaker')
        receipt = self.drive.execute(plan, Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertLess(self.fake.y, -.3)                   # Bret's side of the room, past JT.

    def test_he_never_carries_on_to_someone_else_when_that_face_drops_out(self):
        self.say(vec(.6, .8, 0))
        plan = self.plan(self.context(), step('approach', target='speaker'))
        self.world.people[:] = [('near', None, 1.6, .8)]
        self.looks['near'] = {'similarity': .02}
        receipt = self.drive.execute(plan, Cancellation())
        self.assertNotEqual(receipt.status, 'completed')
        self.assertLess(receipt.travelled_m, .1)

    def test_a_voice_that_could_be_anyone_gets_a_question_and_no_trip(self):
        self.say(vec(.4, .9, 0))
        self.assertIsNone(self.state.likely_asker())
        context = self.context()
        self.assertIn('asker_unclear', context)
        with self.assertRaisesRegex(ValueError, 'WhoAskedUnclear'):
            self.plan(context, step('approach', target='nearest_person'))
        near = self.plan(context, step('approach', target='near'))       # Someone named is still that person.
        self.assertEqual(near.steps[0].target, 'near')

    def test_the_wrong_person_alone_in_view_is_not_taken_for_whoever_asked(self):
        jt = self.introduce('JT', vec(0, 0, 1.))
        self.world.people[:] = [('near', None, 1.6, .8)]
        self.looks['near'] = {'identity': jt, 'similarity': .9}
        self.say(vec(.6, .8, 0))
        self.assertIn('asker_unclear', self.context())
        self.say(vec(.6, .8, 0))
        self.looks['near'] = {'similarity': .3}                          # Too blurred to say it is not him: go.
        self.assertNotIn('asker_unclear', self.context())

    def test_one_person_in_view_needs_no_evidence(self):
        self.world.people[:] = [('near', None, 1.6, .8)]
        self.say(vec(.1, .9, .3))
        self.assertNotIn('asker_unclear', self.context())

    def test_after_a_turn_they_dictated_the_person_straight_ahead_wins_over_a_nearer_one(self):
        # "You need to turn slight right and come to me": the turn was right, and then he swung back to JT.
        self.world.people[:] = [('near', None, 1.6, .5), ('far', None, 2.4, -2.4)]
        plan = DrivePlan('p', (DriveStep('turn', -45.), DriveStep('approach', target='nearest_person')), 'requested', 'x',
                         {'nearest_person': {'target_id': 'nearest_person', 'kind': 'nearest_person', 'visible_now': True}},
                         self.clock() + 60)
        self.assertEqual(self.drive.execute(plan, Cancellation()).status, 'completed')
        self.assertLess(self.fake.theta, -30.)
        self.assertLess(self.fake.y, -.4)

    def test_a_clear_voice_unlike_every_saved_one_is_the_other_person(self):
        self.looks['far'] = {'identity': self.bret, 'similarity': .7}
        self.say(vec(.1, .99, 0), lambda v: memory_tests.observation(v, 3.))
        self.assertEqual(self.state.current[4].reason, 'session_track')
        context = self.context()
        speaker = next(t for t in context['targets'] if t['target_id'] == 'speaker')
        self.assertEqual((speaker['where'], speaker['person_id']),
                         (next(t['where'] for t in context['targets'] if t['target_id'] == 'near'), None))


class NewPersonTests(memory_tests.MemoryFixture):
    def setUp(self):
        super().setUp()
        self.bret = self.enroll('Bret')
        self.begin('This is my partner Casey Jones.', memory_tests.A)
        self.casey = self.call('introduce_person', {'name': 'Casey Jones', 'aliases': ['CJ'], 'subject': 'other',
                                                    'person_id': None, 'face_track_id': None}).data['person_id']
        self.now = self.at
        self.state.present.saw_faces([{'track_id': t, 'identity': p, 'at': self.now, 'face_width_px': 90}
                                      for t, p in (('a', self.bret), ('b', self.casey))], self.now)

    def options(self):
        return moves.offered(self.state, 'session', self.now, human_turns=5, rng=random.Random(2))

    def test_someone_new_is_asked_about_themselves_with_others_in_the_room(self):
        with self.store.transaction() as conn:
            conn.execute("INSERT INTO claims SELECT 'c1',?,'feelings about AI','scared of AI',?,NULL,source_turn,'third_party',"
                         "'accepted',NULL,1,1.,NULL FROM people WHERE id=?", (self.casey, self.bret, self.casey))
        options, private_to = self.options()
        self.assertIsNone(private_to)
        move = next(m for m in options if m.kind == 'get_to_know')
        self.assertIn('Casey', move.direction)
        self.assertNotIn('AI', move.direction)               # What Bret said about them stays out of company.
        self.assertFalse(move.private)
        self.assertEqual(move.marks['getting_to_know'], self.casey)
        chosen = [Director(QUIET, Present(), random.Random(n)).choose(options, 100.).kind for n in range(200)]
        self.assertGreater(chosen.count('get_to_know'), 90)

    def test_the_questions_go_on_while_they_answer_and_stop_when_they_do_not(self):
        options, _ = self.options()
        director = Director(QUIET, Present(), random.Random(3))
        director.recent.append('get_to_know')
        kinds = [director.choose(options, 100.).kind for _ in range(200)]
        self.assertGreater(kinds.count('get_to_know'), 60)
        director.present.unanswered = 1
        self.assertNotIn('get_to_know', {director.choose(options, 100.).kind for _ in range(200)})

    def test_someone_he_knows_well_is_not_new(self):
        self.assertEqual(acquaintance.newcomer(self.state, self.now)['person_id'], self.casey)
        with self.store.transaction() as conn:
            for n in range(acquaintance.KNOWN_AFTER):
                conn.execute("INSERT INTO claims SELECT ?,?,?,'x',?,NULL,source_turn,'self_report','accepted',NULL,1,1.,NULL "
                             "FROM people WHERE id=?", (f'k{n}', self.bret, f'p{n}', self.bret, self.bret))
        self.state.present.recognized.pop(self.casey)
        self.assertIsNone(acquaintance.newcomer(self.state, self.now))

    def test_unnamed_words_after_a_line_to_them_are_their_answer_and_brets_are_not(self):
        new = acquaintance.newcomer(self.state, self.now)
        def answered(reason='motion_low_confidence', score=.38, person=None):
            turn, capture, transcript, seen, _ = self.state.current
            self.state.current = (turn, capture, transcript, seen,
                                  Attribution(None, person, 'supported' if person else 'unresolved', reason,
                                              ((self.bret, score),)))
            return acquaintance.answering(self.state, new, self.now)
        self.assertFalse(answered())                         # He has not spoken to them yet.
        self.state.present.rex_said('Nice to meet you, Casey! Bret told me you helped with Max.', self.now - 3)
        self.assertTrue(answered())
        self.assertFalse(answered(score=.6))                 # Sounds like Bret.
        self.assertFalse(answered(person=self.bret))
        self.now += acquaintance.ANSWER_SECONDS + 5
        self.assertFalse(answered())


    def test_after_two_questions_running_he_gives_something_back(self):
        shown = lambda: acquaintance.picture(self.state, self.now)
        self.assertFalse(shown()['give_something_back'])
        self.assertNotIn('partner', ' '.join(shown()['still_to_find_out']))
        for line in ('What do you bake, Casey?', 'Who taught you?'):
            self.state.present.rex_said(line, self.now)
        self.assertTrue(shown()['give_something_back'])
        self.state.present.rex_said('I burned toast once and blamed Bret.', self.now)
        self.assertFalse(shown()['give_something_back'])


class ThroughTheSessionTests(CuriosityFixture):
    """The production session with a scripted model: run 2439f5c1's two silences."""
    def meet(self, *lines):
        self.bret = self.enroll('Bret')
        self.begin('This is my partner Casey.', memory_tests.A)
        self.casey = self.call('introduce_person', {'name': 'Casey', 'aliases': [], 'subject': 'other',
                                                    'person_id': None, 'face_track_id': None}).data['person_id']
        self.trace.at = self.at + 5
        self.start(*lines)
        self.state.present.saw_faces([{'track_id': t, 'identity': p, 'at': self.trace.at, 'face_width_px': 90}
                                      for t, p in (('a', self.bret), ('b', self.casey))], self.trace.at)
        self.state.present.rex_said('Nice to meet you, Casey! You helped bring Max into the world.', self.trace.at)

    def test_i_did_from_someone_new_is_answered(self):
        self.meet(silent('no_response_needed'), say('You did! What was that night like?'))
        reply = self.hear('I did.', vec(.38, .9, .2))
        self.assertEqual(' '.join(reply.completed_text), 'You did! What was that night like?')
        self.assertTrue([r for r in self.trace.rows if r.get('purpose') == 'newcomer_silence_retry'])

    def test_the_same_words_from_bret_may_get_silence(self):
        self.meet(silent('no_response_needed'))
        self.assertEqual(self.hear('I did.', memory_tests.A).status, 'suppressed')

    def test_a_story_left_hanging_holds_him_for_a_moment_and_not_twenty_seconds(self):
        self.meet(silent('unfinished_thought'), silent('other_addressee'))
        self.hear('He started crying, and then', vec(.31, .9, .2))
        spoke = self.session.last_trusted_speech_at
        self.assertLessEqual(self.session.proactive_hold_until - spoke, PICK_UP_AFTER)
        self.assertFalse(self.state.initiative.floor_held(spoke + PICK_UP_AFTER))
        self.assertEqual(self.state.director.hanging['text'], 'He started crying, and then')
        self.hear('Bret, come look at this.', vec(.31, .9, .2))          # Talk between them still holds him.
        self.assertGreater(self.session.proactive_hold_until - self.session.last_trusted_speech_at, 15)
        self.assertIsNone(self.state.director.hanging)


class UnfinishedStoryTests(unittest.TestCase):
    def setUp(self):
        self.d = Director(QUIET, Present(), random.Random(1))

    def test_a_story_left_hanging_is_asked_after_within_seconds(self):
        self.d.person_spoke(100.); self.d.left_hanging('He started crying, and then', 100.)
        self.d.person_spoke(102.); self.d.left_hanging('the queen', 102.)
        self.assertIsNone(self.d.tick(105., 3.))             # A moment for them to go on.
        self.assertEqual(self.d.tick(102 + PICK_UP_AFTER, PICK_UP_AFTER), 'pick_up')
        move = self.d.pick_up(108.)
        self.assertIn('He started crying, and then the queen', move.direction)
        self.assertNotEqual(self.d.tick(109., 7.), 'pick_up')    # Once.

    def test_words_that_finish_it_or_time_that_passes_let_it_go(self):
        self.d.left_hanging('And then', 100.)
        self.d.person_spoke(103.)
        self.assertNotEqual(self.d.tick(110., 7.), 'pick_up')
        self.d.left_hanging('So the', 200.)
        self.assertNotEqual(self.d.tick(201 + PICK_UP_WITHIN, 31.), 'pick_up')

    def test_he_may_not_let_it_go_as_unfinished_again(self):
        from r3x.adapters import own_turn
        from r3x.semantics import TOOLS
        silent = [t for t in TOOLS if t['name'] == 'remain_silent']
        for move in ('pick_up', 'get_to_know'):
            tool = own_turn.tools(silent, {'agency_step': {'director': move}})[0]
            self.assertEqual(tool['parameters']['properties']['reason']['enum'], ['other_addressee'])


if __name__ == '__main__':
    unittest.main()
