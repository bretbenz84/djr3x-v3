"""Dashboard contracts: the Qt-free feed, LED mirror and rig, and the operator modes the
dashboard drives through the servo and drive owners. No Qt, devices or network."""
import math
import threading
import time
import unittest

from r3x.contracts import Cancellation
from r3x.gui.feed import DashboardFeed, LiveParts
from r3x.gui.lights import LightMirror, MouthAnimation, chest_render_state
from r3x.gui import rig
from r3x.servo_poses import LIMITS, THROTTLE, VISOR_DOWN, head_pulses


def native_available():
    try:
        import numpy  # noqa: F401
        return True
    except Exception:
        return False


def row(event, **data):
    return {'session_id': 's', 'at': 0., 'event': event, **data}


class Clock:
    def __init__(self):
        self.now = 10.

    def __call__(self):
        return self.now


class FeedTranscriptTests(unittest.TestCase):
    def setUp(self):
        self.printed = []
        self.feed = DashboardFeed(console=self.printed.append, clock=Clock(), wall=lambda: 1_700_000_000.)

    def test_console_still_sees_every_row_and_bad_rows_never_break_the_trace(self):
        self.feed(row('turn'))   # Missing turn_id: the feed swallows its own error.
        self.feed(row('listening'))
        self.assertEqual([r['event'] for r in self.printed], ['turn', 'listening'])

    def test_speaker_label_keeps_attribution_uncertainty(self):
        for turn, evidence in (('t1', {'display_name': 'Bret', 'state': 'supported'}),
                               ('t2', {'display_name': 'Bret', 'state': 'hypothesis'}),
                               ('t3', {'display_name': None, 'state': 'unresolved'})):
            self.feed(row('turn', turn_id=turn, original_text='hello'))
            self.feed(row('speaker_evidence', turn_id=turn, **evidence))
        lines = self.feed.snapshot()['lines']
        self.assertEqual([l['speaker'] for l in lines], ['Bret', 'Bret?', 'Unknown speaker'])
        self.assertEqual(lines[2]['note'], 'voice: unresolved')

    def test_reply_grows_by_phrase_and_an_interruption_shows_what_was_heard(self):
        self.feed(row('speech_generated', turn_id='t1', text='First part.'))
        before = self.feed.revision
        self.feed(row('speech_generated', turn_id='t1', text='Second part.'))
        self.feed(row('delivery', turn_id='t1', status='interrupted', completed_text='First part.'))
        lines = self.feed.snapshot()['lines']
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]['text'], 'First part. Second part.')
        self.assertEqual(lines[0]['note'], 'interrupted; heard: First part.')
        self.assertGreater(self.feed.revision, before)

    def test_activity_follows_thinking_speaking_and_delivery(self):
        self.feed(row('startup'))
        self.feed(row('model_request', primary_calls=1))
        self.assertEqual(self.feed.snapshot()['activity'], 'thinking')
        self.feed(row('playback_started', turn_id='t'))
        self.assertEqual(self.feed.snapshot()['activity'], 'speaking')
        self.feed(row('delivery', turn_id='t', status='completed', completed_text='x'))
        self.assertEqual(self.feed.snapshot()['activity'], 'listening')

    def test_shutdown_before_the_conversation_is_up_waits_for_it(self):
        requested = []
        class Runtime:
            def request_shutdown(self, source):
                requested.append(source)
        self.assertFalse(self.feed.shutdown())
        self.assertEqual(requested, [])
        self.feed.attach(LiveParts(runtime=Runtime()))
        self.assertEqual(requested, ['dashboard'])

    def test_face_boxes_carry_what_the_face_shows_and_whether_it_is_read(self):
        from types import SimpleNamespace
        rows = [{'box': [.1, .1, .2, .3], 'track_id': 'a', 'identity': None,
                 'expression_read': {'smile': .81, 'surprise': .1, 'frown': 0.}, 'expression': 'smile'},
                {'box': [.5, .1, .2, .3], 'track_id': 'b', 'identity': None,
                 'expression_read': {'smile': .04, 'surprise': .1, 'frown': 0.}},
                {'box': [.8, .1, .1, .1], 'track_id': 'c', 'identity': None}]
        frame = SimpleNamespace(frame_id='f', at=self.feed.clock())
        camera = SimpleNamespace(hub=SimpleNamespace(peek=lambda: frame), latest=lambda now: rows,
                                 failure=None, expressions=object())
        self.feed.attach(LiveParts(camera=camera))
        shown = self.feed.snapshot()['camera']
        self.assertEqual([f['expression'] for f in shown['faces']],
                         ['smiling · smile 81%', 'neutral · smile 4%', ''])
        self.assertTrue(shown['expressions'])
        camera.expressions = None
        self.assertFalse(self.feed.snapshot()['camera']['expressions'])

    def test_the_jeopardy_board_reaches_the_window_through_the_feed(self):
        from types import SimpleNamespace
        board = {'phase': 'selecting', 'active': True, 'players': [{'name': 'Bret', 'score': 200, 'up': True}]}
        game = SimpleNamespace(snapshot=lambda: board)
        state = SimpleNamespace(jeopardy=game, initiative=SimpleNamespace(quiet=False))
        self.feed.attach(LiveParts(runtime=SimpleNamespace(session=SimpleNamespace(state=state))))
        self.assertEqual(self.feed.snapshot()['jeopardy'], board)
        self.feed.parts.runtime = None
        self.assertEqual(self.feed.snapshot()['jeopardy'], {})

    def test_shutdown_row_detaches_owners_and_notifies_the_window(self):
        closed = []
        self.feed.on_closed.append(lambda: closed.append(True))
        self.feed.attach(LiveParts(runtime=object(), log_path='x.jsonl'))
        self.feed(row('shutdown', report={}))
        self.assertIsNone(self.feed.parts.runtime)
        self.assertEqual(self.feed.parts.log_path, 'x.jsonl')
        self.assertEqual(closed, [True])


class LightMirrorTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.mirror = LightMirror(self.clock)

    def test_head_commands_drive_eyes_and_mouth(self):
        self.mirror.command('head', 'EYE:255,200,0')
        self.mirror.command('head', 'SPEAK:happy')
        self.mirror.command('head', 'SPEAK_LEVEL:300')
        head = self.mirror.snapshot()['head']
        self.assertEqual((head['eye_color'], head['eyes_active']), ((255, 200, 0), True))
        self.assertEqual((head['mouth_mode'], head['mouth_emotion'], head['mouth_level']), ('speak', 'happy', 255))
        self.mirror.command('head', 'SPEAK_STOP')
        self.assertEqual(self.mirror.snapshot()['head']['mouth_mode'], 'active')
        self.mirror.command('head', 'FADEOFF')
        head = self.mirror.snapshot()['head']
        self.assertEqual((head['mouth_mode'], head['eyes_active']), ('fadeoff', False))

    def test_chest_commands_and_compliment_flash(self):
        self.mirror.command('chest', 'SPEAK:sad')
        chest = self.mirror.snapshot()['chest']
        self.assertEqual((chest['mode'], chest['emotion']), ('speak', 'sad'))
        self.assertEqual(chest_render_state(chest, self.clock())['rate'], 2.5)
        self.mirror.command('chest', 'COMPLIMENT')
        self.assertTrue(chest_render_state(self.mirror.snapshot()['chest'], self.clock() + 1)['flash'])
        self.assertFalse(chest_render_state(self.mirror.snapshot()['chest'], self.clock() + 3)['flash'])
        self.mirror.command('chest', 'SPEAK_STOP')
        self.assertEqual(self.mirror.snapshot()['chest']['mode'], 'active')

    def test_the_paced_startup_and_ready_are_mirrored(self):
        self.mirror.command('head', 'STARTUP:12800')
        self.mirror.command('head', 'EYE:255,200,0')
        self.mirror.command('chest', 'STARTUP:12800')
        self.assertEqual(self.mirror.chest['mode'], 'startup')
        self.assertEqual(self.mirror.head['mouth_mode'], 'active')      # Startup overlays the resting glow.
        self.assertFalse(self.mirror.head['eyes_active'])               # Dark behind the visor, whatever colour is sent,
        self.mirror.command('head', 'READY')
        self.mirror.command('chest', 'READY')
        self.assertTrue(self.mirror.head['eyes_active'])                # and on, in that colour, once he is ready.
        self.assertEqual(self.mirror.head['eye_color'], (255, 200, 0))
        self.mirror.command('head', 'WINK')                             # A wink is the board's own: nothing to mirror.
        self.assertTrue(self.mirror.head['eyes_active'])
        self.assertEqual(self.mirror.chest['mode'], 'active')           # Startup ends in the ordinary panel.
        self.mirror.command('head', 'SPEAK:neutral')
        self.mirror.command('chest', 'SPEAK:neutral')
        self.mirror.command('head', 'READY')
        self.mirror.command('chest', 'READY')
        self.assertEqual((self.mirror.head['mouth_mode'], self.mirror.chest['mode']), ('speak', 'speak'))   # Never over a line.

    def test_playback_fallback_never_overrides_real_board_commands(self):
        self.mirror.speaking(True, 120)
        self.assertEqual(self.mirror.snapshot()['head']['mouth_level'], 120)
        self.mirror.command('head', 'SPEAK_STOP')
        self.mirror.speaking(True, 200)
        self.assertEqual(self.mirror.snapshot()['head']['mouth_mode'], 'active')

    @unittest.skipUnless(native_available(), 'numpy unavailable (blocked under the contract runner)')
    def test_mouth_is_dark_when_off_and_fades_out_in_four_seconds(self):
        mouth = MouthAnimation()
        self.assertEqual(float(mouth.render({'mouth_mode': 'off'}, 0.).sum()), 0.)
        lit = mouth.render({'mouth_mode': 'speak', 'mouth_level': 200, 'mouth_updated_at': 1., 'mouth_utterance': 1}, 1.)
        self.assertGreater(float(lit.sum()), 0.)
        state = {'mouth_mode': 'fadeoff', 'mouth_updated_at': 1.}
        self.assertGreater(float(mouth.render(state, 2.).sum()), 0.)
        self.assertEqual(float(mouth.render(state, 5.1).sum()), 0.)

    @unittest.skipUnless(native_available(), 'numpy unavailable (blocked under the contract runner)')
    def test_resting_mouth_is_dark_at_the_edges_and_a_quiet_voice_fills_it(self):
        # Mirrors LED firmware 0.9.0 (owner, November 24).
        rest = MouthAnimation().render({'mouth_mode': 'active', 'mouth_updated_at': 0.}, 3.).reshape(10, 8, 3).sum(axis=2)
        self.assertEqual(float(rest[0].sum() + rest[9].sum() + rest[:, 0].sum() + rest[:, 7].sum()), 0.)
        self.assertEqual(float(rest.max()), float(rest[4:6, 3:5].max()))
        self.assertGreater(float(rest[4, 3]), 1.5 * float(rest[4, 1]))
        self.assertGreater(float(rest[4, 1]), 0.)
        mouth, tallest = MouthAnimation(), 0
        for n in range(90):                              # Three seconds of a quiet voice, thirty frames a second.
            state = {'mouth_mode': 'speak', 'mouth_level': (90, 45, 60, 30, 10)[n // 3 % 5],
                     'mouth_updated_at': n / 30, 'mouth_utterance': 1}
            frame = mouth.render(state, n / 30).reshape(10, 8, 3).sum(axis=2)
            tallest = max(tallest, int((frame[:, 3] > 0).sum()))
        self.assertGreaterEqual(tallest, 8)              # The bars stand tall for it, as for a loud one.

    @unittest.skipUnless(native_available(), 'numpy unavailable (blocked under the contract runner)')
    def test_charging_mouth_is_a_meter_red_at_the_bottom_with_a_band_climbing(self):
        # Mirrors LED firmware 0.4.0: row 0 is the top of the mouth, eight lights a row.
        def rows(soc, age):
            state = {'mouth_mode': 'charge', 'mouth_soc': soc, 'mouth_updated_at': 10.}
            return MouthAnimation().render(state, 10. + age).reshape(10, 8, 3)
        rest = rows(100, 1.2 + 2.5)                       # the band rests for the last second of three
        self.assertTrue((rest == rest[:, :1]).all())      # each row one colour across
        self.assertTrue(rest[9, 0, 0] > 0 and rest[9, 0, 1] == 0 and rest[9, 0, 2] == 0)   # bottom red
        self.assertTrue(rest[0, 0, 2] > 0 and rest[0, 0, 0] == 0 and rest[0, 0, 1] == 0)   # top blue
        half = rows(50, 1.2 + 2.5)
        self.assertEqual([bool(r.sum()) for r in half], [False]*5 + [True]*5)
        brightest = [int(rows(100, 1.2 + t).sum(axis=(1, 2)).argmax()) for t in (.4, 1., 1.6)]
        self.assertEqual(brightest, sorted(brightest, reverse=True))   # towards row 0: upwards
        self.assertGreater(brightest[0], brightest[-1])


@unittest.skipUnless(native_available(), 'numpy unavailable (blocked under the contract runner)')
class RigTests(unittest.TestCase):
    def test_eye_grilles_face_the_camera_at_level_and_turn_with_the_neck(self):
        import numpy as np
        from r3x.drive_space import neck_pulse
        # Fit the actual grille plane independently of the rig's pitch axis.
        with np.load(rig.ASSET_DIR/'geometry.npz') as meshes:
            grille = meshes['mesh_101'][:, :3]
        _, axes = np.linalg.eigh(np.cov(grille.T))
        normal = axes[:, 0]
        if normal[1] > 0:
            normal = -normal
        for yaw in (-39, 0, 39):
            pulses = {**rig.AWAKE_PULSES, 0: neck_pulse(yaw)}
            pose = rig.pose_matrices(rig.rig_values(pulses))['head']
            x, y, z = pose[:3, :3] @ normal
            self.assertAlmostEqual(math.degrees(math.atan2(x, -y)), rig.PORTRAIT_YAW + yaw, delta=.2)
            self.assertAlmostEqual(math.degrees(math.asin(z)), 0., delta=.2)


    def test_transforms_stay_rigid_and_bounded_for_any_pulses(self):
        for pulses in (rig.BOOT_PULSES, rig.AWAKE_PULSES, {ch: hi for ch, (lo, hi) in LIMITS.items()},
                       {0: float('nan'), 3: 'junk'}):
            for m in rig.pose_matrices(rig.rig_values(pulses)).values():
                r = m[:3, :3]
                self.assertTrue(all(math.isfinite(v) for v in m.ravel()))
                self.assertAlmostEqual(float(abs((r @ r.T) - __import__('numpy').eye(3)).max()), 0., places=6)


class RigValueTests(unittest.TestCase):
    def test_visor_closed_at_park_open_at_its_widest_and_head_pitch_follows_v3(self):
        self.assertEqual(rig.rig_values({3: VISOR_DOWN})['visor'], 27.)
        self.assertEqual(rig.rig_values({3: LIMITS[3][0]})['visor'], 0.)
        up = rig.rig_values(head_pulses(1., 0.))['headtilt']
        level = rig.rig_values(head_pulses(0., 0.))['headtilt']
        down = rig.rig_values(head_pulses(-1., 0.))['headtilt']
        self.assertGreater(up, level)
        self.assertGreater(level, down)
        self.assertGreater(rig.rig_values(head_pulses(0., 1.))['headside'], 0.)


class OperatorServoTests(unittest.TestCase):
    def setUp(self):
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        self.clock, self.port = ServoClock(), PulsePort()
        self.robot = RobotServos('fake', open_port=lambda: self.port, clock=self.clock, wait=self.clock.wait)
        self.robot.owner.wait = self.clock.wait
        self.robot.start()
        self.addCleanup(self.robot.close)

    def request(self, kind, **data):
        from r3x.servos import ServoRequest
        return self.robot.owner.execute(ServoRequest(kind + '-1', self.robot.owner.version, kind,
                                                     self.clock() + 30, **data), Cancellation())

    def test_rex_own_motion_yields_while_operator_poses_move_through_the_owner(self):
        self.robot.begin_operator()
        self.assertEqual(self.request('idle').reason, 'OperatorOverride')
        self.assertEqual(self.request('pose', pose='look_left').reason, 'OperatorOverride')
        receipt = self.robot.operator_pose({0: 6000}, Cancellation(), 'op-1')
        self.assertEqual(receipt.status, 'pulses_reached')
        self.assertEqual(self.port.pose[0], 6000)
        hold = self.robot.owner.microphone_hold
        self.clock.now += 60
        self.robot.owner.refresh_microphone_hold()   # Rex does not recentre the array arm meanwhile.
        self.assertEqual(self.robot.owner.microphone_hold, hold)
        self.robot.end_operator()   # Rex's own idle life resumes from here...
        if self.robot.idle._thread is not None:
            self.robot.idle._thread.join(2)   # ...and its first phrase may hold the owner (ServoBusy) meanwhile.
        self.assertEqual(self.robot.operator_pose({0: 5000}, Cancellation(), 'op-2').reason, 'OperatorOverrideOff')

    def test_operator_poses_keep_calibrated_limits_and_throttle_routes(self):
        self.robot.begin_operator()
        self.assertEqual(self.robot.operator_pose({0: LIMITS[0][1] + 100}, Cancellation(), 'op').status, 'rejected')
        receipt = self.robot.operator_pose({8: 6544}, Cancellation(), 'op-throttle')   # One throttle joint.
        self.assertIn(receipt.status, {'pulses_reached', 'rejected'})
        if receipt.status == 'rejected':
            self.assertNotEqual(receipt.reason, 'OperatorOverride')
        self.assertTrue(all(LIMITS[ch][0] <= self.port.pose[ch] <= LIMITS[ch][1] for ch in THROTTLE))

    def test_dashboard_override_worker_moves_joints_and_drops_stale_sliders(self):
        feed = DashboardFeed()
        feed.attach(LiveParts(robot=self.robot))
        self.assertEqual(feed.servos.enable(True), (True, None))
        feed.servos.set('neck', 100.)
        deadline = time.monotonic() + 3
        while self.port.pose[0] != LIMITS[0][1] and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.port.pose[0], LIMITS[0][1])
        feed.servos.enable(False)
        feed.servos.set('neck', 0.)   # After release: never queued, so it cannot run later.
        self.assertEqual(feed.servos.pending, {})
        self.assertFalse(self.robot.owner.operator)
        feed.servos.thread.join(2)
        self.assertFalse(feed.servos.thread.is_alive())


class TeleopTests(unittest.TestCase):
    def setUp(self):
        from tests.test_drive import base_setup
        self.clock, self.fake, self.drive, self.world = base_setup(self)
        self.drive.start()
        self.addCleanup(lambda: self.drive.state != 'closed' and self.drive.close())

    def drives(self):
        return [c for c in self.fake.commands if c['cmd'] == 'drive']

    def test_manual_mode_refuses_rex_plans_until_released(self):
        from tests.test_drive import plan
        from r3x.drive import DriveStep
        self.assertEqual(self.drive.begin_manual(), (True, None))
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=30.), clock=self.clock), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('refused', 'DriveBusy'))
        self.assertIsNone(self.drive.tick_reflex())
        self.drive.end_manual()
        self.assertTrue(self.drive._lock.acquire(blocking=False))
        self.drive._lock.release()

    def test_setpoints_are_clamped_and_forward_holds_at_an_obstacle(self):
        from r3x.drive import MANUAL_SPEED
        self.drive.begin_manual()
        sent = self.drive.manual(5., 0., Cancellation())
        self.assertEqual((sent['status'], sent['lin']), ('sent', MANUAL_SPEED))
        self.assertTrue(self.drive.moving.is_set())
        self.fake.front = lambda: .2
        time.sleep(.05)
        held = self.drive.manual(.2, 0., Cancellation())
        self.assertEqual(held['lin'], 0.)
        self.assertTrue(held['held'])
        self.assertEqual(self.drive.manual(-.1, 0., Cancellation())['lin'], -.1)   # Backing away still works.
        self.drive.end_manual()
        self.assertFalse(self.drive.moving.is_set())
        self.assertEqual(self.fake.commands[-1]['cmd'], 'stop')

    def test_a_stop_holds_the_wheels_until_the_stick_is_released(self):
        self.drive.begin_manual()
        self.drive.manual(.1, 0., Cancellation())
        self.drive.cancel()   # Spoken "stop", the Stop button.
        self.assertEqual(self.drive.manual(.1, 0., Cancellation())['reason'], 'stop_requested')
        self.drive.manual(0., 0., Cancellation())
        self.assertEqual(self.drive.manual(.1, 0., Cancellation())['status'], 'sent')
        self.drive.end_manual()

    def test_closing_the_base_ends_manual_mode(self):
        self.drive.begin_manual()
        self.drive.close()
        self.assertEqual(self.drive.state, 'closed')
        self.assertFalse(self.drive.manual_active)


class OwnerHookTests(unittest.TestCase):
    def test_led_observers_see_only_commands_written(self):
        from r3x.leds import LEDs
        from tests.test_leds import Board
        board, seen = Board(), []
        leds = LEDs('board', opener=lambda path: board, wait=lambda s: None)
        leds.on_command.append(lambda zone, command: seen.append((zone, command)))
        leds.start()
        self.addCleanup(leds.close)
        self.assertIn(('head', 'EYE:255,200,0'), seen)
        self.assertIn(('chest', 'STARTUP'), seen)
        self.assertEqual(len(seen), len(board.lines) - 1)   # Every light command; not the identity check.

    def test_runtime_shutdown_request_is_emitted_once(self):
        from r3x.runtime import VoiceRuntime
        rows = []
        runtime = VoiceRuntime.__new__(VoiceRuntime)
        runtime.stop = threading.Event()
        runtime.trace = type('Trace', (), {'emit': lambda self, event, **data: rows.append((event, data))})()
        runtime.cancel = lambda quiet=False: rows.append(('cancel', {}))
        runtime.request_shutdown('dashboard')
        runtime.request_shutdown('dashboard')
        self.assertEqual(rows, [('shutdown_requested', {'source': 'dashboard'}), ('cancel', {})])


if __name__ == '__main__':
    unittest.main()


class SimulatedBodyTests(unittest.TestCase):
    def test_simulated_maestro_moves_at_the_commanded_speed(self):
        from r3x.gui.sim import SimulatedMaestro
        clock = Clock()
        port = SimulatedMaestro({0: 5000}, clock)
        port.write(bytes((0x87, 0, 10, 0)))             # 10 quarter-us per 10 ms
        port.write(bytes((0x84, 0, 6000 & 127, 6000 >> 7)))
        port.write(bytes((0x90, 0)))
        clock.now += .1
        self.assertEqual(int.from_bytes(port.read(2), 'little'), 5100)
        clock.now += 1.
        self.assertEqual(int.from_bytes(port.read(2), 'little'), 6000)

    def test_dashboard_body_appears_only_without_a_controller_and_never_reaches_rex(self):
        from unittest.mock import patch
        posted = []
        class Body:
            state = 'active'
            def __init__(self, faces=None):
                self.robot = None
            def start(self):
                posted.append('start')
            def post(self, event, turn_id=None):
                posted.append(event)
            def close(self, wait=0.):
                posted.append('close')
        class Settings:
            servo_port = None
        with patch('r3x.gui.sim.SimulatedBody', Body):
            feed = DashboardFeed()
            parts = LiveParts(settings=Settings())
            feed.attach(parts)
            feed(row('startup'))
            feed(row('turn', turn_id='t', original_text='hi'))
            feed(row('playback_started', turn_id='t'))
            feed(row('delivery', turn_id='t', status='completed', completed_text='x'))
            self.assertIsNone(parts.robot)   # Rex is never handed the display body.
            Settings.servo_port = '/dev/cu.maestro'
            other = DashboardFeed()
            other.attach(LiveParts(settings=Settings()))
            self.assertIsNone(other.body)
        self.assertEqual(posted, ['start', 'ready', 'heard', 'speaking', 'done'])

    def test_fixed_webcam_gaze_does_not_accumulate_or_keep_a_previous_dip(self):
        from r3x.gui.sim import SimulatedBody
        from r3x.servo_poses import NECK_CENTER, head_pose
        clock = Clock()
        face = {'at': clock(), 'box': [.6, .57, .2, .2]}
        body = SimulatedBody(clock=clock, faces=lambda: [face])
        body._aim()
        robot = body.robot
        robot.owner.commanded = dict(rig.AWAKE_PULSES)
        robot.idle.rng.seed(42)
        first = robot.talking.gaze()
        self.assertGreater(first.neck, NECK_CENTER)
        self.assertLess(first.pitch, 0.)
        for box in ([.6, .57, .2, .2], [.4, .4, .2, .2]):
            face['box'] = box
            aim = robot.talking.gaze()
            for _ in range(12):
                clock.now += .15
                face['at'] = clock()
                target, _ = robot.idle._head(clock(), False)
                robot.owner.commanded.update(target)
                self.assertEqual(robot.talking.gaze(), aim)
                self.assertAlmostEqual(head_pose(robot.owner.commanded)[0], aim.pitch, delta=.045)
            self.assertAlmostEqual(robot.owner.commanded[0], aim.neck, delta=300)
        self.assertEqual((aim.neck, aim.pitch), (NECK_CENTER, 0.))
        clock.now += 10
        self.assertIsNone(robot.talking.gaze())
        self.assertIsNone(robot.idle.face())

    def test_the_simulated_visor_opens_once_rex_is_up(self):
        """Owner, December 4: the droid's visor stayed shut all run. The wake holds it over his eyes
        until everything has loaded (November 15); the simulated body opens it on 'ready', as the app
        does on the robot, and not before."""
        from r3x.gui.sim import SimulatedBody
        from r3x.servo_poses import VISOR_OPEN
        clock = Clock()
        body = SimulatedBody(clock=clock)
        robot = body.robot
        robot.owner.wait = lambda seconds: setattr(clock, 'now', clock.now + max(seconds, .01))
        seen = []
        robot.before_frame = lambda **_: seen.append((robot.owner.commanded[3], 3 in robot.owner.held_channels))
        robot.close = lambda: seen.append('park')
        body.post('heard')
        body.post('ready')
        body.post('shutdown')
        body._run()   # The real wake on the software board, in fake time.
        self.assertEqual(seen[0], (VISOR_DOWN, True))   # Woken, eyes still shut.
        self.assertEqual(seen[1:], [(VISOR_OPEN, False), 'park'])


class ActuatorOrderTests(unittest.TestCase):
    def test_actuators_follow_the_servo_menu_from_the_top_of_rex_down(self):
        """Owner, December 4: the dashboard lists the joints as the Servo Control menu does, by board
        channel under the board's names; the head's pitch and tilt sit where its two servos are."""
        from r3x.gui.feed import actuator_rows
        from r3x.servo_poses import JOINT_RANGES
        rows = actuator_rows()
        self.assertEqual(sorted(joint for joint, _ in rows), sorted(JOINT_RANGES))
        self.assertEqual([label for _, label in rows], [
            'ch0 Visor', 'ch1+2 Head Pitch', 'ch1+2 Head Tilt', 'ch3 Neck Turn', 'ch4 Neck Lift',
            'ch5 Hero Swing', 'ch6 Hero Elbow', 'ch7 Hero Wrist', 'ch8 Hero Fingers',
            'ch9 Throttle Shoulder', 'ch10 Throttle Elbow', 'ch11 Throttle Forearm', 'ch12 Throttle Wrist',
            'ch13 Throttle Fingers', 'ch14 Poker Swing', 'ch15 Poker Elbow', 'ch16 Poker Forearm', 'ch17 Poker Wrist'])

    def test_an_unreadable_wiring_file_still_lists_every_joint(self):
        import tempfile
        from pathlib import Path
        from r3x.gui.feed import actuator_rows
        from r3x.servo_poses import JOINT_RANGES
        with tempfile.TemporaryDirectory() as folder:
            rows = actuator_rows(Path(folder) / 'missing.toml')
        self.assertEqual(sorted(joint for joint, _ in rows), sorted(JOINT_RANGES))
        self.assertEqual(rows[0], ('neck', 'ch0 Neck'))


class RampMirrorTests(unittest.TestCase):
    def test_droid_follows_the_board_ramp_not_the_commanded_target(self):
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        servo_clock, port = ServoClock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=servo_clock, wait=servo_clock.wait)
        robot.owner.wait = servo_clock.wait
        clock = Clock()
        feed = DashboardFeed(clock=clock)
        feed.attach(LiveParts(robot=robot))   # Before start, as App.live attaches early.
        robot.start()
        self.addCleanup(robot.close)
        feed.snapshot()   # Seeds the mirror from the owner's readback.
        robot.begin_operator()
        receipt = robot.operator_pose({0: 8000}, Cancellation(), 'op')
        self.assertEqual(receipt.status, 'pulses_reached')   # The fake board arrives at once.
        servos = feed.snapshot()['servos']
        self.assertEqual(servos['commanded'][0], 8000)
        self.assertLess(servos['positions'][0], 8000)          # The droid has not got there yet.
        clock.now += 10.
        self.assertEqual(feed.snapshot()['servos']['positions'][0], 8000)

    def test_a_failing_observer_never_affects_the_servos(self):
        from r3x.adapters.maestro import Maestro
        from tests.test_servos import PulsePort
        port = PulsePort()
        bus = Maestro(port)
        def broken(packet):
            raise RuntimeError('display failed')
        bus.observers = [broken]
        bus.targets({0: 6000})
        self.assertEqual(port.pose[0], 6000)


class AvatarWakeTests(unittest.TestCase):
    def test_live_dev_visor_and_eyes_wait_for_audio_landing(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        clock, audio = Clock(), SimpleNamespace()
        feed = DashboardFeed(clock=clock)
        feed.attach(LiveParts(startup_audio=audio))
        feed.body = Mock()
        audio.on_build_heard(clock(), lambda t: 90, 1., 6.5, 12.)
        feed(row('startup'))
        feed.body.post.assert_not_called()
        self.assertFalse(feed.lights.snapshot()['head']['eyes_active'])
        feed(row('startup_audio', status='landed'))
        feed.body.post.assert_called_once_with('ready', None)
        clock.now += 1
        self.assertTrue(feed.lights.snapshot()['head']['eyes_active'])

    def test_new_arm_joints_follow_logical_ids_across_board_rewiring(self):
        from r3x.adapters.maestro import Maestro
        from r3x.gui.sim import SimulatedMaestro
        from r3x.servo_poses import REST, POKER_UP
        from tests.test_servos import PulsePort
        clock = Clock()
        bus = Maestro(PulsePort(), wiring={i: (i+1) % 18 for i in range(18)})
        ramps = SimulatedMaestro(clock=clock)
        bus.observers.append(ramps.write)
        target = {**dict(REST), **dict(POKER_UP), 14: 6200, 15: 7500, 16: 8000, 17: 5400}
        bus.profiles({ch: (10, 0) for ch in target})
        bus.targets(target)
        clock.now += .1
        halfway = rig.rig_values(ramps.positions())
        clock.now += 8
        arrived = rig.rig_values(ramps.positions())
        for name in rig.ARM_CURVES:
            self.assertNotEqual(halfway[name], arrived[name], name)
            self.assertEqual(arrived[name], rig.rig_values(target)[name])


    def test_board_and_simulated_sound_drive_same_lights(self):
        from r3x.gui.lights import EyeBlink, lamp_colors
        from r3x.leds import LIVE_STARTUP_SECONDS
        clock = Clock()
        board, dev = LightMirror(clock), LightMirror(clock)
        dev.simulate_startup()
        for zone in ('head', 'chest'):
            board.command(zone, f'STARTUP:{round(LIVE_STARTUP_SECONDS*1000)}')
        board.command('head', 'EYE:255,200,0')
        clock.now += 1
        dev.startup_sound(clock(), lambda t: 161, 1., 6.5, 12.)
        board.command('head', 'STARTUP_SOUND:1000,6500,12000')
        board.command('head', 'STARTUP_LEVEL:161')
        def panel(mirror):
            return lamp_colors(chest_render_state(mirror.snapshot()['chest'], clock()), clock())
        self.assertEqual(board.snapshot()['head']['boot'], dev.snapshot()['head']['boot'])
        self.assertEqual(panel(board), panel(dev))
        clock.now += 11
        self.assertGreater(sum(any(c) for c in panel(board)[9:]), 10)
        for zone in ('head', 'chest'):
            board.command(zone, 'READY')
        dev.simulate_ready()
        blink = EyeBlink(clock)
        for t, expected in ((0, 0), (.28, 110), (.37, 0), (.46, 180), (.55, 0), (.7, 255)):
            clock.now = 22 + t
            self.assertAlmostEqual(blink.brightness(board.snapshot()['head']), expected/255)
        clock.now = 23
        self.assertEqual(panel(board), panel(dev))
        self.assertTrue(all(any(c) for c in panel(board)))
        clock.now += 3
        self.assertNotIn('boot', dev.snapshot()['head'])
        self.assertFalse(dev.snapshot()['mirrored'])
        dev.speaking(True, 180)
        self.assertEqual(dev.snapshot()['head']['mouth_mode'], 'speak')

    @unittest.skipUnless(native_available(), 'numpy unavailable')
    def test_startup_wait_twinkle_growth_and_settle(self):
        clock, mouth = Clock(), MouthAnimation()
        lights = LightMirror(clock)
        lights.command('head', 'STARTUP:13400')
        lights.command('head', 'STARTUP_SOUND:1000,6500,12000')
        def count(age):
            clock.now = 10 + age
            return (mouth.render(lights.snapshot()['head'], clock())[:, 0] > 0).sum()
        self.assertEqual(count(.9), 0)
        lights.command('head', 'STARTUP_LEVEL:0')
        self.assertEqual(count(2), 0)
        lights.command('head', 'STARTUP_LEVEL:200')
        self.assertGreater(max(count(3+i/20) for i in range(10)), 0)
        self.assertLess(count(7), count(12))
        lights.command('head', 'READY')
        self.assertEqual(count(13), 80)
        self.assertLess(count(16), 80)


@unittest.skipUnless(native_available(), 'numpy unavailable')
class ArmGeometryTests(unittest.TestCase):
    def test_throttle_housing_stays_fixed_and_short_link_leans_forward(self):
        import json
        import numpy as np
        from r3x.gui.arm_meshes import articulated_batches
        batches = json.loads((rig.ASSET_DIR/'materials.json').read_text())
        with np.load(rig.ASSET_DIR/'geometry.npz') as geometry:
            parts = list(articulated_batches(batches, geometry))
        # Both upper corners of the shoulder box belong to the chassis. The
        # shaft passes inside the box but ends below its top edge.
        housing = set()
        for batch, vertices in parts:
            x, y, z = vertices[:, :3].T
            if ((x < -.18) & (abs(y) < .055) & (z > .54)).any():
                housing.add(batch['group'])
        self.assertEqual(housing, {'fixed'})
        rest = rig.pose_matrices(rig.rig_values(rig.AWAKE_PULSES))
        hinge = rig.point(rest['throttle_lower'], [-.205, -.187, .376])
        cuff = rig.point(rest['throttle_bend'], [-.205, -.224, .436])
        self.assertLess(cuff[1], hinge[1] - .03)
        self.assertGreater(cuff[2], hinge[2])


    def test_every_arm_servo_moves_its_exported_parts_and_leaves_other_arms_alone(self):
        import json
        import numpy as np
        from r3x.gui.arm_meshes import articulated_batches
        batches = json.loads((rig.ASSET_DIR/'materials.json').read_text())
        with np.load(rig.ASSET_DIR/'geometry.npz') as geometry:
            parts = list(articulated_batches(batches, geometry))
            self.assertEqual(sum(len(v) for _, v in parts), sum(b['triangles']*3 for b in batches))
        from r3x.servo_poses import FULL_DOWN
        for fingers in LIMITS[15]:
            down = rig.pose_matrices(rig.rig_values({**dict(FULL_DOWN), 15: fingers}))
            tips = []
            for batch, vertices in parts:
                if batch['group'] in ('throttle_front', 'throttle_back'):
                    transform = down[batch['group']]
                    tips.append((vertices[:, :3] @ transform[2, :3] + transform[2, 3]).min())
            # The new endpoint is above the floor in the estimated rig.
            # Fitting the display angles to make the hand touch would hide that gap.
            self.assertGreater(min(tips), .05)
            self.assertLess(min(tips), .15)
        groups = {b['group'] for b, vertices in parts if len(vertices)}
        rest = rig.pose_matrices(rig.rig_values(rig.AWAKE_PULSES))
        for arm, channels in (('hero_pair', (4, 5, 7, 17)), ('throttle_front', (8, 9, 10, 14, 15)),
                              ('poker_cuff', (6, 12, 13, 16))):
            self.assertIn(arm, groups)
            for ch in channels:
                pose = rig.pose_matrices(rig.rig_values({**rig.AWAKE_PULSES, ch: LIMITS[ch][1]}))
                for hand in ('hero_pair', 'throttle_front', 'poker_cuff'):
                    self.assertEqual(np.allclose(rest[hand], pose[hand]), arm != hand, (ch, hand))

    def test_jaws_open_and_poker_stays_behind_hero(self):
        import numpy as np
        def gap(channel, pulse, first, second):
            pose = rig.pose_matrices(rig.rig_values({channel: pulse}))
            return np.linalg.norm(rig.point(pose[first[0]], first[1]) - rig.point(pose[second[0]], second[1]))
        for channel, first, second in (
                (15, ('throttle_front', [-.203,-.280,.547]), ('throttle_back', [-.204,-.255,.563])),
                (17, ('hero_pair', [.427,.079,.834]), ('hero_thumb', [.437,.080,.809]))):
            closed, opened = (gap(channel, pulse, first, second) for pulse in LIMITS[channel])
            self.assertGreater(opened, closed + .04)
        for poker in LIMITS[6]:
            for hero in LIMITS[7]:
                pose = rig.pose_matrices(rig.rig_values({6: poker, 7: hero}))
                rear = rig.point(pose['poker'], [.187, -.004, .412])
                front = rig.point(pose['hero'], rig.SPEC['elbow_pivot'])
                self.assertGreater(rear[1], front[1])
