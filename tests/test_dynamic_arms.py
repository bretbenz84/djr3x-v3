"""Synthetic ESP32 telemetry, camera disparity and Maestro pulse receipts."""
from types import SimpleNamespace
import unittest

from r3x.contracts import Cancellation
from r3x.drive import DriveStep
from r3x.drive_space import ALL_ARMS, camera_arm_hazards
from r3x.servo_poses import DRIVE_ARMS, PARK, POKER_DRIVE
from tests.test_camera_depth import COLUMNS_M, grid, scene, view
from tests.test_drive import ArmFixture, plan, settle


class DynamicArms(ArmFixture, unittest.TestCase):

    def room(self, **changes):
        self.robot.arm_guard = True
        self.fake.tof.update(rl_radial=2000, rr_radial=2000)
        self.fake.tof.update(changes)
        settle()

    def run_trip(self, *steps):
        observed = []
        handle = self.fake.handle
        def record(command):
            if command['cmd'] in ('move', 'turn'):
                observed.append(self.pose(dict(DRIVE_ARMS + POKER_DRIVE + PARK)))
            handle(command)
        self.fake.handle = record
        result = self.drive.execute(plan(*steps), Cancellation())
        self.assertEqual(result.status, 'completed', result)
        self.robot._arm_return.join(3.)
        return observed

    def test_open_forward_then_turn_adds_the_poker_before_the_spin(self):
        self.room()
        before = self.pose((4, 6, 12, 13))
        forward, turn = self.run_trip(DriveStep('move', meters=.35), DriveStep('turn', degrees=30.))
        self.assertEqual(forward, {**before, **dict(PARK)})
        self.assertEqual(turn, {**dict(DRIVE_ARMS + POKER_DRIVE + PARK), 4: before[4]})
        self.assertEqual(self.robot.kept_arms, {'throttle', 'poker'})

    def test_forward_one_foot_with_a_wall_on_the_left_keeps_poker_out_and_heading_straight(self):
        self.room(lf=360, lb=360, rf=950, rb=950, rl=1560, rl_radial=1560)
        before = self.pose((6, 12, 13))
        poses = []
        handle = self.fake.handle
        def record(command):
            if command['cmd'] == 'drive' and command['lin']:
                poses.append(self.pose((6, 12, 13)))
            handle(command)
        self.fake.handle = record
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3048, pace='easy')), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertTrue(poses)
        self.assertTrue(all(p == before for p in poses), poses)
        self.assertLess(abs(self.fake.theta), 1.)
        self.assertGreater(self.fake.assist_gain, 0.)
        self.robot._arm_return.join(3.)
        self.assertNotIn('poker', self.robot.kept_arms)

    def test_short_straight_crawl_stops_if_the_path_closes(self):
        self.room(lf=360, lb=360, rf=950, rb=950)
        self.fake.sensors = lambda: ({}, [520]*64 if self.fake.x > .05 else None)
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3048, pace='easy')), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('blocked', 'arm_clearance_changed'), receipt)
        self.assertGreater(receipt.travelled_m, 0.)
        self.assertLess(receipt.travelled_m, .3)
        self.assertLess(abs(self.fake.theta), 1.)
        self.assertGreater(self.fake.assist_gain, 0.)

    def test_front_radial_closing_beside_clear_grid_stops_the_straight_crawl(self):
        self.room(lf=360, lb=360, rf=950, rb=950)
        self.fake.sensors = lambda: ({'fl_radial': 510, 'fl': 510} if self.fake.x > .05 else {}, None)
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3048, pace='easy')), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('partial', 'straight_path_changed'), receipt)
        self.assertLess(receipt.travelled_m, .3)
        self.assertGreater(self.fake.assist_gain, 0.)

    def test_unconfirmed_wall_steering_requires_poker_tuck(self):
        self.room(lf=360, lb=360, rf=950, rb=950)
        handle = self.fake.handle
        poses = []
        def record(command):
            if command.get('assist_gain') == 0.:
                self.fake.emit(type='ack', seq=command['seq'], accepted=False)
                return
            if command['cmd'] == 'drive' and command['lin']:
                poses.append(self.pose(dict(POKER_DRIVE)))
            handle(command)
        self.fake.handle = record
        self.drive.execute(plan(DriveStep('move', meters=.3048, pace='easy')), Cancellation())
        self.assertTrue(poses)
        self.assertTrue(all(p == dict(POKER_DRIVE) for p in poses), poses)

    def test_reverse_parks_only_the_poker_in_open_space(self):
        self.room()
        before = self.pose((4, 8, 9, 10))
        reverse, = self.run_trip(DriveStep('move', meters=-.25))
        self.assertEqual(reverse, {**dict(DRIVE_ARMS + POKER_DRIVE), **before})
        self.assertEqual(self.robot.kept_arms, {'poker'})

    def test_failed_beam_even_with_grid_and_clear_fused_reading(self):
        self.room(rl_radial=-1)
        self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, {'poker'})
        self.assertEqual(self.pose(dict(POKER_DRIVE)), dict(POKER_DRIVE))
        self.assertEqual(self.drive._near_arms(self.clock()), ALL_ARMS)

    def test_rear_dropout_after_turn_only_releases_clear_front_arms(self):
        self.room(rb=-1, rl_radial=-1, rr_radial=-1)
        self.run_trip(DriveStep('turn', degrees=15.))
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)
        self.drive.tick_arm_clearance()
        self.clock.wait(2.1)
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'hero', 'throttle'})
        self.robot._arm_return.join(3.)
        self.assertEqual(self.robot.kept_arms, {'poker'})
        self.assertEqual(self.pose(dict(POKER_DRIVE)), dict(POKER_DRIVE))
        self.room(rb=900)
        self.drive.tick_arm_clearance()
        self.clock.wait(2.1)
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'poker'})
        self.robot._arm_return.join(3.)
        self.assertFalse(self.robot.kept_arms)

    def test_a_can_only_the_left_back_beam_sees_keeps_the_poker_in_until_it_is_gone(self):
        # Run 2439f5c1 (owner, December 23): the arm came out into a trash can and the hand broke.
        self.room(rl=663, rl_radial=663, lb=117)
        self.drive.tick_arm_clearance()      # Already out when the can shows up: it goes in.
        self.assertIn('poker', self.robot.kept_arms)
        self.assertEqual(self.pose(dict(POKER_DRIVE)), dict(POKER_DRIVE))
        for _ in range(4):                   # And stays in however long the can stands there.
            self.clock.wait(4.)
            settle()
            self.assertNotIn('poker', self.drive.tick_arm_clearance() or ())
            if self.robot._arm_return is not None:
                self.robot._arm_return.join(3.)
        self.assertEqual(self.pose(dict(POKER_DRIVE)), dict(POKER_DRIVE))
        self.room(rl=2000, lb=1500)
        self.clock.wait(9.)                  # Past what he remembers seeing there.
        settle()
        self.drive.tick_arm_clearance()
        self.clock.wait(2.1)
        settle()
        self.assertIn('poker', self.drive.tick_arm_clearance())

    def test_a_missing_right_back_cannot_rule_out_a_tight_passage(self):
        self.room(rb=-1, lf=360, lb=450)
        self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)

    def test_hallway_keeps_every_arm_in_through_a_brief_clear_gap(self):
        self.room(lf=550, rf=540)
        reverse, = self.run_trip(DriveStep('move', meters=-.25))
        self.assertEqual(reverse, dict(DRIVE_ARMS + POKER_DRIVE + PARK))
        self.room(lf=1500, rf=1500)
        self.drive.tick_arm_clearance()
        self.clock.wait(1.)
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)

    def test_person_approaching_while_stationary_moves_only_the_exposed_arm(self):
        self.room()
        self.drive.tick_arm_clearance()
        self.room(lf=480)
        before = self.pose((0, 6, 8, 9, 10, 12, 13))
        self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, {'hero'})
        self.assertEqual(self.port.pose[4], dict(DRIVE_ARMS)[4])
        self.assertEqual(self.pose(before), before)

    def test_overhang_in_center_above_open_floor_and_loss_of_depth_scale(self):
        self.room()
        image = view(scene())
        image['edges'] = [(0., 3.3)]
        self.assertEqual(camera_arm_hazards(image, grid(COLUMNS_M)), {'hero', 'throttle'})
        self.fake.sensors = lambda: ({}, grid(COLUMNS_M)['grid'])
        self.drive.camera_depth = SimpleNamespace(latest=lambda now: dict(image, at=now))
        settle()
        self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, {'hero', 'throttle'})
        self.fake.sensors = None
        for _ in range(3):
            self.clock.wait(1.)
            settle()
            self.assertIsNone(self.drive.tick_arm_clearance())
        self.assertEqual(self.robot.kept_arms, {'hero', 'throttle'})

    def test_a_branch_appears_partway_through_a_move_then_disappears(self):
        self.room()
        self.fake.sensors = lambda: ({'lf': 370} if self.fake.x > .15 else {}, None)
        receipt = self.drive.execute(plan(DriveStep('move', meters=1.)), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('blocked', 'arm_clearance_changed'), receipt)
        self.assertGreater(receipt.travelled_m, 0.)
        self.assertLess(receipt.travelled_m, .8)
        self.assertIsNone(self.fake.pending)
        self.robot._arm_return.join(3.)
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)
        self.fake.sensors = None
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)

    def test_obstacle_interrupts_an_unfold_before_the_remaining_waypoints(self):
        import threading
        self.room(fr_radial=-1)
        self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)
        self.room(fr_radial=3000)
        self.drive.tick_arm_clearance()
        paused, resume = threading.Event(), threading.Event()
        def pause(seconds):
            paused.set()
            resume.wait(2.)
        self.robot.owner._arm_wait = pause
        self.clock.wait(2.1)
        settle()
        try:
            self.assertEqual(self.drive.tick_arm_clearance(), ALL_ARMS)
            self.assertTrue(paused.wait(2.))
            self.room(fr_radial=270)
            self.drive.tick_arm_clearance()
        finally:
            resume.set()
        self.robot._arm_return.join(3.)
        self.drive.tick_arm_clearance()
        self.assertEqual(self.pose(dict(PARK)), dict(PARK))
        self.assertIn('throttle', self.robot.kept_arms)

    def test_isolated_tree_branch_delays_extension_even_when_the_wheel_path_is_open(self):
        self.room()
        self.run_trip(DriveStep('move', meters=.3))
        samples = [3500] * 64
        samples[13] = 440
        self.fake.sensors = lambda: ({}, samples)
        settle()
        self.assertGreater(self.drive.space()['path_m'], 1.)
        self.drive.tick_arm_clearance()
        self.clock.wait(2.1)
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.assertEqual(self.pose(dict(PARK)), dict(PARK))
        self.fake.sensors = None
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.clock.wait(2.1)
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'throttle'})
        self.robot._arm_return.join(3.)

    def test_rear_left_grid_hit_still_holds_poker_but_releases_throttle_after_a_drive(self):
        self.room()
        self.run_trip(DriveStep('turn', degrees=30.))
        self.fake.rear_grid = [1800]*63 + [350]
        settle()
        self.drive.tick_arm_clearance()
        self.clock.wait(2.1)
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'throttle'})
        self.robot._arm_return.join(3.)
        self.assertEqual(self.robot.kept_arms, {'poker'})

    def test_scattered_single_cells_cannot_pin_both_arms_after_a_turn(self):
        self.room()
        self.run_trip(DriveStep('turn', degrees=30.))
        released = set()
        for n in range(12):
            front, rear = [1800]*64, [1800]*64
            front[5 + (n % 3)*8] = 391
            rear[6 + (n % 4)*8] = 360
            self.fake.sensors = lambda: ({}, front)
            self.fake.rear_grid = rear
            self.clock.wait(.22)
            settle()
            released.update(self.drive.tick_arm_clearance() or ())
        self.robot._arm_return.join(3.)
        self.assertEqual(released, {'poker', 'throttle'})
        self.assertFalse(self.robot.kept_arms)

    def test_required_throttle_with_no_route_refuses_before_wheels(self):
        self.room()
        stranded = {8: 4280, 9: 2048, 10: 9048}
        self.port.pose.update(stranded)
        receipt = self.drive.execute(plan(DriveStep('move', meters=.4)), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('refused', 'ArmParkFailed:ThrottleArmLeftWhereItWas'))
        self.robot._arm_return.join(3.)
        self.assertFalse(any(c['cmd'] in ('move', 'drive', 'turn') for c in self.fake.commands))
        self.assertEqual(self.pose(stranded), stranded)
        self.assertNotIn('throttle', self.robot.kept_arms)

    def test_stale_telemetry_requires_full_tuck_even_after_clear_reports(self):
        self.room()
        self.drive.tick_arm_clearance(now=self.clock() + 3.)
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)
        self.assertEqual(self.pose(dict(DRIVE_ARMS + POKER_DRIVE + PARK)), dict(DRIVE_ARMS + POKER_DRIVE + PARK))


class StartupClearance(ArmFixture, unittest.TestCase):
    guard_at_wake = True

    def setUp(self):
        super().setUp()
        # Only these three distances were logged in 2509eb75. Side beams, rear
        # grid and camera availability are synthetic, not a reconstruction.
        self.fake.tof.update(rl=1560, rl_radial=1560, rr_radial=1900, fr=1447, fr_radial=1447,
                             lf=720, lb=660, rf=750, rb=680)
        self.fake.sensors = lambda: ({}, [2000, 2000, 2000, 889, 889, 1447, 1447, 1447]*8)
        self.fake.rear_grid = [410, 420, 1800, 1800, 1800, 1800, 1800, 1800]*8
        self.drive.camera_depth = SimpleNamespace(latest=lambda now: None)
        settle()

    def test_wake_releases_both_arms_even_when_there_is_not_room_to_spin_arms_out(self):
        from r3x.servo_poses import AWAKE_ARMS, REST, POKER_UP
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.clock.wait(2.1)
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'poker', 'throttle'})
        self.robot._arm_return.join(3.)
        awake = dict(AWAKE_ARMS + REST + POKER_UP)
        self.assertEqual(self.pose(awake), awake)
        self.drive.tick_arm_clearance()
        self.assertFalse(self.robot.kept_arms)
        self.assertEqual(self.drive._near_arms(self.clock(), turning=True), ALL_ARMS)

    def test_missing_beam_is_identified_and_recovery_allows_the_wake_to_finish(self):
        from tests.test_voice_core import Trace
        self.drive.trace = Trace()
        self.fake.tof.update(fr_radial=-1)
        settle()
        for _ in range(2):
            self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)
        blocked = [r for r in self.drive.trace.rows if r['event'] == 'arm_clearance' and r['status'] == 'kept_blocked']
        self.assertEqual(blocked[-1]['unavailable'], ['front_right_radial_unavailable', 'fr_radial'])
        self.assertEqual(set(blocked[-1]['blocks']['sensor_unavailable']), ALL_ARMS)
        self.fake.tof.update(fr_radial=1900)
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.clock.wait(2.1)
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), ALL_ARMS)
        self.robot._arm_return.join(3.)
        self.assertFalse(self.robot.kept_arms)

    def test_wake_with_flickering_grid_and_static_left_side_reaches_awake_pose(self):
        # 855ec8cd: side 35-36 cm, front left usually 87 cm, centre 91 cm,
        # front right 93 cm, poker 156 cm. Individual grid cells weren't logged.
        from r3x.servo_poses import AWAKE_ARMS, REST, POKER_UP
        self.fake.tof.update(lf=358, lb=920, rf=951, rb=990, fl_radial=873, fr_radial=926)
        awake = dict(AWAKE_ARMS + REST + POKER_UP)
        for frame in range(15):
            front = [873, 873, 873, 917, 917, 926, 926, 926]*8
            if frame % 3:
                front[22] = 402
            if frame == 6:
                front[8:10] = [494, 494]
            self.fake.sensors = lambda: ({}, front)
            self.fake.rear_grid = [1700]*64
            if frame % 5:
                self.fake.rear_grid[21] = 360
            self.clock.wait(.22)
            settle()
            if self.drive.tick_arm_clearance():
                self.robot._arm_return.join(3.)
        self.assertFalse(self.robot.kept_arms)
        self.assertEqual(self.pose(awake), awake)
        self.assertEqual(self.drive._near_arms(self.clock(), turning=True), ALL_ARMS)
