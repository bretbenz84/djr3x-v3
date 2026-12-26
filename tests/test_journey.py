"""Synthetic telemetry, scripted camera, real drive execution. No hardware."""
import math
import unittest

from r3x.contracts import Cancellation
from r3x.drive import DriveStep
from r3x.drive_space import wrap
from tests import test_room_trips as rooms
from tests.test_drive import base_setup, plan, settle


class JourneyTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.fake, self.drive, self.world = base_setup(self)
        self.drive.start()
        self.addCleanup(self.drive.close)
        settle()

    def trip(self, *steps, origin='requested', cancel=None):
        return self.drive.execute(plan(*steps, clock=self.clock, origin=origin), cancel or Cancellation())

    def test_turn_then_bent_trip_returns_over_both_legs_and_restores_heading(self):
        self.assertEqual(self.trip(DriveStep('move', meters=1.2), DriveStep('turn', degrees=90.),
                                   DriveStep('move', meters=1.)).status, 'completed')
        self.assertTrue(self.drive.context('requested')['return_available'])
        self.assertEqual(self.trip(DriveStep('return_to_start'), origin='self_initiated').status, 'refused')
        self.assertEqual(self.trip(DriveStep('return_to_start'), DriveStep('move', meters=.2)).status, 'refused')
        result = self.trip(DriveStep('return_to_start'))
        self.assertEqual(result.status, 'completed', result)
        self.assertGreater(result.travelled_m, 2.)
        self.assertLess(math.hypot(self.fake.x, self.fake.y), .15)
        self.assertLess(abs(wrap(self.fake.theta)), 10)
        self.assertFalse(self.drive.context('requested')['return_available'])

    def test_an_interrupted_trip_still_has_a_return_path(self):
        cancel = Cancellation()
        self.drive.wait = lambda dt: self.clock.wait(dt) or (cancel.event.set() if self.fake.x > .6 else None)
        result = self.trip(DriveStep('move', meters=1.5), cancel=cancel)
        self.assertEqual(result.status, 'cancelled')
        self.drive.wait = self.clock.wait
        result = self.trip(DriveStep('return_to_start'))
        self.assertEqual(result.status, 'completed', result)
        self.assertLess(abs(self.fake.x), .15)

    def test_return_refuses_tight_passage_and_stale_trip(self):
        self.trip(DriveStep('move', meters=1.))
        self.fake.tof.update(lf=420, lb=420, rf=420, rb=420)
        settle()
        result = self.trip(DriveStep('return_to_start'))
        self.assertNotEqual(result.status, 'completed')
        self.assertEqual(result.travelled_m, 0.)
        self.clock.wait(601.)
        settle()
        self.assertFalse(self.drive.context('requested')['return_available'])

    def test_short_half_turn_blocks_the_following_move(self):
        self.fake.turn_scale = .65
        result = self.trip(DriveStep('turn', degrees=-180.), DriveStep('move', meters=1.))
        self.assertEqual(result.reason, 'large_turn_unverified')
        self.assertLess(result.steps[0]['measured_deg'], -100.)
        self.assertFalse(any(c['cmd']=='move' for c in self.fake.commands))

    def test_a_weak_right_guess_does_not_turn_the_base_away_from_the_left(self):
        head, _ = rooms.RoomTripTests.with_head(self, self.fake, self.drive)
        looks = []
        def locate(*args, **kwargs):
            looks.append((head['neck'], self.fake.theta))
            return dict(found=True, confidence='low' if len(looks)==1 else 'high',
                        x=.91 if len(looks)==1 else .32, width=.22, height=.61, note='tree')
        self.drive.look = lambda after: object()
        self.drive.locator = locate
        result = self.trip(DriveStep('seek', description='tree'))
        self.assertEqual(result.status, 'completed', result)
        self.assertGreater(looks[1][0], 30.)
        self.assertEqual(looks[1][1], 0.)
        self.assertGreater(self.fake.theta, 40.)

    def test_a_tall_tree_ends_the_approach_without_a_route_past_it(self):
        self.drive.look = lambda after: object()
        self.drive.locator = lambda *a, **kw: dict(found=True, confidence='high', x=.64, width=.28, height=.91, note='tree')
        self.drive.router = lambda *a: self.fail('asked how to get around the destination')
        result = self.trip(DriveStep('seek', description='tree'), DriveStep('approach', target='sought', stop_at_m=1.2))
        self.assertEqual(result.steps[-1]['reason'], 'target_fills_view_vertically', result)
        self.assertEqual(result.travelled_m, 0.)
        self.fake.front = lambda: 1.15
        settle()
        self.drive.locator = lambda *a, **kw: dict(found=True, confidence='high', x=.5, width=.2, height=.65, note='tree')
        result = self.trip(DriveStep('approach', target='sought'))
        self.assertEqual(result.steps[-1]['stop_at_m'], 1.2)
        self.assertEqual(result.travelled_m, 0.)

    def test_off_center_tree_and_open_hallway_do_not_relax_a_requested_distance(self):
        self.drive.look = lambda after: object()
        self.drive.locator = lambda *a, **kw: dict(found=True, confidence='high', x=.64, width=.28, height=.7, note='tree')
        self.drive.router = lambda *a: self.fail('routed around an uncertain target')
        self.fake.front = lambda: 1.15
        settle()
        result = self.trip(DriveStep('seek', description='tree'), DriveStep('approach', target='sought', stop_at_m=1.2))
        self.assertNotEqual(result.status, 'completed', result)
        self.assertEqual(result.travelled_m, 0.)

    def test_a_return_stops_when_the_sides_narrow_mid_leg(self):
        self.trip(DriveStep('move', meters=1.3))
        def narrow(dt):
            self.clock.wait(dt)
            if self.fake.x < 1.1:
                self.fake.tof.update(lf=420, lb=420, rf=420, rb=420)
        self.drive.wait = narrow
        result = self.trip(DriveStep('return_to_start'))
        self.assertEqual(result.reason, 'return_path_too_tight', result)
        self.assertGreater(self.fake.x, .6)

    def test_map_disagreement_prevents_a_success_report(self):
        from types import SimpleNamespace
        self.drive.navigator = SimpleNamespace(where=lambda: {'spot': 'desk'},
                                               capture=lambda cancel: {'spot': 'door'})
        self.trip(DriveStep('move', meters=1.))
        result = self.trip(DriveStep('return_to_start'))
        self.assertEqual(result.reason, 'return_spot_unverified', result)
        self.assertNotEqual(result.status, 'completed')

    def test_half_turn_records_disagreement_without_steering_back(self):
        self.fake.odom_slip = -.5
        result = self.trip(DriveStep('turn', degrees=180.))
        self.assertEqual(result.status, 'completed', result)
        self.assertGreater(result.steps[0]['heading_disagreement_deg'], 75)
        self.assertEqual(sum(c['cmd'] == 'turn' for c in self.fake.commands), 1)

    def test_explicit_clearance_brakes_while_rolling(self):
        self.drive.look = lambda after: object()
        self.drive.locator = lambda *a, **kw: dict(found=True, confidence='high', x=.5, width=.22, height=.6, note='tree')
        self.fake.front = lambda: 2.5 - self.fake.x
        settle()
        result = self.trip(DriveStep('seek', description='tree'), DriveStep('approach', target='sought', stop_at_m=1.2))
        self.assertGreater(self.fake.x, .5, result)
        self.assertGreaterEqual(self.fake.front(), 1.2, result)

    def test_view_disagrees_with_restored_heading(self):
        from types import SimpleNamespace
        from random import Random
        from r3x.room_map import THUMB_H, THUMB_W
        original = Random(32).randbytes(THUMB_W * THUMB_H)
        shifted = bytes(10) + original[:-10]
        self.drive.navigator = SimpleNamespace(where=lambda: {}, thumb_now=lambda: (original, 0.))
        self.trip(DriveStep('move', meters=1.))
        self.drive.navigator.thumb_now = lambda: (shifted, 0.)
        result = self.trip(DriveStep('return_to_start'))
        self.assertEqual(result.reason, 'return_view_disagrees', result)
        self.assertNotEqual(result.status, 'completed')
