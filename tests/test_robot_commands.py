"""Natural-language model choices executed by production owners; synthetic I/O only."""
from dataclasses import replace
from types import SimpleNamespace
import random
import unittest
from r3x.capture import Endpoint, Frame
from r3x.contracts import Cancellation, Cancelled, Capture, Transcript, ToolCall
from r3x.servo_poses import DANCE_STEPS, NAMED_POSES, POSE_COMMANDS, pose_lanes, throttle_clear, THROTTLE
from r3x.servos import ServoOwner, ServoRequest
from r3x.robot_servos import RobotServos
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from r3x.leds import LightRequest
from tests.test_servos import Clock, PulsePort
from tests.test_leds import rig, choice
from tests import test_leds
from tests.test_memory_core import MemoryFixture, observation
from tests.test_voice_core import Brain


class CaptureMotionTests(MemoryFixture):
    def test_motion_transition_preserves_entire_utterance_and_abstains_identity(self):
        endpoint=Endpoint('s')
        parts=[]
        for i in range(20):
            part=endpoint.push(Frame(bytes([i])*1024,i*.032,(i+1)*.032,motion_risk=i<8),True)
            if part: parts.append(part)
        parts.append(endpoint.finish())
        self.assertEqual(len(parts),1)
        capture=parts[0]
        self.assertEqual(capture.pcm,b''.join(bytes([i])*1024 for i in range(20)))
        self.assertTrue(capture.motion_risk)
        self.assertFalse(capture.echo_risk)
        attribution=self.state.begin('t',capture,Transcript('Show me a happy light animation',-.01,True),observation())
        self.assertIsNone(attribution.person_id)
        self.assertIsNone(attribution.track_id)
        self.assertFalse(attribution.learning_eligible)

    def test_motion_audio_is_analyzed_and_flagged_not_discarded(self):
        # Owner ruling, September 27: motion lowers confidence; evidence is kept.
        from r3x.perception import Perception
        from r3x.speakers import VoiceObservation
        class Encoder:
            capability=SimpleNamespace(model='synthetic:3')
            def analyze(self,*args): return VoiceObservation('synthetic:3',(1.,0.,0.),(),2.,1.,reason='synthetic')
        class ASR:
            def transcribe(self,capture,cancel): return Transcript('Show me a happy light animation',-.01,True)
        capture=Capture('c','s',bytes(1024),0,1,1,motion_risk=True)
        turns=list(Perception(ASR(),Encoder(),self.state.trace).analyze_many(capture,Cancellation()))
        self.assertEqual(turns[0].transcript.text,'Show me a happy light animation')
        self.assertTrue(turns[0].voice.motion)
        self.assertEqual(turns[0].voice.embedding,(1.,0.,0.))


class PoseTests(unittest.TestCase):
    def setUp(self):
        self.port,self.clock=PulsePort(),Clock()
        self.owner=ServoOwner(lambda:self.port,medium='simulation',clock=self.clock,wait=self.clock.wait)
        self.owner.start();self.addCleanup(self.owner.close)
        self.run_pose(kind='startup')

    def run_pose(self,pose=None,kind='pose',cancel=None):
        return self.owner.execute(ServoRequest('test',self.owner.version,kind,self.clock()+120,pose=pose),cancel or Cancellation())

    def test_all_named_pose_transitions_and_park_have_valid_routes(self):
        for start in NAMED_POSES:
            for end in POSE_COMMANDS:
                if end in DANCE_STEPS:
                    continue   # Not a board pose: RobotServos runs the dance beside the conversation (tests/test_dance.py).
                with self.subTest(start=start,end=end):
                    self.assertEqual(self.run_pose(start).status,'pulses_reached')
                    self.assertEqual(self.run_pose(end).status,'pulses_reached')
        self.assertEqual(self.run_pose(kind='shutdown').status,'pulses_reached')

    def test_look_poses_move_the_head_the_requested_way(self):
        # Live September 28: "look down and to your left" raised the head (head_lift 30%)
        # and a following "look to your left" (old 4000) swung the neck back right.
        # Side and up/down are separate steps; each keeps the other axis.
        from r3x.servo_poses import DRIVE_HEAD, HEAD_LEVEL, NECK_CENTER, head_pose
        lift = dict(DRIVE_HEAD)[1]
        self.run_pose('look_down');self.run_pose('look_left')
        self.assertLess(self.port.pose[0], NECK_CENTER)
        self.assertLess(self.port.pose[1], lift)      # Smaller lift lowers the head.
        # Looking down drives the two head servos against each other: left falls, right rises.
        self.assertLess(self.port.pose[2], HEAD_LEVEL[0]);self.assertGreater(self.port.pose[11], HEAD_LEVEL[1])
        down = (self.port.pose[1], self.port.pose[2], self.port.pose[11])
        self.run_pose('look_right');self.run_pose('look_left')
        self.assertEqual((self.port.pose[1], self.port.pose[2], self.port.pose[11]), down)  # Neck poses keep up/down.
        left = NECK_CENTER-self.port.pose[0]
        self.run_pose('look_right')
        self.assertEqual(left, self.port.pose[0]-NECK_CENTER)  # As far left as right.
        self.run_pose('look_up')
        self.assertGreater(self.port.pose[1], lift)
        self.assertGreater(self.port.pose[2], HEAD_LEVEL[0]);self.assertLess(self.port.pose[11], HEAD_LEVEL[1])
        self.run_pose('look_level')
        self.assertEqual((self.port.pose[1], self.port.pose[2], self.port.pose[11]), (lift, *HEAD_LEVEL))

    def test_a_side_look_never_swings_the_head_back_the_other_way(self):
        # First live run October 10: Rex was following Bret at the neck's left limit; "look
        # left" went to the fixed 33-degree pose, which moved his head to the right.
        from r3x.servo_poses import LIMITS, NECK_LEFT, NECK_RIGHT, at_pose
        self.assertEqual(self.run_pose({0: LIMITS[0][0]}).status, 'pulses_reached')   # Facing hard left.
        self.port.packets.clear()
        self.assertEqual(self.run_pose('look_left').status, 'pulses_reached')
        self.assertEqual(self.port.pose[0], LIMITS[0][0])                                # Stays hard left...
        self.assertEqual([p for p in self.port.targets if p[1] == 0 and p[2]+128*p[3] > LIMITS[0][0]], [])
        self.assertTrue(at_pose('look_left', self.port.pose))                            # ...and counts as looking left.
        self.assertEqual(self.run_pose('look_right').status, 'pulses_reached')
        self.assertEqual(self.port.pose[0], NECK_RIGHT)                                  # From the left: the usual pose.
        self.assertEqual(self.run_pose('look_right').status, 'pulses_reached')
        self.assertEqual(self.port.pose[0], LIMITS[0][1])                                # Asked again: further right.
        self.run_pose('look_center')
        self.assertEqual(self.run_pose('look_left').status, 'pulses_reached')
        self.assertEqual(self.port.pose[0], NECK_LEFT)
        self.assertFalse(at_pose('look_right', self.port.pose))
        # Rex's own repeated step (no hold) is content with looking left already: nothing moves.
        self.assertEqual(self.run_pose('release_poses').status, 'pulses_reached')   # The person's hold is over.
        own = self.owner.execute(ServoRequest('own', self.owner.version, 'pose', self.clock()+60, pose='look_left', hold_pose=False), Cancellation())
        self.assertEqual((own.status, own.changed_channels, self.port.pose[0]), ('pulses_reached', (), NECK_LEFT))

    def test_raising_the_neck_extends_the_pole_to_its_measured_top_and_keeps_the_head_angle(self):
        # October 13: "raise your neck" and "your highest neck pose" tipped the head up instead.
        from r3x.servo_poses import LIMITS
        self.run_pose('look_level')
        head = (self.port.pose[2], self.port.pose[11])
        self.assertEqual(self.run_pose('neck_up').status, 'pulses_reached')
        self.assertEqual(self.port.pose[1], LIMITS[1][1])
        self.assertEqual((self.port.pose[2], self.port.pose[11]), head)
        self.assertEqual(self.run_pose('neck_down').status, 'pulses_reached')
        self.assertEqual(self.port.pose[1], LIMITS[1][0])

    def test_side_tilts_cock_the_head_and_keep_the_pitch_and_neck(self):
        # October 10: two facing head servos; moved the same way they cock the head to a side.
        from r3x.servo_poses import HEAD_LEVEL, LOOK_PITCH, LOOK_TILT, NECK_CENTER, head_pose
        self.run_pose('look_right')
        self.run_pose('tilt_right')
        self.assertLess(self.port.pose[2], HEAD_LEVEL[0] - 300)   # Tilting right lowers both pulses...
        self.assertLess(self.port.pose[11], HEAD_LEVEL[1] - 300)
        tilt_right = (self.port.pose[2], self.port.pose[11])
        self.assertAlmostEqual(head_pose(self.port.pose)[0], 0., delta=.03)      # ...and keeps the pitch...
        self.assertAlmostEqual(head_pose(self.port.pose)[1], LOOK_TILT, delta=.03)
        self.assertGreater(self.port.pose[0], NECK_CENTER)                        # ...and the neck.
        self.run_pose('tilt_left')
        self.assertGreater(self.port.pose[2], tilt_right[0]);self.assertGreater(self.port.pose[11], tilt_right[1])
        self.assertAlmostEqual(head_pose(self.port.pose)[1], -LOOK_TILT, delta=.03)
        self.run_pose('look_up')                                                  # Pitch steps keep the tilt.
        self.assertAlmostEqual(head_pose(self.port.pose)[1], -LOOK_TILT, delta=.05)
        self.assertAlmostEqual(head_pose(self.port.pose)[0], LOOK_PITCH, delta=.05)
        self.run_pose('tilt_straight')
        self.assertAlmostEqual(head_pose(self.port.pose)[1], 0., delta=.03)
        self.run_pose('look_level')
        self.assertEqual((self.port.pose[2], self.port.pose[11]), HEAD_LEVEL)

    def test_head_expressions_as_pose_steps_return_the_head_and_hold_nothing(self):
        # Owner, October 10 evening: use the new freedom for expression, like a perplexed dog.
        from r3x.servo_poses import GESTURES, HEAD_PAIR, head_pose
        self.run_pose('look_down')
        before, held = dict(self.port.pose), set(self.owner.held_channels)
        for name in ('perplexed', 'wiggle', 'sympathetic', 'nod', 'laugh', 'skeptical', 'deflated', 'proud'):
            self.assertIn(name, GESTURES)
            self.port.packets.clear()
            self.assertEqual(self.run_pose(name).status, 'pulses_reached')
            self.assertEqual(self.port.pose, before)                       # Back where it was, pitched down.
            self.assertEqual(self.owner.held_channels, held)                # The expression itself holds nothing.
            sent = [(p[1], p[2]+128*p[3]) for p in self.port.targets if p[1] in HEAD_PAIR]
            cocked = [abs(head_pose(dict(sent[i:i+2]))[1]) for i in range(0, len(sent), 2)]
            self.assertGreater(max(cocked), .3 if name in ('perplexed', 'wiggle', 'sympathetic', 'skeptical') else -1)   # It visibly cocked (the others pitch).
        self.assertAlmostEqual(head_pose(self.port.pose)[0], -.8, delta=.03)   # Still looking down afterwards.

    def test_head_pair_is_never_sent_alone_or_outside_the_measured_envelope(self):
        from r3x.servo_poses import HEAD_FULL_UP, head_pulses
        before = len(self.port.targets)
        self.assertEqual(self.run_pose({2: 7000}).reason, 'IncompleteHeadPose')
        self.assertEqual(self.run_pose({2: 8128, 11: 7616}).reason, 'HeadPairOutsideEnvelope')
        self.assertEqual(len(self.port.targets), before)
        # The owner's measured extremes are reachable: fully up, tilted left.
        self.assertEqual(self.run_pose(head_pulses(1., -1.)).status, 'pulses_reached')
        self.assertEqual(self.port.pose[2], HEAD_FULL_UP[0])

    def test_poker_arm_routes_through_clearance_and_refuses_a_collision(self):
        # October 10: the elbow can rise fully only with the wrist at or below straight. December 9, the new
        # arm: fully up is its LOWEST pulse (548 us) and the scaled ceiling holds below 1648 us.
        from r3x.servo_poses import POKER, POKER_DRIVE, POKER_ELBOW_UP, POKER_WRIST_IN, poker_elbow_top
        self.assertEqual(self.run_pose(dict(POKER_DRIVE)).status, 'pulses_reached')
        before = len(self.port.targets)
        self.assertEqual(self.run_pose({12: POKER_ELBOW_UP, 13: POKER_WRIST_IN}).reason, 'PokerElbowWristCollision')
        self.assertEqual(self.run_pose({12: POKER_ELBOW_UP}).status, 'pulses_reached')   # Elbow alone keeps the wrist.
        self.assertEqual(len(self.port.targets), before + 2)   # One target per channel, nothing for the refusal.
        self.port.packets.clear()
        curled = {12: poker_elbow_top(POKER_WRIST_IN), 13: POKER_WRIST_IN}
        self.assertEqual(self.run_pose(curled).status, 'pulses_reached')
        sent = [(p[1], p[2]+128*p[3]) for p in self.port.targets]
        # The elbow drops before the wrist is ever asked to curl in (one joint per stage).
        self.assertEqual(sent[0], (12, curled[12]))
        self.assertTrue(all(value == curled[12] for ch, value in sent[:sent.index((13, POKER_WRIST_IN))] if ch == 12))
        self.port.packets.clear()
        self.assertEqual(self.run_pose(dict(POKER_DRIVE)).status, 'pulses_reached')
        sent = [(p[1], p[2]+128*p[3]) for p in self.port.targets]
        # The wrist uncurls before the elbow rises.
        self.assertLess(sent.index((13, POKER_DRIVE[1][1])), sent.index((12, POKER_DRIVE[0][1])))
        self.assertTrue(all(value == curled[12] for ch, value in sent[:sent.index((13, POKER_DRIVE[1][1]))] if ch == 12))
        self.assertEqual({ch: self.port.pose[ch] for ch in POKER}, dict(POKER_DRIVE))

    def test_startup_raises_the_poker_arm_to_45_degrees_and_idle_wanders_around_it(self):
        # Owner, October 10 evening: the arm stayed at its park after the wake and looked wrong.
        import random
        from r3x.servo_poses import POKER, POKER_IDLE, POKER_PARK, POKER_UP, IdlePhrase, idle_lanes
        port, clock = PulsePort(), Clock()
        owner = ServoOwner(lambda: port, medium='simulation', clock=clock, wait=clock.wait)
        self.addCleanup(owner.close)
        owner.start()
        self.assertEqual({ch: port.pose[ch] for ch in POKER}, dict(POKER_PARK))
        port.packets.clear()
        self.assertEqual(owner.execute(ServoRequest('s', owner.version, 'startup', clock()+120), Cancellation()).status, 'pulses_reached')
        self.assertEqual({ch: port.pose[ch] for ch in POKER}, dict(POKER_UP))
        sent = [(p[1], p[2]+128*p[3]) for p in port.targets if p[1] in POKER]
        self.assertLess(sent.index((12, POKER_UP[0][1])), sent.index((13, POKER_UP[1][1])))   # Elbow down before the wrist moves.
        for seed in range(12):   # Idle drifts around the 45-degree pose, never back down to the park or the floor.
            lanes = idle_lanes(dict(port.pose), random.Random(seed), phrase=IdlePhrase((('poker', 0.),)))
            final = {ch: value for lane in lanes for beat in lane for ch, value in beat.targets if ch in POKER}
            self.assertTrue(all(POKER_IDLE[ch][0] <= final[ch] <= POKER_IDLE[ch][1] for ch in POKER), final)
            self.assertLessEqual(abs(final[12] - POKER_UP[0][1]) + abs(final[13] - POKER_UP[1][1]), 1800)

    def test_shutdown_returns_the_poker_arm_to_its_park(self):
        # First live start, October 10: the arm began at its park (elbow up, wrist 1564 us),
        # dropped at once to an assumed elbow-down rest, and shutdown left it there.
        from r3x.servo_poses import POKER, POKER_PARK, UNPOWERED_REST
        self.assertEqual({ch: dict(UNPOWERED_REST)[ch] for ch in POKER}, dict(POKER_PARK))   # Cold start holds it there.
        self.assertEqual(self.run_pose('poker_out').status, 'pulses_reached')
        self.port.packets.clear()
        self.assertEqual(self.run_pose(kind='shutdown').status, 'pulses_reached')
        self.assertEqual({ch: self.port.pose[ch] for ch in POKER}, dict(POKER_PARK))
        sent = [(p[1], p[2]+128*p[3]) for p in self.port.targets if p[1] in POKER]
        self.assertLess(sent.index((13, POKER_PARK[1][1])), sent.index((12, POKER_PARK[0][1])))   # Wrist first, then elbow up.

    def test_visor_runs_inverted(self):
        from r3x.servo_poses import VISOR_DOWN, VISOR_IDLE, VISOR_OPEN, VISOR_SPEECH, VISOR_SURPRISE, VISOR_UP
        self.run_pose('visor_up');up = self.port.pose[3]
        self.run_pose('visor_down')
        self.assertLess(up, self.port.pose[3])                    # Low pulses raise the visor now.
        self.assertEqual((up, self.port.pose[3]), (VISOR_UP, VISOR_DOWN))
        self.assertEqual((VISOR_OPEN, VISOR_SURPRISE), (1433*4, 1136*4))   # Owner's readings, October 11.
        # October 22: "all the way up" landed inside the range the visor wanders while he talks and
        # idles, so nothing rose. Up is now above both ranges, short of the surprise limit.
        self.assertLess(VISOR_SURPRISE, VISOR_UP)
        self.assertLess(VISOR_UP, min(VISOR_SPEECH[0], VISOR_IDLE[0]) - 600)
        self.run_pose('visor_up')
        self.assertEqual(self.port.pose[3], VISOR_UP)             # Lowered, it still rises again.

    def test_surprised_eases_the_visor_wide_open_and_returns_it(self):
        from r3x.servo_poses import (HEAD_EXPRESSIONS, HEAD_LIFT_NORMAL, HEAD_PAIR, SURPRISE_LIFT_ACCEL,
                                     SURPRISE_LIFT_SPEED, VISOR_OPEN, VISOR_SURPRISE, VISOR_UP, board_seconds, head_pose)
        self.run_pose('visor_up')
        self.assertEqual(self.run_pose('release_poses').status, 'pulses_reached')
        before = dict(self.port.pose)
        self.port.packets.clear()
        self.assertEqual(self.run_pose('surprised').status, 'pulses_reached')
        visor = [p[2]+128*p[3] for p in self.port.targets if p[1] == 3]
        self.assertEqual(visor, [VISOR_SURPRISE, VISOR_UP])                  # Wide open, then back.
        # Owner, November 15: it shot up way too fast (no ramp, about 0.2 s). It eases in now and
        # takes about a second from the open neutral, still ahead of the head lift.
        _, speed, acceleration = HEAD_EXPRESSIONS['surprised']['visor']
        ramp = [p for p in self.port.packets if p[0] == 0x89 and p[1] == 3][0]
        self.assertEqual(ramp[2] + 128*ramp[3], acceleration)
        self.assertGreater(acceleration, 0)
        opening = board_seconds(VISOR_OPEN - VISOR_SURPRISE, speed, acceleration)
        rising = board_seconds(2310*4 - HEAD_LIFT_NORMAL, SURPRISE_LIFT_SPEED, SURPRISE_LIFT_ACCEL)
        self.assertTrue(.8 < opening < rising, (opening, rising))
        sent = [(p[1], p[2]+128*p[3]) for p in self.port.targets if p[1] in HEAD_PAIR]
        self.assertAlmostEqual(head_pose(dict(sent[:2]))[0], .15, delta=.03)   # The head tips up a little.
        # Owner, November 15: the head lift shoots up to 2310 us and settles back to where it stood
        # (normally 1093 us), a little quicker on the way up than its usual pace.
        from r3x.servo_poses import HEAD_LIFT_NORMAL, HEAD_LIFT_SPEED, HEAD_LIFT_SURPRISE, SURPRISE_LIFT_SPEED
        self.assertEqual((HEAD_LIFT_NORMAL, HEAD_LIFT_SURPRISE), (1093*4, 2310*4))
        self.assertEqual([p[2]+128*p[3] for p in self.port.targets if p[1] == 1], [HEAD_LIFT_SURPRISE, before[1]])
        self.assertEqual([p[2]+128*p[3] for p in self.port.packets if p[0] == 0x87 and p[1] == 1],
                         [SURPRISE_LIFT_SPEED, HEAD_LIFT_SPEED])
        self.assertEqual(self.port.pose, before)
        self.assertFalse(self.owner.held_channels)

    def test_talking_preserves_requested_visor_and_fully_lowered_arm(self):
        self.run_pose('visor_down');self.run_pose('throttle_down')
        self.assertEqual(self.run_pose(kind='talking').status,'pulses_reached')
        for name in ('visor_down','throttle_down'):
            for ch,pulse in NAMED_POSES[name]: self.assertEqual(self.port.pose[ch],pulse)
        self.assertEqual(self.run_pose('release_poses').status,'pulses_reached')
        self.assertFalse(self.owner.held_channels)
        self.assertEqual(self.run_pose(kind='talking').status,'pulses_reached')
        self.assertNotEqual(self.port.pose[3],4544)

    def test_release_brings_a_raised_neck_down_while_the_arms_are_kept_clear(self):
        # December 23 (b0d0a3e0): "I'll bring it back to normal. I couldn't complete that movement."
        from r3x.servo_poses import HEAD_LIFT_NORMAL
        self.assertEqual(self.run_pose('neck_up').status, 'pulses_reached')
        self.owner.kept_arms = frozenset({'hero', 'poker', 'throttle'})
        self.owner.held_channels.update(self.owner.kept_channels)
        arms = {ch: self.port.pose[ch] for ch in self.owner.kept_channels if ch in self.port.pose}
        self.assertEqual(self.run_pose('release_poses').status, 'pulses_reached')
        self.assertEqual(self.port.pose[1], HEAD_LIFT_NORMAL)
        self.assertEqual({ch: self.port.pose[ch] for ch in arms}, arms)
        self.assertEqual(self.owner.held_channels, set(self.owner.kept_channels))
        self.assertEqual(self.run_pose('throttle_offer').status, 'rejected')

    def test_stale_invalid_and_cancelled_requests(self):
        before=len(self.port.targets)
        self.assertEqual(self.run_pose('invented').status,'rejected')
        token=Cancellation();token.event.set()
        self.assertEqual(self.run_pose('throttle_offer',cancel=token).status,'cancelled')
        request=ServoRequest('stale',-1,'pose',self.clock()+60,pose='throttle_offer')
        self.assertEqual(self.owner.execute(request,Cancellation()).status,'rejected')
        self.assertEqual(len(self.port.targets),before)


class PoseSessionTests(MemoryFixture):
    def test_hand_request_reaches_controller_before_acknowledgement(self):
        clock=Clock();port=PulsePort()
        robot=RobotServos('fake',open_port=lambda:port,clock=clock,wait=clock.wait)
        robot.owner.wait=clock.wait
        robot.start();self.addCleanup(robot.close)
        brain=Brain(ToolCall('pose','set_robot_pose',{'poses':['throttle_offer'],'look_after':None,'say_before':None,'text':'Here is my hand.'}))
        class Sink(SyntheticSink):
            def play(inner,*args):
                for ch,value in NAMED_POSES['throttle_offer']:
                    self.assertEqual(port.pose[ch],value)
                return super().play(*args)
        output=OutputOwner(SyntheticTTS(),Sink(),self.state.trace,robot=robot)
        session=Session('s',brain,output,self.state.trace,self.state);self.addCleanup(session.close)
        result=session.process_turn(Capture('c','s',bytes(1024),98,99,99.6),Transcript('Hold out your hand',-.01,True),session.revision)
        self.assertEqual(result.status,'completed')
        self.assertEqual(brain.calls,1)
        self.assertTrue(any(r['event']=='robot_pose_result' and r['status']=='pulses_reached' for r in self.state.trace.rows))


class BlinkTests(unittest.TestCase):
    def test_three_eye_blinks_restore_color_without_chest_or_mouth_commands(self):
        led,ports,clock=rig();self.addCleanup(led.close)
        led.begin('happy');led.finish(led.version)
        head=len(ports['head'].commands);chest=len(ports['chest'].commands)
        result=led.blink(LightRequest('b','blink',1,clock()+5,led.version),Cancellation(),lambda:True)
        self.assertEqual(result,'commands_sent')
        commands=ports['head'].commands[head:]
        self.assertEqual(commands.count('EYE:0,0,0'),3)
        self.assertEqual(commands[-1],'EYE:0,255,100')
        self.assertTrue(all(c.startswith('EYE:') for c in commands))
        self.assertEqual(len(ports['chest'].commands),chest)

    def test_shutdown_during_blink_never_relit(self):
        led,ports,clock=rig();self.addCleanup(led.close)
        def wait(n): clock.wait(n);led.cancel()
        led.wait=wait
        with self.assertRaises(Exception):
            led.blink(LightRequest('b','blink',1,clock()+5,led.version),Cancellation(),lambda:True)
        self.assertEqual(ports['head'].commands[-1],'FADEOFF')
        led.wait=clock.wait


class BlinkSessionTests(MemoryFixture):
    setup_session = test_leds.LEDSessionTests.setup_session
    turn = test_leds.LEDSessionTests.turn
    def test_blink_request_uses_production_output(self):
        self.setup_session(choice('before_speech',None,'blink'))
        result=self.turn()
        self.assertEqual(result.status,'suppressed')
        self.assertEqual(result.lights[0]['status'],'commands_sent')
        self.assertEqual(self.ports['head'].commands.count('EYE:0,0,0'),3)

    def test_blink_cancellation_restores_eyes_and_reports_interruption(self):
        self.setup_session(choice('before_speech',None,'blink'))
        def interrupt(n): self.session.cancel()
        self.led.wait=interrupt
        result=self.turn()
        self.assertEqual(result.status,'interrupted')
        self.assertEqual(result.lights[0]['status'],'cancelled')
        self.assertEqual(self.ports['head'].commands[-1],'EYE:255,200,0')
        self.led.wait=lambda n:None


class PoseRejectionTests(MemoryFixture):
    def test_unavailable_pose_not_offered_or_executed(self):
        from r3x.semantics import grounded_tools
        self.assertNotIn('set_robot_pose',{t['name'] for t in grounded_tools({'source_turn_id':'t'})})
        call=ToolCall('p','set_robot_pose',{'poses':['throttle_offer'],'look_after':None,'say_before':None,'text':'Here is my hand.'})
        with self.assertRaises(ValueError):
            self.state.propose_pose(call,{'state_revision':self.store.revision},Cancellation())

    def test_failed_motion_cannot_speak_success_text(self):
        from r3x.servos import ServoReceipt
        robot=SimpleNamespace(owner=SimpleNamespace(state='active'),
            execute_pose=lambda *a:ServoReceipt('p','failed',1,100,'simulation',reason='ServoArrivalTimeout'))
        brain=Brain(ToolCall('p','set_robot_pose',{'poses':['throttle_offer'],'look_after':None,'say_before':None,'text':'Here is my hand.'}))
        output=OutputOwner(SyntheticTTS(),SyntheticSink(),self.state.trace,robot=robot)
        session=Session('s',brain,output,self.state.trace,self.state);self.addCleanup(session.close)
        result=session.process_turn(Capture('c','s',bytes(1024),98,99,99.6),Transcript('Hold out your hand',-.01,True),session.revision)
        self.assertNotIn('Here is my hand.',result.completed_text)
        self.assertEqual(result.completed_text,['That move got stuck partway.'])   # Its own line since November 21.


class HeldPoseContinuationTests(MemoryFixture):
    def test_resume_after_other_turn_releases_hold_before_reply_and_talking(self):
        clock,port=Clock(),PulsePort()
        robot=RobotServos('fake',open_port=lambda:port,clock=clock,wait=clock.wait)
        robot.owner.wait=clock.wait
        robot.start();robot.open_eyes();self.addCleanup(robot.close)
        brain=Brain(ToolCall('offer','set_robot_pose',{'poses':['throttle_offer'],'look_after':None,'say_before':None,'text':None}))
        output=OutputOwner(SyntheticTTS(),SyntheticSink(),self.state.trace,robot=robot)
        session=Session('s',brain,output,self.state.trace,self.state);self.addCleanup(session.close)
        def turn(index,text):
            return session.process_turn(Capture(str(index),'s',bytes(1024),98+index*10,99+index*10,99.6+index*10),
                Transcript(text,-.01,True),session.revision)
        self.assertEqual(turn(0,'Hold out your hand').status,'suppressed')
        self.assertEqual(robot.owner.held_channels,{8,9,10})
        brain.text='Still here.'
        turn(1,'Thank you.')
        self.assertEqual(brain.snapshots[-1].context['robot_pose_state']['held_parts'],['throttle_arm'])
        self.assertEqual(robot.owner.held_channels,{8,9,10})
        brain.text=ToolCall('resume','set_robot_pose',{'poses':['release_poses'],'look_after':None,'say_before':None,'text':'Back to normal.'})
        class Sink(SyntheticSink):
            def play(inner,*args):
                self.assertFalse(robot.owner.held_channels)
                return super().play(*args)
        output.sink=Sink()
        result=turn(2,'You can resume normal motion now.')
        self.assertEqual(result.status,'completed')
        self.assertFalse(robot.owner.held_channels)
        before={ch:port.pose[ch] for ch in THROTTLE}
        robot.owner.rng = random.Random(1)  # A throttle-led phrase.
        port.packets.clear()
        receipt=robot.owner.execute(ServoRequest('talk',robot.owner.version,'talking',clock()+60),Cancellation())
        self.assertEqual(receipt.status,'pulses_reached')
        moves = [p for p in port.targets if p[0] == 0x9F and p[2] == 8]
        self.assertEqual(len(moves), 2)
        self.assertNotEqual(moves[0], moves[1])
        self.assertEqual(before,{ch:port.pose[ch] for ch in THROTTLE})
        brain.text='Moving normally.'
        turn(3,'Hello again.')
        self.assertEqual(brain.snapshots[-1].context['robot_pose_state']['held_parts'],[])


class ThrottleSpaceTests(unittest.TestCase):
    """Owner, November 20: the throttle arm is on his right and reaches straight ahead."""
    # Read-only reading on the charger, November 20: open at the front left, 0.46 m at the front right.
    NOV20 = {'front_m': .472, 'front_left_m': 1.088, 'front_center_m': .62, 'front_right_m': .472,
             'front_radial_right_m': .456, 'left_m': .421, 'right_m': .701, 'rear_left_m': 2., 'left_back_m': .55}

    def test_only_the_front_right_keeps_the_throttle_in_and_under_a_third_of_a_metre(self):
        from r3x.drive_space import arms_blocked
        self.assertNotIn('throttle', arms_blocked(self.NOV20))
        self.assertNotIn('throttle', arms_blocked({**self.NOV20, 'right_m': .05}))   # Flush side sensors.
        self.assertIn('throttle', arms_blocked({**self.NOV20, 'front_radial_right_m': .25}))
        self.assertIn('throttle', arms_blocked({**self.NOV20, 'front_right_m': None, 'front_radial_right_m': None}))
        self.assertNotIn('poker', arms_blocked(self.NOV20))   # Owner, December 11: its left side (0.42 m) no longer counts...
        self.assertIn('poker', arms_blocked({**self.NOV20, 'rear_left_m': .45}))   # ...the rear-left beam within 0.5 m does.
        self.assertNotIn('poker', arms_blocked({**self.NOV20, 'rear_left_m': .55}))
        self.assertIn('poker', arms_blocked({**self.NOV20, 'rear_left_m': None}))   # No reading keeps it in.

    def test_the_poker_arm_needs_room_at_the_rear_left_and_the_left_back_together(self):
        # Owner, December 23 (run 2439f5c1): out into a trash can at rear-left 0.66 m, left side 0.12 m.
        from r3x.drive_space import poker_clearance
        def reads(rear, side):
            return poker_clearance({'rear_left_m': rear, 'left_back_m': side})
        self.assertEqual(reads(.663, .117), 'too_close')
        self.assertEqual(reads(.52, .4), 'too_close')     # Neither beam alone, but their average.
        self.assertEqual(reads(4., .117), 'too_close')    # Open floor at one beam never averages the can away.
        self.assertEqual(reads(.45, 2.), 'too_close')
        self.assertEqual(reads(None, .117), 'too_close')
        self.assertEqual(reads(1.56, .36), 'clear')       # A wall beside him (December 18).
        self.assertEqual(reads(2., None), 'no_reading')
        self.assertEqual(reads(None, 2.), 'no_reading')

    # Run 3010103e (owner, November 27): after the kitchen look-around, a cabinet 12-15 cm ahead of his left and
    # middle, the front-right beam reading nothing and the depth matrix's right band 3.5 m. The arm came out.
    NOV27 = {'front_m': .12, 'front_left_m': .12, 'front_center_m': .15, 'front_right_m': 3.5,
             'front_radial_left_m': .15, 'front_radial_right_m': 4., 'left_m': .39, 'right_m': .6}

    def test_something_close_straight_ahead_keeps_the_throttle_in_too(self):
        from r3x.drive_space import arms_blocked, throttle_room_m
        self.assertIn('throttle', arms_blocked(self.NOV27))
        self.assertAlmostEqual(throttle_room_m(self.NOV27), .15)
        # Further off, the middle does not count (November 20: 0.62 m there on the charger let it out).
        self.assertNotIn('throttle', arms_blocked({**self.NOV27, 'front_center_m': .4}))
        self.assertNotIn('throttle', arms_blocked({**self.NOV20, 'front_center_m': .31}))
        # The matrix silent: the front right alone, as before.
        self.assertNotIn('throttle', arms_blocked({**self.NOV27, 'front_center_m': None}))

    def test_a_reach_with_something_close_straight_ahead_is_refused_and_says_where(self):
        robot, port = self.robot(self.NOV27)
        before = {ch: port.pose[ch] for ch in THROTTLE}
        receipt = robot.execute_pose('throttle_offer', Cancellation(), 'offer')
        self.assertEqual((receipt.status, receipt.reason), ('rejected', 'ThrottleExtensionBlocked:ahead_0.15m'))
        self.assertEqual({ch: port.pose[ch] for ch in THROTTLE}, before)

    def robot(self, space):
        clock, port = Clock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait)
        robot.owner.wait = clock.wait
        robot.start(); robot.open_eyes(); self.addCleanup(robot.close)
        robot.arm_space = lambda: space
        return robot, port

    def test_a_fully_extended_throttle_needs_half_a_metre_at_the_front_right(self):
        robot, port = self.robot(self.NOV20)
        before = {ch: port.pose[ch] for ch in THROTTLE}
        receipt = robot.execute_pose('throttle_offer', Cancellation(), 'offer')
        self.assertEqual((receipt.status, receipt.reason), ('rejected', 'ThrottleExtensionBlocked:front_right_0.46m'))
        self.assertEqual({ch: port.pose[ch] for ch in THROTTLE}, before)
        self.assertEqual(robot.execute_pose('throttle_high_five', Cancellation(), 'five').status, 'pulses_reached')
        robot.arm_space = lambda: {**self.NOV20, 'front_right_m': .9, 'front_radial_right_m': .8}
        self.assertEqual(robot.execute_pose('throttle_offer', Cancellation(), 'offer2').status, 'pulses_reached')
