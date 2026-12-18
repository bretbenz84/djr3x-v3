"""Delivery cues through production playback and the servo executor with a simulated board."""
from queue import Queue
from threading import Event
import unittest

from r3x.contracts import Cancellation, Playback, ProviderFailure
from r3x.embodiment import Embodiment, Feeling
from r3x.output import Delivery, OutputOwner
from r3x.performance import Gesture, Performance, SimulatedGesture
from r3x.scenario import SyntheticTTS
from r3x.servo_poses import HEAD, HEAD_LIFT_NORMAL, LIMITS, VISOR_OPEN, head_pose
from tests import test_physical_attention, test_servos, test_voice_core


class VocalMotionTests(unittest.TestCase):
    def setUp(self):
        clock = test_servos.Clock()
        robot, self.port = test_physical_attention.robot_fixture(clock, clock.wait)
        self.addCleanup(robot.owner.close)
        self.addCleanup(robot.talking.stop)
        self.robot = robot
        self.neck = 4500
        robot.talking.gaze = lambda: self.neck
        self.cycles = []
        self.ready = Event()
        self.count = 1
        self.port.packets.clear()
        execute = robot.owner.execute

        def recorded(request, cancel):
            self.port.packets.clear()
            receipt = execute(request, cancel)
            self.cycles.append((receipt.status, list(self.port.targets), dict(self.port.pose)))
            if len(self.cycles) >= self.count:
                self.ready.set()
                cancel.event.wait(2.)   # Hold here until the synthetic phrase ends.
            return receipt
        robot.owner.execute = recorded
        trace = test_voice_core.Trace()
        gestures = SimulatedGesture(trace.clock)
        gestures.start()
        self.output = OutputOwner(SyntheticTTS(), self, trace, gestures=gestures, speech_motion=robot.talking)
        self.output.embodiment = Embodiment(trace.clock)
        robot.talking.feeling = self.output.embodiment.sample
        self.fail_audio = False

    def play(self, chunks, cancel, started):
        list(chunks)
        self.assertFalse(self.cycles)
        if self.fail_audio:
            raise ProviderFailure('NoPlayback')
        started(100.)
        self.assertTrue(self.ready.wait(2.))
        cancel.check()
        return Playback(32, 100., 101., 0)

    def say(self, line, count=1):
        self.count = count
        self.cycles.clear()
        self.ready.clear()
        phrases = Queue()
        phrases.put(line)
        phrases.put(None)
        delivery = Delivery()
        self.output.run(phrases, Cancellation(), 'reply', delivery)
        if not self.fail_audio:
            self.assertEqual(delivery.status, 'completed', delivery.error)
            self.assertEqual([status for status, _, _ in self.cycles], ['pulses_reached'] * count)
        return delivery

    def values(self, channel, cycle=0):
        return [p[2] + 128*p[3] for p in self.cycles[cycle][1] if p[0] == 0x84 and p[1] == channel]

    def test_standalone_laughs_have_distinct_head_accents_and_return_to_gaze(self):
        from r3x.laughs import LAUGHS
        from r3x.startup_audio import Prerecorded
        winks = []
        self.output._wink_eye = lambda delivery, turn: winks.append(delivery.status)
        accents = set()
        for tag in LAUGHS:
            with self.subTest(tag=tag):
                delivery = self.say(Prerecorded(f'[{tag}]', bytes(128)))
                self.assertEqual(delivery.completed_reaction, tag)
                self.assertEqual(self.values(0)[-1], self.neck)
                self.assertEqual(self.values(1)[-1], HEAD_LIFT_NORMAL)
                self.assertEqual(self.values(3)[-1], VISOR_OPEN)
                self.assertTrue({p[1] for p in self.cycles[0][1]} <= {*HEAD, 3})
                accents.add(tuple(tuple(self.values(ch)) for ch in (0,1,2,11)))
        self.assertEqual(len(accents), 16)
        self.assertEqual(winks, ['started'])

    def test_knowing_wink_leans_left_at_both_ends_of_the_neck_range(self):
        from r3x.startup_audio import Prerecorded
        for self.neck in LIMITS[0]:
            self.say(Prerecorded('[laughs knowingly]', bytes(128)))
            tilts = [head_pose({2: left, 11: right})[1]
                     for left, right in zip(self.values(2), self.values(11))]
            self.assertLess(tilts[0], -.1)
            self.assertLess(tilts[1], 0.)
            self.assertAlmostEqual(tilts[-1], 0., delta=.01)

    def test_laugh_has_two_lifts_then_returns_to_listener_without_looping(self):
        delivery = self.say('[LAUGHS] You got me.', 2)
        self.assertEqual(delivery.completed_text, ['You got me.'])
        lifts = self.values(1)
        self.assertEqual(len(lifts), 4)
        self.assertGreater(lifts[0], lifts[2])
        self.assertGreater(lifts[2], lifts[1])
        self.assertEqual(lifts[-1], HEAD_LIFT_NORMAL)
        self.assertEqual(set(self.values(0)), {self.neck})
        self.assertEqual(self.values(3)[-1], VISOR_OPEN)
        self.assertNotEqual(self.values(1, 1), lifts)
        self.assertFalse(self.values(4, 1))
        self.assertIsNone(self.output.embodiment.sample())

    def test_mischief_pauses_glances_and_returns_even_at_either_neck_limit(self):
        for self.neck in LIMITS[0]:
            self.say('[mischievously] Keep this between us.')
            opening, aside, back = self.values(0)
            self.assertEqual((opening, back), (self.neck, self.neck))
            self.assertNotEqual(aside, opening)
            self.assertTrue(LIMITS[0][0] <= aside <= LIMITS[0][1])
            self.assertFalse(self.values(7))

    def test_sarcasm_holds_a_narrow_visor_and_still_hands_only_during_its_phrase(self):
        self.say('[sarcastic] Excellent plan.', 2)
        for _, packets, pose in self.cycles:
            self.assertGreater(pose[3], VISOR_OPEN)
            self.assertGreater(head_pose(pose)[1], .1)
            self.assertEqual(pose[0], self.neck)
            self.assertTrue({p[1] for p in packets} <= {*HEAD, 3})
        self.say('That sounds sarcastic. [laughs] Maybe.')
        self.assertTrue(self.values(6))  # Ordinary sway resumes.
        self.assertIsNone(self.output.embodiment.sample())

    def test_proud_throttle_accent_once_across_cycles_and_phrases(self):
        self.robot.talking.feeling = lambda turn: Feeling('proud', 1.)
        def shoulder(cycle):
            return [p[3] + 128*p[4] for p in self.cycles[cycle][1] if p[0] == 0x9F and p[2] == 8]
        start = self.port.pose[8]
        self.say('I fixed it.', 2)
        rise, back = shoulder(0)
        self.assertLess(rise, start)
        self.assertEqual(back, start)
        self.assertFalse(shoulder(1))
        self.say('All by myself.')
        self.assertFalse(shoulder(0))

    def test_excitement_uses_the_existing_one_hand_accent_budget(self):
        self.say('[excited] New wheels!', 2)
        self.assertGreater(self.cycles[0][2][1], HEAD_LIFT_NORMAL)
        self.assertLess(self.cycles[0][2][3], VISOR_OPEN)
        self.assertTrue(self.values(4))
        self.assertFalse(self.values(4, 1))
        self.say('[excited] And new paint!')
        self.assertFalse(self.values(4))

    def test_held_head_and_quiet_delivery_win(self):
        self.robot.owner.held_channels.update(HEAD)
        self.say('[mischievously] A secret.')
        self.assertEqual({p[1] for p in self.cycles[0][1]}, {3})
        self.robot.owner.held_channels.clear()
        self.say('[excited] [whispers] I won.')
        self.assertFalse(self.values(4))
        self.assertEqual(set(self.values(0)), {self.neck})

    def test_explicit_performance_overrides_a_conflicting_cue(self):
        self.say(Performance('[laughs] Really?', Gesture('g', 'deflated', 'unfocused', 'normal', 130.),
                             'after_speech', lambda: True, lambda: None))
        self.assertTrue(self.values(6))   # Ordinary speech, no automatic laugh before the requested gesture.
        self.assertEqual(self.output.embodiment.sample(), Feeling('deflated', 1.))
        self.say('[excited] A second phrase.')
        self.assertLess(self.cycles[0][2][1], HEAD_LIFT_NORMAL)
        self.assertFalse(self.values(4))

    def test_interrupted_laugh_stops_before_second_lift(self):
        token = Cancellation()
        def interrupt():
            if self.port.pose[1] > HEAD_LIFT_NORMAL:
                token.event.set()
        self.port.on_target = interrupt
        phrases = Queue()
        phrases.put('[laughs] Never mind.')
        phrases.put(None)
        delivery = Delivery()
        self.output.run(phrases, token, 'cut', delivery)
        self.assertEqual(delivery.status, 'interrupted')
        self.assertEqual(len(set(self.values(1))), 1)   # Cancellation may resend the hold.
        self.assertEqual(self.cycles[0][0], 'cancelled')
        self.assertIsNone(self.output.embodiment.sample())

    def test_no_motion_when_playback_never_starts(self):
        self.fail_audio = True
        self.assertEqual(self.say('[laughs] Not this time.').status, 'failed')
        self.assertFalse(self.cycles)
        self.assertFalse(self.port.targets)


class StreamedCueTests(unittest.TestCase):
    def test_split_tags_reach_voice_and_body_but_not_delivered_history(self):
        from r3x.embodiment import VocalCue
        from tests.test_feelings import Sway
        spoken = []
        class Voice(SyntheticTTS):
            def synthesize(self, text, cancel):
                spoken.append(text)
                yield from super().synthesize(text, cancel)
        class Brain:
            def reply(self, snapshot, cancel):
                yield '[mischie'
                yield 'vously] This stays between us. [exc'
                yield 'ited] I am getting new wheels!'
        session = test_voice_core.CoreTests.setup_core(self, brain=Brain(), tts=Voice())
        self.addCleanup(session.close)
        motion = session.output.speech_motion = Sway()
        delivery = test_voice_core.CoreTests.turn(self, 'Rex, tell me your secret.')
        self.assertEqual(delivery.status, 'completed')
        self.assertEqual(sum(r['event'] == 'model_request' for r in self.trace.rows), 1)
        self.assertEqual(spoken, ['[mischievously] This stays between us.', '[excited] I am getting new wheels!'])
        self.assertEqual(motion.cues, [VocalCue.MISCHIEF, VocalCue.EXCITEMENT])
        self.assertEqual(session.history[-1]['content'], 'This stays between us. I am getting new wheels!')
