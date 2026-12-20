"""Familiarity (owner, October 31): "Each time I turn him on he greets me and comments on the telescope in
the room. There is no sense of novelty or familiarity", "we almost need a recency bias as well", and "Someone
rex sees 20 minutes apart vs 20 days apart has no current avenue of expression." What Rex keeps saying wears
out across days and rests; a view he sees most days is everyday; a greeting knows how long it has been.
Production Session, state owner and room evidence owner with fake clocks, synthetic fingerprints and a
scripted reply model; no I/O."""
import base64
from array import array
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from r3x import familiarity, jokes
from r3x.output import TextOutput
from r3x.places import Places, VIEW_EVERYDAY_DAYS
from r3x.session import Session
from r3x.speakers import SpeakerTracker
from r3x.state import CoreState
from tests import test_agency_plan as plans
from tests import test_memory_core as memory_tests
from tests.test_curiosity import Brain, CuriosityFixture, say
from tests.test_places import PlaceFixture, HALL, KITCHEN, near, unit
from tests.test_proactive import event, face
from tests.test_voice_core import Trace

DAY = familiarity.DAY
T0 = 1.7e9


def familiar(snapshot):
    return snapshot.context['right_now'].get('familiar') or {}


class TalkedAboutTests(memory_tests.MemoryFixture):
    def said(self, *lines, person=None, keep=('bret',)):
        with self.store.transaction() as conn:
            for text, at in lines:
                familiarity.record(conn, text, person, at, set(keep))

    def test_what_he_keeps_saying_wears_out_then_rests(self):
        self.said(('That telescope is pointed at the room again, Bret.', T0),
                  ('Your telescope survives another inspection.', T0 + 60), ('A lonely kettle.', T0 + 90))
        now = familiarity.context(self.store, [], T0 + 120)
        self.assertEqual(now, {'worn_out': ['telescope']})          # Once is not a habit; names never count.
        self.assertEqual(familiarity.context(self.store, [], T0 + 2 * DAY), {'used_lately': ['telescope']})
        self.assertIsNone(familiarity.context(self.store, [], T0 + 7 * DAY))   # Rested: fair game again.
        # The more he said it, the longer it rests.
        self.said(*[('The telescope again.', T0 + 10 * DAY + i) for i in range(9)])
        self.assertEqual(familiarity.context(self.store, [], T0 + 15 * DAY), {'worn_out': ['telescope']})
        self.assertIsNone(familiarity.context(self.store, [], T0 + 23 * DAY))

    def test_a_private_line_stays_with_its_audience_and_goes_when_they_are_forgotten(self):
        bret = self.enroll('Bret')
        self.said(('Still building that telescope mount?', T0), ('The telescope mount lives.', T0 + 5), person=bret)
        self.assertIsNone(familiarity.context(self.store, [], T0 + 10))     # A guest alone is not shown them.
        self.assertIn('telescope', familiarity.context(self.store, [bret], T0 + 10)['worn_out'])
        self.begin('Please forget me.')
        self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
        self.assertEqual(self.store.rows('SELECT * FROM talked_about'), [])

    def test_the_roast_writer_is_given_what_is_worn_out(self):
        picture = {'familiar': {'talked_about': {'worn_out': ['telescope']}}}
        self.assertEqual(json.loads(jokes.roast_brief('Sam', [], picture, {}))['worn_out'], ['telescope'])


class HeardLinesTests(CuriosityFixture):
    def test_his_heard_lines_count_across_sessions_and_nobody_elses_words_do(self):
        self.enroll('Bret')
        self.start(say('That telescope is aimed at the couch again.'), say('Max is guarding the telescope, I see.'))
        self.hear('Telescope, telescope, telescope. Look at my bicycle.')
        self.hear('Ha.')
        words = {r['word'] for r in self.store.rows('SELECT word FROM talked_about')}
        self.assertIn('telescope', words)
        self.assertNotIn('bicycle', words)        # A person's words are never his.
        self.assertNotIn('max', words)            # Names of pets and people are not spent by being said.
        self.start(say('Hello.'))                 # A new conversation reads it back from the store.
        self.hear('Morning.')
        self.assertEqual(familiar(self.brain.snapshots[0])['talked_about']['worn_out'][0], 'telescope')

    def test_a_line_nobody_heard_counts_for_nothing(self):
        self.enroll('Bret')
        self.brain = Brain(say('The telescope, the telescope.'))
        self.session = Session('session', self.brain, TextOutput(self.trace), self.trace, self.state)
        self.hear('Hi.')
        self.assertEqual(self.store.rows('SELECT * FROM talked_about'), [])

    def test_the_picture_says_how_familiar_the_view_is(self):
        self.enroll('Bret')
        self.state.places = SimpleNamespace(view_context=lambda: {'this_view': 'everyday', 'seen_on': '9 of the last 14 days'},
                                            context=lambda: {'status': 'recognized'})
        self.start(say('Hi.'))
        self.hear('Morning.')
        self.assertEqual(familiar(self.brain.snapshots[0])['view']['this_view'], 'everyday')


class ArrivalNoteTests(CuriosityFixture):
    def welcome(self, guest=False):
        from dataclasses import replace
        person = self.enroll('Bret')
        moment = 'the toaster represents the union'
        with self.store.transaction() as conn:
            jokes.bank(conn, 'yesterday', person, jokes.audience_key(person), moment, self.state.wall_clock()-DAY)
        self.state.current = self.state.conversation_source = None
        from r3x.performance import SimulatedGesture
        from r3x.contracts import ToolCall
        from r3x.semantics import grounded_tools
        hello = ToolCall('hello', 'respond_with_gesture', {
            'text': 'Your representative just popped up.', 'primitive': 'wink', 'target': 'unfocused',
            'intensity': 'normal', 'timing': 'with_speech', 'used_material': moment})
        self.start(say('Hello there.') if guest else hello)
        gestures = SimulatedGesture(self.trace.clock)
        gestures.start()
        self.session.output.gestures = gestures
        self.addCleanup(self.session.close)
        self.trace.at += 400
        opening = event(person, at=self.trace.at)
        if guest:
            opening = replace(opening, faces=(*opening.faces, face(self.trace.at, track='guest')))
        self.state.present.saw_faces(opening.faces, self.trace.at)
        result = self.session.process_opportunity(opening, self.session.revision, lambda: True)
        self.assertEqual(result.status, 'completed')
        self.assertEqual(len(self.brain.snapshots), 1)
        ctx = self.brain.snapshots[0].context
        if not guest:
            self.assertIn('respond_with_gesture', {t['name'] for t in grounded_tools(ctx)})
            self.assertEqual(result.completed_text, [hello.arguments['text']])
            self.assertEqual(result.gestures[0]['status'], 'simulated')
        return ctx, self.store.rows('SELECT uses FROM callback_moments')[0]['uses']

    def test_private_greeting_can_pay_off_a_shared_joke_and_rest_it(self):
        ctx, uses = self.welcome()
        self.assertNotIn('photo_memory', ctx)
        self.assertEqual(ctx['callbacks']['last_time'][0]['moment'], 'the toaster represents the union')
        self.assertEqual(uses, 1)

    def test_guest_keeps_a_private_greeting_callback_out_of_the_request(self):
        ctx, uses = self.welcome(guest=True)
        self.assertNotIn('callbacks', ctx)
        self.assertEqual(uses, 0)

    def test_the_hello_is_told_the_time_apart_what_is_worn_out_and_that_the_view_is_everyday(self):
        # October 31: the note is written before the picture of the present; it first went out without
        # the worn-out words or the view, and 5 of 6 paid hellos opened on the telescope.
        bret = self.enroll('Bret')
        wall = self.state.wall_clock()
        with self.store.transaction() as conn:
            for line in ('That telescope again.', 'The telescope, still standing guard.'):
                familiarity.record(conn, line, bret, wall - 3600, set())
            conn.execute('INSERT INTO visits VALUES(?,?,?,?)', ('v1', bret, wall - 20 * DAY - 3600, wall - 20 * DAY))
        self.state.places = SimpleNamespace(view_context=lambda: {'this_view': 'everyday', 'seen_on': '9 of the last 14 days'},
                                            context=lambda: {'status': 'recognized'})
        self.state.current = self.state.conversation_source = None
        self.start('Bret! Twenty days. I counted.')
        self.trace.at += 400
        self.state.present.saw_faces([face(self.trace.at, bret)], self.trace.at)
        result = self.session.process_opportunity(event(bret, at=self.trace.at), self.session.revision, lambda: True)
        self.assertEqual(result.status, 'completed')
        note = next(m['content'] for m in self.brain.snapshots[0].messages if 'Startup greeting' in str(m.get('content')))
        self.assertIn('You last saw them about 20 days ago (a long time: two weeks or more)', note)
        self.assertIn('Worn out lately, so not in this hello in any words: telescope', note)
        self.assertIn('This is your everyday view', note)


class WakeNoteTests(CuriosityFixture):
    def test_unmatched_view_does_not_become_a_move_in_the_greeting_or_record(self):
        bret = self.enroll('Bret')
        wake = {'woke_up': 'the view differs from before shutdown; cause unknown',
                'went_to_sleep': 'about 5 minutes ago'}
        self.state.places = SimpleNamespace(view_context=lambda: None, woke_context=lambda: wake,
            context=lambda: {'status': 'new_place', 'place': {'never_seen_before': True}})
        self.state.current = self.state.conversation_source = None
        self.start('Morning, Bret.')
        self.trace.at += 400
        self.state.present.saw_faces([face(self.trace.at, bret)], self.trace.at)
        self.session.process_opportunity(event(bret, at=self.trace.at), self.session.revision, lambda: True)
        snap = self.brain.snapshots[0]
        note = next(m['content'] for m in snap.messages if 'Startup greeting' in str(m.get('content')))
        self.assertIn('Leave the room out of this hello', note)
        self.assertNotIn('whether you changed rooms', note)
        records = self.store.rows("SELECT how, what FROM rex_events WHERE how='worked out'")
        self.assertTrue(any('cannot tell from that whether you moved' in r['what'] for r in records))
        self.assertFalse(any('you were moved' in r['what'] for r in records))

    def test_a_move_while_off_leads_the_hello_and_the_room_is_not_left_out(self):
        bret = self.enroll('Bret')
        moved = {'woke_up': 'the view differs from before shutdown; cause unknown',
                 'went_to_sleep': 'about 3 hours ago', 'went_to_sleep_in': 'workshop', 'now_in': 'living room'}
        self.state.places = SimpleNamespace(view_context=lambda: {'this_view': 'everyday', 'seen_on': '9 of the last 14 days'},
                                            woke_context=lambda: moved, context=lambda: {'status': 'recognized'})
        self.state.current = self.state.conversation_source = None
        self.start('Bret, did I change rooms?')
        self.trace.at += 400
        self.state.present.saw_faces([face(self.trace.at, bret)], self.trace.at)
        self.session.process_opportunity(event(bret, at=self.trace.at), self.session.revision, lambda: True)
        snapshot = self.brain.snapshots[0]
        note = next(m['content'] for m in snapshot.messages if 'Startup greeting' in str(m.get('content')))
        self.assertIn('You were switched off in the workshop about 3 hours ago. The view looks different now '
                      '(this looks like the living room)', note)
        self.assertNotIn('everyday view', note)       # The move is the news, not something to leave out.
        self.assertEqual(familiar(snapshot)['woke_up'], moved)


class WakeTests(PlaceFixture):
    restart = lambda self, days=1: ViewTests.restart(self, days)
    look = lambda self, vector, seconds: ViewTests.look(self, vector, seconds)

    def test_waking_somewhere_else_is_noticed_and_waking_where_he_slept_is_not(self):
        kitchen, hall = self.room('kitchen', KITCHEN), self.room('hallway', HALL)
        self.restart(0)
        self.look(near(KITCHEN, 1), 60)                       # Switched off in the kitchen...
        self.restart(3 / 24)                                  # ...and on again three hours later, in the hallway.
        self.look(near(HALL, 2), 15)
        self.assertFalse(self.places.current['sure'])  # A visual guess must not name a new room at wake.
        self.assertNotIn('now_in', self.places.woke_context())
        self.places.current['sure'] = True
        self.assertEqual(self.places.woke_context(), {
            'woke_up': 'the view differs from before shutdown; cause unknown',
            'went_to_sleep': 'about 3 hours ago', 'went_to_sleep_in': 'kitchen', 'now_in': 'hallway'})
        self.clock.now += 600
        self.assertIsNone(self.places.woke_context())         # Ten minutes on, it is old news.
        self.restart(1 / 24)                                  # Off and on again where he last was: nothing to say.
        self.look(near(HALL, 3), 15)
        self.assertEqual(self.places.woke['verdict'], 'same_place')
        self.assertIsNone(self.places.woke_context())

    def test_an_unclear_view_or_a_drive_first_claims_nothing(self):
        desk = unit(11)
        self.restart(0)
        self.look(desk, 60)
        self.restart(1 / 24)
        self.look(near(desk, 4, .53), 90)                    # About .75 alike: maybe the light, maybe not.
        self.assertEqual(self.places.woke['verdict'], 'unsure')
        self.assertIsNone(self.places.woke_context())
        self.restart(1 / 24)
        self.places.note_motion()                            # He drove off before deciding.
        self.look(unit(12), 15)
        self.assertEqual(self.places.woke['verdict'], 'drove')
        self.assertIsNone(self.places.woke_context())

    def test_a_first_run_with_nothing_kept_says_nothing(self):
        self.restart(0)
        self.look(unit(13), 30)
        self.assertIsNone(self.places.woke)
        self.assertIsNone(self.places.woke_context())


class ViewTests(PlaceFixture):
    def restart(self, days=1):
        """The next day's run: a fresh room evidence owner over the same store."""
        self.clock.now += days * DAY
        camera = SimpleNamespace(session_id='s', latest=lambda now: self.faces, hub=None)
        self.places = Places(camera, self.encoder, self.store, motion=lambda: self.moving[0],
                             clock=self.clock, wall_clock=lambda: T0 + self.clock.now)
        self.places.load()

    def look(self, vector, seconds):
        self.see(vector, int(seconds / 1.5))

    def test_a_view_seen_on_earlier_days_is_familiar_then_everyday_and_a_new_one_is_new(self):
        self.restart(0)
        desk = unit(7)
        self.look(desk, 300)
        self.assertIsNone(self.places.view_context())       # His own run never makes a view familiar.
        for day in range(1, VIEW_EVERYDAY_DAYS + 1):
            self.restart()
            self.look(near(desk, day), 30)
            if day == 1:
                self.assertEqual(self.places.view_context(), {'this_view': 'seen_before', 'seen_on': '1 of the last 14 days'})
        self.assertEqual(self.places.view_context(), {'this_view': 'everyday', 'seen_on': '4 of the last 14 days'})
        self.look(unit(8), 30)                                # Somewhere he has never been.
        self.assertEqual(self.places.view_context()['this_view'], 'new')
        self.restart(VIEW_EVERYDAY_DAYS * 5)                  # Weeks away: the old days no longer count.
        self.look(near(desk, 99), 30)
        self.assertEqual(self.places.view_context()['this_view'], 'new')

    def test_one_view_all_day_is_one_sample_and_moving_or_a_stale_check_says_nothing(self):
        self.restart(0)
        self.look(unit(9), 3600)
        self.assertEqual(len(self.store.rows('SELECT * FROM place_views')), 1)
        self.restart()
        self.moving[0] = True
        self.look(unit(9), 60)
        self.assertIsNone(self.places.view_context())        # Driving: no check.
        self.moving[0] = False
        self.look(unit(9), 15)
        self.assertEqual(self.places.view_context()['this_view'], 'seen_before')
        self.clock.now += 60
        self.assertIsNone(self.places.view_context())         # An old check is not about now.

    def test_a_rooms_saved_views_count_as_days_he_was_there(self):
        self.restart(0)
        self.room('kitchen', KITCHEN)
        self.restart()
        self.look(near(KITCHEN, 5), 15)
        self.assertEqual(self.places.view_context()['this_view'], 'seen_before')


class NewThingTests(PlaceFixture):
    """Owner, December 3 (run 86614190): "I wanted to show Rex our new christmas tree, and he saw it and named
    it, but there was no excitement simulated about the novelty." The tree stood where his November 24 photo
    of the same doorway shows shelving, and nothing told him so. A fake picture model stands in for the hosted
    one (tools/check_room_changes.py is the paid probe on his real photos)."""
    restart = lambda self, days=1: ViewTests.restart(self, days)
    look = lambda self, vector, seconds: ViewTests.look(self, vector, seconds)
    DOORWAY = unit(21)

    def home(self, folder, answers):
        """A doorway photographed nine days ago, and a picture model that answers from `answers` in turn."""
        self.restart(0)
        self.room('living room', self.DOORWAY)
        self.folder, self.asked = Path(folder), []
        (self.folder / 'home').mkdir()
        (self.folder / 'home/doorway.jpg').write_bytes(b'then')
        self.places.map.add_photo('home', None, None, self.places.namespace, self.DOORWAY, file='home/doorway.jpg')
        self.answers = list(answers)
        self.restart(9)
        self.watching()

    def watching(self):
        def changer(image, earlier, cancel):
            self.asked.append((image.data_url, [i.frame_id for i in earlier]))
            answer = self.answers.pop(0)
            if isinstance(answer, Exception): raise answer
            answer = answer if isinstance(answer, dict) else {'new': answer}
            return {kind: [{'thing': t} for t in answer.get(kind, ())] for kind in ('new', 'gone')}
        self.encoder.jpeg = lambda frame: b'now'
        self.places.photos_dir, self.places.changer = self.folder, changer

    def stand(self, vector, seconds=6):
        self.look(vector, seconds)
        self.places._compare_one()      # The worker's turn.

    def test_a_big_thing_his_earlier_photo_of_the_view_does_not_show_is_new_here(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [['lit Christmas tree']])
            self.stand(near(self.DOORWAY, 1, .95))
            self.assertEqual(len(self.asked), 1)                       # The frame beside his own earlier photo.
            self.assertTrue(self.asked[0][0].endswith(base64.b64encode(b'now').decode()))
            self.assertEqual(len(self.asked[0][1]), 1)
            view = self.places.view_context()
            self.assertEqual(view['new_here'], [{'thing': 'lit Christmas tree', 'first_noticed': 'just now'}])
            self.assertEqual(self.places.change_to_mention()['things'], ['lit Christmas tree'])
            self.stand(near(self.DOORWAY, 2, .95), 120)                # The same view is not asked about again.
            self.assertEqual(len(self.asked), 1)
            self.look(unit(22), 15)                                    # Looking somewhere else: nothing new there.
            self.assertNotIn('new_here', self.places.view_context() or {})
            self.restart(2); self.watching(); self.answers = [[]]      # Two days on it is still recent...
            self.stand(near(self.DOORWAY, 3, .95))
            self.assertEqual(self.places.view_context()['new_here'][0]['first_noticed'], 'about 2 days ago')
            self.assertIsNone(self.places.change_to_mention())         # ...but no longer a surprise to announce.
            self.restart(2); self.watching(); self.answers = [[]]      # And then it is part of the room.
            self.stand(near(self.DOORWAY, 4, .95))
            self.assertNotIn('new_here', self.places.view_context())

    def test_an_unchanged_view_a_view_with_no_earlier_photo_and_a_drive_past_say_nothing(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [[]])
            self.moving[0] = True
            self.stand(near(self.DOORWAY, 1, .95))                     # Rolling: not asked.
            self.moving[0] = False
            self.stand(unit(23))                                       # No photo of this view: not asked.
            self.assertEqual(self.asked, [])
            self.stand(near(self.DOORWAY, 1, .95))                     # Nothing changed.
            self.assertEqual(len(self.asked), 1)
            self.assertNotIn('new_here', self.places.view_context())
            self.assertEqual(self.store.rows('SELECT * FROM place_changes'), [])

    def test_a_photo_from_this_evening_is_not_how_it_was_before(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [])
            with self.store.transaction() as c:    # The only photo of the view was taken an hour ago.
                c.execute('UPDATE room_photos SET captured_at=? WHERE file IS NOT NULL', (T0 + self.clock.now - 3600,))
            self.places.load()
            self.stand(near(self.DOORWAY, 1, .95))
            self.assertEqual(self.asked, [])

    def test_a_failed_look_claims_nothing_and_they_stop_after_a_few(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [RuntimeError('no network')] * 3)
            for i in range(5):
                self.stand(near(self.DOORWAY, i, .95), 45)
            self.assertEqual(len(self.asked), 3)
            self.assertNotIn('new_here', self.places.view_context())

    def test_the_same_tree_from_another_side_is_not_news_twice_and_saying_it_closes_the_opening(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [['lit Christmas tree'], ['Christmas tree', 'red armchair']])
            other = unit(24)
            (self.folder / 'home/other.jpg').write_bytes(b'then')
            self.places.map.add_photo('home', None, None, self.places.namespace, other, file='home/other.jpg',
                                      at=T0 + self.clock.now - 5 * DAY)
            self.places.load()
            self.stand(near(self.DOORWAY, 1, .95))
            news = self.places.change_to_mention()
            news['queued'] = True                                      # His next beat is about it.
            self.assertTrue(self.places.change_open(['lit Christmas tree']))
            self.places.change_said('I was only told about the kettle.')
            self.assertTrue(self.places.change_open(['lit Christmas tree']))
            self.places.change_said('Hold on, that tree was not here before.')
            self.assertFalse(self.places.change_open(['lit Christmas tree']))   # Said: the beat is let go.
            self.stand(near(other, 2, .95), 45)
            self.assertEqual(self.places.change_to_mention()['things'], ['red armchair'])
            self.clock.now += 200                                      # Not got to in three minutes: the moment passed.
            self.assertIsNone(self.places.change_to_mention())


class GoneThingTests(PlaceFixture):
    """Owner, December 4: "would it work in reverse ... 'oh hey where did your telescope go?' mainly for large
    omissions of things that are usually there but suddenly gone", and the Christmas tree gone in January."""

    restart, look, DOORWAY = NewThingTests.restart, NewThingTests.look, NewThingTests.DOORWAY
    home, watching, stand = NewThingTests.home, NewThingTests.watching, NewThingTests.stand

    def second_day(self, days_ago=4):
        (self.folder / 'home/again.jpg').write_bytes(b'then too')
        self.places.map.add_photo('home', None, None, self.places.namespace, near(self.DOORWAY, 50, .97),
                                  file='home/again.jpg', at=T0 + self.clock.now - days_ago * DAY)
        self.places.load()

    def test_a_big_thing_photos_from_two_earlier_days_show_is_gone_from_here(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [{'gone': ['telescope']}])
            self.second_day()
            self.stand(near(self.DOORWAY, 1, .95))
            self.assertEqual(len(self.asked[0][1]), 2)                 # Both earlier days beside the frame.
            view = self.places.view_context()
            self.assertEqual(view['gone_from_here'], [{'thing': 'telescope', 'first_noticed': 'just now'}])
            self.assertNotIn('new_here', view)
            news = self.places.change_to_mention()
            self.assertEqual((news['new'], news['gone'], news['things']), ([], ['telescope'], ['telescope']))
            self.places.change_said('Where did your telescope go?')
            self.assertIsNone(self.places.change_to_mention())

    def test_a_missing_fixture_he_never_mentioned_gets_another_chance_next_visit(self):
        from r3x.familiarity import record
        with TemporaryDirectory() as folder:
            self.home(folder, [{'gone': ['telescope on tripod']}])
            self.second_day()
            self.places._note_change(array('f', unit(24)), [], ['large silver objects'])
            self.restart(4)
            self.watching()
            self.stand(near(self.DOORWAY, 1, .95))
            self.places.change_to_mention()['queued'] = True
            self.restart(2)
            self.watching()
            self.answers = [{'new': ['cardboard box'], 'gone': ['large telescope on tripod']}]
            self.stand(near(self.DOORWAY, 2, .95))
            self.clock.now += 190
            self.places.change_said('A cardboard box!')
            self.assertEqual(self.places.change_to_mention()['things'], ['large telescope on tripod'])
            with self.store.transaction() as conn:
                record(conn, 'Where did the telescope go?', None, T0 + self.clock.now)
            self.restart(0)
            self.watching()
            self.answers = [{'gone': ['telescope']}]
            self.stand(near(self.DOORWAY, 3, .95))
            self.assertIsNone(self.places.change_to_mention())

    def test_there_on_one_earlier_day_only_is_not_usually_there(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [{'gone': ['moving box']}])
            self.stand(near(self.DOORWAY, 1, .95))
            self.assertEqual(len(self.asked), 1)
            self.assertNotIn('gone_from_here', self.places.view_context())
            self.assertIsNone(self.places.change_to_mention())

    def test_how_the_room_is_now_becomes_what_later_looks_are_compared_with(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [['lit Christmas tree']])
            self.stand(near(self.DOORWAY, 1, .95))
            kept = self.store.rows("SELECT id,file FROM room_photos WHERE source='kept'")
            self.assertEqual(len(kept), 1)                             # The frame with the tree is a photo now.
            self.assertEqual((self.folder / kept[0]['file']).read_bytes(), b'now')
            # Five days on, past its three days as news, the model is shown the tree photo first; even if it
            # named the tree again, a thing he already noticed is not a surprise twice.
            self.restart(5); self.watching(); self.answers = [['Christmas tree']]
            self.stand(near(self.DOORWAY, 2, .95))
            self.assertEqual(self.asked[-1][1][0], 'room-photo:' + kept[0]['id'])
            self.assertIsNone(self.places.change_to_mention())

    def test_an_unchanged_view_is_kept_once_a_day_and_only_the_newest_few(self):
        with TemporaryDirectory() as folder:
            self.home(folder, [[]])
            self.stand(near(self.DOORWAY, 1, .95))
            count = lambda: self.store.rows("SELECT COUNT(*) n FROM room_photos WHERE source='kept'")[0]['n']
            self.assertEqual(count(), 1)
            self.restart(0); self.watching(); self.answers = [[]]      # Restarted the same evening: not kept again.
            self.stand(near(self.DOORWAY, 2, .95))
            self.assertEqual(count(), 1)
            for day in range(6):
                self.restart(); self.watching(); self.answers = [[]]
                self.stand(near(self.DOORWAY, 10 + day, .97))
            self.assertEqual(count(), 4)
            self.assertEqual(len(list((self.folder / 'home').glob('*.jpg'))), 5)   # The four, and his first photo.


class NewThingBeatTests(memory_tests.MemoryFixture):
    setup_owner, tick = plans.PlanTests.setup_owner, plans.PlanTests.tick

    def noticing(self, things):
        news = [{'new': things, 'gone': [], 'things': things, 'at': 0., 'queued': False}]
        self.state.places = SimpleNamespace(
            view_context=lambda: None, woke_context=lambda: None, context=lambda: None, news=news,
            change_to_mention=lambda: next((n for n in news if not n['queued']), None),
            change_open=lambda t: any(n['things'] == list(t) for n in news),
            change_said=lambda text: news.clear() if 'tree' in text else None)
        return news

    def test_a_missing_thing_gets_its_own_words(self):
        from r3x.session import GONE_THING_BEAT, NEW_THING_BEAT, change_beat
        self.assertEqual(change_beat({'new': [], 'gone': ['telescope']}), GONE_THING_BEAT.format(things='telescope'))
        both = change_beat({'new': ['green sofa'], 'gone': ['telescope']})
        self.assertEqual(both, NEW_THING_BEAT.format(things='green sofa') + ' ' + GONE_THING_BEAT.format(things='telescope'))

    def test_a_new_thing_in_the_room_becomes_his_next_beat(self):
        from r3x.session import NEW_THING_BEAT
        self.setup_owner()
        self.tick(100)                                                 # A goal is under way.
        goal = self.state.agency.record['id']
        news = self.noticing(['lit Christmas tree'])
        self.tick(self.trace.at + 9)                                   # The next lull: it goes ahead of the goal's beats.
        record = self.state.agency.record
        step = record['steps'][record['cursor'] - 1]
        self.assertEqual(step['instruction'], NEW_THING_BEAT.format(things='lit Christmas tree'))
        self.assertEqual(step['new_thing'], ['lit Christmas tree'])
        self.assertTrue(news[0]['queued'])
        self.assertEqual(record['outcomes'][-1]['status'], 'completed')   # He brought it up.
        self.assertEqual(record['id'], goal)                           # The goal carries on.

    def test_an_unheard_missing_object_question_waits_through_one_interruption(self):
        self.setup_owner()
        self.tick(100)
        news = self.noticing(['telescope'])
        news[0].update(new=[], gone=['telescope'])
        def interrupt(snapshot, cancel):
            self.session.note_speech(self.trace.at, sustained=True)
            cancel.check()
            yield 'Never heard.'
        self.executor.choose = interrupt
        self.assertEqual(self.tick(self.trace.at + 9).status, 'interrupted')
        self.state.agency.human_spoke(None, self.trace.at + 1)
        self.executor.choose = lambda s, c: iter(['Where did the telescope go?'])
        self.assertEqual(self.tick(self.trace.at + 30).status, 'completed')
        record = self.state.agency.record
        step = record['steps'][record['cursor'] - 1]
        self.assertEqual(step['new_thing'], ['telescope'])
        self.assertEqual(record['outcomes'][-1]['heard_text'], 'Where did the telescope go?')

    def test_the_beat_is_let_go_once_it_has_been_said(self):
        from r3x.session import NEW_THING_BEAT
        self.setup_owner()
        self.tick(100)
        news = self.noticing(['lit Christmas tree'])
        news[0]['queued'] = True
        self.assertTrue(self.state.agency.insert_beat(NEW_THING_BEAT.format(things='lit Christmas tree'), self.trace.at,
                                                      new_thing=['lit Christmas tree']))
        self.session._talked_about('Wait, that tree is new.', {}, 'turn')   # His reply got there first.
        self.assertEqual(news, [])
        self.tick(self.trace.at + 9)
        self.assertIn('new_thing_said', [o.get('revision_reason') for o in self.state.agency.record['outcomes']])


class VisitTests(memory_tests.MemoryFixture):
    def setUp(self):
        super().setUp()
        self.state.wall_clock = lambda: T0 + self.state.trace.at
        with self.store.transaction() as conn:
            self.jordan = self.store.add_person(conn, 'Jordan', [], None)

    def stay(self, state, person, seconds):
        """Recognized by face every ten seconds for this long."""
        for _ in range(int(seconds / 10) + 1):
            state.trace.at += 10
            state.present.saw_faces([face(state.trace.at, person)], state.trace.at)
            state.note_visits(state.trace.at)

    def test_a_greeting_hears_how_long_it_has_been_and_how_often_they_come(self):
        self.stay(self.state, self.jordan, 120)
        self.state.trace.at += 20 * DAY
        self.stay(self.state, self.jordan, 20)
        self.assertEqual(self.state.last_visit(self.jordan), {'last_here': 'about 20 days ago',
            'absence': 'a long time: two weeks or more', 'days_here_lately': '0 of the last 14 days'})
        self.stay(self.state, self.jordan, 60)
        self.state.trace.at += 600                            # Gone ten minutes, then back.
        self.stay(self.state, self.jordan, 20)
        back = self.state.last_visit(self.jordan)
        self.assertEqual(back['absence'], 'barely gone: they were here minutes ago')
        self.assertEqual(back['days_here_lately'], '1 of the last 14 days')

    def test_visits_outlast_a_restart(self):
        self.stay(self.state, self.jordan, 60)
        later = CoreState(self.store, SpeakerTracker(memory_tests.NS), Trace())
        later.trace.at = self.state.trace.at + 4 * 3600
        later.wall_clock = lambda: T0 + later.trace.at
        self.stay(later, self.jordan, 20)
        self.assertEqual(later.last_visit(self.jordan)['absence'], 'back the same day')

    def test_the_arrival_carries_it_and_no_record_claims_nothing(self):
        self.assertNotIn('last_visit', self.state.opportunity_context(event(self.jordan))['visual_arrival'])
        self.stay(self.state, self.jordan, 60)
        self.state.trace.at += 3 * DAY
        self.stay(self.state, self.jordan, 10)
        arrival = self.state.opportunity_context(event(self.jordan, at=self.state.trace.at))['visual_arrival']
        self.assertEqual(arrival['last_visit']['absence'], 'a few days')

    def test_the_conversation_record_stands_in_before_visits_were_kept(self):
        with self.store.transaction() as conn:
            conn.execute("INSERT INTO conversation_exchanges VALUES('x','old',?,NULL,?,'Hi.','Hello.','completed','conversation')",
                         (self.jordan, T0 + self.state.trace.at - 2 * DAY))
        self.stay(self.state, self.jordan, 10)
        self.assertEqual(self.state.last_visit(self.jordan)['last_here'], 'about 2 days ago')

    def test_forgetting_someone_removes_their_visits(self):
        bret = self.enroll('Bret')
        self.stay(self.state, bret, 30)
        self.assertTrue(self.store.rows('SELECT * FROM visits WHERE person_id=?', (bret,)))
        self.begin('Please forget me.')
        self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
        self.assertEqual(self.store.rows('SELECT * FROM visits WHERE person_id=?', (bret,)), [])
