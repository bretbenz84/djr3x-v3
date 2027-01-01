"""When Rex does something of his own and what kind of thing it is (owner, December 23). Synthetic clocks only."""
import random
from types import SimpleNamespace
import unittest
from unittest import mock

from r3x import director as directing, moves, parlor
from r3x.contracts import ToolCall
from r3x.director import ANSWERED_WITHIN, DUD_REST, JOKE_LANDS_WITHIN, PATIENCE, Director, Move
from r3x.output import OutputOwner
from r3x.present import Present
from r3x.runtime import VoiceRuntime
from r3x.scenario import SyntheticTTS
from r3x.semantics import grounded_tools
from r3x.session import Session
from tests import test_memory_core as memory_tests
from tests import test_turn_taking as timing_tests
from tests.test_agency_plan import Executor, Planner

ALL = [Move(k, k, question=k in ('question', 'favor', 'game', 'follow_up')) for k in directing.APPETITE if k not in ('opener', 'sound')]


def quiet_visit(seconds, seed, *, jokes=True):
    """A person who never answers: what he does and when, one row per act."""
    trace, present = SimpleNamespace(emit=lambda *a, **k: None), Present()
    d = Director(trace, present, random.Random(seed))
    rows, last = [], 0.
    d.person_spoke(0.)
    for tenth in range(int(seconds * 5)):
        now = tenth / 5
        act = d.tick(now, now - last)
        if act in (None, 'cue', 'wince'):
            if act: rows.append((now, d.cue(now, act)[0], 'shown'))
            continue
        move = d.dud(now) if act == 'dud' else d.choose(ALL, now)
        if move.kind == 'company':
            d.acted('company', now - last)
            rows.append((now, 'company', 'shown'))
            continue
        d.said('A line.', now, joke=jokes and move.kind in ('tease', 'take', 'bit'), own=move.kind)
        present.unanswered += 1
        last = now
        rows.append((now, move.kind, 'said'))
    return rows


class QuietCompanyTests(unittest.TestCase):
    def test_someone_who_says_nothing_gets_company_and_not_a_monologue(self):
        for seed in range(40):
            rows = quiet_visit(300, seed)
            said = [r for r in rows if r[2] == 'said']
            with self.subTest(seed=seed):
                self.assertLessEqual(said[0][0], PATIENCE[0][1] + directing.ACT_AGAIN[1] + .3)   # He starts something soon...
                self.assertTrue(5 <= len(said) <= 12, len(said))              # ...and does not fill the room.
                self.assertLess(sum(at > 120 for at, _, _ in said), 6)         # Lively first, then he cools down.
                gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
                self.assertLess(max(gaps), 40)                                 # Never switched off, either.
                late = [k for at, k, how in said[3:] if k in directing.ADDRESSED]
                self.assertLess(len(late), 3)                                  # Ignored, he mostly minds his own business.
                self.assertLessEqual(sum(k in ('dud', 'ignored') for _, k, _ in said), 2)

    def test_he_is_quick_at_first_and_slows_as_lines_go_by(self):
        waits = []
        for unanswered in range(6):
            present = Present(); present.unanswered = unanswered
            drawn = []
            for seed in range(60):
                d = Director(None, present, random.Random(seed)); d.tick(0., 0.); drawn.append(d.wait)
            waits.append(sum(drawn) / len(drawn))
        self.assertLess(waits[0], 6)
        self.assertEqual(waits[:5], sorted(waits[:5]))
        self.assertGreater(waits[4], 40)

    def test_the_same_kind_of_thing_does_not_come_twice_running(self):
        repeats = 0
        for seed in range(40):
            kinds = [k for _, k, how in quiet_visit(300, seed) if how == 'said']
            repeats += sum(a == b for a, b in zip(kinds, kinds[1:]))
        self.assertLess(repeats, 12)


class DeadJokeTests(unittest.TestCase):
    def setUp(self):
        self.present = Present()
        self.d = Director(SimpleNamespace(emit=lambda *a, **k: None), self.present, random.Random(1))

    def test_a_joke_nobody_reacts_to_gets_one_line_at_his_own_expense(self):
        self.d.said('That mount has ambitions.', 100., joke=True)
        self.assertIsNone(self.d.tick(103., 3.))
        self.assertEqual(self.d.tick(100 + JOKE_LANDS_WITHIN, JOKE_LANDS_WITHIN), 'dud')
        move = self.d.dud(106.)
        self.assertIn('That mount has ambitions.', move.direction)
        self.d.said('Well.', 108., own='dud')
        self.present.unanswered = 2
        self.assertNotEqual(self.d.choose(ALL, 150.).kind, 'ignored')           # Once a silence is enough.

    def test_a_laugh_a_smile_or_an_answer_means_it_landed(self):
        for landed in (lambda: self.d.amused(102.), lambda: self.d.person_spoke(102.)):
            self.d.said('A joke.', 100., joke=True)
            landed()
            self.assertNotEqual(self.d.tick(106., 6.), 'dud')
        self.d.said('Dinner is at six.', 200.)                                  # Not a joke: silence is just silence.
        self.assertNotIn(self.d.tick(206., 6.), ('dud', 'wince'))

    def test_the_next_one_soon_after_only_makes_him_wince(self):
        self.d.said('One.', 100., joke=True); self.d.tick(106., 6.); self.d.dud(106.)
        self.d.person_spoke(110.)
        self.d.said('Two.', 120., joke=True)
        self.assertEqual(self.d.tick(126., 6.), 'wince')
        self.d.person_spoke(130.)
        self.d.said('Three.', 110. + DUD_REST, joke=True)
        self.assertEqual(self.d.tick(116. + DUD_REST, 6.), 'dud')


    def test_a_joke_from_before_a_song_or_a_game_is_forgotten(self):
        self.d.said('A joke.', 100., joke=True)
        self.assertNotIn(self.d.tick(160., 6.), ('dud', 'wince'))


class FeelingTests(memory_tests.MemoryFixture):
    def test_what_he_feels_changes_what_he_does_and_fades(self):
        def share(kind, prepare):
            chosen = 0
            for seed in range(300):
                d = Director(SimpleNamespace(emit=lambda *a, **k: None), Present(), random.Random(seed))
                prepare(d)
                chosen += d.choose(ALL, 100.).kind == kind
            return chosen
        self.assertGreater(share('tease', lambda d: d.amused(99.) or d.amused(99.)), share('tease', lambda d: None))
        self.assertGreater(share('question', lambda d: d.noticed(99.)), share('question', lambda d: None))
        d = Director(SimpleNamespace(emit=lambda *a, **k: None), Present())
        d.amused(100.); d.amused(100.)
        self.assertEqual((d.strongest(100.), d.posture(100.).name), ('mischief', 'amused'))
        self.assertIsNone(d.strongest(700.))

    def test_he_leans_toward_what_this_person_answers_and_forgets_with_them(self):
        sam = self.enroll('Sam')
        d = self.state.director
        for n in range(6):
            d.said('Q?', n * 30., own='question', person=sam); d.person_spoke(n * 30. + 5)
            d.said('T.', n * 30. + 10, own='tease', person=sam)   # Next heard from 20 s later: not a response to it.
        with self.store.transaction() as conn:
            directing.save(conn, d.settled)
        self.assertEqual(directing.load(self.store, sam), {'question': [6, 6, 0], 'tease': [5, 0, 0]})
        with self.store.transaction() as conn:
            conn.execute('DELETE FROM people WHERE id=?', (sam,))
            directing.save(conn, d.settled)                                      # A late row for someone gone saves nothing.
        self.assertEqual(self.store.rows('SELECT * FROM move_outcomes'), [])


class MovesTests(memory_tests.MemoryFixture):
    def offered(self, now=100., turns=5):
        return moves.offered(self.state, 'session', now, human_turns=turns, rng=random.Random(2))

    def test_private_material_needs_that_person_alone(self):
        sam = self.enroll('Sam')
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}], 100.)
        options, person = self.offered()
        self.assertEqual(person, sam)
        self.assertTrue({'question', 'tease', 'game'} <= {m.kind for m in options})
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 101., 'face_width_px': 90},
                                      {'track_id': 'b', 'identity': None, 'at': 101., 'face_width_px': 90}], 101.)
        options, person = self.offered(101.)
        self.assertIsNone(person)
        self.assertFalse([m.kind for m in options if m.private])

    def test_callbacks_need_no_saved_bit_but_do_need_company_and_fresh_material(self):
        sam = self.enroll('Sam')
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}], 100.)
        options, _ = self.offered()
        self.assertNotIn('follow_up', {m.kind for m in options})
        callback = next(m for m in options if m.kind == 'callback')
        self.assertTrue(callback.private and callback.joke and not callback.question)
        self.assertNotIn('callback', {m.kind for m in self.offered(turns=0)[0]})
        d = Director(self.state.trace, self.state.present, random.Random(3))
        d.said('The jury wants a second opinion.', 101., own='callback', joke=True, person=sam)
        d.amused(102.)
        for now in (110., 120., 130.):
            chosen = d.choose([callback, Move('imagine', 'new')], now)
            self.assertEqual(chosen.kind, 'imagine')
            d.said('A new thought.', now, own=chosen.kind)
        self.assertEqual(d.choose([callback], 140.), callback)

    def test_a_saved_bit_is_chosen_at_speaking_time_and_can_expire_before_then(self):
        from r3x import jokes
        from r3x.adapters import own_turn
        sam = self.enroll('Sam')
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}], 100.)
        moment = 'The piano demands a solo'
        audience = jokes.audience_key(sam)
        wall = self.state.wall_clock()
        with self.store.transaction() as conn:
            jokes.bank(conn, 'yesterday', sam, audience, moment, wall - 86400.)
        move = next(m for m in self.offered(turns=0)[0] if m.kind == 'callback')
        step = {'scope': 'audience', 'director': move.kind, 'instruction': move.direction}
        def notes():
            ready = jokes.callbacks(self.store, 'session', sam, audience, wall)
            return own_turn.moment({'callbacks': ready}, step)
        self.assertEqual(notes()['callbacks']['last_time'][0]['moment'], moment)
        with self.store.transaction() as conn:
            jokes.callback_used(conn, 'session', audience, sam, moment, wall)
        self.assertNotIn(moment, str((step, notes())))

    def test_a_directed_question_names_the_topic_for_delivery_tracking(self):
        sam = self.enroll('Sam')
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}], 100.)
        question = next(m for m in self.offered()[0] if m.kind == 'question')
        self.assertIn(question.marks['curious_about'], question.direction)

    def test_a_game_takes_two(self):
        sam = self.enroll('Sam')
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}], 100.)
        args = {'action': 'start', 'game': 'twenty_questions', 'premise': 'an animal', 'secret': 'platypus', 'winner': None}
        with self.store.transaction() as conn:
            parlor.apply(conn, args, sam, 'session', 1000.)
            with self.assertRaisesRegex(ValueError, 'GameNeedsSomeoneYouKnow'):
                parlor.apply(conn, args, None, 'session', 1000.)
        self.assertEqual({m.kind for m in self.offered()[0]}, {'game', 'company'})
        self.state.present.unanswered = 1                                      # One nudge, then no more of it.
        self.assertEqual({m.kind for m in self.offered()[0]}, {'musing', 'company'})
        self.state.present.unanswered = 2                                      # Set aside: his evening goes on.
        self.assertTrue({m.kind for m in self.offered()[0]} >= {'take', 'confide'})
        self.assertNotIn('game', {m.kind for m in self.offered()[0]})
        self.state.present.unanswered = 0
        self.assertNotIn('platypus', ' '.join(m.direction for m in self.offered()[0]))
        self.assertEqual(parlor.context(self.store, sam, 'session', 1001.)['playing']['secret'], 'platypus')
        with self.store.transaction() as conn:
            parlor.apply(conn, {**args, 'action': 'settle', 'winner': 'them'}, sam, 'session', 1002.)
        self.assertEqual(parlor.context(self.store, sam, 'session', 1003.)['score'], {'you': 0, 'them': 1})
        dare = next(m for m in self.offered()[0] if m.kind == 'game')
        self.assertIn('only if they say yes', dare.direction)
        self.state.present.unanswered = 1                                      # Nobody is answering: no dare either.
        self.assertNotIn('game', {m.kind for m in self.offered()[0]})
        own = {'trigger': 'reconsideration', 'people': [], 'faces': [], 'conversation_intent': {'revision': 0},
               'personal_memory': {'person_id': sam}, 'agency_step': {'kind': 'contribute', 'director': 'game', **dare.marks}}
        self.assertNotIn('parlor_game', {t['name'] for t in grounded_tools(own)})   # Only a person's words start one.

    def test_a_line_of_his_own_does_not_play_on_alone(self):
        from r3x.adapters import own_turn
        parlor_notes = {'playing': {'game': 'twenty_questions', 'secret': 'platypus'}, 'score': {'you': 1, 'them': 0}, 'meaning': 'x'}
        for move in ('follow_up', None):
            notes = own_turn.moment({'parlor': parlor_notes}, {'director': move, 'scope': 'audience'})
            self.assertEqual(notes['parlor'], {'score': {'you': 1, 'them': 0}})
        self.assertIn('playing', own_turn.moment({'parlor': parlor_notes}, {'director': 'game', 'scope': 'audience'})['parlor'])

    def test_a_bet_outlives_the_visit_and_the_opener_is_used_once(self):
        sam = self.enroll('Sam')
        self.state.present.saw_faces([{'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}], 100.)
        wall = self.state.wall_clock()
        with self.store.transaction() as conn:
            parlor.apply(conn, {'action': 'start', 'game': 'bet', 'premise': 'the mount slips by Friday', 'secret': None,
                                'winner': None}, sam, 'earlier', wall - 2 * 86400)
            conn.execute("INSERT INTO conversation_exchanges(id,session_id,person_id,origin,human_text,heard_text,status,medium,created_at) "
                         "VALUES('x','earlier',?,'human','a','b','completed','audio',?)", (sam, wall - 90000)) \
                if 'medium' in {r['name'] for r in self.store.rows('PRAGMA table_info(conversation_exchanges)')} else None
        self.assertTrue([m for m in self.offered()[0] if m.kind == 'follow_up' and 'the mount slips' in m.direction])
        self.assertEqual(parlor.context(self.store, sam, 'session', wall)['open_bets'][0]['days_ago'], 2)
        with mock.patch.object(parlor, 'opener', return_value={'id': 'o', 'kind': 'bet', 'idea': 'Claim the bet is his'}):
            options = self.offered()[0]
        opener = next(m for m in options if m.kind == 'opener')
        self.assertEqual((opener.private, opener.marks), (True, {'opener': 'o'}))
        d = Director(SimpleNamespace(emit=lambda *a, **k: None), Present(), random.Random(3))
        self.assertGreater(sum(d.choose(options, 100.).kind == 'opener' for _ in range(100)), 60)


class LiveLoopTests(memory_tests.MemoryFixture):
    """The production scheduler and session with a scripted model."""
    def setUp(self):
        super().setUp()
        self.state.director = Director(self.state.trace, self.state.present, random.Random(5))
        self.trace = self.state.trace
        self.executor, self.planner = Executor(), Planner()
        self.session = Session('session', self.executor, OutputOwner(SyntheticTTS(), timing_tests.ClockSink(self.trace), self.trace),
                               self.trace, self.state)
        self.session.agency_planner = self.planner
        self.runtime = VoiceRuntime(SimpleNamespace(), SimpleNamespace(), None, self.session, self.trace)
        self.runtime.started_at = 0
        self.count = 0
        def say(snapshot, cancel):
            self.count += 1
            yield ToolCall(f'c{self.count}', 'respond_with_intent', {
                'text': f'Line number {["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"][self.count % 10]}.',
                'intent_update': None, 'next_opportunity': None, 'invitation_update': None})
        self.executor.choose = say

    def run_until(self, end):
        while self.trace.at < end:
            self.trace.at += .5
            self.runtime.audio_seen_at = self.trace.at
            self.state.present.saw_faces([{'track_id': 't', 'identity': None, 'at': self.trace.at, 'face_width_px': 90}], self.trace.at)
            self.runtime.proactive_tick()

    def test_a_callback_gets_the_comeback_and_the_settled_question_only_for_this_audience(self):
        from r3x.adapters import own_turn
        from r3x.conversation_memory import earlier_play
        from r3x.proactive import Opportunity
        sam = self.enroll('Sam')
        self.trace.at = 100.
        face = {'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}
        self.state.present.saw_faces([face], 100.)
        setup = 'I like crews who have to live with everyone they annoy.'
        question = 'Trying the new nozzle tonight?'
        rows = [('human_turn', 'Favorite show?', setup), ('human_turn', 'Oh, like you.', 'Ouch.'),
                ('reconsideration', '', question), ('human_turn', 'Sunday. We already discussed that.', 'Sunday.'),
                ('reconsideration', '', 'Will it clog?'), ('human_turn', 'Yes.', 'Oh.'),
                ('dream', '', 'Private dream.'), ('human_turn', 'Look up.', 'Nice ceiling.')]
        with self.store.transaction() as conn:
            for i, (origin, human, heard) in enumerate(rows):
                conn.execute("INSERT INTO conversation_exchanges VALUES(?, 'session', ?, NULL, ?, ?, ?, 'completed', ?)",
                             (str(i), sam, i, human, heard, origin))
            conn.execute("INSERT INTO conversation_exchanges VALUES('x','session',?,NULL,10,'','Unfinished','interrupted','reconsideration')", (sam,))
            conn.execute("INSERT INTO conversation_exchanges VALUES('y','other',?,NULL,11,'','Older','completed','reconsideration')", (sam,))
        self.state.agency.insert_beat(directing.DIRECTIONS['callback'], 100., director='callback',
                                      scope='audience', subject_person=sam, joke=True)
        event = Opportunity('test', 'session', 100., None, None, (face,), float('-inf'), False, 'reconsideration')
        self.session.process_opportunity(event, self.session.revision, lambda: True)
        self.assertEqual(self.count, 1)
        snapshot = self.executor.snapshots[-1]
        ctx = snapshot.context
        step = ctx['agency_step']
        notes = own_turn.moment(ctx, step)
        self.assertEqual(notes['earlier_play'], [
            {'you_said': setup, 'next_words': 'Oh, like you.'},
            {'you_started': question, 'next_words': 'Sunday. We already discussed that.'},
            {'you_started': 'Will it clog?', 'next_words': 'Yes.'}])
        self.assertNotIn('about_them', notes)
        self.assertFalse(earlier_play(self.store, 'session', ctx, {**step, 'scope': 'general'}))
        self.assertFalse(earlier_play(self.store, 'session', ctx, {**step, 'subject_person': 'other'}))
        self.assertFalse(earlier_play(self.store, 'session', {**ctx, 'faces': [face, {}]}, step))

    def test_a_reworded_project_question_is_replaced_before_playback(self):
        from r3x.adapters import own_turn
        from r3x.proactive import Opportunity
        sam = self.enroll('Sam')
        self.trace.at = 100.
        face = {'track_id': 'a', 'identity': sam, 'at': 100., 'face_width_px': 90}
        self.state.present.saw_faces([face], 100.)
        with self.store.transaction() as conn:
            conn.execute("""INSERT INTO conversation_exchanges VALUES('x','session',?,NULL,1,'',
                'When those nozzles arrive, are you trying carbon fiber?', 'completed','reconsideration')""", (sam,))
        self.state.agency.insert_beat(directing.DIRECTIONS['callback'], 100., director='callback',
                                      scope='audience', subject_person=sam, joke=True)
        event = Opportunity('test', 'session', 100., None, None, (face,), float('-inf'), False, 'reconsideration')
        new = 'I was promised a supporting role. Why am I holding the scenery?'
        replies = iter(['Think the carbon fiber will clog this time?', new])
        self.executor.choose = lambda s, c: iter([ToolCall('c', 'respond_with_intent',
                                                         {'text': next(replies), 'intent_update': None})])
        result = self.session.process_opportunity(event, self.session.revision, lambda: True)
        self.assertEqual(result.completed_text, [new])
        self.assertEqual(len(self.executor.snapshots), 2)
        retry = self.executor.snapshots[-1]
        brain = SimpleNamespace(lull_model='test', reasoning_effort='low', own_tier='default')
        payload = own_turn.build(brain, retry, [], retry.context)
        self.assertIn(retry.messages[-1], payload['input'])
        self.assertNotIn('clog this time', str(self.session.history_messages()))

    def heard_sound(self):
        from r3x.room_sounds import RoomSounds
        from tests.test_room_sounds import Tagger
        from r3x.capture import Frame
        from pathlib import Path
        import tempfile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        room = RoomSounds(Tagger(everything={466: .9}), Path(folder.name).resolve(), threaded=False)
        self.session.room_sounds = room
        self.trace.at = 100.
        self.trace.session_id = self.session.session_id
        room.trace = self.trace
        room.start()
        self.addCleanup(room.close)
        room.feed(Frame(bytes(64000), 98., 100., False, False))

    def test_a_bang_can_get_a_line_in_a_lull_through_the_normal_writer(self):
        from r3x.adapters import own_turn
        self.heard_sound()
        self.session.last_trusted_speech_at = self.session.last_interaction_at = 100.
        self.state.agency.human_spoke(None, 100.)
        self.state.director.person_spoke(100.)
        with mock.patch.object(moves, 'offered', return_value=([], None)):
            self.run_until(111.)
        [context] = [s.context for s in self.executor.snapshots if 'room_sound' in s.context]
        self.assertEqual(own_turn.moment(context, context['agency_step'])['room_sound']['possible_sound'], 'Bang')
        self.assertTrue(any(m['role'] == 'assistant' for m in self.session.history))
        self.assertFalse(any(m['role'] == 'user' for m in self.session.history))

    def test_a_bang_does_not_break_a_quiet_request(self):
        self.heard_sound()
        self.state.initiative.quiet = True
        self.run_until(111.)
        self.assertEqual(self.executor.snapshots, [])
        self.assertEqual(self.count, 0)

    def test_a_sound_that_expired_before_its_turn_gets_no_line(self):
        from r3x.proactive import Opportunity
        self.heard_sound()
        token = self.session.room_sounds.recent(100.).token
        self.state.agency.insert_beat('Ask about the sound.', 100., director='sound', sound_token=token)
        self.trace.at = 114.
        event = Opportunity('test', 'session', 114., None, None, (), float('-inf'), False, 'reconsideration')
        self.session.process_opportunity(event, self.session.revision, lambda: True)
        self.assertEqual(self.executor.snapshots, [])
        self.assertIsNone(self.state.agency.step(114.))

    def test_a_person_can_ask_about_the_bang_in_an_ordinary_reply(self):
        from r3x.contracts import Capture, Transcript
        self.heard_sound()
        self.trace.at = 103.
        self.session.process_turn(Capture('human', 'session', bytes(96000), 100., 103., 103.),
                                  Transcript('Did you hear that?', -.01, True), 0, memory_tests.observation())
        [snapshot] = self.executor.snapshots
        self.assertEqual(snapshot.context['room_sound']['possible_sound'], 'Bang')
        self.assertIsNone(self.session.room_sounds.recent(103.))

    def test_a_silent_person_hears_from_him_with_or_without_a_plan(self):
        def broken(facts, cancel):
            raise RuntimeError('no planner today')
        for choose in (None, broken):
            with self.subTest(planner='working' if choose is None else 'broken'):
                self.planner.choose = choose
                self.trace.at = 100.
                self.session.last_trusted_speech_at = self.session.last_interaction_at = 100.
                self.state.agency.human_spoke(None, 100.); self.state.director.person_spoke(100.)
                before = self.count
                self.run_until(160.)
                self.assertGreaterEqual(self.count - before, 2)
                self.run_until(400.)
                self.assertLessEqual(self.count - before, 12)

    def test_a_feeling_can_show_without_a_word_or_a_model_call(self):
        from r3x.performance import SimulatedGesture
        gestures = SimulatedGesture(self.trace.clock); gestures.start()
        self.session.output.gestures, self.session.output.embodiment = gestures, self.state.embodiment
        self.trace.at = 100.
        self.session._flicker('wince', 'deflated', 'normal', '')
        self.assertEqual(self.state.embodiment.sample().name, 'deflated')       # It stays on him a moment.
        self.assertEqual((self.count, self.state.present.unanswered, self.session.history_messages()), (0, 0, ()))
        self.assertFalse(self.session._processing.locked())

    def test_the_writer_cannot_decline_a_remark_he_was_sent_to_make(self):
        from r3x.adapters import own_turn
        base = {'trigger': 'reconsideration', 'conversation_intent': {'revision': 0}, 'people': [], 'faces': []}
        def reasons(move):
            step = {'kind': 'contribute', 'scope': 'general', 'director': move, 'inserted': True, 'instruction': 'x'}
            offered = own_turn.tools(grounded_tools({**base, 'agency_step': step}), {**base, 'agency_step': step})
            silent = next(t for t in offered if t['name'] == 'remain_silent')
            return set(silent['parameters']['properties']['reason']['enum'])
        self.assertEqual(reasons('musing'), {'other_addressee', 'unfinished_thought'})   # Only for a reason about them.
        self.assertIn('no_response_needed', reasons('sound'))
        self.assertIn('no_response_needed', reasons('notice'))                           # He had to look first.


if __name__ == '__main__':
    unittest.main()
