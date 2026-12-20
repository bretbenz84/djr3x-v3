"""What happened to Rex: events grouped into experiences (docs/OWN_THREAD_PROPOSAL.md, step 4 widened,
December 12).

Session 3725e26f: he found the Christmas tree, rolled toward it and was stopped; seven minutes later, in
another room, he could not say what he thought of it. The drive receipt below is that session's, copied
from its log; the room photos are rows like the ones his database held.

Production state owner, store and Session with fake clocks, a scripted reply model and a scripted
reflection model; temporary databases and folders; no I/O. Nothing here shows what a real reply model
chooses to say about an experience, whether it looks back or links a remark, or how any of it sounds.
"""
import base64
import json
from types import SimpleNamespace
from uuid import uuid4

from r3x import experience, preferences
from r3x.contracts import ToolCall
from r3x.scene import SceneImage
from r3x.semantics import grounded_tools, validate
from tests.test_curiosity import say
from tests.test_rex_tastes import DAY, T0, TasteFixture, no_change, taste

PNG = base64.b64encode(b'\x89PNG\r\n\x1a\n' + bytes(64)).decode()
# Session 3725e26f, 447 s: the search succeeded, the approach was stopped by a stop word.
TREE_RECEIPT = {
    'request_id': 'b35be6ab:call_d21fadf6', 'status': 'cancelled', 'reason': 'stop_requested',
    'steps': [{'action': 'seek', 'description': 'Christmas tree', 'status': 'completed', 'reason': 'found',
               'note': 'lit Christmas tree on right side', 'turned_deg': 103.4, 'looks': 2, 'vision_calls': 2},
              {'action': 'approach', 'target': 'sought', 'status': 'cancelled', 'reason': 'stop_requested',
               'travelled_m': 1.49}],
    'started_at': 73646.4, 'finished_at': 73667.9, 'travelled_m': 1.49, 'turned_deg': 103.4,
    'medium': 'drive_controller', 'evidence': 'firmware done results, odometry and IMU heading; no visual confirmation'}
TREE_PHOTO = 'Living room with a decorated Christmas tree, wall art and cat tree, beside a doorway leading to a bedroom.'
HOME = {'building_id': 'home', 'room_id': None, 'room': None, 'sure': False, 'spot_id': 'cfda990c'}


def small_turn():
    return {'request_id': uuid4().hex, 'status': 'completed', 'reason': None, 'finished_at': 1.,
            'steps': [{'action': 'turn', 'status': 'completed', 'turned_deg': 90.}]}


def trip_to(room, status='completed', reason=None):
    return {'request_id': uuid4().hex, 'status': status, 'reason': reason, 'finished_at': 1.,
            'steps': [{'action': 'go_to', 'description': room, 'status': status, 'reason': reason}]}


class ExperienceFixture(TasteFixture):
    def setUp(self):
        super().setUp()
        self.pictures = self.path.parent / 'experience-photos'
        self.state.experience_dir = self.pictures
        with self.store.transaction() as conn:
            conn.execute("INSERT INTO buildings(id,name,created_at) VALUES('home','home',?)", (T0 - 30 * DAY,))

    def keep(self, receipt, person=None, place=HOME, asked='Find the Christmas tree and go to the Christmas tree.',
             why='Bret asked me to find the Christmas tree and go to it.', own=False, picture=None, request=None):
        with self.store.transaction() as conn:
            return experience.trip(conn, session_id='visit', request_id=request or uuid4().hex, receipt=receipt, why=why,
                                   asked=asked, own=own, person=person, place=place, wall=self.wall, picture=picture)

    def photo(self, description, at, file=None):
        with self.store.transaction() as conn:
            conn.execute('INSERT INTO room_photos(id,building_id,namespace,vector,file,description,captured_at,source) '
                         "VALUES(?,?,?,?,?,?,?,'seen')", (uuid4().hex, 'home', 'test', b'', file, description, at))

    def offered(self, said='', recent='', person=None):
        part, private = experience.context(self.store, said, recent, person, self.wall)
        return part or {}, private

    def one(self, experience_id, person=None):
        row = self.store.rows('SELECT * FROM rex_experiences WHERE id=?', (experience_id,))[0]
        return experience.render(self.store, row, person, self.wall)


class RecordTests(ExperienceFixture):
    def test_the_tree_run_is_one_experience_with_how_he_knows_each_part(self):
        tree = self.keep(TREE_RECEIPT)
        self.photo(TREE_PHOTO, self.wall + 30)                                  # Taken where he stopped.
        self.photo('Living room with lit Christmas tree left, open doorway to a bedroom center.', self.wall - 9 * DAY)
        self.photo('Kitchen with granite island, sink and cabinets.', self.wall - 9 * DAY)
        self.wall += 404                                                        # The workshop question.
        shown = self.one(tree)
        self.assertEqual((shown['what'], shown['whose_idea']), ('looking for Christmas tree', 'someone asked'))
        self.assertEqual(shown['their_words'], 'Find the Christmas tree and go to the Christmas tree.')
        events = [(e['how'], e['what']) for e in shown['events']]
        self.assertEqual(events[0], ('did', 'looked for Christmas tree and found it'))
        self.assertEqual(events[1], ('saw', 'lit Christmas tree on right side'))
        self.assertEqual(events[2], ('did', 'rolled 1.5 m toward it: stopped when told to stop'))
        self.assertEqual(events[3], ('saw', 'a picture you took there then shows: ' + TREE_PHOTO))
        self.assertEqual(events[4][0], 'knew before')
        self.assertIn('1 of your earlier pictures', events[4][1])               # The kitchen names no tree.
        self.assertIn('about 9 days before', events[4][1])
        self.assertNotIn('ran into', json.dumps(shown))                         # Nothing he was not told or shown.
        self.assertEqual(shown['when'], 'about 5 minutes ago')

    def test_small_moves_fade_and_trips_toward_something_are_kept(self):
        self.assertIsNone(self.keep(small_turn()))
        came = {'request_id': 'r', 'status': 'completed', 'finished_at': 1.,
                'steps': [{'action': 'approach', 'target': 'nearest_person', 'status': 'completed', 'travelled_m': 1.2}]}
        self.assertIsNone(self.keep(came))                                      # "Come here", done: routine.
        blocked = self.keep({**came, 'status': 'partial', 'reason': 'path_blocked', 'steps': [
            {**came['steps'][0], 'status': 'partial', 'reason': 'path_blocked', 'travelled_m': .4}]})
        self.assertEqual(self.one(blocked)['events'][0]['what'],
                         'rolled 0.4 m toward the person there: stopped part of the way (something was in the way)')
        missed = self.keep({'request_id': 'm', 'status': 'failed', 'reason': 'not_seen', 'finished_at': 1., 'steps': [
            {'action': 'seek', 'description': 'the lantern', 'status': 'failed', 'reason': 'not_seen', 'note': 'no match'}]})
        self.assertEqual(self.one(missed)['events'], [{'how': 'did', 'what': 'looked for the lantern and did not find it'}])

    def test_room_guesses_and_stationary_retries_are_not_remembered_as_arrivals(self):
        for fields, expected in [({'ask_if_this_is': 'foyer', 'travelled_m': 3.5}, 'without confirmation'),
                                 ({'reason': 'already_here', 'travelled_m': 0.}, 'did not roll')]:
            receipt = trip_to('foyer')
            receipt['steps'] = [dict(action='go_to', room='foyer', status='completed', **fields)]
            shown = self.one(self.keep(receipt))
            self.assertEqual(shown['what'], 'going to foyer')
            self.assertIn(expected, shown['events'][0]['what'])
            self.assertNotIn('got to', shown['events'][0]['what'])

    def test_the_tenth_trip_to_the_kitchen_is_not_a_tenth_memory(self):
        first = self.keep(trip_to('kitchen'))
        for _ in range(9):
            self.wall += 600
            self.assertEqual(self.keep(trip_to('kitchen')), first)
        shown = self.one(first)
        self.assertEqual((shown['times_lately'], len(shown['events'])), (10, 1))
        self.assertNotEqual(self.keep(trip_to('kitchen', 'partial', 'path_blocked')), first)   # A trip that went wrong is its own.

    def test_a_receipt_seen_twice_adds_nothing(self):
        tree = self.keep(TREE_RECEIPT, request='one')
        self.assertEqual(self.keep(TREE_RECEIPT, request='one'), tree)
        self.assertEqual(len(self.one(tree)['events']), 3)

    def test_looks_of_one_room_and_day_are_one_experience(self):
        place = {**HOME, 'room_id': 'w', 'room': 'workshop', 'sure': True}
        with self.store.transaction() as conn:
            looks = {experience.look(conn, session_id='visit', observation_id=f'o{i}', description=f'A telescope, view {i}.',
                                     uncertainty='clear enough', question='What do you see?', person=None, place=place,
                                     wall=self.wall + i) for i in range(8)}
        self.assertEqual(len(looks), 1)
        shown = self.one(looks.pop())
        self.assertEqual((shown['what'], shown['where'], len(shown['events'])), ('looks you took in the workshop', 'workshop', 6))
        self.assertEqual(shown['events'][-1], {'how': 'saw', 'what': 'A telescope, view 7.', 'sure': 'clear enough'})

    def test_a_corrected_or_withdrawn_look_is_corrected_here_too(self):
        with self.store.transaction() as conn:
            looks = experience.look(conn, session_id='visit', observation_id='o1', description='A red kettle on the bench.',
                                    person=None, place=HOME, wall=self.wall)
            experience.look(conn, session_id='visit', observation_id='o2', description='A telescope.', person=None,
                            place=HOME, wall=self.wall + 1)
            experience.look_corrected(conn, 'o1', 'A red watering can on the bench.', 'they said so')
            experience.look_corrected(conn, 'o2')
        self.assertEqual(self.one(looks)['events'], [{'how': 'saw', 'what': 'A red watering can on the bench.',
                                                      'sure': 'they said so'}])
        self.assertEqual(self.offered('the kettle')[0].get('the_talk_brings_up'), None)
        with self.store.transaction() as conn:
            experience.look_corrected(conn, 'o1')
        self.assertEqual(self.store.rows('SELECT id FROM rex_experiences'), [])   # Nothing left of it.

    def test_a_room_nobody_confirmed_is_said_to_be_a_guess(self):
        tree = self.keep(TREE_RECEIPT, place={**HOME, 'room_id': 'l', 'room': 'living room', 'sure': False})
        self.assertEqual(self.one(tree)['where'], 'living room (your guess; nobody confirmed the room)')

    def test_something_new_in_a_known_view_is_noted_once(self):
        place = {**HOME, 'room_id': 'l', 'room': 'living room', 'sure': True}
        with self.store.transaction() as conn:
            new = experience.change(conn, session_id='visit', new=['Christmas tree'], gone=['floor lamp'], place=place, wall=self.wall)
            again = experience.change(conn, session_id='visit', new=['Christmas tree'], gone=['floor lamp'], place=place, wall=self.wall + 60)
        self.assertIsNone(again)
        shown = self.one(new)
        self.assertEqual(shown['what'], 'something new in the living room: Christmas tree')
        self.assertEqual([e['how'] for e in shown['events']], ['saw', 'worked out'])

    def test_what_he_was_told_stays_told_and_keeps_its_audience(self):
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT)                                          # Nobody's private memory was in play.
        with self.store.transaction() as conn:
            experience.told(conn, tree, text='You just ran into the Christmas tree.', told_by=bret, person=bret,
                            turn_id='t', wall=self.wall)
            experience.told(conn, tree, text='That tree is fake.', told_by=None, person=None, turn_id='u', wall=self.wall)
        mine = self.store.rows('SELECT * FROM rex_experiences')[0]
        with_bret = experience.render(self.store, mine, bret, self.wall, {bret: 'Bret'})['events']
        self.assertIn({'how': 'told', 'what': 'You just ran into the Christmas tree.', 'who': 'Bret'}, with_bret)
        self.assertIn({'how': 'told', 'what': 'That tree is fake.', 'who': 'someone'}, with_bret)
        with_guest = experience.render(self.store, mine, None, self.wall)['events']
        self.assertNotIn('ran into', json.dumps(with_guest))                    # Bret's words stay with Bret.
        self.assertIn({'how': 'saw', 'what': 'lit Christmas tree on right side',
                       'sure': 'a note from your search camera; it can be wrong'}, with_guest)
        self.assertNotIn('ran', json.loads(mine['words']))                      # A report never widens what finds it.


class OfferTests(ExperienceFixture):
    def test_asking_about_it_brings_it_back_after_twenty_other_things(self):
        tree = self.keep(TREE_RECEIPT)
        for i in range(20):
            self.wall += 900
            self.keep(trip_to(f'room {i}'))
        part, _ = self.offered('What did you think of the Christmas tree?')
        self.assertNotIn(tree, [e['experience_id'] for e in part['lately']])    # Five hours on, it is not "lately".
        self.assertEqual([e['experience_id'] for e in part['the_talk_brings_up']], [tree])
        # "The one you saw earlier": nothing in these words names it, the talk just before does.
        part, _ = self.offered('No, I mean the one you saw earlier.', recent='What did you think of the Christmas tree?')
        self.assertEqual([e['experience_id'] for e in part['the_talk_brings_up']], [tree])
        self.assertNotIn('the_talk_brings_up', self.offered('How are you today?')[0])

    def test_at_most_three_lately_newest_first(self):
        ids = []
        for i in range(5):
            self.wall += 60
            ids.append(self.keep(trip_to(f'room {i}')))
        part, private = self.offered()
        self.assertEqual([e['experience_id'] for e in part['lately']], ids[:1:-1])
        self.assertFalse(private)
        self.assertEqual(self.offered('Tell me a joke.')[0].keys(), {'meaning', 'lately'})

    def test_a_private_experience_is_offered_only_with_its_person(self):
        bret, jeff = self.enroll('Bret'), self.enroll('Jeff', vector=(0., 1., 0.))
        self.keep(TREE_RECEIPT, person=bret)
        self.assertEqual(self.offered('the Christmas tree', person=jeff), ({}, False))
        self.assertEqual(self.offered('the Christmas tree'), ({}, False))
        part, private = self.offered(person=bret)
        self.assertEqual((len(part['lately']), private), (1, True))

    def test_it_survives_a_restart_and_goes_after_a_fortnight(self):
        from r3x.memory import Memory
        tree = self.keep(TREE_RECEIPT)
        self.store.close()
        self.store = self.state.store = Memory(self.path)
        self.store.start()
        self.wall += 13 * DAY
        self.assertEqual(self.offered('that Christmas tree')[0]['the_talk_brings_up'][0]['experience_id'], tree)
        self.wall += 2 * DAY
        self.assertEqual(self.offered('that Christmas tree'), ({}, False))
        self.state.experience_tick('later', {})
        self.assertEqual(self.store.rows('SELECT id FROM rex_experiences'), [])

    def test_forgetting_a_person_takes_what_happened_with_them_and_what_names_them(self):
        bret, jeff = self.enroll('Bret'), self.enroll('Jeff', vector=(0., 1., 0.))
        private = self.keep(TREE_RECEIPT, person=jeff, picture=lambda note: experience.save_picture(
            self.pictures, SceneImage('f', 0., 'data:image/png;base64,' + PNG)))
        named = self.keep({**trip_to('kitchen'), 'steps': [{'action': 'approach', 'description': 'Jeff at the counter',
                                                            'status': 'partial', 'reason': 'path_blocked'}],
                           'status': 'partial'}, why='Wanted a word with Jeff.')
        other = self.keep(trip_to('workshop'), person=bret)
        self.assertEqual(len(list(self.pictures.iterdir())), 1)
        self.begin('Forget everything about me.', (0., 1., 0.))               # Jeff's own voice.
        self.assertEqual(self.call('forget_person', {'person_id': jeff}).outcome, 'ok')
        self.assertEqual([r['id'] for r in self.store.rows('SELECT id FROM rex_experiences')], [other])
        self.assertEqual(list(self.pictures.iterdir()), [])                     # His kept picture went with it.
        self.assertNotIn(private, (named, other))

    def test_a_failed_note_never_reaches_the_turn_and_nothing_moves_the_revision(self):
        before = self.store.revision
        self.state.actions.begin('req', 'drive_base', 'find it', 'turn', 'room', 1.)
        self.assertIsNotNone(self.state.experience_trip('visit', TREE_RECEIPT))
        self.assertEqual(self.store.revision, before)                           # A reply in flight keeps its view.
        self.state.places = type('Broken', (), {'where': lambda self: 1 / 0})()
        self.assertIsNotNone(self.state.experience_trip('visit', {**TREE_RECEIPT, 'request_id': 'again'}))
        self.state.frozen = True
        self.assertIsNone(self.state.experience_trip('visit', TREE_RECEIPT))    # An evaluation writes nothing.


class SessionTests(ExperienceFixture):
    def lived(self, snapshot):
        return snapshot.context.get('experiences') or {}

    def test_asked_what_he_thought_he_has_the_experience_in_one_generation(self):
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret)
        self.photo(TREE_PHOTO, self.wall + 30)
        self.wall += 404
        self.start('Festive. All those lights.')
        self.hear('Well, that was fun. What did you think of the Christmas tree?')
        self.assertEqual(len(self.brain.snapshots), 1)                          # No look, no second call.
        shown = self.lived(self.brain.snapshots[0])['lately'][0]
        self.assertEqual(shown['experience_id'], tree)
        self.assertIn(TREE_PHOTO, json.dumps(shown))
        names = {d['name'] for d in grounded_tools(self.brain.snapshots[0].context)}
        self.assertIn('forget_experience', names)
        self.assertNotIn('look_back', names)                                    # That photo's file is not on disk here.
        offered = [r for r in self.trace.rows if r['event'] == 'experiences_offered']
        self.assertEqual(offered[0]['lately'], [tree])
        self.assertEqual(self.store.rows('SELECT aired_at FROM rex_experiences')[0]['aired_at'], None)
        self.hear('Still thinking about that tree?')
        self.assertIsNone(self.store.rows('SELECT aired_at FROM rex_experiences')[0]['aired_at'])   # "Huh." names nothing.

    def test_his_own_heard_line_about_it_means_it_has_been_talked_about(self):
        self.keep(TREE_RECEIPT)
        self.start('I found it, and then the tree found me.')
        self.hear('You just ran into the Christmas tree.')
        self.assertEqual(self.store.rows('SELECT aired_at FROM rex_experiences')[0]['aired_at'], self.wall)

    def test_a_remark_joins_the_experience_only_when_the_reply_says_which(self):
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret)
        about = lambda text, link: ToolCall(uuid4().hex, 'respond_with_intent', {
            'text': text, 'intent_update': None, 'asked_about': None, 'invitation_update': None,
            'next_opportunity': None, 'about_experience': link})
        self.start(about('Then the tree found me.', tree), about('Mm.', None), about('Sure.', 'not-an-id'))
        self.hear('You just ran into the Christmas tree.')
        self.hear('And the game is on at seven.')                               # Television: answered, linked to nothing.
        self.hear('Also it was a dragon.')                                      # An id he was never shown.
        told = self.store.rows("SELECT what, told_by, person_id FROM rex_events WHERE how='told'")
        self.assertEqual(told, [{'what': 'You just ran into the Christmas tree.', 'told_by': bret, 'person_id': bret}])
        self.assertEqual([r['experience_id'] for r in self.trace.rows if r['event'] == 'experience_not_offered'], ['not-an-id'])
        validate('respond_with_intent', about('x', None).arguments)
        validate('respond_with_intent', say('x').arguments)                     # Scripted callers may leave it out.

    def test_looking_back_shows_him_his_own_picture_and_takes_no_fresh_look(self):
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret, picture=lambda note: experience.save_picture(
            self.pictures, SceneImage('frame', 0., 'data:image/png;base64,' + PNG)))
        self.wall += 404
        self.start(ToolCall('look', 'look_back', {'say_first': 'Hmm.', 'experience_id': tree}), 'Tall, lit, a bit much.')
        delivery = self.hear('What did the Christmas tree look like?')
        first, second = self.brain.snapshots
        self.assertIn('look_back', {d['name'] for d in grounded_tools(first.context)})
        self.assertEqual(first.images, ())
        self.assertEqual([i.data_url for i in second.images], ['data:image/png;base64,' + PNG])
        result = json.loads(second.continuation[-1]['output'])
        self.assertEqual((result['outcome'], result['data']['pictures'][0]['note']), ('ok', 'lit Christmas tree on right side'))
        self.assertIn('not what is in front of you now', result['data']['meaning'])
        self.assertIn('Tall, lit, a bit much.', ' '.join(delivery.completed_text))
        self.assertEqual([r for r in self.trace.rows if r['event'] == 'inspection_result'], [])

    def test_a_look_at_the_thing_from_earlier_is_a_look_back_not_a_new_picture(self):
        # December 13 (paid probe): "What color were the lights on the tree?" got a fresh look at the workshop.
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret, picture=lambda note: experience.save_picture(
            self.pictures, SceneImage('frame', 0., 'data:image/png;base64,' + PNG)))
        self.wall += 404
        self.start(ToolCall('look', 'inspect_view', {'say_first': 'Hmm.', 'seen_earlier': tree, 'direction': 'current',
                                                     'question': 'What color are the lights?', 'next_opportunity': None}),
                   'Warm white, mostly.')
        self.session.output.inspection = SimpleNamespace(directions=('current',), close=lambda: None, cancel=lambda: None)
        delivery = self.hear('What color were the lights on the tree?')
        first, second = self.brain.snapshots
        look = next(d for d in grounded_tools(first.context) if d['name'] == 'inspect_view')
        self.assertEqual(look['parameters']['properties']['seen_earlier']['enum'], [None, tree])
        self.assertEqual(list(look['parameters']['properties'])[:2], ['say_first', 'seen_earlier'])   # Asked before where.
        self.assertEqual([i.data_url for i in second.images], ['data:image/png;base64,' + PNG])
        self.assertIn('Warm white, mostly.', ' '.join(delivery.completed_text))
        self.assertEqual([r for r in self.trace.rows if r['event'] in {'inspection_result', 'inspection_requested'}], [])
        self.assertEqual([r['name'] for r in self.trace.rows if r['event'] == 'tool_result'][-1], 'look_back')

    def test_a_look_back_with_no_picture_answers_from_the_notes(self):
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret)
        self.start(ToolCall('look', 'inspect_view', {'say_first': 'Hmm.', 'seen_earlier': tree, 'direction': 'current',
                                                     'question': 'Did I hit it?', 'next_opportunity': None}),
                   'I was told to stop, and I stopped.')
        self.session.output.inspection = SimpleNamespace(directions=('current',), close=lambda: None, cancel=lambda: None)
        delivery = self.hear('Did you actually hit the tree?')
        second = self.brain.snapshots[-1]
        result = json.loads(second.continuation[-1]['output'])
        self.assertEqual((result['outcome'], result['data']['pictures'], second.images), ('ok', [], ()))
        self.assertIn('No picture was kept', result['data']['meaning'])
        self.assertIn('I was told to stop', ' '.join(delivery.completed_text))

    def test_the_look_tool_asks_nothing_new_when_nothing_happened(self):
        self.enroll('Bret')
        self.start('Nothing much.')
        self.session.output.inspection = SimpleNamespace(directions=('current',), close=lambda: None, cancel=lambda: None)
        self.hear('What have you been doing?')
        look = next(d for d in grounded_tools(self.brain.snapshots[-1].context) if d['name'] == 'inspect_view')
        self.assertEqual(look['parameters']['properties']['seen_earlier']['enum'], [None])

    def test_an_experience_can_be_dropped_and_its_picture_goes(self):
        tree = self.keep(TREE_RECEIPT, picture=lambda note: experience.save_picture(
            self.pictures, SceneImage('frame', 0., 'data:image/png;base64,' + PNG)))
        self.start(ToolCall('drop', 'forget_experience', {'experience_id': tree}), 'Gone.')
        self.hear('That never happened. Forget about the Christmas tree.')
        self.assertEqual(self.store.rows('SELECT id FROM rex_experiences'), [])
        self.assertEqual(list(self.pictures.iterdir()), [])
        self.assertNotIn('experiences', self.brain.snapshots[-1].context)

    def test_only_an_experience_this_request_showed_can_be_used(self):
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret)
        self.begin('Forget the tree.')
        refused = self.state.execute(ToolCall('c', 'forget_experience', {'experience_id': tree}), self.store.revision,
                                     __import__('r3x.contracts', fromlist=['Cancellation']).Cancellation(), context={})
        self.assertEqual((refused.outcome, refused.reason), ('rejected', 'ExperienceNotOffered'))
        self.assertEqual(len(self.store.rows('SELECT id FROM rex_experiences')), 1)


class SearchPictureTests(ExperienceFixture):
    def test_the_search_cameras_match_is_kept_with_the_trip_that_found_it(self):
        at = [10.]
        finds = experience.Finds(lambda: at[0])
        image = SceneImage('frame', 10., 'data:image/png;base64,' + PNG)
        locate = finds.watching(lambda description, image, cancel, hint=None: {
            'found': description == 'Christmas tree', 'confidence': 'high', 'note': 'lit Christmas tree on right side'})
        self.assertFalse(locate('lantern', image, None)['found'])
        self.assertTrue(locate('Christmas tree', image, None, hint='near x=0.5')['found'])
        self.state.finds = finds
        self.state.actions.begin('req', 'drive_base', 'find it', 'turn', 'room', 1., asked='Find the tree.')
        tree = self.state.experience_trip('visit', TREE_RECEIPT)
        kept = list(self.pictures.iterdir())
        self.assertEqual(len(kept), 1)
        self.assertEqual(self.one(tree)['events'][1]['picture'], 'kept')
        labels, images = self.state.experience_images(tree, None)
        self.assertEqual((labels[0]['from'], len(images)), ('your search camera', 1))
        at[0] += 500
        self.assertIsNone(finds.take('lit Christmas tree on right side'))       # An old match is not this trip's.

    def test_pictures_nothing_points_at_are_swept_and_bad_data_is_never_written(self):
        self.assertIsNone(experience.save_picture(self.pictures, SceneImage('f', 0., 'data:image/png;base64,***')))
        self.assertIsNone(experience.save_picture(self.pictures, object()))
        name = experience.save_picture(self.pictures, SceneImage('f', 0., 'data:image/jpeg;base64,' + PNG))
        self.assertTrue(name.endswith('.jpg'))
        self.assertEqual(experience.sweep(self.store, self.pictures), 1)


class ReflectionTests(ExperienceFixture):
    def test_reflection_reads_experiences_and_may_keep_one(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'You just ran into the Christmas tree.', rex='Then the tree found me.')
        tree = self.keep(TREE_RECEIPT, person=bret)
        done = self.reflect(lambda facts: {**no_change(facts), 'keep': [
            {'experience_id': facts['lived'][0]['id'], 'summary': 'I found the tree and got closer than I meant to.',
             'reason': 'A mishap worth a joke later.'},
            {'experience_id': 'lived:made-up', 'summary': 'I flew.', 'reason': 'x'},
            {'experience_id': facts['experiences'][0]['id'], 'summary': 'Not an experience.', 'reason': 'x'}]})
        lived = self.reflector.calls[0]['lived'][0]
        self.assertEqual((lived['id'], lived['what']), ('lived:' + tree, 'looking for Christmas tree'))
        self.assertEqual([k['decision'] for k in done['keep']], ['accepted', 'rejected', 'rejected'])
        self.wall += 40 * DAY
        self.state.experience_tick('later', {})                                 # Long past the fortnight.
        shown = self.offered('that Christmas tree', person=bret)[0]['the_talk_brings_up'][0]
        self.assertEqual(shown['looking_back'], 'I found the tree and got closer than I meant to.')
        self.assertEqual(shown['events'][1]['what'], 'lit Christmas tree on right side')   # The events are untouched.

    def test_an_experience_is_read_once_and_fades_unless_kept(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Nice evening.')
        self.keep(TREE_RECEIPT, person=bret)
        self.reflect()
        self.tomorrow()
        self.exchange(bret, 'Morning.')
        self.reflect()
        self.assertEqual(self.reflector.calls[0]['lived'], [])                  # Already reviewed yesterday.
        self.wall += 15 * DAY
        self.state.experience_tick('later', {})
        self.assertEqual(self.store.rows('SELECT id FROM rex_experiences'), [])

    def test_a_taste_may_stand_on_what_happened_to_him_but_rapport_and_goals_may_not(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Nice evening.')
        tree = 'lived:' + self.keep(TREE_RECEIPT, person=bret)
        done = self.reflect(lambda facts: {
            'rapport': {'change': 'update', 'read_revision': 0, 'warmth': 'warm', 'teasing': 'welcome',
                        'what_works': 'Trees.', 'reason': 'x', 'sources': [tree]},
            'tastes': [taste('new', 'Christmas decorations', [tree])],
            'goals': [{'person_id': bret, 'suggestion': '', 'source': tree}], 'keep': []})
        self.assertEqual(done['rapport']['decision'], 'rejected')
        self.assertEqual(done['goals'][0]['decision'], 'rejected')
        self.assertEqual((done['tastes'][0]['decision'], done['tastes'][0]['status']), ('accepted', 'tentative'))
        evidence = self.store.rows('SELECT source_exchange, person_id FROM rex_preference_events')
        self.assertEqual(evidence, [{'source_exchange': tree, 'person_id': bret}])
        self.begin('Forget everything about me.')
        self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
        self.assertEqual(self.store.rows('SELECT id FROM rex_preference_events'), [])
        self.assertNotIn('christmas_decorations', preferences.current(self.store, self.wall))

    def test_an_experience_gone_since_it_was_read_supports_nothing(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Nice evening.')
        tree = self.keep(TREE_RECEIPT, person=bret)

        def answer(facts):
            with self.store.transaction() as conn:
                experience.withdraw(conn, tree, bret)                           # Dropped while the model was thinking.
            return {**no_change(facts), 'tastes': [taste('new', 'Christmas decorations', ['lived:' + tree])],
                    'keep': [{'experience_id': 'lived:' + tree, 'summary': 'A tree.', 'reason': 'x'}]}
        done = self.reflect(answer)
        self.assertEqual((done['tastes'][0]['reason'], done['keep'][0]['reason']), ('SourceNotInBatch', 'SourceNotInBatch'))


class InitiativeTests(ExperienceFixture):
    def test_an_unremarked_experience_is_his_to_raise_once_and_never_while_fresh(self):
        tree = self.keep(TREE_RECEIPT)
        self.assertIsNone(self.state.experience_to_mention(None))               # It only just happened.
        self.wall += 120
        self.assertEqual(self.state.experience_to_mention(None)['id'], tree)
        self.assertEqual([e['experience_id'] for e in experience.unaired(self.store, None, self.wall)], [tree])
        self.state.experience_mentioned(tree)
        self.assertIsNone(self.state.experience_to_mention(None))
        self.wall += 3600
        self.trace.at += 3600
        self.assertIsNone(self.state.experience_to_mention(None))               # The moment has long passed.

    def test_talked_about_or_routine_it_is_left_alone(self):
        tree = self.keep(TREE_RECEIPT)
        self.keep(trip_to('kitchen'))
        with self.store.transaction() as conn:
            experience.aired(conn, [tree], 'That tree found me.', self.wall)
        self.wall += 120
        self.assertIsNone(self.state.experience_to_mention(None))
        self.assertEqual(len(experience.unaired(self.store, None, self.wall)), 1)   # The planner still sees the trip.

    def test_the_beat_names_only_the_entry_and_may_be_let_go(self):
        from r3x.session import lived_beat
        bret = self.enroll('Bret')
        tree = self.keep(TREE_RECEIPT, person=bret)
        beat = lived_beat({'id': tree})
        self.assertIn(tree, beat)
        self.assertNotIn('Christmas', beat)                                     # What happened stays with its audience.
        context = {'trigger': 'reconsideration', 'gesture_enabled': True, 'conversation_intent': {},
                   'agency_step': {'kind': 'contribute', 'lived': tree, 'origin': 'planner', 'scope': 'general'}}
        self.assertIn('remain_silent', {d['name'] for d in grounded_tools(context)})
