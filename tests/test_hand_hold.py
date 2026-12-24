"""Holding something light, like a card (owner, November 20): hand_take, hand_grip, hand_let_go.

Owner, later November 20: he says "Okay, ready." and the open hand closes four seconds later, nothing more
said; told they missed it, hand_take opens it to try again.

Synthetic pulse transport, fake clock and fake range readings only; nothing here shows how the
hand looks, whether the fingers grip a card, or what the real sensors read when someone hands
him something.
"""
import unittest

from r3x.contracts import Cancellation, Capture, ToolCall, Transcript
from r3x.hand_hold import held, set_held, CLOSE_AFTER_S, FACE_NEAR_PX, LET_GO_S, SETTLE_S, WAIT_S, HandWatch
from r3x.output import OutputOwner
from r3x.robot_servos import RobotServos
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.servo_poses import (POKER_NEAR_OBSTACLE, FULL_DOWN, FINGERS_CLOSED, FINGERS_OPEN, HAND_PARK, HAND_STEPS, LIMITS, NAMED_POSES, NECK_CENTER,
                             PARK, POSE_COMMANDS, REST, THROTTLE, THROTTLE_GRAB, THROTTLE_HAND, head_pose)
from r3x.servos import ServoRequest
from r3x.session import Session
from tests.test_memory_core import MemoryFixture
from tests.test_servos import Clock, PulsePort
from tests.test_voice_core import Brain

CLEAR = {'front_right_m': .9, 'front_radial_right_m': .85, 'left_back_m': 1.5}


class HandWatchTests(unittest.TestCase):
    """Held out to give it back: 'grip' means someone is at the hand to take it."""
    def settle(self, watch, front, face=None):
        for t in (0., .2, .4):
            self.assertIsNone(watch.observe(t, front, face))

    def test_something_coming_into_reach_closes_it_once_it_stays(self):
        watch = HandWatch(0.)
        self.settle(watch, .9)
        self.assertIsNone(watch.observe(SETTLE_S, .85, None))
        self.assertIsNone(watch.observe(1., .4, None))      # One near reading could be a flicker.
        self.assertIsNone(watch.observe(1.1, .38, None))
        self.assertEqual(watch.observe(1.2, .38, None), 'grip')

    def test_one_flickered_report_read_three_times_does_not_close_it(self):
        # Review, November 20: the frame loop looks about thirty times a second and the wheel board reports
        # ten times a second, so one bad report was read as "two near readings in a row".
        watch = HandWatch(0.)
        self.settle(watch, .9)
        for t in (1., 1.033, 1.066):
            self.assertIsNone(watch.observe(t, .3, None))
        self.assertIsNone(watch.observe(1.1, .9, None))
        self.assertIsNone(watch.observe(1.133, .9, None))

    def test_a_flicker_and_the_arm_already_in_view_do_not_close_it(self):
        watch = HandWatch(0.)
        self.settle(watch, .9)
        for t, front in ((1., .4), (1.1, .9), (1.2, .4), (1.3, .9)):
            self.assertIsNone(watch.observe(t, front, None))
        arm_in_view = HandWatch(0.)
        self.settle(arm_in_view, .42)   # The reach itself reads 0.42 m: only something nearer counts.
        self.assertIsNone(arm_in_view.observe(1., .40, None))
        self.assertIsNone(arm_in_view.observe(1.1, .40, None))
        self.assertIsNone(arm_in_view.observe(1.2, .30, None))
        self.assertIsNone(arm_in_view.observe(1.3, .29, None))
        self.assertEqual(arm_in_view.observe(1.4, .29, None), 'grip')

    def test_a_face_coming_close_closes_it_but_one_already_close_does_not(self):
        watch = HandWatch(0.)
        self.settle(watch, None, 150.)
        self.assertIsNone(watch.observe(1., None, FACE_NEAR_PX, 10.))       # One look by the camera,
        self.assertIsNone(watch.observe(1.03, None, FACE_NEAR_PX, 10.))     # read again by the next frame.
        self.assertEqual(watch.observe(1.5, None, FACE_NEAR_PX, 10.5), 'grip')   # Its next look agrees.
        gone = HandWatch(0.)
        self.settle(gone, None, 150.)
        self.assertIsNone(gone.observe(1., None, FACE_NEAR_PX, 10.))
        self.assertIsNone(gone.observe(1.5, None, 150., 10.5))              # They leaned back out.
        self.assertIsNone(gone.observe(2., None, FACE_NEAR_PX, 11.))
        already = HandWatch(0.)
        self.settle(already, None, FACE_NEAR_PX + 20)
        self.assertIsNone(already.observe(1., None, FACE_NEAR_PX + 40))

    def test_nothing_brought_ends_the_wait(self):
        watch = HandWatch(0.)
        self.settle(watch, .9)
        self.assertIsNone(watch.observe(WAIT_S - .1, .9, None))
        self.assertEqual(watch.observe(WAIT_S, .9, None), 'timeout')


class HandRig(unittest.TestCase):
    def setUp(self):
        self.clock, self.port = Clock(), PulsePort()
        self.robot = RobotServos('fake', open_port=lambda: self.port, clock=self.clock, wait=self.clock.wait)
        self.robot.owner.wait = self.clock.wait
        self.robot.start(); self.robot.open_eyes(); self.addCleanup(self.robot.close)
        self.space = dict(CLEAR)
        self.robot.arm_space = lambda: self.space
        self.faces = []
        self.robot.hand_faces = lambda: self.faces

    def frames(self, seconds, step=.1):
        end = self.clock() + seconds
        while self.clock() < end:
            self.robot.before_frame()
            if self.robot._hand_worker is not None:
                self.robot._hand_worker.join(5.)
            self.clock.now += step

    def hand(self):
        return {ch: self.port.pose[ch] for ch in THROTTLE_HAND}

    def arm(self):
        return {ch: self.port.pose[ch] for ch in THROTTLE}

    def holding(self):
        self.take()
        self.assertEqual(self.robot.execute_pose('hand_grip', Cancellation(), 'grip').status, 'pulses_reached')
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(PARK), FINGERS_CLOSED))

    def take(self):
        receipt = self.robot.execute_pose('hand_take', Cancellation(), 'take')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        return receipt


class HandPoseTests(HandRig):
    def test_steps_are_offered_and_closed_is_the_lowest_pulse(self):
        self.assertTrue(set(HAND_STEPS) <= set(POSE_COMMANDS))
        self.assertEqual((FINGERS_CLOSED, FINGERS_OPEN), LIMITS[15])

    def test_take_reaches_out_open_and_looks_down_to_the_right(self):
        self.assertEqual(dict(THROTTLE_GRAB), {8: 1136 * 4, 9: 1554 * 4, 10: 743 * 4})   # Owner's grab position (November 21).
        self.assertEqual(dict(HAND_PARK)[14], 1451 * 4)                              # The hand level.
        self.take()
        self.assertEqual({ch: self.port.pose[ch] for ch in THROTTLE}, dict(THROTTLE_GRAB))
        self.assertEqual(self.hand(), {14: dict(HAND_PARK)[14], 15: FINGERS_OPEN})
        self.assertGreater(self.port.pose[0], NECK_CENTER)                    # To his right.
        self.assertLess(head_pose(self.port.pose)[0], 0)                      # And down.
        self.assertEqual(self.robot.hand_state(), 'open')
        self.assertTrue(self.robot.owner.holding_requested_look())

    def test_no_room_at_the_front_right_refuses_it(self):
        self.space = {'front_right_m': .25, 'front_radial_right_m': .42}
        receipt = self.robot.execute_pose('hand_take', Cancellation(), 'take')
        self.assertEqual((receipt.status, receipt.reason), ('rejected', 'ThrottleExtensionBlocked:front_right_0.25m'))
        self.assertEqual(self.robot.hand_state(), 'empty')
        self.assertEqual(self.hand(), dict(HAND_PARK))

    def test_it_closes_three_seconds_after_the_arm_is_out_and_he_holds_it(self):
        self.assertEqual(CLOSE_AFTER_S, 3.)   # Owner, November 21 (was four).
        self.take()
        self.space = {'front_right_m': .3, 'front_radial_right_m': .32}   # A hand with a card comes in:
        self.faces = [(FACE_NEAR_PX + 50, self.clock())]                  # nothing closes it early.
        self.frames(CLOSE_AFTER_S - .2)
        self.assertEqual((self.robot.hand_state(), self.port.pose[15]), ('open', FINGERS_OPEN))
        self.frames(.4)
        self.assertEqual(self.port.pose[15], FINGERS_CLOSED)
        self.assertEqual(self.robot.hand_state(), 'holding')
        self.assertTrue(self.robot.hand_closed_on_time())
        self.assertEqual(self.arm(), dict(PARK))                            # Folded in as for a drive.
        self.assertFalse(self.robot.owner.holding_requested_look())        # Eyes back to the people.
        self.assertTrue(set(THROTTLE_HAND) <= self.robot.owner.held_channels)
        self.clock.now += 200.   # Long past the 90 s yield of a person's pose.
        self.robot.owner.yield_stale_hold()
        self.assertTrue(set(THROTTLE_HAND) <= self.robot.owner.held_channels)

    def test_relax_the_drive_and_idle_never_let_it_go(self):
        # Owner, November 20: while he holds something, idle movement must not let it go either.
        import random
        from r3x.servo_poses import IdlePhrase
        self.holding()
        owner = self.robot.owner
        def request(kind, **kw):
            return owner.execute(ServoRequest(kind, owner.version, kind, self.clock() + 120., **kw), Cancellation())
        self.assertEqual(self.robot.execute_pose('release_poses', Cancellation(), 'relax').status, 'pulses_reached')
        self.assertEqual(request('talking').status, 'pulses_reached')
        for seed in range(5):
            owner.rng = random.Random(seed)
            self.assertEqual(request('idle', idle=IdlePhrase((('throttle', 0.),), throttle_rest=True)).status,
                             'pulses_reached')
        self.assertEqual(self.robot.execute_pose('arm_dance', Cancellation(), 'dance').status, 'pulses_reached')
        self.clock.now += 200.   # Past every hold's yield.
        owner.yield_stale_hold()
        self.assertEqual(request('base_park').status, 'pulses_reached')
        owner.begin_arm_return()
        self.assertEqual(owner.return_arm().status, 'pulses_reached')
        self.assertEqual(self.port.pose[15], FINGERS_CLOSED)
        self.assertEqual(self.arm(), dict(PARK))   # Still folded in after the drive.
        self.assertEqual(self.robot.hand_state(), 'holding')
        self.assertTrue({*THROTTLE, *THROTTLE_HAND} <= owner.held_channels)

    def test_give_back_reaches_out_and_opens_when_someone_comes(self):
        self.holding()
        self.assertEqual(self.robot.execute_pose('hand_let_go', Cancellation(), 'go').status, 'pulses_reached')
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(THROTTLE_GRAB), FINGERS_CLOSED))
        self.assertEqual(self.robot.hand_state(), 'offering')
        self.assertTrue(self.robot.owner.holding_requested_look())   # Looking at the hand.
        self.frames(1.)
        self.assertEqual(self.port.pose[15], FINGERS_CLOSED)          # Nobody near yet.
        self.space = {'front_right_m': .3, 'front_radial_right_m': .32}
        self.frames(.4)
        self.assertEqual(self.port.pose[15], FINGERS_OPEN)
        self.space = dict(CLEAR)
        self.frames(LET_GO_S + .3)
        self.assertEqual(self.arm(), dict(REST))
        self.assertEqual(self.hand(), dict(HAND_PARK))
        self.assertEqual(self.robot.hand_state(), 'empty')
        self.assertFalse({*THROTTLE, *THROTTLE_HAND} & self.robot.owner.held_channels)

    def test_nobody_coming_for_it_folds_it_back_in(self):
        self.holding()
        self.robot.execute_pose('hand_let_go', Cancellation(), 'go')
        self.frames(WAIT_S + 1., step=.5)
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(PARK), FINGERS_CLOSED))
        self.assertEqual(self.robot.hand_state(), 'holding')

    def test_the_hand_reaches_with_the_room_the_sensor_reads_when_nobody_is_near(self):
        # Run b6249519: with Bret three feet away the front right read 0.48-0.49 m and "let go" was refused
        # twice; with nobody near it read 0.52 m (run 17e088f3). Not a full extension: 0.3 m is enough.
        self.space = {'front_right_m': .48, 'front_radial_right_m': .49}
        self.take()
        self.robot.execute_pose('hand_grip', Cancellation(), 'grip')
        receipt = self.robot.execute_pose('hand_let_go', Cancellation(), 'go')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        self.assertEqual(self.robot.hand_state(), 'offering')
        offer = self.robot.execute_pose('throttle_offer', Cancellation(), 'offer')   # A full extension still wants 0.5 m.
        self.assertEqual(offer.reason, 'ThrottleExtensionBlocked:front_right_0.48m')

    def test_give_back_needs_room_and_keeps_holding_otherwise(self):
        self.holding()
        self.space = {'front_right_m': .25, 'front_radial_right_m': .42}
        self.assertEqual(self.robot.execute_pose('hand_let_go', Cancellation(), 'go').status, 'rejected')
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(PARK), FINGERS_CLOSED))
        self.assertEqual(self.robot.hand_state(), 'holding')

    def test_missed_it_opens_the_hand_to_try_again(self):
        remembered = []
        self.robot.held_memory = (lambda: False, lambda holding, why: remembered.append((holding, why)))
        self.take()
        self.frames(CLOSE_AFTER_S + .5)
        self.assertEqual((self.robot.hand_state(), self.arm(), self.port.pose[15]), ('holding', dict(PARK), FINGERS_CLOSED))
        self.take()                                                          # "I didn't make it."
        self.assertEqual((self.robot.hand_state(), self.arm(), self.port.pose[15]), ('open', dict(THROTTLE_GRAB), FINGERS_OPEN))
        self.assertFalse(self.robot.hand_closed_on_time())
        self.assertEqual(remembered, [(True, 'gripped'), (False, 'try_again')])
        self.frames(CLOSE_AFTER_S + .5)                                      # Another four seconds.
        self.assertEqual((self.robot.hand_state(), self.port.pose[15]), ('holding', FINGERS_CLOSED))

    def test_closed_on_their_word_it_is_not_opened_to_try_again(self):
        self.take()
        self.robot.execute_pose('hand_grip', Cancellation(), 'there-you-go')   # Said before the four seconds.
        self.assertFalse(self.robot.hand_closed_on_time())
        self.assertEqual(self.robot.execute_pose('hand_take', Cancellation(), 'again').reason, 'AlreadyHoldingSomething')

    def test_another_arm_pose_ends_the_wait(self):
        self.take()
        self.assertEqual(self.robot.execute_pose('throttle_high_five', Cancellation(), 'five').status, 'pulses_reached')
        self.assertEqual(self.robot.hand_state(), 'empty')
        self.space = {'front_right_m': .3, 'front_radial_right_m': .3}
        self.frames(1.)
        self.assertEqual(self.port.pose[15], FINGERS_OPEN)   # Nothing closes it now.


    def test_put_it_on_the_floor_lowers_then_opens_then_rests(self):
        self.holding()
        receipt = self.robot.execute_pose('hand_put_down', Cancellation(), 'down')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(FULL_DOWN), FINGERS_OPEN))
        self.assertEqual(self.robot.hand_state(), 'letting_go')
        self.frames(LET_GO_S + .3)
        self.assertEqual(self.arm(), dict(REST))
        self.assertEqual(self.robot.hand_state(), 'empty')

    def test_put_down_needs_something_held_and_room(self):
        self.assertEqual(self.robot.execute_pose('hand_put_down', Cancellation(), 'down').reason, 'NotHoldingAnything')
        self.holding()
        self.space = {'front_right_m': .4, 'front_radial_right_m': .42}
        self.assertEqual(self.robot.execute_pose('hand_put_down', Cancellation(), 'down').status, 'rejected')
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(PARK), FINGERS_CLOSED))

    def test_holding_never_opens_to_take_another(self):
        self.holding()
        self.assertEqual(self.robot.execute_pose('hand_take', Cancellation(), 'take2').reason, 'AlreadyHoldingSomething')
        self.assertEqual(self.port.pose[15], FINGERS_CLOSED)


class Run471f4739Tests(HandRig):
    """Run 471f4739 (November 20): after a let go the arm never rested, the next "hold this" was refused
    for room, and the third crashed the frame loop and shut him down."""

    def let_go_from_grab(self):
        self.holding()
        self.robot.execute_pose('hand_let_go', Cancellation(), 'go')
        self.robot.execute_pose('hand_let_go', Cancellation(), 'go-now')   # Asked again: open now.
        self.assertEqual((self.robot.hand_state(), self.port.pose[15]), ('letting_go', FINGERS_OPEN))

    def test_the_rest_waits_for_a_busy_board_instead_of_giving_up(self):
        self.let_go_from_grab()
        owner, real, busy = self.robot.owner, self.robot.owner.execute, [6]
        def busy_execute(request, cancel):
            if request.request_id.startswith('hand:rest') and busy[0]:
                busy[0] -= 1
                from r3x.servos import ServoReceipt
                return ServoReceipt(request.request_id, 'rejected', owner.version, self.clock(), 'simulation',
                                    reason='ServoBusy')
            return real(request, cancel)
        owner.execute = busy_execute
        self.frames(LET_GO_S + .3)
        self.assertEqual(busy[0], 0)
        self.assertEqual(self.arm(), dict(REST))
        self.assertEqual(self.robot.hand_state(), 'empty')

    def test_idle_does_not_compete_with_the_hands_own_move(self):
        import threading
        gate = threading.Event()
        self.robot._hand_worker = threading.Thread(target=gate.wait, daemon=True)
        self.robot._hand_worker.start()
        self.assertTrue(self.robot.idle.busy())
        gate.set(); self.robot._hand_worker.join()
        self.assertFalse(self.robot.idle.busy())

    def test_the_frame_loop_never_sees_a_hand_error(self):
        rows = []
        self.robot.trace = type('T', (), {'emit': lambda _, event, **kw: rows.append((event, kw))})()
        self.robot._hand_state, self.robot._let_go_at = 'letting_go', None   # As during the third try's looks.
        self.robot.before_frame()
        self.robot._hand_state = 'offering'
        self.robot._hand = type('Broken', (), {'observe': lambda *a: 1 / 0})()
        self.robot.before_frame()
        self.assertIn(('hand_hold', {'status': 'tick_failed', 'error_type': 'ZeroDivisionError', 'state': 'offering'}), rows)

    def test_hold_this_again_right_after_a_let_go(self):
        self.let_go_from_grab()
        self.space = {'front_right_m': .30, 'front_radial_right_m': .33}   # Bret close with the next thing.
        receipt = self.robot.execute_pose('hand_take', Cancellation(), 'take-again')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)   # The arm is already out there.
        self.assertEqual((self.robot.hand_state(), self.port.pose[15]), ('open', FINGERS_OPEN))
        self.frames(1.)
        self.assertEqual(self.robot.hand_state(), 'open')   # Not closed by the person already standing there.


class ReviewNovember20Tests(unittest.TestCase):
    """Review, November 20: a request arriving while the hand made a move of its own was refused as busy
    ("I couldn't complete that movement"), and a return to rest that had been waiting for the board ran
    after a new "hold this" and pulled the arm back in. Here waits are real and short, so the hand's own
    move can be caught in the middle; the fake clock moves only when the test moves it."""

    def setUp(self):
        import time
        self.clock, self.port = Clock(), PulsePort()
        self.robot = RobotServos('fake', open_port=lambda: self.port, clock=self.clock, wait=lambda s: time.sleep(.001))
        self.robot.owner.wait = self.clock.wait
        self.robot.start(); self.robot.open_eyes(); self.addCleanup(self.robot.close)
        self.robot.arm_space = lambda: dict(CLEAR)
        self.assertEqual(self.robot.execute_pose('hand_take', Cancellation(), 'take').status, 'pulses_reached')
        self.assertEqual(self.robot.execute_pose('hand_grip', Cancellation(), 'grip').status, 'pulses_reached')
        self.robot.execute_pose('hand_let_go', Cancellation(), 'go')
        self.robot.execute_pose('hand_let_go', Cancellation(), 'go-now')
        self.assertEqual(self.robot.hand_state(), 'letting_go')

    def arm(self):
        return {ch: self.port.pose[ch] for ch in THROTTLE}

    def rest_caught_in_the_middle(self):
        """The arm's own return to rest starts and stops part way, holding the board for a moment."""
        import threading
        entered, release = threading.Event(), threading.Event()
        def on_target():
            if threading.current_thread().name == 'throttle-hand':
                entered.set(); release.wait(5.)
        self.port.on_target = on_target
        self.clock.now += LET_GO_S + .1
        self.robot.before_frame()
        self.assertTrue(entered.wait(5.))
        threading.Timer(.1, release.set).start()

    def rest_waiting_for_the_board(self):
        """The return to rest starts while his line's talking motion has the board, and waits its turn."""
        import time
        owner, real, self.talking = self.robot.owner, self.robot.owner.execute, [True]
        def execute(request, cancel):
            if request.request_id.startswith('hand:rest') and self.talking[0]:
                from r3x.servos import ServoReceipt
                return ServoReceipt(request.request_id, 'rejected', owner.version, self.clock(), 'simulation',
                                    reason='ServoBusy')
            return real(request, cancel)
        owner.execute = execute
        self.clock.now += LET_GO_S + .1
        self.robot.before_frame()
        time.sleep(.02)
        self.assertTrue(self.robot._hand_worker.is_alive())

    def test_hold_this_during_the_arms_return_is_done_not_refused(self):
        self.rest_caught_in_the_middle()
        receipt = self.robot.execute_pose('hand_take', Cancellation(), 'take-again')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        self.assertEqual((self.robot.hand_state(), self.arm(), self.port.pose[15]), ('open', dict(THROTTLE_GRAB), FINGERS_OPEN))

    def test_a_look_during_the_arms_return_is_done_not_refused(self):
        self.rest_caught_in_the_middle()
        receipt = self.robot.execute_pose('look_left', Cancellation(), 'look')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        self.robot._hand_worker.join(5.)
        self.assertEqual((self.robot.hand_state(), self.arm()), ('empty', dict(REST)))   # The return still finished.

    def test_a_waiting_return_gives_way_to_a_new_hold_this(self):
        self.rest_waiting_for_the_board()
        receipt = self.robot.execute_pose('hand_take', Cancellation(), 'take-again')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        self.assertFalse(self.robot._hand_worker.is_alive())   # Dropped, not left to run after the request.
        self.talking[0] = False                                 # His line ends: nothing pulls the arm back in.
        for _ in range(5):
            self.robot.before_frame()
            self.clock.now += .1
        self.assertEqual((self.robot.hand_state(), self.arm(), self.port.pose[15]), ('open', dict(THROTTLE_GRAB), FINGERS_OPEN))

    def test_a_drive_drops_a_waiting_return_so_the_arm_stays_folded(self):
        self.rest_waiting_for_the_board()
        self.assertEqual(self.robot.prepare_base_motion(Cancellation()).status, 'pulses_reached')
        self.assertFalse(self.robot._hand_worker.is_alive())
        self.talking[0] = False
        for _ in range(5):
            self.robot.before_frame()
            self.clock.now += .1
        self.assertEqual((self.robot.hand_state(), self.arm()), ('empty', dict(PARK)))


class WrongHoldTests(HandRig):
    """Review, November 20: he cannot feel his hand, so "holding" must not start from nothing, and the
    arm must not be left out or unfolded while he holds something."""

    def test_a_grip_with_no_hand_out_closes_nothing_and_remembers_nothing(self):
        remembered = []
        self.robot.held_memory = (lambda: False, lambda holding, why: remembered.append(holding))
        self.take()
        self.robot.execute_pose('throttle_high_five', Cancellation(), 'five')   # Another arm pose ended the wait.
        self.robot.execute_pose('release_poses', Cancellation(), 'relax')
        self.assertEqual(self.robot.hand_state(), 'empty')
        receipt = self.robot.execute_pose('hand_grip', Cancellation(), 'late')   # "There you go", too late.
        self.assertEqual((receipt.status, receipt.reason), ('rejected', 'HandNotOut'))
        self.assertEqual(self.robot.hand_state(), 'empty')
        self.assertNotEqual(self.port.pose[15], FINGERS_CLOSED)
        self.assertEqual(remembered, [])

    def test_told_to_relax_while_holding_it_out_folds_it_back_in(self):
        self.holding()
        self.robot.execute_pose('hand_let_go', Cancellation(), 'go')
        self.assertEqual(self.arm(), dict(THROTTLE_GRAB))
        self.assertEqual(self.robot.execute_pose('release_poses', Cancellation(), 'relax').status, 'pulses_reached')
        self.assertEqual((self.robot.hand_state(), self.arm(), self.port.pose[15]), ('holding', dict(PARK), FINGERS_CLOSED))

    def test_on_guard_the_arm_stays_folded_with_what_he_holds(self):
        self.holding()
        self.assertEqual(self.robot.sentry_stance(Cancellation()).status, 'pulses_reached')
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(PARK), FINGERS_CLOSED))
        self.assertEqual(self.robot.sentry_arm(True, Cancellation()).status, 'pulses_reached')   # At an intruder.
        self.assertEqual((self.arm(), self.port.pose[15]), (dict(PARK), FINGERS_CLOSED))


class RunFe1d4feaTests(HandRig):
    """Run fe1d4fea (November 20): the fingers closed only after "Got it." played, and the arm folded as
    they were still closing."""

    def test_the_fingers_close_quickly_and_grip_before_the_arm_moves(self):
        from r3x.hand_hold import GRIP_SETTLE_S
        from r3x.servo_poses import FINGER_SPEED, pose_lanes
        self.assertEqual(pose_lanes('hand_grip', dict(self.port.pose))[0][0].speed, FINGER_SPEED)
        self.take()
        writes = []
        self.port.on_target = lambda: writes.append((self.clock(), dict(self.port.pose)))
        self.robot.execute_pose('hand_grip', Cancellation(), 'grip')
        closed_at = next(t for t, pose in writes if pose[15] == FINGERS_CLOSED)
        arm_at = next(t for t, pose in writes if pose[8] != dict(THROTTLE_GRAB)[8])
        self.assertGreaterEqual(arm_at - closed_at, GRIP_SETTLE_S)
        self.assertEqual(self.arm(), dict(PARK))


class RememberedHoldTests(MemoryFixture):
    """Owner, November 20: holding something survives a shutdown and the next launch."""

    def robot(self, port):
        clock = Clock()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait)
        robot.owner.wait = clock.wait
        robot.held_memory = (lambda: held(self.store), lambda holding, why: set_held(self.store, holding, why))
        robot.arm_space = lambda: dict(CLEAR)
        return robot, clock

    def test_the_table_starts_empty_and_keeps_one_row(self):
        self.assertFalse(held(self.store))
        set_held(self.store, True, 'owner')
        set_held(self.store, True, 'gripped')
        self.assertTrue(held(self.store))
        self.assertEqual(len(self.store.rows('SELECT * FROM held_item')), 1)

    def test_a_grip_lasts_through_shutdown_and_the_next_wake(self):
        port = PulsePort()
        robot, clock = self.robot(port)
        robot.start(); robot.open_eyes()
        self.assertEqual(robot.execute_pose('hand_take', Cancellation(), 'take').status, 'pulses_reached')
        robot.execute_pose('hand_grip', Cancellation(), 'grip')
        self.assertTrue(held(self.store))
        robot.close()
        self.assertEqual(port.pose[15], FINGERS_CLOSED)            # The shutdown park leaves it closed.
        self.assertEqual({ch: port.pose[ch] for ch in THROTTLE}, dict(PARK))
        again, clock = self.robot(port)
        again.start(); again.open_eyes(); self.addCleanup(again.close)
        self.assertEqual(port.pose[15], FINGERS_CLOSED)            # The wake leaves it closed too.
        self.assertEqual({ch: port.pose[ch] for ch in THROTTLE}, dict(PARK))   # And the arm folded.
        self.assertEqual(again.hand_state(), 'holding')
        self.assertTrue({*THROTTLE, *THROTTLE_HAND} <= again.owner.held_channels)
        self.assertEqual(again.execute_pose('hand_put_down', Cancellation(), 'down').status, 'pulses_reached')
        self.assertFalse(held(self.store))

    def test_a_board_switched_off_closes_the_fingers_first_when_holding(self):
        set_held(self.store, True, 'owner')
        port = PulsePort()
        port.pose = {ch: 0 for ch in port.pose}   # Off since power-up.
        robot, clock = self.robot(port)
        robot.start(); robot.open_eyes(); self.addCleanup(robot.close)
        self.assertEqual(port.pose[15], FINGERS_CLOSED)
        self.assertEqual(robot.hand_state(), 'holding')


class HandTimingTests(HandRig):
    def test_the_countdown_starts_when_the_arm_is_out_not_after_the_look(self):
        # Run 5aa92add (owner, November 21): the arm was out 1.8 s before "Okay, ready." began and the
        # countdown started when the line ended, so it closed about 8 s after the arm got there.
        look = self.robot._look_at_hand
        def slow_look(request_id):
            look(request_id)
            self.clock.now += 2.   # Turning to look at the hand takes a while on the robot.
        self.robot._look_at_hand = slow_look
        self.take()
        self.frames(CLOSE_AFTER_S - 2. - .3)
        self.assertEqual((self.robot.hand_state(), self.port.pose[15]), ('open', FINGERS_OPEN))
        self.frames(.6)
        self.assertEqual(self.port.pose[15], FINGERS_CLOSED)

    def test_a_traced_let_go_finishes_and_rests_the_arm_once(self):
        # Run 5aa92add: logging the arm's rest raised a TypeError, so the hand stayed letting_go and every
        # frame sent the arm to rest again (about 200 times) until shutdown. Untraced checks never saw it.
        rows = []
        self.robot.trace = type('Trace', (), {'emit': lambda _, event, **row: rows.append((event, row))})()
        self.take()
        self.assertEqual(self.robot.execute_pose('hand_let_go', Cancellation(), 'go').status, 'pulses_reached')
        self.frames(LET_GO_S + 1.)
        self.assertEqual(self.robot.hand_state(), 'empty')
        self.assertEqual(self.arm(), dict(REST))
        rests = [row for event, row in rows if event == 'hand_hold' and row.get('status') == 'arm_rest']
        self.assertEqual([row['move_status'] for row in rests], ['pulses_reached'])
        self.assertFalse([row for event, row in rows if row.get('error_type')])


class HandConversationTests(MemoryFixture):
    """The production session runs the model's chosen steps; the model here is scripted."""

    def test_hold_this_then_let_it_go(self):
        clock, port = Clock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait)
        robot.owner.wait = clock.wait
        robot.start(); robot.open_eyes(); self.addCleanup(robot.close)
        space = dict(CLEAR)
        robot.arm_space = lambda: space
        # A line after the reach would keep them standing there: only "Okay, ready." is said.
        take = ToolCall('take', 'set_robot_pose', {'poses': ['hand_take'], 'look_after': None,
                                                   'say_before': None, 'text': 'Pop it in my hand.'})
        brain = Brain(take)
        output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace, robot=robot)
        session = Session('s', brain, output, self.state.trace, self.state); self.addCleanup(session.close)

        def turn(index, text):
            return session.process_turn(Capture(str(index), 's', bytes(1024), 98 + index * 10, 99 + index * 10,
                                                99.6 + index * 10), Transcript(text, -.01, True), session.revision)

        def wait(seconds):
            end = clock() + seconds
            while clock() < end:
                robot.before_frame()
                if robot._hand_worker is not None:
                    robot._hand_worker.join(5.)
                clock.now += .1
        result = turn(0, 'Can you hold this card?')
        self.assertEqual(result.completed_text, ['Okay, ready.'])
        self.assertEqual(port.pose[15], FINGERS_OPEN)
        wait(CLOSE_AFTER_S - .3)
        self.assertEqual(port.pose[15], FINGERS_OPEN)
        wait(.6)
        self.assertEqual(port.pose[15], FINGERS_CLOSED)
        brain.text = take   # "I didn't make it": the hand opens and reaches out again.
        self.assertEqual(turn(1, "Wait, I didn't make it in time.").completed_text, ['Okay, ready.'])
        self.assertIn('missed it', brain.snapshots[-1].context['robot_pose_state']['throttle_hand'])
        self.assertEqual(port.pose[15], FINGERS_OPEN)
        wait(CLOSE_AFTER_S + .3)
        self.assertEqual(port.pose[15], FINGERS_CLOSED)
        brain.text = 'Got it.'
        turn(2, 'Thanks.')
        self.assertIn('closed by themselves', brain.snapshots[-1].context['robot_pose_state']['throttle_hand'])
        space['front_right_m'] = .9   # They step back before asking for it.
        brain.text = ToolCall('go', 'set_robot_pose', {'poses': ['hand_let_go'], 'look_after': None,
                                                       'say_before': None, 'text': 'All yours.'})
        self.assertEqual(turn(3, 'You can let it go now.').completed_text, ['All yours.'])
        self.assertEqual(port.pose[15], FINGERS_CLOSED)   # Out again, opening once they come for it.
        for reading in (.9, .9, .9, .9, .9, .9, .9, .3, .3, .3):
            space['front_right_m'] = reading
            robot.before_frame()
            if robot._hand_worker is not None:
                robot._hand_worker.join(5.)
            clock.now += .1
        self.assertEqual(port.pose[15], FINGERS_OPEN)

    def test_the_hand_moves_while_he_says_it(self):
        import threading
        clock, port = Clock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait)
        robot.owner.wait = clock.wait
        robot.start(); robot.open_eyes(); self.addCleanup(robot.close)
        robot.arm_space = lambda: dict(CLEAR)
        self.assertEqual(robot.execute_pose('hand_take', Cancellation(), 'take').status, 'pulses_reached')
        moved, real = threading.Event(), robot.execute_pose
        def execute_pose(*args, **kwargs):
            moved.set()
            return real(*args, **kwargs)
        robot.execute_pose = execute_pose
        seen = []
        class Sink(SyntheticSink):
            def play(inner, *args):
                seen.append(moved.wait(2.))   # "Got it." is still playing when the fingers close.
                return super().play(*args)
        brain = Brain(ToolCall('grip', 'set_robot_pose', {'poses': ['hand_grip'], 'look_after': None,
                                                          'say_before': 'Got it.', 'text': None}))
        output = OutputOwner(SyntheticTTS(), Sink(), self.state.trace, robot=robot)
        session = Session('s', brain, output, self.state.trace, self.state); self.addCleanup(session.close)
        result = session.process_turn(Capture('0', 's', bytes(1024), 98, 99, 99.6),
                                      Transcript('There you go.', -.01, True), session.revision)
        self.assertEqual(result.completed_text, ['Got it.'])
        self.assertEqual(seen[:1], [True])
        self.assertEqual(port.pose[15], FINGERS_CLOSED)

    def test_no_room_asks_them_to_step_back(self):
        clock, port = Clock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait)
        robot.owner.wait = clock.wait
        robot.start(); robot.open_eyes(); self.addCleanup(robot.close)
        robot.arm_space = lambda: {'front_right_m': .25, 'front_radial_right_m': .25}
        brain = Brain(ToolCall('take', 'set_robot_pose', {'poses': ['hand_take'], 'look_after': None,
                                                          'say_before': None, 'text': 'Pop it in my hand.'}))
        output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace, robot=robot)
        session = Session('s', brain, output, self.state.trace, self.state); self.addCleanup(session.close)
        result = session.process_turn(Capture('0', 's', bytes(1024), 98, 99, 99.6),
                                      Transcript('Can you hold this?', -.01, True), session.revision)
        self.assertEqual(result.completed_text, ['Step back a little so my arm has room.'])
        receipt = [m for m in session.history if 'Robot pose controller receipt' in str(m.get('content'))][-1]
        self.assertIn('step back', receipt['content'])

    def scripted(self, call, robot):
        output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace, robot=robot)
        session = Session('session', Brain(call), output, self.state.trace, self.state); self.addCleanup(session.close)
        return session

    def robot(self):
        clock, port = Clock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait)
        robot.owner.wait = clock.wait
        robot.start(); robot.open_eyes(); self.addCleanup(robot.close)
        robot.arm_space = lambda: dict(CLEAR)
        return robot, clock, port

    def test_a_refused_hand_step_says_what_to_do_next(self):
        # Review, November 20: these were all "I couldn't complete that movement."
        robot, clock, port = self.robot()
        session = self.scripted(ToolCall('grip', 'set_robot_pose', {'poses': ['hand_grip'], 'look_after': None,
                                                                    'say_before': None, 'text': 'Got it.'}), robot)
        result = session.process_turn(Capture('0', 'session', bytes(1024), 98, 99, 99.6),
                                      Transcript('There you go.', -.01, True), session.revision)
        self.assertEqual(result.completed_text, ["My hand's not out. Ask me to hold it again."])
        receipt = [m for m in session.history if 'Robot pose controller receipt' in str(m.get('content'))][-1]
        self.assertIn('hand_take', receipt['content'])
        self.assertEqual(port.pose[15], dict(HAND_PARK)[15])

    def test_unknown_rear_left_never_becomes_an_obstacle_or_an_all_clear(self):
        robot, clock, port = self.robot()
        robot.owner.kept_arms = frozenset({'poker'})
        robot.arm_space = lambda: dict(CLEAR, rear_left_m=None)
        session = self.scripted(ToolCall('try', 'set_robot_pose', {'poses': ['poker_out', 'tilt_left'],
                                'look_after': None, 'say_before': None, 'text': 'Fully extended.'}), robot)
        result = session.process_turn(Capture('0', 'session', bytes(1024), 98, 99, 99.6),
                                      Transcript('Extend the poker arm and tilt your head.', -.01, True), session.revision)
        self.assertEqual(result.completed_text, ["I can't get a reading behind me on the left, so I'm keeping that arm close."])
        self.assertEqual(session.brain.snapshots[-1].context['robot_pose_state']['poker_rear_left'], 'no_reading')
        self.assertEqual(robot.owner.kept_arms, {'poker'})
        for channel in (12, 13):
            lo, hi = POKER_NEAR_OBSTACLE[channel]
            self.assertLessEqual(lo, port.pose[channel])
            self.assertLessEqual(port.pose[channel], hi)
        poses = [r for r in self.state.trace.rows if r['event'] == 'robot_pose_result']
        self.assertEqual(poses[0]['reason'], 'PokerArmReadingUnavailable')
        self.assertEqual(poses[1]['pose'], 'tilt_left')
        from r3x.actions import how_it_went
        action = self.state.actions.recent[-1]
        self.assertEqual(action['motion']['status'], 'partial')
        self.assertIn('no reading behind you on the left', how_it_went(action))

    def test_one_clear_reading_does_not_release_the_poker_arm_or_blame_a_blockage(self):
        robot, clock, port = self.robot()
        robot.owner.kept_arms = frozenset({'poker'})
        robot.arm_space = lambda: dict(CLEAR, rear_left_m=.52)
        receipt = robot.execute_pose('poker_out', Cancellation(), 'waiting')
        self.assertEqual(receipt.reason, 'PokerArmWaitingForClearance')
        self.assertEqual(robot.owner.kept_arms, {'poker'})

    def test_a_kept_poker_arm_says_why_once(self):
        # Run 6549d643 (owner, November 21): "I couldn't complete that movement.", then "a mystery".
        robot, clock, port = self.robot()
        robot.owner.kept_arms = frozenset({'poker'})
        robot.arm_space = lambda: dict(CLEAR, rear_left_m=.4)
        session = self.scripted(ToolCall('down', 'set_robot_pose', {'poses': ['poker_down'], 'look_after': None,
                                                                    'say_before': None, 'text': 'Poker down.'}), robot)
        result = session.process_turn(Capture('0', 'session', bytes(1024), 98, 99, 99.6),
                                      Transcript('Can you put down your poker arm?', -.01, True), session.revision)
        # Owner, November 24: it comes out a little instead of not at all, and he says it stopped short.
        self.assertEqual(result.completed_text, ["Something's close behind me on my left, so that's as far as that arm goes."])
        self.assertEqual((port.pose[12], port.pose[13]), (POKER_NEAR_OBSTACLE[12][1], POKER_NEAR_OBSTACLE[13][0]))   # Least far out.
        receipt = [m for m in session.history if 'Robot pose controller receipt' in str(m.get('content'))][-1]
        self.assertIn('PokerArmLimitedByObstacle', receipt['content'])
        self.assertIn('left-back sensors read something close', receipt['content'])

    def test_hold_this_with_a_full_hand_says_to_let_go_first(self):
        robot, clock, port = self.robot()
        robot.execute_pose('hand_take', Cancellation(), 'take'); robot.execute_pose('hand_grip', Cancellation(), 'grip')
        session = self.scripted(ToolCall('take', 'set_robot_pose', {'poses': ['hand_take'], 'look_after': None,
                                                                    'say_before': None, 'text': 'Pop it in.'}), robot)
        result = session.process_turn(Capture('0', 'session', bytes(1024), 98, 99, 99.6),
                                      Transcript('Can you hold this?', -.01, True), session.revision)
        self.assertEqual(result.completed_text, ["My hand's full. Tell me to let go first."])
        self.assertEqual(port.pose[15], FINGERS_CLOSED)

    def test_his_own_looks_go_on_while_he_holds_something(self):
        # Review, November 20: the closed hand counted as a pose a person had just asked for, so for as long
        # as he held something (across launches) none of his own beats could look or pose.
        from copy import deepcopy
        from r3x.proactive import Opportunity
        from tests.test_agency_plan import Planner, draft
        robot, clock, port = self.robot()
        self.state.trace.clock = clock
        robot.execute_pose('hand_take', Cancellation(), 'take'); robot.execute_pose('hand_grip', Cancellation(), 'grip')
        clock.now += 300.   # Long after anything a person asked of his servos.
        session = self.scripted(ToolCall('pose', 'set_robot_pose', {'poses': ['look_left'], 'look_after': None,
                                                                    'say_before': None, 'text': None}), robot)
        planner, value = Planner(), draft()
        value['steps'] = [{**value['steps'][0], 'kind': 'pose', 'instruction': 'One small silent curious movement.'}]
        planner.choose = lambda facts, cancel: deepcopy(value)
        session.agency_planner = planner
        neck = port.pose[0]
        session.process_opportunity(Opportunity('physical', 'session', clock(), None, None, (), float('-inf'), False,
                                                'reconsideration'), 0, lambda: True)
        self.assertIn('pose', planner.requests[0]['capabilities'])
        self.assertNotEqual(port.pose[0], neck)                   # His head turned to look.
        self.assertEqual((port.pose[15], {ch: port.pose[ch] for ch in THROTTLE}), (FINGERS_CLOSED, dict(PARK)))

    def test_his_own_beats_cannot_hold_out_the_hand(self):
        call = ToolCall('take', 'set_robot_pose', {'poses': ['hand_take'], 'look_after': None, 'say_before': None,
                                                   'text': None})
        context = {'robot_pose_enabled': True, 'state_revision': self.store.revision, 'trigger': 'visual_arrival'}
        with self.assertRaisesRegex(ValueError, 'HandStepsOnlyWhenAsked'):
            self.state.propose_pose(call, context, Cancellation())
        person = {k: v for k, v in context.items() if k != 'trigger'}
        self.assertEqual(self.state.propose_pose(call, person, Cancellation()), ('hand_take',))


if __name__ == '__main__':
    unittest.main()
