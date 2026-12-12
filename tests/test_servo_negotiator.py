"""Force overlapping production requests at a real write boundary using a synthetic port."""
import threading
import unittest

from r3x.contracts import Cancellation
from r3x.servos import ServoOwner, ServoRequest
from r3x.servo_poses import IdlePhrase
from tests.test_servos import Clock, PulsePort


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.port, self.clock = PulsePort(), Clock()
        self.owner = ServoOwner(lambda: self.port, medium='simulation', clock=self.clock, wait=self.clock.wait)
        self.owner.start()
        self.addCleanup(self.owner.close)
        self.assertEqual(self.execute('startup').status, 'pulses_reached')
        self.reports, self.results, self.workers = [], {}, []
        self.owner.on_conflict = lambda **row: self.reports.append(row)
        self.writing, self.release = threading.Event(), threading.Event()
        self.addCleanup(self.finish)
        def pause_once():
            self.port.on_target = lambda: None
            self.writing.set()
            self.release.wait(3.)
        self.port.on_target = pause_once

    def execute(self, kind, cancel=None, **kwargs):
        if kind == 'idle':
            kwargs['idle'] = IdlePhrase((('head', 0.),))
        request = ServoRequest(kind, self.owner.version, kind, self.clock()+30., **kwargs)
        return self.owner.execute(request, cancel or Cancellation())

    def start(self, kind, **kwargs):
        def run():
            self.results[kind] = self.execute(kind, **kwargs)
        worker = threading.Thread(target=run)
        self.workers.append(worker)
        worker.start()
        if len(self.workers) == 1:
            self.assertTrue(self.writing.wait(2.))
        else:
            gate = self.owner.negotiator
            with gate._changed:
                self.assertTrue(gate._changed.wait_for(lambda: gate.pending and gate.pending.kind == kind, .5))

    def finish(self):
        self.release.set()
        for worker in self.workers:
            worker.join(3.)
            self.assertFalse(worker.is_alive())

    def test_expression_gets_next_turn_even_when_idle_tries_again(self):
        self.start('idle')
        self.start('gesture', primitive='laugh')
        self.assertEqual(self.execute('idle').reason, 'ServoBusy')
        self.finish()
        self.assertEqual(self.results['idle'].status, 'cancelled')
        self.assertEqual(self.results['gesture'].status, 'pulses_reached')
        self.assertTrue(any(r['kind']=='gesture' and r['blocked_by']=='idle' for r in self.reports))
        self.assertFalse(self.owner.busy)

    def test_pose_displaces_the_waiting_gesture_without_replaying_it(self):
        self.start('talking')
        version = self.owner.version
        self.start('gesture', primitive='skeptical')
        self.start('pose', pose='look_left')
        self.finish()
        self.assertEqual(self.results['talking'].status, 'cancelled')
        self.assertEqual(self.results['gesture'].status, 'cancelled')
        self.assertEqual(self.results['pose'].status, 'pulses_reached')
        self.assertIn(0, self.owner.held_channels)
        self.assertEqual(self.owner.version, version+1)

    def test_stop_discards_both_active_and_waiting_work(self):
        self.start('idle')
        version = self.owner.version
        self.start('gesture')
        self.owner.cancel()
        self.finish()
        self.assertEqual([r.status for r in self.results.values()], ['cancelled', 'cancelled'])
        self.assertEqual(self.owner.version, version)
        self.assertEqual(self.execute('park').status, 'pulses_reached')

    def test_expired_handoff_sends_no_gesture(self):
        self.start('idle')
        version = self.owner.version
        self.start('gesture')
        self.clock.wait(31.)
        self.finish()
        self.assertEqual(self.results['gesture'].reason, 'StaleServoRequest')
        self.assertEqual(self.owner.version, version)

    def test_cancelled_or_stale_gesture_cannot_displace_an_idle_move(self):
        self.start('idle')
        token = Cancellation()
        token.event.set()
        self.assertEqual(self.execute('gesture', cancel=token).status, 'cancelled')
        old = ServoRequest('old', self.owner.version-1, 'gesture', self.clock()+10.)
        self.assertEqual(self.owner.execute(old, Cancellation()).reason, 'StaleServoRequest')
        self.finish()
        self.assertEqual(self.results['idle'].status, 'pulses_reached')

    def test_gesture_never_interrupts_a_requested_pose(self):
        self.start('pose', pose='look_right')
        self.assertEqual(self.execute('gesture').reason, 'ServoBusy')
        self.finish()
        self.assertEqual(self.results['pose'].status, 'pulses_reached')
        self.assertIn(0, self.owner.held_channels)
