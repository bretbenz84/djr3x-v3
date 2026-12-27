"""Model-selected drive plans through the production Session, state and output owners."""
import json
import threading
import time
import unittest
from uuid import uuid4

from r3x.contracts import Capture, ProviderFailure, ToolCall, Transcript
from r3x.inspection import CurrentView, InspectionRequest
from r3x.output import OutputOwner
from r3x.proactive import Arrivals, Opportunity
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.scene import SceneImage
from r3x.semantics import grounded_tools, validate
from r3x.session import Session
from r3x.settings import Settings
from r3x.hardware_ownership import HardwareLocks
from r3x.servo_poses import NAMED_POSES, REST, PARK, base_lanes, LIMITS as SERVO_LIMITS
from tests.test_drive import base_setup, settle
from tests.test_memory_core import MemoryFixture
from tests.test_proactive import face


def step(action, degrees=None, meters=None, target=None, stop_at_m=None):
    """Tests write signed robot-frame values; the tool carries direction words."""
    direction = None
    if degrees is not None:
        direction, degrees = ('left' if degrees > 0 else 'right'), abs(degrees)
    if meters is not None:
        direction, meters = ('forward' if meters > 0 else 'backward'), abs(meters)
    return {'action': action, 'direction': direction, 'degrees': degrees, 'meters': meters,
            'target': target, 'stop_at_m': stop_at_m, 'description': None}


def drive_call(*steps, text=None, speak='before_motion', look_after=None, purpose='asked to move'):
    """Tests write a line and when it plays; the tool has separate before/after slots."""
    return ToolCall('drive', 'drive_base', {'steps': list(steps), 'purpose': purpose, 'look_after': look_after,
                                             'say_before': text if speak == 'before_motion' else None,
                                             'say_after': text if speak == 'after_motion' else None})


class DriveBrain:
    """First call selects the tool; a continuation answers from the receipt."""
    def __init__(self, call, followup='I only made it part of the way.'):
        self.call, self.followup, self.snapshots = call, followup, []

    def reply(self, snapshot, cancel):
        self.snapshots.append(snapshot)
        yield self.followup if snapshot.continuation else self.call


class FakeScene:
    def __init__(self, clock):
        self.clock, self.stale = clock, False

    def snapshot(self, include_offered=False):
        if hasattr(self.clock, 'wait'):
            self.clock.wait(.1)   # A new camera frame arrives as time passes.
        at = self.clock() - (5. if self.stale else 0.)
        return 'scene', (SceneImage('frame-'+str(at), at, 'data:image/png;base64,after'),)


class FellShortTests(unittest.TestCase):
    def test_a_finished_move_that_did_less_than_asked_is_named(self):
        # December 1 (522663b2): 101 of 180 degrees, then "There. Facing the other way now."; "Come here"
        # turned him 42 degrees, rolled nowhere, and he said "Here I am."
        from r3x.session import drive_fell_short
        turn = {'action': 'turn', 'requested_deg': 180., 'commanded_deg': 101., 'status': 'completed', 'turned_deg': 101.}
        self.assertIn('101', drive_fell_short({'steps': [{'action': 'move', 'travelled_m': .15}, turn]}))
        self.assertIsNone(drive_fell_short({'steps': [{**turn, 'turned_deg': 176.}]}))
        self.assertIsNone(drive_fell_short({'steps': [{**turn, 'requested_deg': 20., 'turned_deg': 13.}]}))   # A nudge.
        came = {'action': 'approach', 'target': 'nearest_person', 'status': 'completed', 'travelled_m': 0., 'turned_deg': 42.}
        self.assertIn('did not roll', drive_fell_short({'steps': [came]}))
        self.assertIsNone(drive_fell_short({'steps': [{**came, 'travelled_m': 1.2}]}))
        self.assertIsNone(drive_fell_short({'steps': [{**came, 'target': 'sought'}]}))


class DriveSessionTests(MemoryFixture):
    def setup_drive(self, call, followup='I only made it part of the way.', inspection=False):
        self.clock, self.fake, self.drive, self.world = base_setup(self)
        self.state.trace.clock = self.clock   # One clock for plan expiry and receipts.
        self.drive.trace = self.state.trace
        self.drive.start()
        self.addCleanup(lambda: self.drive.state == 'closed' or self.drive.close())
        self.brain = DriveBrain(call, followup)
        view = None
        if inspection:
            view = CurrentView(FakeScene(self.clock), clock=self.clock)
            view.start()
        self.output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace, drive=self.drive, inspection=view)
        self.session = Session('session', self.brain, self.output, self.state.trace, self.state)
        self.addCleanup(self.session.close)

    def turn(self, text='Roll forward a bit.'):
        return self.session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), 98, 99, 99.6),
                                         Transcript(text, -.01, True), self.session.revision)

    def rows(self, event):
        return [r for r in self.state.trace.rows if r['event'] == event]

    def test_disagreeing_turn_does_not_offer_a_retry_or_play_success(self):
        self.setup_drive(drive_call(step('turn', degrees=120.), step('move', meters=1.),
                                   text='Made it.', speak='after_motion'), followup='I lost my bearings.')
        self.fake.odom_slip = -.5
        result = self.turn('Turn left 120 degrees and go forward a meter.')
        self.assertEqual(result.completed_text, ['I lost my bearings.'])
        self.assertFalse(self.brain.snapshots[-1].context.get('drive_refusal_replan'))
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))

    def test_requested_return_uses_the_last_trip_once(self):
        self.setup_drive(drive_call(step('move', meters=1.)))
        self.turn('Roll forward one meter.')
        self.brain.call = drive_call(step('return_to_start'))
        self.turn('Go back to where you were.')
        receipt = self.rows('drive_result')[-1]
        self.assertEqual(receipt['steps'][0]['reason'], 'returned_to_start', receipt)
        self.assertLess(abs(self.fake.x), .15)
        self.turn('Go back to where you started.')
        self.assertEqual(len(self.rows('drive_result')), 2)

    def test_what_a_search_found_is_remembered_past_other_moves_and_the_ten_minutes(self):
        # December 12 (3725e26f): seven minutes and nine small moves after finding the Christmas tree he could not
        # say what he thought of it. The search is now an experience in his saved record (experience.py).
        from r3x.experience import Finds
        self.setup_drive(drive_call({**step('seek'), 'description': 'the lantern'}))
        wall = [1.78e9]
        self.state.wall_clock = lambda: wall[0]
        self.state.experience_dir = self.path.parent / 'experience-photos'
        self.state.finds = Finds(self.clock)
        self.drive.look = lambda after: SceneImage('f', self.clock(), 'data:image/png;base64,aGk=', 'high')
        self.drive.locator = self.state.finds.watching(lambda *args, **kwargs: {
            'found': True, 'x': .5, 'y': .5, 'width': .3, 'height': .6,
            'confidence': 'high', 'note': 'glowing amber lantern'})
        settle()
        self.turn('Find the lantern.')
        for _ in range(10):
            self.state.actions.note_own_move('turned left', 'look around', self.clock(), 'completed')
        self.session.history.clear()
        before = len(self.brain.snapshots)
        self.clock.now += 410
        wall[0] += 410
        self.brain.call = 'I liked that warm glow.'
        self.turn('What did you think of the lantern?')
        context = self.brain.snapshots[-1].context
        self.assertNotIn('lantern', str(context['right_now']['rex']['recent_acts']))
        lived, = context['experiences']['lately']
        self.assertEqual((lived['what'], lived['their_words']), ('looking for the lantern', 'Find the lantern.'))
        self.assertEqual(lived['events'], [{'how': 'did', 'what': 'looked for the lantern and found it'},
                                           {'how': 'saw', 'what': 'glowing amber lantern', 'picture': 'kept',
                                            'sure': 'a note from your search camera; it can be wrong'}])
        self.assertEqual(len(self.brain.snapshots) - before, 1)                 # One generation, no fresh look.
        self.assertEqual(len(list(self.state.experience_dir.iterdir())), 1)     # The picture the search matched.
        self.clock.now += 4 * 3600
        wall[0] += 4 * 3600
        self.session.history.clear()
        self.turn('How are the wheels?')
        self.assertNotIn('experiences', self.brain.snapshots[-1].context)       # Hours on, and nothing names it.
        self.turn('That lantern, though.')
        self.assertEqual(self.brain.snapshots[-1].context['experiences']['the_talk_brings_up'][0]['what'],
                         'looking for the lantern')

    def test_a_stop_after_the_search_keeps_what_it_saw_and_says_how_the_rest_ended(self):
        self.state.actions.begin('request', 'drive_base', 'look around', 'turn', 'room', 1., person=None,
                                 asked='Find the tree.')
        found = dict(action='seek', description='the tree', status='completed', reason='found', note='lit tree')
        kept = self.state.experience_trip('session', dict(
            status='cancelled', reason='stop_requested', medium='drive_controller', finished_at=10.,
            steps=[dict(found, status='failed', note='no match'), found,
                   dict(action='approach', target='sought', status='cancelled', reason='stop_requested', travelled_m=.8)]))
        events = [(e['how'], e['what']) for e in self.store.rows('SELECT how, what FROM rex_events WHERE experience_id=?', (kept,))]
        self.assertEqual(events, [('did', 'looked for the tree and did not find it'),
                                  ('did', 'looked for the tree and found it'), ('saw', 'lit tree'),
                                  ('did', 'rolled 0.8 m toward it: stopped when told to stop')])
        self.state.actions.clear()
        self.assertEqual(len(self.store.rows('SELECT id FROM rex_experiences')), 1)   # Clearing his moves leaves it.

    def test_trip_then_shutdown_waits_for_receipt_and_delivery(self):
        call = drive_call(step('move', meters=-.9144), text="I'll back up first, then shut down.")
        call.arguments['shut_down_after'] = True
        self.setup_drive(call)
        # Rear clearance limited the real request to 76 cm. A partial last leg can still finish an estimated trip.
        self.fake.rear_grid = [4000] * 64
        for row in (3, 4, 5):
            self.fake.rear_grid[row * 8 + 2] = 1060
        settle()
        exits = []
        self.session.on_shutdown = lambda turn: exits.append(
            (turn, self.rows('drive_result')[-1]['status'], self.rows('delivery')[-1]['completed_text']))
        self.turn('Can you back up like three feet? And then shut down.')
        self.assertEqual(exits, [(self.rows('turn')[0]['turn_id'], 'partial', call.arguments['say_before'])])
        self.assertAlmostEqual(self.fake.x, -.76, places=2)
        self.assertEqual(self.rows('drive_result')[0]['steps'][0]['reason'], 'shortened_by_clearance')
        self.assertEqual(len(self.brain.snapshots), 1)

    def test_estimated_distance_can_end_at_an_obstacle_then_power_off(self):
        call = drive_call(step('move', meters=1.), text='Made it!', speak='after_motion')
        call.arguments['shut_down_after'] = True
        self.setup_drive(call)
        self.fake.block_after = .75
        exits = []
        self.session.on_shutdown = exits.append
        result = self.turn('Move forward about a meter then shut down.')
        self.assertEqual(self.rows('drive_result')[0]['status'], 'partial')
        self.assertEqual(exits, [self.rows('turn')[0]['turn_id']])
        self.assertNotIn('Made it!', result.completed_text)
        self.assertEqual(len(self.brain.snapshots), 1)

    def test_no_wheel_travel_does_not_power_off(self):
        call = drive_call(step('move', meters=1.))
        call.arguments['shut_down_after'] = True
        self.setup_drive(call, followup='No room here. Staying on.')
        self.fake.owner = 'manual'
        settle()
        exits = []
        self.session.on_shutdown = exits.append
        self.turn('Move forward then power off.')
        self.assertFalse(self.fake.x)
        self.assertFalse(exits)

    def test_block_before_another_step_does_not_power_off_or_retry(self):
        call = drive_call(step('move', meters=1.), step('turn', degrees=90.), text='Goodnight!', speak='after_motion')
        call.arguments['shut_down_after'] = True
        self.setup_drive(call, followup='I got blocked. Staying on.')
        self.fake.block_after = .2
        exits = []
        self.session.on_shutdown = exits.append
        result = self.turn('Move forward three feet, turn left and power off.')
        self.assertEqual(result.completed_text, ['I got blocked. Staying on.'])
        self.assertFalse(self.brain.snapshots[-1].tools_enabled)
        self.assertEqual(exits, [])

    def test_overlapping_speech_cannot_authorize_drive_then_shutdown(self):
        call = drive_call(step('move', meters=.3))
        call.arguments['shut_down_after'] = True
        self.setup_drive(call)
        exits = []
        self.session.on_shutdown = exits.append
        self.session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), 98, 99, 99.6, overlap=True),
                                  Transcript('Move forward then power off.', -.01, True), self.session.revision)
        self.assertFalse(self.rows('drive_result'))
        self.assertEqual(exits, [])
        self.assertIn('UntrustedSource', str(self.brain.snapshots[-1].continuation))

    def test_proactive_drive_cannot_request_shutdown(self):
        call = drive_call(step('move', meters=.3))
        call.arguments['shut_down_after'] = True
        self.setup_drive(call)
        self.begin('Hello again.')
        self.session._latest_speech = 50.
        now = self.clock()
        event = Opportunity(uuid4().hex, 'session', now, 'face', None, (face(now),), 50., False)
        exits = []
        self.session.on_shutdown = exits.append
        delivery = self.session.process_opportunity(event, self.session.revision, lambda: True)
        self.assertEqual(delivery.error, 'ShutdownRequiresDirectTrip')
        self.assertEqual(exits, [])
        self.assertFalse(self.rows('drive_result'))

    def test_requested_move_speaks_first_then_drives_and_records_the_receipt(self):
        self.setup_drive(drive_call(step('move', meters=.5), text='Rolling forward!'))
        delivery = self.turn()
        self.assertEqual(delivery.status, 'completed')
        self.assertEqual(delivery.completed_text, ['Rolling forward!'])
        self.assertAlmostEqual(self.fake.x, .5, places=2)
        self.assertEqual(len(self.brain.snapshots), 1)  # No extra model call on success.
        offered = self.brain.snapshots[0].context['drive']
        self.assertTrue(offered['available'])
        self.assertEqual(offered['limits']['max_move_m'], 10.)
        self.assertNotIn('step_m', offered['limits'])  # A leg length was misread as the most he could move.
        events = [r['event'] for r in self.state.trace.rows]
        self.assertLess(events.index('phrase_completed'), events.index('drive_receipt'))
        notes = [m['content'] for m in self.session.history.messages() if m.get('role') == 'developer']
        self.assertTrue(any(n.startswith('Drive controller receipt') and '"completed"' in n for n in notes))

    def test_a_delayed_direction_is_marked_as_heard_before_the_last_turn(self):
        self.setup_drive(drive_call(step('turn', degrees=15.), text='Turning.'))
        self.turn('I need you to turn.')
        self.brain.call = 'I made that turn.'
        self.turn('Slight left.')
        self.assertTrue(self.brain.snapshots[-1].context['drive']['heard_before_last_drive'])
        now = self.clock()
        self.session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), now+.1, now+.4, now+.5),
                                  Transcript('A little more.', -.01, True), self.session.revision)
        self.assertNotIn('heard_before_last_drive', self.brain.snapshots[-1].context['drive'])

    def test_repeated_drive_acknowledgment_varies_without_another_call(self):
        self.setup_drive(drive_call(step('move', meters=.25), text='On it.'))
        first = self.turn()
        self.brain.call = drive_call(step('move', meters=.25), text='On it.')
        second = self.turn()
        self.assertEqual(first.completed_text, ['On it.'])
        self.assertEqual(len(second.completed_text), 1)
        self.assertNotEqual(first.completed_text, second.completed_text)
        self.assertEqual(len(self.brain.snapshots), 2)
        self.assertAlmostEqual(self.fake.x, .5, places=2)

    def test_after_motion_text_waits_for_completion_or_the_model_explains_the_receipt(self):
        self.setup_drive(drive_call(step('move', meters=1.), text='Here I am!', speak='after_motion'),
                         followup='Something stopped me after a few inches.')
        self.fake.block_after = .2
        delivery = self.turn()
        self.assertEqual(delivery.completed_text, ['Something stopped me after a few inches.'])
        followup = self.brain.snapshots[-1]
        output = json.loads(followup.continuation[-1]['output'])
        self.assertEqual(output['drive']['status'], 'partial')
        self.assertEqual(output['drive']['steps'][0]['status'], 'blocked')
        # October 16: the explanation may instead be one new plan, and only a drive plan.
        self.assertTrue(followup.tools_enabled)
        self.assertEqual([d['name'] for d in grounded_tools(followup.context)], ['drive_base'])

    def test_rejected_plan_never_moves_and_is_explained(self):
        self.setup_drive(drive_call(step('move', meters=12.)), followup='That is farther than I can go in one step.')
        delivery = self.turn('Drive twelve metres forward.')
        self.assertEqual(delivery.completed_text, ['That is farther than I can go in one step.'])
        output = json.loads(self.brain.snapshots[-1].continuation[-1]['output'])
        self.assertEqual((output['outcome'], output['reason']), ('rejected', 'DriveMoveOutOfRange'))
        self.assertFalse(any(c['cmd'] in {'move', 'turn', 'drive'} for c in self.fake.commands))

    def test_an_arm_park_refusal_is_explained_as_his_arm_not_the_room(self):
        # November 19 (a5963bfa): "ArmParkFailed:ThrottleRouteOutsideClearance" was read as room
        # clearance; he said something 40 cm away boxed him in and asked to be picked up.
        self.setup_drive(drive_call(step('turn', degrees=-90.), text='Turning right.'),
                         followup='My arm would not fold, so I stayed put.')
        class Servos:
            def prepare_base_motion(self, cancel):
                return type('R', (), {'status': 'rejected', 'reason': 'ServoBusy'})()
            def finish_base_motion(self, look_pending=False, keep_parked=frozenset()):
                pass
        self.drive.servos = Servos()
        self.turn('Turn to your right.')
        output = json.loads(self.brain.snapshots[-1].continuation[-1]['output'])
        self.assertEqual(output['drive']['reason'], 'ArmParkFailed:ServoBusy')
        self.assertIn('Nothing in the room blocked him', output['meaning'])
        self.assertFalse(any(c['cmd'] in {'move', 'turn', 'drive'} for c in self.fake.commands))

    def test_unoffered_target_is_rejected(self):
        self.setup_drive(drive_call(step('approach', target='face-invented')), followup='I cannot see you.')
        self.turn('Come here.')
        output = json.loads(self.brain.snapshots[-1].continuation[-1]['output'])
        self.assertEqual(output['reason'], 'DriveTargetNotOffered')

    def test_stacked_request_runs_steps_in_order(self):
        self.setup_drive(drive_call(step('turn', degrees=180.), step('move', meters=-.4), step('turn', degrees=-90.),
                                    text='Spin, back up, and a quarter turn.'))
        delivery = self.turn('Spin around, back up a bit, then turn right.')
        self.assertEqual(delivery.status, 'completed')
        commands = [c['cmd'] for c in self.fake.commands if c['cmd'] in {'turn', 'move'}]
        self.assertEqual(commands[:2], ['turn', 'move'])
        self.assertEqual(commands[-1], 'turn')
        receipt = self.rows('drive_result')[-1]
        self.assertEqual([s['action'] for s in receipt['steps']], ['turn', 'move', 'turn'])

    def test_self_initiated_plans_share_room_scale_limits_and_fail_silently(self):
        # October 2 owner ruling: his own moves are bounded by obstacles, not by smaller caps.
        self.setup_drive(drive_call(step('move', meters=11.), text='Coming over!', purpose='greet the arrival'))
        now = self.clock()
        self.begin("Hello again.")
        self.session._latest_speech = 50.
        event = Opportunity(uuid4().hex, 'session', now, 'face', None, (face(now),), 50., False)
        delivery = self.session.process_opportunity(event, self.session.revision, lambda: True)
        self.assertEqual(self.brain.snapshots[0].context['drive']['origin'], 'self_initiated')
        self.assertEqual(delivery.status, 'failed')
        self.assertEqual(delivery.error, 'DriveMoveOutOfRange')
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))
        self.assertIn('drive_base', [d['name'] for d in grounded_tools(self.brain.snapshots[0].context)])

    def test_look_after_answers_from_a_frame_captured_after_the_base_stopped(self):
        self.setup_drive(drive_call(step('move', meters=.3), look_after='What is on the floor?'),
                         followup='A sock, it seems.', inspection=True)
        delivery = self.turn('Go look at that thing on the floor.')
        self.assertEqual(delivery.completed_text, ['A sock, it seems.'])
        followup = self.brain.snapshots[-1]
        self.assertTrue(followup.images)
        inspection = followup.context['inspection']
        self.assertEqual(inspection['motion_status'], 'base_motion_finished')
        receipt = self.rows('drive_result')[-1]
        self.assertGreaterEqual(inspection['captured_at'], receipt['finished_at'])

    def test_after_the_look_the_picture_can_go_to_the_owners_phone(self):
        # Owner, November 26 ("go see if the dog's on the couch and send me a photo").
        from tests.test_party_tricks import Push
        self.setup_drive(drive_call(step('move', meters=.3), look_after='Is the dog on the couch?'),
                         followup=ToolCall('p', 'send_photo', {'caption': 'Couch: occupied by dog.', 'text': 'Sent.'}),
                         inspection=True)
        self.session.photo_push = Push()
        from unittest import mock
        def picture(scene, include_offered=False):
            scene.clock.wait(.1)   # A new camera frame arrives as time passes.
            return 'scene', (SceneImage('frame-' + str(scene.clock()), scene.clock(), 'data:image/jpeg;base64,/9g='),)
        with mock.patch.object(FakeScene, 'snapshot', picture):
            delivery = self.turn('Go see if the dog is on the couch and send me a photo.')
        self.assertEqual(delivery.completed_text, ['Sent.'])
        self.assertEqual(self.session.photo_push.sent[0][1], 'Couch: occupied by dog.')
        self.assertEqual(self.session.photo_push.sent[0][2], b'\xff\xd8')         # The picture from the look.
        self.assertIn('send_photo', {d['name'] for d in grounded_tools(self.brain.snapshots[-1].context)})

    def test_direction_words_set_robot_frame_signs_and_mismatches_are_rejected(self):
        self.setup_drive(drive_call(step('turn', degrees=-45.), step('move', meters=-.3)))
        self.turn('Turn right and back up a little.')
        commands = [c for c in self.fake.commands if c['cmd'] in {'turn', 'move'}]
        self.assertLess(commands[0]['deg'], 0)
        self.assertLess(commands[-1]['dist'], 0)
        wrong = {**step('turn', degrees=45.), 'direction': 'forward'}
        from r3x.contracts import Cancellation
        context = self.brain.snapshots[0].context
        with self.assertRaisesRegex(ValueError, 'DriveDirectionMismatch'):
            self.state.propose_drive(drive_call(wrong), {**context, 'state_revision': self.store.revision}, Cancellation())

    def test_long_move_runs_as_checked_legs_within_the_plan_total(self):
        self.setup_drive(drive_call(step('move', meters=2.5)))
        self.turn('Drive two and a half metres forward.')
        moves = [c for c in self.fake.commands if c['cmd'] == 'move']
        self.assertEqual([m['dist'] for m in moves], [1.5, 1.])
        self.assertAlmostEqual(self.fake.x, 2.5, places=2)
        self.assertEqual(len(self.rows('drive_result')[-1]['steps'][0]['legs']), 2)

    def test_a_person_is_never_answered_by_a_wordless_move(self):
        # October 3 (30cbd025): "Do you have access to your compass direction?" was answered
        # by a silent 17 degree turn; the answer came 12 seconds later from an unrelated beat.
        self.setup_drive(drive_call(step('turn', degrees=-17.)), followup='I can track turns, but I have no compass reading.')
        delivery = self.turn('Do you have access to your compass direction?')
        self.assertEqual(delivery.completed_text, ['I can track turns, but I have no compass reading.'])
        self.assertEqual(len(self.brain.snapshots), 2)
        notes = [m['content'] for m in self.brain.snapshots[-1].messages if m.get('role') == 'developer']
        self.assertIn('moved without a word', notes[-1])
        self.assertEqual(self.rows('drive_result')[-1]['status'], 'completed')

    def test_a_move_with_its_own_line_needs_no_second_call(self):
        self.setup_drive(drive_call(step('turn', degrees=-17.), text='Turning.'))
        self.assertEqual(self.turn('Turn right a touch.').completed_text, ['Turning.'])
        self.assertEqual(len(self.brain.snapshots), 1)

    def test_a_dictated_route_runs_exactly_as_given(self):
        # October 3: "slight left, forward a few feet, slight right, then go on" was replaced
        # by a separate planner's own turn and distance. Nothing rewrites a plan any more;
        # getting around obstacles happens inside the approach, from the camera and sensors.
        self.setup_drive(drive_call(step('turn', degrees=40.), step('move', meters=.4),
                                    step('approach', target='object-dog')))
        self.world.objects[:] = [('object-box', 'box', .85, 0.), ('object-dog', 'dog', 2.2, .1)]
        settle()
        self.turn('Go a bit left, forward a little, then on to the dog.')
        commands = [c for c in self.fake.commands if c['cmd'] in {'turn', 'move'}]
        self.assertEqual(commands[0]['cmd'], 'turn')
        self.assertAlmostEqual(self.rows('drive_result')[-1]['steps'][0]['measured_deg'], 40., delta=1.)
        self.assertEqual((commands[1]['cmd'], commands[1]['dist']), ('move', .4))
        self.assertFalse([r for r in self.rows('model_request') if r.get('purpose') == 'drive_route_planning'])

    def test_turn_look_then_one_follow_up_plan_from_the_fresh_view(self):
        calls = []
        class Brain:
            def __init__(inner): inner.snapshots = []
            def reply(inner, snapshot, cancel):
                inner.snapshots.append(snapshot)
                calls.append(snapshot)
                if not snapshot.continuation:
                    yield drive_call(step('turn', degrees=90.), look_after='Is the clock photo here?', text='Looking left.')
                elif len(calls) == 2:
                    target = next(t['target_id'] for t in snapshot.context['drive']['targets'] if t.get('label') == 'clock')
                    yield ToolCall('next', 'drive_base', {'steps': [step('approach', target=target)], 'purpose': 'go to the photo',
                                                          'look_after': None, 'say_before': None, 'say_after': 'There it is!'})
                else:
                    yield 'Here I am, right by the clock photo.'
        self.setup_drive(drive_call(step('turn', degrees=90.)), inspection=True)
        self.session.brain = Brain()
        self.world.objects[:] = [('object-photo', 'clock', 0., 2.)]   # Directly to Rex's left.
        settle()
        delivery = self.turn('Turn left and find the photo of a clock.')
        # October 16: an approach's arrival line is written on arrival, the planned one as intent.
        self.assertEqual(delivery.completed_text, ['Looking left.', 'Here I am, right by the clock photo.'])
        notes = [m['content'] for m in calls[-1].messages if m.get('role') == 'developer']
        self.assertTrue(any('You have arrived' in n and 'There it is!' in n for n in notes))
        tools = {d['name'] for d in grounded_tools(calls[1].context)}
        self.assertEqual(tools, {'describe_view', 'drive_base'})
        results = self.rows('drive_result')
        self.assertEqual([r['steps'][0]['action'] for r in results], ['turn', 'approach'])
        self.assertEqual(results[-1]['status'], 'completed')

    def test_stop_during_driving_halts_the_wheels(self):
        call = drive_call(step('move', meters=1.5))
        call.arguments['shut_down_after'] = True
        self.setup_drive(call)
        exits = []
        self.session.on_shutdown = exits.append
        result = {}
        worker = threading.Thread(target=lambda: result.update(d=self.turn('Drive forward then shut down.')))
        worker.start()
        deadline = time.monotonic() + 3
        while not any(c['cmd'] == 'move' for c in self.fake.commands) and time.monotonic() < deadline:
            time.sleep(.005)
        self.session.cancel()
        worker.join(5)
        self.assertEqual(result['d'].status, 'interrupted')
        after = self.fake.commands[[c['cmd'] for c in self.fake.commands].index('move'):]
        self.assertIn('stop', [c['cmd'] for c in after])
        self.assertLess(self.fake.x, 1.4)
        self.assertEqual(exits, [])
        notes = [m['content'] for m in self.session.history.messages() if m.get('role') == 'developer']
        self.assertTrue(any('cancelled' in n for n in notes if 'Drive controller receipt' in n))

    def test_unavailable_drive_is_offered_as_a_reason_not_a_tool_failure(self):
        self.setup_drive(drive_call(step('move', meters=.5)), followup='The gamepad has the wheels.')
        self.fake.owner = 'manual'
        settle()
        delivery = self.turn('Come forward a bit.')
        self.assertEqual(self.brain.snapshots[0].context['drive']['unavailable_reason'], 'gamepad_in_control')
        self.assertEqual(delivery.completed_text, ['The gamepad has the wheels.'])
        self.assertFalse(any(c['cmd'] in {'turn', 'move'} for c in self.fake.commands))

    def test_on_the_charger_a_requested_turn_runs_and_travel_is_refused(self):
        # Owner, December 6 (run 3053748c): "Hey, can you turn to face me, please?" on the charger was refused.
        self.setup_drive(drive_call(step('turn', degrees=90.)), followup='Turned.')
        self.fake.charging = True
        settle()
        self.turn('Turn left.')
        drive = self.brain.snapshots[0].context['drive']
        self.assertTrue(drive['available'])
        self.assertEqual(drive['on_charger']['allowed_steps'], ['turn', 'face'])
        self.assertIn('270 degrees', drive['on_charger']['meaning'])
        self.assertTrue(any(c['cmd'] == 'turn' for c in self.fake.commands))
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))

    def test_face_me_on_your_right_turns_right_on_the_charger(self):
        # Owner, December 6 (run 0a95be99): "Hey Rex, can you turn to face me?" then "I'm on your right." with
        # nobody in view and his voice unplaced; the plan was rejected and Rex blamed the charger.
        self.setup_drive(drive_call({**step('face', target='speaker'), 'direction': 'right'}), followup='There you are.')
        self.fake.charging = True
        settle()
        self.turn("Hey Rex, can you turn to face me? I'm on your right.")
        drive = self.brain.snapshots[0].context['drive']
        self.assertNotIn('speaker', [t['target_id'] for t in drive['targets']])
        self.assertIn('speaker_unplaced', drive)
        turns = [c for c in self.fake.commands if c['cmd'] == 'turn']
        self.assertTrue(turns)
        self.assertLess(turns[0]['deg'], -45.)   # Right, the side he was told.
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))

    def test_face_me_uses_closest_radar_bearing_without_a_face_or_audio_direction(self):
        from tests.test_drive import FakeRadar
        self.setup_drive(drive_call(step('face', target='speaker'), text='Turning your way.'))
        self.drive.radar = FakeRadar()
        self.drive.radar.bodies_list = [
            {'target_id': 'radar:+110', 'bearing_deg': 110., 'range_m': 3., 'confidence': .95, 'moving': True},
            {'target_id': 'radar:-65', 'bearing_deg': -65., 'range_m': 1.2, 'confidence': .7, 'moving': True}]
        self.turn('Can you turn to face me?')
        turns = [c['deg'] for c in self.fake.commands if c['cmd'] == 'turn']
        self.assertEqual(len(turns), 1)
        self.assertAlmostEqual(turns[0], -65., delta=6.)  # Controller compensates for coasting.
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))
        receipt = self.rows('drive_result')[0]['steps'][0]
        self.assertEqual(receipt['reason'], 'radar_direction_only_no_face_in_view')
        self.assertEqual(receipt['radar_range_m'], 1.2)
        self.assertEqual(receipt['radar_bearing_deg'], -65.)

    def test_face_me_does_not_turn_on_a_lost_radar_return(self):
        from tests.test_drive import FakeRadar
        self.setup_drive(drive_call(step('face', target='nearest_person')))
        self.drive.radar = FakeRadar()
        self.drive.radar.bodies_list = [
            {'target_id': 'radar:+110', 'bearing_deg': 110., 'range_m': 2., 'confidence': .8, 'moving': True}]
        def lost(snapshot, cancel):
            if snapshot.continuation:
                yield 'Which side are you on?'
            else:
                self.drive.radar.bodies_list.clear()
                yield self.brain.call
        self.brain.reply = lost
        self.turn('Face me.')
        self.assertEqual(self.rows('drive_result')[0]['reason'], 'radar_target_lost')
        self.assertFalse(any(c['cmd'] in {'turn', 'move'} for c in self.fake.commands))

    def test_face_me_with_no_side_named_says_why_honestly(self):
        self.setup_drive(drive_call(step('face', target='speaker')), followup='Which side are you on?')
        self.fake.charging = True
        settle()
        self.turn('Turn to face me.')
        output = json.loads(self.brain.snapshots[-1].continuation[-1]['output'])
        self.assertEqual(output['reason'], 'SpeakerNotPlaced')
        self.assertIn('not the charger', output['meaning'])
        self.assertFalse(any(c['cmd'] in {'turn', 'move'} for c in self.fake.commands))

    def test_on_the_charger_a_plan_that_travels_is_rejected_before_motion(self):
        self.setup_drive(drive_call(step('turn', degrees=90.), step('move', meters=.5)), followup='Plugged in.')
        self.fake.charging = True
        settle()
        self.turn('Turn left and come here.')
        self.assertFalse(any(c['cmd'] in {'turn', 'move'} for c in self.fake.commands))

    def test_a_silent_depth_matrix_is_told_and_he_still_drives(self):
        # November 14 (c85e39dc): both matrices stopped answering and the wheels were locked out all run.
        # Owner, November 24: with the grid out he drives on the ring, slower, and the model is told why.
        self.setup_drive(drive_call(step('turn', degrees=90.), text='Taking it slow.'))
        self.fake.matrix = False                  # The controller stops sending depth frames.
        self.clock.now += 2.
        settle()
        self.turn('Turn left.')
        offered = self.brain.snapshots[0].context['drive']
        self.assertTrue(offered['available'])
        self.assertIn('front', offered['depth_grid_out'])
        self.assertIn('front_depth_matrix_unavailable', offered['sensor_notes'])
        self.assertTrue(any(c['cmd'] == 'turn' for c in self.fake.commands))


    def test_a_momentary_sensor_dropout_still_drives_once_it_reads_again(self):
        # Owner, November 21 (b9f6091f): a half-second sensor stall refused "down the hall".
        self.setup_drive(drive_call(step('turn', degrees=90.), text='One sec, my sensors blinked.'))
        settle()
        self.assertTrue(self.drive.context('requested')['available'])   # Good readings a moment ago.
        ring = dict(self.fake.tof)
        self.fake.tof = {k: -1 for k in ring}
        self.clock.now += 2.
        settle()
        back_at = self.clock() + 2.
        def recover():
            while self.clock() < back_at:
                time.sleep(.001)
            self.fake.tof = dict(ring)
        threading.Thread(target=recover, daemon=True).start()
        self.turn('Turn left.')
        offered = self.brain.snapshots[0].context['drive']
        self.assertTrue(offered['available'])
        self.assertIn('radial_ring_unavailable', offered['sensor_recovering'])
        self.assertTrue(any(c['cmd'] == 'turn' for c in self.fake.commands))
        self.assertEqual(self.rows('drive_sensor_wait')[-1]['outcome'], 'recovered')


class DriveRuntimeTests(MemoryFixture):
    def runtime_for(self, session, faces):
        from types import SimpleNamespace
        from r3x.runtime import VoiceRuntime
        from tests.test_agency_plan import Planner
        session.agency_planner = Planner()
        runtime = VoiceRuntime(SimpleNamespace(), SimpleNamespace(), None, session, self.state.trace,
                               perception=SimpleNamespace(camera=SimpleNamespace(latest=lambda now: faces())))
        runtime.started_at = 0
        return runtime

    def test_radar_evidence_reaches_planner_without_autonomous_wheel_tools(self):
        from types import SimpleNamespace
        from r3x.output import TextOutput
        from tests.test_voice_core import Brain
        brain = Brain('A rhythm worth considering.')
        output = TextOutput(self.state.trace)
        body = {'target_id': 'radar:+150', 'kind': 'radar_body', 'bearing_deg': 150., 'range_m': 2.,
                'moving': True, 'where': 'behind on the left'}
        output.drive = SimpleNamespace(context=lambda origin, speaker_direction=None, speaker_person=None: {
            'available': True, 'origin': origin, 'targets': [body], 'limits': {}})
        session = Session('session', brain, output, self.state.trace, self.state)
        self.addCleanup(session.close)
        runtime = self.runtime_for(session, lambda: ())
        runtime.drive = SimpleNamespace(radar=SimpleNamespace(bodies=lambda: [dict(body, frames=4, confidence=.7)]),
                                        availability=lambda now: (True, None), moving=threading.Event(),
                                        motion_risk=lambda: False)
        self.state.trace.at = 200.
        runtime.audio_seen_at = 200.
        runtime.proactive_tick()
        self.assertEqual(brain.calls, 1)
        context = brain.snapshots[0].context
        self.assertEqual(context['trigger'], 'reconsideration')
        self.assertIn('radar:+150',session.agency_planner.requests[0]['evidence'])
        self.assertEqual({d['name'] for d in grounded_tools(context)}, {'respond_with_intent', 'remain_silent'} | ({'revise_agency_plan'} if context['agency_step']['scope']=='audience' else set())
                         | ({'voice_mode'} if context.get('accent_line_allowed') else set()))   # An accent line (October 25).
        self.state.trace.at, runtime.audio_seen_at = 230., 230.
        session.proactive_hold_until = float('-inf')
        runtime.proactive_tick()
        self.assertEqual(brain.calls, 2)   # Fresh plan advancement, not a radar polling timer.



class WheelsDownTests(MemoryFixture):
    def test_configured_wheels_that_failed_to_start_are_explained_not_denied(self):
        brain = DriveBrain(drive_call(step('move', meters=1.5)), followup='My wheels are not connected right now.')
        output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace)
        output.drive_unavailable = 'wheel_controller_not_connected:DriveConfigUnacknowledged'
        session = Session('session', brain, output, self.state.trace, self.state)
        self.addCleanup(session.close)
        delivery = session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), 98, 99, 99.6),
                                        Transcript('Move forward five feet.', -.01, True), session.revision)
        drive = brain.snapshots[0].context['drive']
        self.assertFalse(drive['available'])
        self.assertIn('not_connected', drive['unavailable_reason'])
        output_json = json.loads(brain.snapshots[-1].continuation[-1]['output'])
        self.assertTrue(output_json['reason'].startswith('DriveUnavailable:wheel_controller_not_connected'))
        self.assertEqual(delivery.completed_text, ['My wheels are not connected right now.'])


class DriveContractTests(unittest.TestCase):
    def context(self, **extra):
        return {'source_turn_id': 't', 'drive': {'available': True, 'origin': 'requested', 'targets': [
            {'target_id': 'face-1', 'kind': 'face'}, {'target_id': 'radar:+120', 'kind': 'radar_body'}]}, **extra}

    def test_targets_are_grounded_and_look_after_needs_inspection(self):
        tools = {d['name']: d for d in grounded_tools(self.context())}
        target = tools['drive_base']['parameters']['properties']['steps']['items']['properties']['target']
        self.assertEqual(target['enum'], ['face-1', 'radar:+120', None])
        self.assertEqual(tools['drive_base']['parameters']['properties']['look_after']['enum'], [None])
        self.assertNotIn('drive_base', {d['name'] for d in grounded_tools({'source_turn_id': 't'})})
        unseen = {d['name'] for d in grounded_tools(self.context(trigger='unseen_presence'))}
        self.assertEqual(unseen, {'drive_base','remain_silent'})

    def test_step_syntax_is_validated(self):
        validate('drive_base', drive_call(step('turn', degrees=45.)).arguments)
        for bad in ({**step('turn', degrees=10.), 'action': 'teleport'},
                    {**step('turn', degrees=10.), 'degrees': float('nan')},
                    {**step('turn', degrees=10.), 'direction': 'up'},
                    {'action': 'turn', 'degrees': 1}):
            with self.assertRaises(ValueError):
                validate('drive_base', drive_call(bad).arguments)

    def test_settings_require_distinct_explicit_ports_and_radar_needs_wheels(self):
        Settings(drive_port='/dev/cu.usbserial-110', radar_port='/dev/cu.usbmodem2301')
        for values in ({'radar_port': '/dev/cu.usbmodem2301'}, {'drive_port': 'usbserial-110'},
                       {'drive_port': '/dev/cu.a', 'servo_port': '/dev/cu.a'}):
            with self.assertRaises(ValueError):
                Settings(**values)

    def test_hardware_leases_cover_the_base_and_radar(self):
        locks = HardwareLocks()
        self.assertTrue(str(locks.lease('drive_base').path).endswith('.v3-drive_base'))
        self.assertTrue(str(locks.lease('radar').path).endswith('.v3-radar'))

    def test_current_view_rejects_frames_from_before_motion(self):
        from r3x.contracts import Cancellation
        clock = lambda: 200.
        scene = FakeScene(clock)
        scene.stale = True
        view = CurrentView(scene, clock=clock)
        view.start()
        data, images = view.execute(InspectionRequest('r', 'current', 'q', 0, 200., captured_after=199.), Cancellation(), lambda: True)
        self.assertEqual((data['reason'], images), ('FreshCurrentViewUnavailable', ()))

    def test_faces_reframed_by_base_motion_are_not_new_arrivals(self):
        arrivals = Arrivals()
        arrivals.note_base_motion(10.)
        for i in range(10):
            at = 11 + i*.5
            arrivals.observe([face(at, None, 'new-track')], at)
        self.assertIsNone(arrivals.take('s', 16, float('-inf')))
        investigating = Arrivals()
        investigating.note_base_motion(10., allow_new=True)
        for i in range(10):
            at = 11 + i*.5
            investigating.observe([face(at, None, 'new-track')], at)
        self.assertIsNotNone(investigating.take('s', 16, float('-inf')))

    def test_base_lanes_route_every_named_pose_to_park_and_back(self):
        from r3x.servo_poses import HEAD_PARK
        base = {ch: (low + high)//2 for ch, (low, high) in SERVO_LIMITS.items()}
        for name, pose in NAMED_POSES.items():
            current = {**base, **dict(REST), **dict(pose)}
            lanes = base_lanes('base_park', current)
            throttle = [lane for lane in lanes if any(ch in {8, 9, 10} for ch, _ in lane[0].targets)]
            final = dict(throttle[0][-1].targets) if throttle else {ch: current[ch] for ch in (8, 9, 10)}
            self.assertEqual(final, dict(PARK), name)
        arms = [dict(lane[-1].targets) for lane in base_lanes('base_park', {**base, **dict(REST)})
                if any(ch in {4, 6} for ch, _ in lane[0].targets)]
        self.assertEqual(arms, [{4: 7424, 6: 8000}])   # Hero elbow fully up, poker arm highest.
        from r3x.servos import BASE_HELD
        self.assertTrue({4, 6} <= BASE_HELD)            # Held until the drive finishes.
        parked = {**base, **dict(PARK)}
        back = base_lanes('base_release', parked)
        self.assertEqual(dict(back[0][-1].targets), dict(REST))

    def test_startup_notice_names_the_wheels(self):
        from r3x.providers import LifecycleResult
        from r3x.startup_notice import notice_text
        text = notice_text(Settings(), [LifecycleResult('drive_base', 'start', 'failed', 'ProviderFailure')])
        self.assertIn('wheel controller', text)

    def test_general_opportunities_need_no_face_but_lulls_still_need_a_source(self):
        from dataclasses import replace
        import tempfile
        from pathlib import Path
        from r3x.memory import Memory
        from r3x.speakers import SpeakerTracker
        from r3x.state import CoreState
        from tests.test_voice_core import Trace
        with tempfile.TemporaryDirectory() as temp:
            store = Memory(Path(temp).resolve()/'core.sqlite3')
            store.start()
            try:
                state = CoreState(store, SpeakerTracker('synthetic:3'), Trace())
                unseen = Opportunity('e1', 's', 100., None, None, (), float('-inf'), False, 'unseen_presence')
                self.assertEqual(state.opportunity_context(unseen)['opportunity']['audience'], 'nobody_visible')
                lull = Opportunity('e2', 's', 100., None, None, (), float('-inf'), False, 'conversation_lull')
                with self.assertRaisesRegex(ValueError, 'LullRequiresConversationOrActiveIntent'):
                    state.opportunity_context(lull)
                ambient = replace(unseen, kind='ambient')
                self.assertEqual(state.opportunity_context(ambient)['faces'], [])
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()


class ArrivalLineTests(MemoryFixture):
    """October 14 (e1f8b2c6): he rolled up to the owner in silence ("you're just gonna walk up on
    me like that, but not say anything?"); a silent approach is fine, arriving in silence is not."""
    setup_drive, turn, rows = DriveSessionTests.setup_drive, DriveSessionTests.turn, DriveSessionTests.rows

    def test_arriving_beside_someone_on_his_own_gets_a_line(self):
        self.setup_drive(drive_call(step('approach', target='face-1'), purpose='roll closer to Bret'),
                         followup='There you are. Comfortable chair?')
        self.world.people.append(('face-1', None, 2.2, 0.))
        settle()
        now = self.clock()
        self.begin('Hello again.')
        self.session._latest_speech = 50.
        event = Opportunity(uuid4().hex, 'session', now, None, None, (face(now),), 50., False, 'reconsideration')
        delivery = self.session.process_opportunity(event, self.session.revision, lambda: True)
        self.assertEqual(self.rows('drive_result')[-1]['status'], 'completed')
        self.assertEqual(delivery.completed_text, ['There you are. Comfortable chair?'])
        notes = [m['content'] for m in self.brain.snapshots[-1].messages if m.get('role') == 'developer']
        self.assertIn('rolled up to them on your own', notes[-1])

    def test_a_requested_move_is_not_cancelled_by_who_the_camera_sees_while_moving(self):
        # The same run: "back up five feet" was cancelled halfway by the private-memory guard
        # when backing up changed the view. The guard still protects words after the move.
        from tests.test_memory_core import observation
        self.setup_drive(drive_call(step('move', meters=-.8), purpose='back up'),
                         followup='Backed up.')
        person = self.enroll('Bret')
        backup, self.brain.call = self.brain.call, 'Nice work.'
        self.session.process_turn(Capture(uuid4().hex, 'session', uuid4().bytes * 1000, 90, 93, 93,
                                          voiced_intervals=((0., 3.),)), Transcript('I fixed the porch light.', -.01, True),
                                  self.session.revision, observation())
        self.brain.call = backup
        def latest(now):
            faces = [face(now, person, 'bret')]
            if self.fake.x < -.2:      # Backing up brings someone else into view.
                faces.append(face(now, None, 'other'))
            return faces
        delivery = self.session.process_turn(Capture(uuid4().hex, 'session', uuid4().bytes * 1000, 96, 99, 99,
                                                     voiced_intervals=((0., 3.),)),
                                             Transcript("You're too close. Back up a bit.", -.01, True),
                                             self.session.revision, observation(), (face(self.clock(), person, 'bret'),),
                                             latest_faces=latest)
        self.assertTrue(self.brain.snapshots[1].context['personal_memory'].get('recent_exchanges')
                        or self.brain.snapshots[1].context['personal_memory'].get('current_session_exchanges'))
        self.assertEqual(self.rows('drive_result')[-1]['status'], 'completed')
        self.assertAlmostEqual(self.fake.x, -.8, places=1)
