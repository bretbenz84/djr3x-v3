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

    def test_reverse_parks_only_the_poker_in_open_space(self):
        self.room()
        before = self.pose((4, 8, 9, 10))
        reverse, = self.run_trip(DriveStep('move', meters=-.25))
        self.assertEqual(reverse, {**dict(DRIVE_ARMS + POKER_DRIVE), **before})
        self.assertEqual(self.robot.kept_arms, {'poker'})

    def test_failed_beam_even_with_grid_and_clear_fused_reading(self):
        self.room(rl_radial=-1)
        self.drive.tick_arm_clearance()
        self.assertEqual(self.robot.kept_arms, ALL_ARMS)
        self.assertEqual(self.pose(dict(DRIVE_ARMS + POKER_DRIVE + PARK)), dict(DRIVE_ARMS + POKER_DRIVE + PARK))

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
