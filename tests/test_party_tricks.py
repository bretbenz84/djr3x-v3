"""Christmas mode, the fortune teller, the toast and going to check on something (owner, November 26). Fake
serial ports, a fake clock, a fake phone service and scripted model calls only: nothing here moves the robot,
reaches ntfy or ElevenLabs, and whether the reply model picks these tools is a paid probe's job, not this file's.
How Santa's voice sounds, how the raised glass looks with a cup in hand and the trip itself are unchecked."""
import base64
from array import array
import math
import random
import unittest
from uuid import uuid4

from r3x.contracts import Cancellation, Capture, ToolCall, Transcript
from r3x.leds import CHRISTMAS_EYE, COLORS, EYE_REFRESH_SECONDS
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.semantics import TOOLS, as_existing_tool, grounded_tools
from r3x.servo_poses import LIMITS, NAMED_POSES, REST, THROTTLE, pose_lanes, validate_pose
from r3x.session import PHOTO_FAILED_LINE, Session
from r3x.voice_modes import MODE_SECONDS, VOICES, VoiceModes, directive
from tests.test_dance import DanceRobot, sent
from tests.test_leds import rig
from tests.test_memory_core import MemoryFixture


class ChristmasTests(unittest.TestCase):
    def test_santas_voice_lasts_until_turned_off_and_another_mode_ends_it(self):
        self.assertEqual(VOICES['christmas'], 'ZncHSOpbSyuBVFfZSUAG')
        modes = VoiceModes()
        modes.switch('christmas', True, 0.)
        self.assertTrue(modes.on('christmas', MODE_SECONDS * 30))                 # Hours later, still Santa.
        self.assertEqual(modes.context(5000.), {'christmas': {'until': 'turned off'}})
        self.assertIn('until someone turns it off', directive(modes.context(5000.)))
        self.assertIn('Santa', directive(modes.context(5000.)))
        modes.switch('pirate', True, 6000.)
        self.assertEqual(modes.active(6001.), ('pirate',))                        # One mode at a time.
        modes.switch('christmas', True, 7000.)
        modes.switch('christmas', False, 7001.)
        self.assertEqual(modes.active(7002.), ())

    def test_the_eyes_stay_tree_bulb_yellow_through_feelings_and_come_back_after(self):
        # Owner, November 27 (run 3010103e): "never have red eyes. Red eyes read as evil for a robot."
        led, strips, clock = rig()
        self.addCleanup(led.close)
        on = [True]
        led.christmas = lambda: on[0]
        eyes = lambda: [c for c in strips['head'].commands if c.startswith('EYE:')]
        start = len(eyes())
        yellow = 'EYE:' + ','.join(map(str, CHRISTMAS_EYE))
        for pattern in ('angry', 'sad', 'curious', 'happy'):
            led.tick(); clock.wait(EYE_REFRESH_SECONDS)
            led.react(pattern)                                                       # a feeling's eyes...
            led.tick()
        led.begin('angry', speaking=True); led.tick(); led.settle(); led.tick()
        shown = eyes()[start:]
        self.assertTrue(shown)
        self.assertEqual(set(shown), {yellow})                                       # ...are yellow at Christmas
        self.assertNotIn('EYE:' + ','.join(map(str, COLORS['angry'])), shown)
        led.guarding = True                                                         # Sentry mode's red wins.
        led.tick()
        led.guarding, on[0] = False, False
        led.tick()
        self.assertEqual(eyes()[-1], 'EYE:' + ','.join(map(str, led.eye_color)))

    def test_the_chest_runs_christmas_colours_renewed_until_the_mode_ends(self):
        led, strips, clock = rig()
        self.addCleanup(led.close)
        on = [True]
        led.christmas = lambda: on[0]
        chest = lambda: [c for c in strips['chest'].commands if c.startswith('XMAS:')]
        start = len(chest())
        for _ in range(8):                                   # 8 s: renewed well inside the board's 10 s
            led.tick(); clock.wait(1.)
        self.assertEqual(set(chest()[start:]), {'XMAS:1'})
        self.assertGreaterEqual(len(chest()[start:]), 3)
        led.guarding = True                                  # Sentry mode's red takes the chest back at once.
        led.tick()
        self.assertEqual(chest()[-1], 'XMAS:0')
        led.guarding = False
        led.tick()
        self.assertEqual(chest()[-1], 'XMAS:1')
        on[0] = False
        led.tick(); clock.wait(5.); led.tick()
        self.assertEqual(chest()[-1], 'XMAS:0')
        self.assertEqual(chest().count('XMAS:0'), chest()[start:].count('XMAS:0') + start)   # sent once each time


class FortuneAndToastToolTests(unittest.TestCase):
    def names(self, **context):
        base = {'event_id': 'e', 'source_turn_id': 't', 'led_enabled': True, 'led_patterns': ['curious', 'happy'],
                'robot_pose_enabled': True}
        return {d['name'] for d in grounded_tools({**base, **context})}

    def test_both_answer_a_persons_request_only_and_need_their_lights_or_arms(self):
        self.assertTrue({'tell_fortune', 'give_toast'} <= self.names())
        self.assertFalse({'tell_fortune', 'give_toast'} & self.names(trigger='conversation_lull'))
        self.assertNotIn('tell_fortune', self.names(led_enabled=False))
        self.assertNotIn('give_toast', self.names(robot_pose_enabled=False))

    def test_the_fortune_is_purple_for_the_whole_line_and_the_toast_ends_on_a_raised_glass(self):
        fortune = as_existing_tool(ToolCall('f', 'tell_fortune', {'text': 'The spirits stir.'}))
        self.assertEqual((fortune.name, fortune.arguments), ('animate_lights', {
            'pattern': 'curious', 'timing': 'during_speech', 'duration': 'normal', 'text': 'The spirits stir.'}))
        toast = as_existing_tool(ToolCall('t', 'give_toast', {'text': 'To Bret. Cheers!'}))
        self.assertEqual((toast.name, toast.arguments), ('set_robot_pose', {
            'say_before': 'To Bret. Cheers!', 'poses': ['glass_up', 'glass_down'], 'look_after': None, 'text': None}))


class Scripted:
    def __init__(self, call):
        self.call = call

    def reply(self, snapshot, cancel):
        yield self.call


class RaiseGlassTests(DanceRobot):
    def test_the_glass_goes_up_as_for_a_high_five_and_the_arm_comes_back_with_the_fingers_untouched(self):
        lanes = pose_lanes('raise_glass', dict(self.robot.owner.commanded))
        for beat in lanes[0]:
            validate_pose({**self.robot.owner.commanded, **dict(beat.targets)})
        before = dict(self.port.pose)
        since = len(self.port.packets)
        receipt = self.robot.execute_pose('raise_glass', Cancellation(), 'g')
        self.assertEqual(receipt.status, 'pulses_reached', receipt.reason)
        shoulder = [v for ch, v in sent(self.port, since) if ch == 8]
        self.assertIn(dict(NAMED_POSES['throttle_high_five'])[8], shoulder)       # Up...
        self.assertEqual({ch: self.port.pose[ch] for ch in THROTTLE}, {ch: before[ch] for ch in THROTTLE})   # ...and back.
        self.assertNotIn(15, {ch for ch, _ in sent(self.port, since)})            # A held cup stays held.
        self.assertFalse(self.robot.owner.held_channels - self.robot.owner.kept_channels)

    def test_the_toast_raises_the_arm_as_it_begins_and_lowers_it_once_the_words_have_played(self):
        # Owner, November 27: "he should raise up his throttle arm and put it down when done" (run 3010103e:
        # the arm went up only after the whole toast).
        output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace, robot=self.robot)
        self.state.trace.clock = self.clock
        toast = 'To the cook, who burned nothing important this year. Cheers!'
        session = Session('s', Scripted(ToolCall('t', 'give_toast', {'text': toast})), output, self.state.trace, self.state)
        self.addCleanup(session.close)
        since = len(self.port.packets)
        result = session.process_turn(Capture(uuid4().hex, 's', bytes(1024), 98., 99., 99.6),
                                      Transcript('Rex, give us a toast!', -.01, True), session.revision)
        self.assertEqual(result.completed_text, [toast])
        events = self.state.trace.rows
        order = [(e['event'], e.get('pose')) for e in events if e['event'] in ('robot_pose_result', 'phrase_completed')]
        # The synthetic voice finishes at once, so only the end is ordered here: down after the last word.
        self.assertEqual(order[-1], ('robot_pose_result', 'glass_down'))
        self.assertLess(order.index(('phrase_completed', None)), len(order) - 1)
        self.assertTrue(all(e['status'] == 'pulses_reached' for e in events if e['event'] == 'robot_pose_result'))
        self.assertIn(dict(NAMED_POSES['throttle_high_five'])[8], [v for ch, v in sent(self.port, since) if ch == 8])
        self.assertEqual({ch: self.port.pose[ch] for ch in THROTTLE}, dict(REST))   # Down again...
        self.assertFalse(set(THROTTLE) & (self.robot.owner.held_channels - self.robot.owner.kept_channels))   # ...and his.
        self.assertNotIn(15, {ch for ch, _ in sent(self.port, since)})                # A held cup stays held.

    def test_the_glass_steps_come_only_together_and_only_from_a_persons_toast(self):
        call = lambda poses: ToolCall('p', 'set_robot_pose', {'poses': poses, 'look_after': None, 'say_before': None,
                                                              'text': None})
        context = {'robot_pose_enabled': True, 'state_revision': self.state.store.revision}
        self.assertEqual(self.state.propose_pose(call(['glass_up', 'glass_down']), context, Cancellation()),
                         ('glass_up', 'glass_down'))
        for poses, extra in ((['glass_up'], {}), (['glass_down', 'glass_up'], {}),
                             (['glass_up', 'glass_down'], {'trigger': 'conversation_lull'})):
            with self.assertRaisesRegex(ValueError, 'GlassStepsOnlyForTheToast'):
                self.state.propose_pose(call(poses), {**context, **extra}, Cancellation())


class Push:
    def __init__(self, outcome='sent'):
        self.outcome, self.sent = outcome, []

    def send(self, title, message, photo=None, **options):
        self.sent.append((title, message, photo, options))
        return {'outcome': self.outcome, 'status': 200 if self.outcome == 'sent' else None}


class Image:
    data_url = 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8jpeg').decode()


class SendPhotoTests(unittest.TestCase):
    def test_offered_only_right_after_a_persons_look_with_a_phone_to_send_to(self):
        names = lambda **c: {d['name'] for d in grounded_tools({'event_id': 'e', 'source_turn_id': 't', **c})}
        look = {'inspection_description_allowed': True, 'inspection': {'request_id': 'r'}, 'photo_push': True}
        self.assertIn('send_photo', names(**look))
        self.assertNotIn('send_photo', names(**{**look, 'photo_push': False}))
        self.assertNotIn('send_photo', names(**{**look, 'agency_step': {'kind': 'look'}}))
        self.assertNotIn('send_photo', names(photo_push=True))                    # No look, no picture.
        self.assertIn('send_photo', {d['name'] for d in TOOLS})

    def test_the_picture_goes_with_his_caption_and_he_speaks_only_once_it_has(self):
        session = Session('s', None, OutputOwner(SyntheticTTS(), SyntheticSink(), None), Rows())
        session.photo_push = Push()
        call = ToolCall('p', 'send_photo', {'caption': 'Max is on the couch. Again.', 'text': 'Sent you the evidence.'})
        self.assertEqual(session._send_photo(call, (Image(),), 't'), 'Sent you the evidence.')
        title, caption, photo, _ = session.photo_push.sent[0]
        self.assertEqual((caption, photo), ('Max is on the couch. Again.', b'\xff\xd8jpeg'))
        session.photo_push = Push('failed')
        self.assertEqual(session._send_photo(call, (Image(),), 't'), PHOTO_FAILED_LINE)
        session.photo_push = None
        self.assertEqual(session._send_photo(call, (Image(),), 't'), PHOTO_FAILED_LINE)
        session.close()


class Rows:
    clock = staticmethod(lambda: 0.)
    def __init__(self): self.rows = []
    def emit(self, event, **data): self.rows.append({'event': event, **data})


def samples(pcm):
    return array('h', pcm[:len(pcm) // 2 * 2])


class FortuneVoiceTests(unittest.TestCase):
    """Owner, November 27 (run 3010103e): the fortune should sound more like one. Rex's own voice through a
    crystal ball on the Mac: a little slower and lower, with a soft echo. Synthetic tones only: whether it
    sounds mystic enough is the owner's ear."""

    def tone(self, seconds=1., hz=200., rate=22050):
        return array('h', (round(8000 * math.sin(2 * math.pi * hz * n / rate)) for n in range(int(seconds * rate)))).tobytes()

    def test_the_voice_comes_out_slower_and_lower_with_an_echo_after_it(self):
        from r3x.fortune_voice import ECHOES, SLOWER, crystal_ball
        tone = self.tone()
        out = samples(b''.join(crystal_ball([tone], 22050)))
        stretched = int(len(tone) // 2 / SLOWER)
        tail = round(max(s for s, _ in ECHOES) * 22050)
        self.assertAlmostEqual(len(out), stretched + tail, delta=5)
        half = out[stretched // 2:stretched]
        crossings = sum((a < 0) != (b < 0) for a, b in zip(half, half[1:])) / 2
        self.assertAlmostEqual(crossings / (len(half) / 22050), 200 * SLOWER, delta=4)   # 184 Hz: lower
        self.assertLess(max(map(abs, out)), 32767)                                    # never clipped
        self.assertGreater(max(map(abs, out[stretched + 100:])), 500)                 # the echo trails after the words

    def test_it_streams_the_same_whatever_the_chunks(self):
        from r3x.fortune_voice import crystal_ball
        tone = self.tone(.5) + b'\x01'                                   # an odd byte count too
        whole = b''.join(crystal_ball([tone], 22050))
        cuts = sorted(random.Random(3).sample(range(1, len(tone)), 40))
        pieces = [tone[a:b] for a, b in zip([0, *cuts], [*cuts, len(tone)])]
        chunked = b''.join(crystal_ball(pieces, 22050))
        self.assertLessEqual(abs(len(whole) - len(chunked)), 4)
        a, b = samples(whole), samples(chunked)
        self.assertLessEqual(max(abs(x - y) for x, y in zip(a, b)), 2)


class FortuneSessionTests(MemoryFixture):
    def test_a_fortune_is_said_in_the_fortune_tellers_voice_and_other_lines_are_not(self):
        led, ports, clock = rig()
        led.clock = self.state.trace.clock
        led.wait = lambda n: setattr(self.state.trace, 'at', self.state.trace.at + n)
        self.addCleanup(led.close)
        for name, args, fortune in (('tell_fortune', {'text': 'The spirits whisper of a missing screw.'}, True),
                                    ('animate_lights', {'pattern': 'curious', 'timing': 'during_speech',
                                                        'duration': 'brief', 'text': 'Purple, as asked.'}, False)):
            with self.subTest(name=name):
                frames = []
                class Counting(SyntheticSink):
                    def play(self, chunks, cancel, on_start, visualize=True):
                        chunks = list(chunks)
                        frames.append(sum(len(c) for c in chunks) // 2)
                        return super().play(chunks, cancel, on_start, visualize)
                output = OutputOwner(SyntheticTTS(), Counting(), self.state.trace, leds=led)
                session = Session('s', Scripted(ToolCall('f', name, args)), output, self.state.trace, self.state)
                self.addCleanup(session.close)
                since = len(self.state.trace.rows)
                result = session.process_turn(Capture(uuid4().hex, 's', bytes(1024), 98., 99., 99.6),
                                              Transcript('Rex, read my fortune.', -.01, True), session.revision)
                self.assertEqual(result.completed_text, [args['text']])
                said = [r for r in self.state.trace.rows[since:] if r['event'] == 'speech_generated']
                self.assertEqual([r.get('delivery') for r in said], ['fortune_teller' if fortune else None])
                self.assertEqual(frames[-1] > 32, fortune)       # The synthetic take is 32 samples; slowed and echoed: more.
                self.assertIn('SPEAK:curious', ports['head'].commands)   # Still purple for the whole line.


class JingleBellsTests(MemoryFixture):
    """Owner, November 27: jingle bells as Christmas mode comes on, fading out. A synthetic clip only: the real
    one is the owner's to choose and its sound is unchecked here."""

    def clip(self, folder, rate=44100, channels=2, seconds=8.):
        import wave
        from pathlib import Path
        path = Path(folder) / 'bells.wav'
        frames = array('h')
        for n in range(int(rate * seconds)):
            frames.extend([round(12000 * math.sin(2 * math.pi * 3000 * n / rate))] * channels)
        with wave.open(str(path), 'wb') as out:
            out.setnchannels(channels); out.setsampwidth(2); out.setframerate(rate)
            out.writeframes(frames.tobytes())
        return path

    def test_any_wav_becomes_five_seconds_of_speech_rate_mono_fading_to_nothing(self):
        import tempfile
        from r3x.voice_modes import JINGLE_FADE, JINGLE_SECONDS, jingle_bells
        with tempfile.TemporaryDirectory() as folder:
            pcm = samples(jingle_bells(self.clip(folder)))
            self.assertIsNone(jingle_bells(self.clip(folder).with_name('none.wav')))
        self.assertAlmostEqual(len(pcm) / 22050, JINGLE_SECONDS, delta=.01)
        start = max(map(abs, pcm[:2205]))
        self.assertGreater(start, 5000)
        self.assertLess(max(map(abs, pcm[-50:])), 100)                                # faded out
        middle = int((JINGLE_SECONDS - JINGLE_FADE / 2) * 22050)
        self.assertLess(max(map(abs, pcm[middle:middle + 2205])), .7 * start)         # on its way down

    def run_christmas(self, path):
        from unittest import mock
        output = OutputOwner(SyntheticTTS(), SyntheticSink(), self.state.trace)
        call = lambda snapshot: ToolCall('mode', 'voice_mode', {'mode': 'christmas', 'switch': 'on', 'requested': True,
            'source_turn_id': snapshot.context.get('source_turn_id', 'x'), 'text': 'Ho ho ho!'})
        class Brain:
            def reply(self, snapshot, cancel):
                yield call(snapshot)
        session = Session('s', Brain(), output, self.state.trace, self.state)
        self.addCleanup(session.close)
        since = len(self.state.trace.rows)
        with mock.patch('r3x.voice_modes.JINGLE_FILE', path):
            result = session.process_turn(Capture(uuid4().hex, 's', bytes(1024), 98., 99., 99.6),
                                          Transcript('Turn on Christmas mode.', -.01, True), session.revision)
        return result, [r for r in self.state.trace.rows[since:] if r['event'] in
                        ('sound_played', 'sound_missing', 'speech_generated')]

    def test_the_bells_play_before_santas_first_line(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            result, events = self.run_christmas(self.clip(folder))
        self.assertEqual(result.completed_text, ['Ho ho ho!'])
        self.assertEqual([(e['event'], e.get('sound')) for e in events],
                         [('sound_played', 'jingle_bells'), ('speech_generated', None)])
        self.assertTrue(events[0]['completed'])

    def test_without_the_clip_christmas_comes_on_as_before(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            result, events = self.run_christmas(Path(folder) / 'missing.wav')
            self.assertEqual(result.completed_text, ['Ho ho ho!'])
            self.assertEqual([(e['event'], e.get('sound')) for e in events],
                             [('sound_missing', 'jingle_bells'), ('speech_generated', None)])
