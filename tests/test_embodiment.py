"""Synthetic conversation, playback and pulse transport. No live model or robot."""
import unittest
from queue import Queue
from threading import Event

from r3x.contracts import Cancellation, ProviderFailure
from r3x.embodiment import Embodiment, Feeling, MAX_SECONDS
from r3x.output import Delivery, OutputOwner
from r3x.performance import Gesture, Performance, SimulatedGesture
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.servo_poses import HEAD, HEAD_LIFT_NORMAL, VISOR_OPEN, VISOR_SPEECH, head_pose, talking_lanes
from tests import test_memory_core, test_performance, test_physical_attention, test_servos, test_voice_core


class ConversationTests(test_memory_core.MemoryFixture):
    setup_physical = test_physical_attention.PhysicalSessionTests.setup_physical
    turn = test_physical_attention.PhysicalSessionTests.turn

    def request(self, primitive, intensity='normal'):
        call = test_performance.choice('after_speech')
        call.arguments.update(target='unfocused', primitive=primitive, intensity=intensity)
        self.brain.text = call
        return self.turn()

    def test_deflated_settles_below_neutral_and_fades_then_resumes_ordinary_idle(self):
        self.setup_physical()
        idle = self.robot.idle
        idle.feeling = self.state.embodiment.sample
        reply = self.request('deflated')
        self.assertEqual(reply.gestures[0]['status'], 'pulses_reached')
        self.assertEqual(self.brain.calls, 1)
        self.assertLess(self.port.pose[1], HEAD_LIFT_NORMAL)
        self.assertGreater(self.port.pose[3], VISOR_OPEN)
        self.assertLessEqual(self.port.pose[3], VISOR_SPEECH[1])
        def next_idle():
            idle._due.update(dict.fromkeys(('head', 'visor', 'hero', 'poker', 'throttle'), 0.))
            return idle._compose(self.state.trace.clock(), False)
        strongest = next_idle()
        self.assertEqual(set(dict(strongest.parts)), {'head', 'visor'})
        self.assertEqual(dict(strongest.head)[1], self.port.pose[1])
        self.state.trace.at += 4
        recovery = next_idle()
        self.assertLess(dict(strongest.head)[1], dict(recovery.head)[1])
        self.assertLess(dict(recovery.head)[1], HEAD_LIFT_NORMAL)
        self.assertLess(recovery.feeling_visor, strongest.feeling_visor)
        self.state.trace.at += 3
        self.assertIsNone(self.state.embodiment.sample())
        self.assertIn('hero', dict(next_idle().parts))
        rows = [row for row in self.state.trace.rows if row['event'] == 'posture']
        self.assertEqual([row['phase'] for row in rows], ['started', 'released', 'idle', 'ended'])
        self.assertEqual({row['feeling'] for row in rows}, {'deflated'})
        self.assertEqual({row['request_id'] for row in rows}, {reply.gestures[0]['request_id']})
        self.assertEqual(rows[-1]['reason'], 'faded')

    def test_recent_speaker_keeps_gaze_without_accumulating_the_dip(self):
        self.setup_physical()
        self.request('deflated')
        idle = self.robot.idle
        idle.feeling = self.state.embodiment.sample
        idle.face = lambda: {'neck': 4100, 'at': self.state.trace.clock(), 'y': .4}
        self.state.trace.at += .2
        pitches = []
        for _ in range(4):
            idle._due['head'] = 0.
            phrase = idle._compose(self.state.trace.clock(), False)
            targets = dict(phrase.head)
            self.robot.owner.commanded.update(targets)
            pitches.append(head_pose(targets)[0])
        self.assertLess(abs(targets[0] - 4100), 400)
        self.assertAlmostEqual(max(pitches), min(pitches), delta=.01)

    def test_skepticism_gives_way_to_delight_and_stop_clears_it(self):
        self.setup_physical()
        self.request('skeptical', 'subtle')
        self.assertEqual(self.state.embodiment.sample(), Feeling('skeptical', .5))
        self.assertGreater(head_pose(self.port.pose)[1], .05)
        self.request('wiggle')
        self.assertEqual(self.state.embodiment.sample(), Feeling('delighted', 1.))
        self.session.cancel()
        self.assertIsNone(self.state.embodiment.sample())

    def sent(self, since, channel):
        """Targets the board was sent for one channel since a packet count."""
        out = []
        for packet in self.port.packets[since:]:
            if packet[0] == 0x84 and packet[1] == channel:
                out.append(packet[2] + 128 * packet[3])
            elif packet[0] == 0x9F and packet[2] <= channel < packet[2] + packet[1]:
                i = channel - packet[2]
                out.append(packet[3 + i*2] + 128 * packet[4 + i*2])
        return out

    def test_laugh_pride_and_sympathy_each_leave_their_own_posture(self):
        self.setup_physical()
        idle = self.robot.idle
        idle.feeling = self.state.embodiment.sample
        seen = {}
        for primitive, name in (('laugh', 'amused'), ('proud', 'proud'), ('sympathetic', 'warm')):
            reply = self.request(primitive)
            self.assertEqual(reply.gestures[0]['status'], 'pulses_reached', primitive)
            self.assertEqual(self.state.embodiment.sample().name, name)
            idle._due.update(dict.fromkeys(('head', 'visor', 'hero', 'poker', 'throttle'), 0.))
            phrase = idle._compose(self.state.trace.clock(), False)
            seen[name] = (dict(phrase.head)[1], round(head_pose(dict(phrase.head))[1], 2), phrase.feeling_visor,
                          set(dict(phrase.parts)))
        self.assertGreater(seen['proud'][0], seen['amused'][0])          # Proud stands tallest.
        self.assertLess(seen['warm'][0], HEAD_LIFT_NORMAL)               # Warm settles a little lower...
        self.assertGreater(seen['warm'][1], .1)                          # ...leaning toward the person.
        self.assertLess(seen['amused'][1], 0.)                           # Amused leans the other way.
        self.assertEqual(seen['warm'][3], {'head', 'visor'})             # Arms rest for a warm moment.
        self.assertEqual(len({row[:3] for row in seen.values()}), 3)

    def test_offence_looks_away_and_checks_back_once_then_only_glares(self):
        self.setup_physical()
        neck = self.port.pose[0]
        before = len(self.port.packets)
        reply = self.request('angry')
        self.assertEqual(reply.gestures[0]['status'], 'pulses_reached')
        necks = self.sent(before, 0)
        self.assertGreater(max(abs(value - neck) for value in necks), 1000)   # About 16 degrees aside...
        self.assertEqual(self.port.pose[0], neck)                             # ...and back to the listener.
        self.assertEqual(self.state.embodiment.sample().name, 'offended')
        self.state.trace.at += 30
        before = len(self.port.packets)
        reply = self.request('angry')
        self.assertEqual(reply.gestures[0]['status'], 'pulses_reached')
        self.assertFalse([value for value in self.sent(before, 0) if abs(value - neck) > 500])
        rows = [(row['name'], row['status']) for row in self.state.trace.rows if row['event'] == 'mannerism']
        self.assertEqual(rows, [('offended', 'sent_with_gesture'), ('offended', 'too_soon')])

    def test_pride_flourishes_the_hero_hand_unless_small_or_the_arm_is_held(self):
        self.setup_physical()
        wrist = self.port.pose[5]
        before = len(self.port.packets)
        self.assertEqual(self.request('proud', 'subtle').gestures[0]['status'], 'pulses_reached')
        self.assertFalse(self.sent(before, 5))                                # A small passing pride: no flourish.
        before = len(self.port.packets)
        self.assertEqual(self.request('proud').gestures[0]['status'], 'pulses_reached')
        self.assertIn(7600, self.sent(before, 5))
        self.assertEqual(self.port.pose[5], wrist)
        self.assertFalse(self.sent(before, 7))                                # Never the microphone shoulder.
        self.state.trace.at += 400
        self.robot.owner.held_channels.add(5)
        before = len(self.port.packets)
        self.assertEqual(self.request('proud').gestures[0]['status'], 'pulses_reached')   # The expression still runs.
        self.assertFalse(self.sent(before, 5))

        self.assertEqual(self.state.embodiment.sample().name, 'proud')
        self.robot.owner.held_channels.remove(5)
        before = len(self.port.packets)
        self.assertEqual(self.request('proud').gestures[0]['status'], 'pulses_reached')
        self.assertIn(7600, self.sent(before, 5))
        statuses = [row['status'] for row in self.state.trace.rows if row['event'] == 'mannerism']
        self.assertEqual(statuses, ['sent_with_gesture', 'no_motion', 'sent_with_gesture'])

    def test_a_new_session_clears_recovery_even_if_the_core_is_reused(self):
        from r3x.session import Session
        self.setup_physical()
        self.request('skeptical')
        self.assertIsNotNone(self.state.embodiment.sample())
        restarted = Session('next', self.brain, self.output, self.state.trace, self.state)
        self.addCleanup(restarted.close)
        self.assertIsNone(self.state.embodiment.sample())

    def test_idle_defers_to_a_chosen_look_a_listening_cue_and_still_mode(self):
        self.setup_physical()
        self.request('deflated')
        idle = self.robot.idle
        idle.feeling = self.state.embodiment.sample
        def compose():
            idle._due['head'] = 0.
            return idle._compose(self.state.trace.clock(), False)
        idle.hold_direction()
        self.assertIsNone(compose().feeling_visor)
        idle.look_at_people()
        idle.pace = lambda: 'still'
        self.assertIsNone(compose().feeling_visor)
        idle.pace = lambda: 'normal'
        idle.listen()
        self.assertTrue(compose().listening)
        self.assertIsNone(compose().feeling_visor)

    def test_rejected_gesture_adds_no_posture_even_when_speech_succeeded(self):
        self.setup_physical()
        self.robot.owner.held_channels.add(3)
        reply = self.request('skeptical')
        self.assertEqual(reply.status, 'completed')
        self.assertEqual(reply.gestures[0]['status'], 'failed')
        self.assertIsNone(self.state.embodiment.sample())


class EmbodimentTests(unittest.TestCase):
    def setUp(self):
        self.trace = test_voice_core.Trace()
        self.state = Embodiment(self.trace.clock, self.trace.emit)

    def test_stale_receipts_cannot_revive_or_supersede_a_new_feeling(self):
        old = self.state.begin_gesture('old')
        self.state.clear()
        self.state.delivered(old, 'old', 'one', Feeling('deflated', 1.))
        self.assertIsNone(self.state.sample())
        old = self.state.begin_gesture('old')
        new = self.state.begin_gesture('now')
        self.state.delivered(new, 'now', 'two', Feeling('delighted', 1.))
        self.state.delivered(old, 'old', 'one', Feeling('skeptical', 1.))
        self.state.finish('old', False)
        self.assertEqual(self.state.sample().name, 'delighted')
        self.assertIsNone(self.state.sample('different'))
        self.trace.at += MAX_SECONDS
        self.assertIsNone(self.state.sample())
        self.assertEqual([(row['phase'], row['feeling'], row.get('reason')) for row in self.trace.rows], [
            ('started', 'delighted', None), ('idle', 'delighted', None), ('ended', 'delighted', 'ceiling')])

    def test_new_playback_expires_both_delivered_and_pending_expressions(self):
        for pending in (True, False):
            token = self.state.begin_gesture('previous')
            def commit():
                self.state.delivered(token, 'previous', 'gesture', Feeling('skeptical', 1.))
            if not pending:
                commit()
                self.assertIsNotNone(self.state.sample())
            self.state.playback('next')
            if pending:
                commit()
            self.assertIsNone(self.state.sample())

    def test_one_gesture_carries_through_streamed_phrases_and_clears_on_audio_failure(self):
        for fail in (False, True):
            gestures = SimulatedGesture(self.trace.clock)
            gestures.start()
            seen = []
            state = self.state
            class TTS(SyntheticTTS):
                def synthesize(self, text, cancel):
                    seen.append(state.sample('reply'))
                    if fail and len(seen) == 2:
                        raise ProviderFailure('NoAudio')
                    yield from super().synthesize(text, cancel)
            output = OutputOwner(TTS(), SyntheticSink(), self.trace, gestures=gestures)
            output.embodiment = state
            queue = Queue()
            queue.put(Performance('', Gesture('g', 'skeptical', 'unfocused', 'normal', self.trace.clock()+30),
                                  'with_speech', lambda: True, lambda: None))
            queue.put('Really?')
            queue.put('You think so?')
            queue.put(None)
            delivery = Delivery()
            output.run(queue, Cancellation(), 'reply', delivery)
            self.assertEqual(seen, [Feeling('skeptical', 1.)] * 2)
            self.assertEqual(delivery.status, 'failed' if fail else 'completed')
            self.assertEqual(state.sample(), None if fail else seen[-1])

    def test_delight_has_one_hand_accent_across_phrases_on_the_pulse_transport(self):
        clock = test_servos.Clock()
        robot, port = test_physical_attention.robot_fixture(clock, clock.wait)
        self.addCleanup(robot.owner.close)
        self.addCleanup(robot.talking.stop)
        robot.talking.feeling = lambda turn: Feeling('delighted', 1.)
        for first in (True, False):
            port.packets.clear()
            ready = Event()
            def observe():
                if len(port.targets) >= 25:
                    ready.set()
            port.on_target = observe
            robot.talking.start('one-reply', Cancellation())
            self.assertTrue(ready.wait(2.))
            robot.talking.stop()
            channels = {packet[1] for packet in port.targets if packet[0] == 0x84}
            self.assertEqual({4, 5}.intersection(channels), {4, 5} if first else set())
            self.assertNotIn(7, channels)

    def test_throttle_feelings_from_rest_and_raised_with_clearance_and_pacing(self):
        from r3x.servo_poses import (REST, THROTTLE, THROTTLE_RELAXED, THROTTLE_MIN_SPEED,
                                     THROTTLE_WRIST_SPEED, UNPOWERED_REST, motion_profiles, throttle_clear)
        for start in (REST, *THROTTLE_RELAXED):
            current = {**dict(UNPOWERED_REST), **dict(start)}
            def accent(name, strength=1., **options):
                lanes = talking_lanes(current, feeling=Feeling(name, strength), **options)
                return next((lane for lane in lanes if 8 in dict(lane[0].targets)), ())
            for name in ('skeptical', 'offended', 'delighted'):
                self.assertFalse(accent(name))
            for name in ('warm', 'proud', 'amused', 'deflated'):
                self.assertFalse(accent(name, quiet=True))
                self.assertFalse(accent(name, held={9}))
                self.assertFalse(accent(name, arms=False))
                at = current
                for beat in accent(name):
                    target = dict(beat.targets)
                    self.assertEqual(set(target), set(THROTTLE))
                    self.assertTrue(throttle_clear(at, target))
                    profiles = motion_profiles(beat, at)
                    self.assertGreaterEqual(min(speed for speed, _ in profiles.values()), THROTTLE_MIN_SPEED)
                    self.assertLessEqual(profiles[10][0], THROTTLE_WRIST_SPEED)
                    at = target
                if name != 'deflated':
                    self.assertEqual(at, dict(start))
                elif start == REST:
                    self.assertGreater(at[8], current[8])
                else:
                    self.assertFalse(accent(name))
            proud, amused, warm = (accent(name)[0] for name in ('proud', 'amused', 'warm'))
            self.assertLess(dict(proud.targets)[8], dict(amused.targets)[8])
            self.assertGreater(proud.dwell, amused.dwell)
            self.assertLess(dict(proud.targets)[8], dict(accent('proud', .5)[0].targets)[8])
            self.assertGreater(motion_profiles(amused, current)[9][0], motion_profiles(warm, current)[9][0])
            self.assertLess(dict(warm.targets)[9], current[9])

    def test_speaking_profiles_keep_aim_and_respect_quiet_and_held_channels(self):
        clock = test_servos.Clock()
        robot, port = test_physical_attention.robot_fixture(clock, clock.wait)
        self.addCleanup(robot.owner.close)
        for name in ('skeptical', 'delighted', 'deflated'):
            def targets(held=(), quiet=False):
                lanes = talking_lanes(port.pose, neck=4610, held=held, quiet=quiet, feeling=Feeling(name, 1.))
                return {ch: value for lane in lanes for beat in lane for ch, value in beat.targets}
            pose = targets()
            self.assertEqual(pose[0], 4610)
            self.assertEqual(set(pose) - {*HEAD, 3}, {4, 5} if name == 'delighted' else {8, 9, 10} if name == 'deflated' else set())
            self.assertEqual(targets((*HEAD, 3, 4, 8)), {})
            self.assertEqual(set(targets(quiet=True)), {*HEAD, 3})
            if name == 'delighted':
                self.assertGreater(pose[1], HEAD_LIFT_NORMAL)
                self.assertLess(pose[3], VISOR_OPEN)
            elif name == 'skeptical':
                self.assertGreater(head_pose(pose)[1], .1)
            else:
                self.assertLess(head_pose(pose)[0], -.1)
