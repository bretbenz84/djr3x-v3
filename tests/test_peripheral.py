"""Anonymous synthetic boxes, fake clocks and the production idle/servo path."""
from types import SimpleNamespace
import unittest

from r3x.embodiment import Feeling
from r3x.peripheral import PeripheralAttention
from r3x.drive_space import neck_pulse
from r3x.runtime import VoiceRuntime
from r3x.servo_poses import HEAD
from tests import test_physical_attention, test_servos, test_voice_core


def sight(at, angle, label='face', track='one', y=.4, **extra):
    return dict(box=[.45-angle/90, y-.05, .1, .1], at=at, label=label, score=.9,
                track_id=track, target_id=track, **extra)


class CueTests(unittest.TestCase):
    def setUp(self):
        self.view = PeripheralAttention()
        self.view.observe(0., (), (), 0., -10.)

    def sample(self, now, *rows, neck=0., moved=-10., moving=False):
        faces = [r for r in rows if r['label'] == 'face']
        self.view.observe(now, faces, [r for r in rows if r not in faces], neck, moved, moving)

    def take(self, now):
        return self.view.take(now, 0., -10.)

    def test_face_wins_over_animal_and_moving_object_and_does_not_need_identity(self):
        for at in (2., 3.5):
            self.sample(at, sight(at, -26, 'dog'), sight(at, 12 if at == 2 else 26, 'cup'),
                        sight(at, 32, track=str(at)))
        cue = self.take(3.5)
        self.assertEqual((cue.reason, cue.label), ('arrival', 'face'))
        self.assertAlmostEqual(cue.bearing, 32)
        self.assertIsNone(self.take(3.5))

    def test_withdrawn_duplicate_and_old_frames_never_start_a_glance(self):
        self.sample(2, sight(2, 30))
        self.sample(2.5, sight(2, 30))
        self.assertIsNone(self.take(2.5))
        self.sample(3, sight(3, 30))
        self.assertIsNone(self.take(5))
        self.sample(5, sight(5, -30))
        self.sample(5.5, sight(5.5, -30))
        self.sample(5.75)
        self.assertIsNone(self.take(5.75))

    def test_static_and_recalled_objects_and_centre_activity_are_ignored(self):
        for at in (2., 3.5, 5.):
            self.sample(at, sight(at, 32, 'cup'), sight(at, -28, 'cat', recently_seen=True),
                        sight(at, 10), sight(at, -30, 'dog') | {'score': .3},
                        sight(at, 27, face_width_px=21))
            self.assertIsNone(self.take(at))

    def test_real_displacement_needs_a_consistent_object_track(self):
        self.sample(2, sight(2, 15, 'cup'))
        self.sample(3.5, sight(3.5, 28, 'cup', 'new'))
        self.assertIsNone(self.take(3.5))
        self.sample(5, sight(5, 39, 'cup', 'new'))
        self.assertEqual(self.take(5).reason, 'movement')

    def test_furniture_whose_box_shifts_is_never_a_reason_to_look(self):
        self.sample(2, sight(2, 15, 'couch'))
        self.sample(3.5, sight(3.5, 28, 'couch'))
        self.sample(5, sight(5, 39, 'couch'))
        self.assertIsNone(self.take(5))

    def test_startup_reframes_and_camera_sway_cannot_create_arrivals(self):
        self.sample(.2, sight(.2, 30))
        self.sample(1., sight(1., 30))
        self.assertIsNone(self.take(1.))
        self.sample(2., sight(2., -30), moving=True)
        self.sample(3., sight(2.2, -30), moved=2.5)
        self.sample(3.5, sight(3.5, -30), moved=2.5)
        self.sample(4., sight(4., -26, track='new'), moved=2.5, neck=-4)
        self.assertIsNone(self.view.take(4., -4., 2.5))
        self.sample(6., sight(6., 30), moved=2.5)
        self.sample(6.5, sight(6.5, 30), moved=2.5)
        self.assertIsNone(self.view.take(6.5, 0., 6.5))

    def test_opposite_edge_waits_for_cooldown_and_neck_travel(self):
        for at in (2., 2.5):
            self.sample(at, sight(at, 30))
        self.assertIsNotNone(self.take(2.5))
        for at in (5., 5.5):
            self.sample(at, sight(at, -30))
        self.assertIsNone(self.take(5.5))
        for at in (16., 16.5):
            self.sample(at, sight(at, -30), neck=-90.)
        self.assertIsNone(self.view.take(16.5, -90., -10.))

    def test_familiar_edge_resists_track_churn_then_recovers(self):
        for at, allowed in ((2, True), (18, False), (70, True)):
            self.sample(at, sight(at, -30, 'dog', track=str(at)))
            self.sample(at+1.5, sight(at+1.5, -31, 'dog', track='other'))
            self.assertEqual(self.take(at+1.5) is not None, allowed)


class GlanceTests(unittest.TestCase):
    def setUp(self):
        self.clock = test_servos.Clock()
        self.robot, self.port = test_physical_attention.robot_fixture(self.clock, self.clock.wait)
        self.addCleanup(self.robot.owner.close)
        self.owner, self.idle = self.robot.owner, self.robot.idle
        self.addCleanup(self.idle.close)
        self.trace = self.idle.trace = test_voice_core.Trace()
        self.idle.peripheral = PeripheralAttention()
        self.rows = ()
        self.runtime = SimpleNamespace(camera=SimpleNamespace(latest=lambda now: self.rows),
            arrivals=SimpleNamespace(observe=lambda faces, now: None), robot=self.robot, drive=None,
            session=SimpleNamespace(state=SimpleNamespace(objects=None), check_opportunity=lambda: None),
            peripheral=self.idle.peripheral, social_turn=None)
        self.clock.wait(1.)
        self.feed()
        self.clock.wait(2.)
        self.feed(0, 30)
        self.clock.wait(.5)
        self.feed(0, 30)
        self.port.packets.clear()
        self.idle._allowed = True
        self.idle._resume = self.clock()

    def feed(self, *angles):
        self.rows = tuple(sight(self.clock(), angle-self.owner.neck_degrees(), track=str(i))
                          for i, angle in enumerate(angles))
        VoiceRuntime.observe_visual(self.runtime, self.clock())

    def tick(self):
        self.idle.tick(True)
        self.assertIsNotNone(self.idle._thread)
        self.idle._thread.join(2)
        self.assertFalse(self.idle._thread.is_alive())
        self.idle.tick(True)  # Collect the receipt and start the ordinary breath between moves.

    def test_head_only_then_return_to_fresh_face_near_original_heading(self):
        self.tick()
        self.assertEqual(self.port.pose[0], neck_pulse(22))
        self.assertEqual(self.idle.activity[0], 'peripheral_arrival')
        self.clock.wait(1.)
        self.feed(5, 31)
        self.tick()
        self.assertEqual(self.port.pose[0], neck_pulse(5))
        self.assertTrue({p[1] for p in self.port.targets} <= set(HEAD))
        check = next(r for r in self.trace.rows if r['event']=='peripheral_recheck')
        self.assertTrue(check['fresh_return_face'] and check['nearby_detection'])
        # The arrival is still there: a double take. On the way back he looks once more, then returns.
        phases = lambda: [r['phase'] for r in self.trace.rows if r['event']=='peripheral_glance']
        self.assertEqual(phases(), ['notice','look_back'])
        self.clock.wait(.4)   # The usual breath between idle moves.
        self.tick()
        self.assertEqual(self.port.pose[0], neck_pulse(27))
        self.clock.wait(1.)
        self.feed(5, 31)
        self.tick()
        self.assertEqual(self.port.pose[0], neck_pulse(5))
        self.assertEqual(phases(), ['notice','look_back','second_look','return'])
        # His own awareness keeps a label and a side for two minutes, never who it was.
        noticed = self.idle.peripheral.noticed(self.clock())
        self.assertEqual([(row['label'], row['side'], row['reason'], row['still_there']) for row in noticed],
                         [('face', 'left', 'arrival', True)])
        self.assertFalse(self.idle.peripheral.noticed(self.clock() + 121))
        self.assertTrue({p[1] for p in self.port.targets} <= set(HEAD))
        self.assertIsNone(self.idle._return_look or self.idle._second_look)

    def test_a_second_arrival_soon_after_gets_one_look_only(self):
        self.idle._double_at = self.clock()
        self.tick()
        self.clock.wait(1.)
        self.feed(5, 31)
        self.tick()
        self.assertEqual([r['phase'] for r in self.trace.rows if r['event']=='peripheral_glance'], ['notice','return'])
        self.assertIsNone(self.idle._second_look)

    def test_disappearance_restores_pose_without_chasing_or_claiming_a_sighting(self):
        home = {ch:self.port.pose[ch] for ch in HEAD}
        self.tick()
        self.clock.wait(1.5)
        self.feed()
        self.tick()
        self.assertEqual({ch:self.port.pose[ch] for ch in HEAD}, home)
        self.assertFalse(next(r['nearby_detection'] for r in self.trace.rows if r['event']=='peripheral_recheck'))

    def test_bad_object_snapshot_withdraws_cue_and_preserves_opportunity_check(self):
        checks = []
        self.runtime.session.check_opportunity = lambda: checks.append(True)
        self.runtime.trace = self.trace
        def unavailable(min_samples):
            raise ValueError('bad observation')
        self.runtime.session.state.objects = SimpleNamespace(snapshot=unavailable)
        self.feed(0, 30)
        self.assertEqual(checks, [True])
        self.assertIsNone(self.idle._peripheral_phrase(self.clock(), False))
        self.assertEqual(self.trace.rows[-1]['event'], 'peripheral_observation_failed')

    def test_a_new_servo_version_supersedes_the_return(self):
        self.tick()
        self.owner.version += 1
        self.clock.wait(1.5)
        self.assertIsNone(self.idle._peripheral_phrase(self.clock(), False))
        self.assertIsNone(self.idle._return_look)

    def test_waiting_for_an_answer_beats_a_distraction_and_keeps_small_motion(self):
        from r3x.gaze import ReplyFocus
        from r3x.servo_poses import head_pose
        now = self.clock()
        self.idle.rng.seed(12)
        self.owner.rng.seed(12)
        focus = ReplyFocus(now, True, 'listener', None)
        self.idle.reply_focus = lambda at: focus if focus.active(at) else None
        listener = sight(now, -24) | {'identity':'listener'}
        other = sight(now, 30) | {'identity':'other'}
        faces = [other, listener]
        self.idle.face = lambda target: target.aim(faces, self.owner.neck_degrees())
        self.idle._glance_until = now + 3.
        self.idle._due['head'] = now + 20.
        self.assertIsNone(self.idle._peripheral_phrase(now, False))
        self.tick()
        self.assertAlmostEqual(self.owner.neck_degrees(), -12, delta=1.)
        self.assertGreater(abs(head_pose(self.port.pose)[1]), .08)
        faces.remove(listener)
        previous = {ch:self.port.pose[ch] for ch in HEAD}
        self.clock.wait(1.5)
        self.tick()
        self.assertEqual(self.port.pose[0], previous[0])
        self.assertTrue(any(self.port.pose[ch] != previous[ch] for ch in HEAD))
        self.assertIsNone(ReplyFocus(now, True, None, 'missing').aim(faces, 0.))
        self.assertIsNone(ReplyFocus(now, True, None, None).aim([listener, other], 0.))

    def test_speech_discards_the_return(self):
        self.tick()
        self.robot.note_speech()
        self.clock.wait(1.5)
        self.assertIsNone(self.idle._peripheral_phrase(self.clock(), False))
        self.assertEqual(self.port.pose[0], neck_pulse(22))

    def test_engagement_look_stillness_and_held_pose_have_priority(self):
        now = self.clock()
        self.assertIsNone(self.idle._peripheral_phrase(now, True))
        self.idle.feeling = lambda: Feeling('skeptical', 1.)
        self.assertIsNone(self.idle._peripheral_phrase(now, False))
        self.idle.feeling = lambda: None
        self.idle.pace = lambda: 'still'
        self.assertIsNone(self.idle._peripheral_phrase(now, False))
        self.idle.pace = lambda: 'normal'
        self.idle.hold_direction()
        self.assertIsNone(self.idle._peripheral_phrase(now, False))
        self.idle.look_at_people()
        self.idle.may_glance = lambda now: False
        self.assertIsNone(self.idle._peripheral_phrase(now, False))
        self.idle.may_glance = lambda now: True
        self.owner.hold_look(HEAD)
        self.assertIsNone(self.idle._peripheral_phrase(now, False))
        self.assertFalse(self.port.targets)
