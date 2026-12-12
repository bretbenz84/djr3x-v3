"""A synthetic session log through the replay. No saved personal log, robot or network."""
import unittest
import threading
from queue import Queue

from r3x.body_replay import Replay, merge, plain
from r3x.gaze import TrackNames, reply_choice
from r3x.social_turn import GAP_SECONDS, SocialTurn


def face(x, at, identity=None, track='t1', width=.1):
    return {'box': [x - width/2, .35, width, .2], 'at': at, 'identity': identity, 'track_id': track, 'face_width_px': 120}


def frame(at, *faces):
    return {'at': at, 'event': 'camera_frame', 'face_details': list(faces)}


class ReplayTests(unittest.TestCase):
    def test_a_reply_a_posture_and_the_return_to_the_listener_are_counted(self):
        rows = [
            {'at': 0., 'event': 'camera_motion', 'moving': False, 'source': 'head:idle', 'request_id': 'a'},
            frame(1., face(.5, 1., 'bret')),
            {'at': 2., 'event': 'capture', 'capture_id': 'c', 'speech_ended_at': 1.9},
            {'at': 2.1, 'event': 'turn', 'turn_id': 't', 'capture_id': 'c', 'trusted': True},
            {'at': 2.2, 'event': 'speaker_evidence', 'turn_id': 't', 'speaker_id': 'bret', 'direction': None},
            frame(2.5, face(.5, 2.5, 'bret')),
            {'at': 3., 'event': 'speech_generated', 'turn_id': 't', 'text': '[laughs] Sure you did.'},
            {'at': 3.1, 'event': 'playback_started', 'turn_id': 't'},
            {'at': 3.2, 'event': 'gesture_delivery', 'turn_id': 't', 'request_id': 't:g', 'status': 'pulses_reached',
             'primitive': 'skeptical', 'intensity': 'normal'},
            {'at': 4., 'event': 'playback_started', 'turn_id': 't'},
            {'at': 5., 'event': 'delivery', 'turn_id': 't', 'status': 'completed', 'medium': 'audio',
             'completed_text': ['Sure you did.']},
            frame(5.4, face(.5, 5.4, 'bret')),
            frame(12., face(.5, 12., 'bret')),
        ]
        out = Replay(rows).run()
        self.assertEqual(out['reply_gaze'], {'speaker_face': 1})
        self.assertEqual(out['postures'], {'skeptical': 1})
        self.assertEqual(out['posture_endings'], {'faded': 1})
        self.assertAlmostEqual(out['posture_seconds']['skeptical'], 12. - 3.2)
        self.assertEqual(out['reply_focus'], {'found': 1})
        self.assertEqual(out['voice_tags'], {'laughs': 1})
        self.assertAlmostEqual(out['speaking_seconds'], 1.9)
        total = plain(merge([out, out]))
        self.assertEqual(total['replies_played'], 2)
        self.assertEqual(total['gestures'], {'skeptical/pulses_reached': 2})

    def test_an_unsettled_camera_and_an_unseen_speaker_are_told_apart(self):
        rows = [
            {'at': 0., 'event': 'turn', 'turn_id': 't', 'capture_id': 'c', 'trusted': True},
            {'at': .1, 'event': 'speaker_evidence', 'turn_id': 't', 'speaker_id': 'bret', 'direction': None},
            frame(.5, face(.3, .5, 'jeremy')),
            {'at': .6, 'event': 'camera_motion', 'moving': True, 'source': 'head:idle', 'request_id': 'a'},
            {'at': 1., 'event': 'playback_started', 'turn_id': 't'},
            {'at': 2., 'event': 'delivery', 'turn_id': 't', 'status': 'completed', 'medium': 'audio', 'completed_text': ['Hm.']},
            {'at': 3., 'event': 'camera_motion', 'moving': False, 'source': 'head:idle', 'request_id': 'a'},
            frame(4., face(.3, 4., 'jeremy')),
            {'at': 5., 'event': 'turn', 'turn_id': 'u', 'capture_id': 'd', 'trusted': True},
            {'at': 5.1, 'event': 'speaker_evidence', 'turn_id': 'u', 'speaker_id': 'bret', 'direction': None},
            {'at': 5.2, 'event': 'playback_started', 'turn_id': 'u'},
        ]
        out = Replay(rows).run()
        self.assertEqual(out['reply_gaze'], {'waiting_for_view': 1, 'only_face': 1})
        self.assertEqual(out['reply_gaze_notes']['speaker_unseen_looked_at_another_face'], 1)


    def test_recovered_track_and_unidentified_fallback_are_not_wrong_people(self):
        for track, source in [('t1', 'speaker_track'), ('other', 'only_face')]:
            rows = [
                {'at': 0., 'event': 'turn', 'turn_id': 't', 'capture_id': 'c', 'trusted': True},
                {'at': .1, 'event': 'speaker_evidence', 'turn_id': 't', 'speaker_id': 'bret'},
                frame(.5, face(.3, .5, 'bret')),
                frame(1., face(.3, 1., track=track)),
                {'at': 1.2, 'event': 'playback_started', 'turn_id': 't'},
            ]
            out = Replay(rows).run()
            self.assertEqual(out['reply_gaze'], {source: 1})
            notes = out['reply_gaze_notes']
            self.assertNotIn('speaker_unseen_looked_at_another_face', notes)
            self.assertEqual(notes['speaker_unseen_looked_at_unidentified_face'], int(track == 'other'))
            if track == 't1':
                self.assertNotIn('speaker_face_seen_within_5s_but_not_at_onset', notes)


class TrackNameTests(unittest.TestCase):
    def test_a_name_is_carried_on_its_track_for_aim_only_and_never_duplicated(self):
        names = TrackNames()
        self.assertEqual(names.fill([face(.5, 0., 'bret', 'a')], 0.)[0]['identity'], 'bret')
        lost = face(.5, 1., None, 'a')
        carried = names.fill([lost, face(.2, 1., None, 'b')], 1.)
        self.assertEqual([f['identity'] for f in carried], ['bret', None])
        self.assertTrue(carried[0]['identity_carried'])
        self.assertIsNone(lost['identity'])   # The camera's own row is untouched.
        self.assertEqual(reply_choice(carried, 0., 'bret').source, 'speaker_track')
        # Bret recognized on another track: the old track gives up the name.
        moved = names.fill([face(.5, 2., None, 'a'), face(.2, 2., 'bret', 'b')], 2.)
        self.assertEqual([f['identity'] for f in moved], [None, 'bret'])
        self.assertIsNone(names.fill([face(.5, 30., None, 'b')], 30.)[0]['identity'])

    def test_reply_choice_names_its_reason(self):
        left, right = face(.2, 0., None, 'a'), face(.8, 0., None, 'b', width=.2)
        self.assertEqual(reply_choice([], 0.).source, 'nothing')
        self.assertEqual(reply_choice([], 0., None, {'status': 'observed', 'bearing_deg': 20.}).source, 'voice_bearing')
        self.assertEqual(reply_choice([left], 0.).source, 'only_face')
        self.assertIs(reply_choice([left, right], 0.).face, right)
        self.assertEqual(reply_choice([left, right], 0.).source, 'largest_face')
        self.assertEqual(reply_choice([left, right], 0., None, {'status': 'ambiguous'}).source, 'held_ambiguous_voice')


class SocialTurnTests(unittest.TestCase):
    def observe(self, turn, at, person='bret', speaking=False):
        return turn.consider(at, [face(.02, at, person)], 30., speaking=speaking)

    def test_only_sustained_talk_with_a_recognized_person_far_to_one_side_turns_him(self):
        turn = SocialTurn()
        for start in (0, 60, 40 + int(GAP_SECONDS)):
            for at in range(start, start + 26):
                if at - start in (5, 15):
                    turn.spoke('bret', at)
                if at - start == 21:
                    turn.spoke(None, at)
                if at - start == 12:
                    turn.consider(at, [], 30.)
                else:
                    self.assertIsNone(self.observe(turn, at, speaking=at - start >= 20 and at - start != 22))
            choice = self.observe(turn, start + 26)
            if start == 60:
                self.assertIsNone(choice)
            else:
                self.assertEqual(choice.reason, 'craned_at_one_person')
                self.assertGreater(choice.degrees, 50.)
                turn.turned(start + 26)

    def test_absence_replacement_or_unrelated_speech_cannot_authorize_a_turn(self):
        for case in ('absence', 'replacement', 'other_speaker', 'stale_frame'):
            turn = SocialTurn()
            for at in range(21):
                if at in (10, 16):
                    turn.spoke('other' if case == 'other_speaker' else 'bret', at)
                if case == 'stale_frame':
                    result = turn.consider(at, [face(.02, 0., 'bret')], 30.)
                elif case == 'absence' and 0 < at < 20:
                    result = turn.consider(at, [], 30.)
                else:
                    person = 'other' if case == 'replacement' and at == 20 else 'bret'
                    result = self.observe(turn, at, person)
                self.assertIsNone(result, case)

    def test_a_stranger_someone_in_front_or_a_quiet_room_never_turns_him(self):
        turn = SocialTurn()
        stranger = [face(.02, 0., None)]
        for at in (0., 30.):
            turn.spoke('bret', at)
            self.assertIsNone(turn.consider(at + 3., stranger, 30.))
        group = [face(.02, 0., 'bret'), face(.5, 0., 'jeremy', 'b')]
        turn.consider(0., group, 0.)
        turn.spoke('bret', 10.); turn.spoke('bret', 20.)
        self.assertIsNone(turn.consider(30., group, 0.))                   # Jeremy is within easy reach.
        quiet = SocialTurn()
        self.observe(quiet, 0.)
        self.assertIsNone(self.observe(quiet, 60.))            # Nobody has spoken.


class SocialTurnWiringTests(unittest.TestCase):
    """The runtime hands the decision to the drive owner's own checks. No wheels, no threads left running."""
    def setUp(self):
        from types import SimpleNamespace
        from r3x.actions import Actions
        from r3x.output import OutputOwner
        from r3x.runtime import VoiceRuntime
        self.now = 100.
        self.rows, self.plans = [], []
        trace = SimpleNamespace(clock=lambda: self.now, emit=lambda event, **data: self.rows.append({'event': event, **data}))
        receipt = SimpleNamespace(status='completed', reason=None, turned_deg=54.)
        self.receipt = receipt
        drive = SimpleNamespace(motion_risk=lambda: False, moving=SimpleNamespace(is_set=lambda: False),
                                execute=lambda plan, cancel: (self.plans.append(plan), receipt)[1])
        owner = SimpleNamespace(camera_moving=False, head_moved_at=0., neck_degrees=lambda: 30.,
                                holding_requested_look=lambda: False)
        self.actions = Actions()
        self.state = SimpleNamespace(current=None, jeopardy=SimpleNamespace(active=False), actions=self.actions,
                                     initiative=SimpleNamespace(motion_level=lambda now: 'normal'))
        self.session = SimpleNamespace(state=self.state, last_interaction_at=float('-inf'),
                                       last_trusted_speech_at=float('-inf'), revision=0, _lock=threading.RLock(),
                                       _processing=threading.Lock(), output=OutputOwner(None, None, trace, drive=drive))
        self.runtime = SimpleNamespace(social_turn=SocialTurn(), session=self.session, robot=SimpleNamespace(owner=owner),
                                       drive=drive, trace=trace, music=None, speech_confirmed=False,
                                       stop=threading.Event(), captures=Queue(), turns=Queue(), asr_busy=threading.Event(),
                                       _social_heard=None, _social_thread=None, guarding=lambda: False)
        self.runtime.camera = SimpleNamespace(latest=lambda at: [face(.02, at - .2, 'bret')])
        self.runtime.speech_quiet = lambda now: VoiceRuntime.speech_quiet(self.runtime, now)
        self.consider = lambda: VoiceRuntime._consider_social_turn(
            self.runtime, self.now, self.runtime.camera.latest(self.now))

    def hear(self, turn_id, at, person='bret'):
        self.state.current = (turn_id, SimpleNamespaceEnded(at), None, None, SimpleNamespaceSpeaker(person))
        self.session.last_trusted_speech_at = at

    def conversation(self, start=100):
        for at in range(start, start + 20):
            self.now = at
            if at - start in (6, 16):
                self.hear(str(at), at - 1)
            self.consider()
        self.now = start + 20

    def test_a_busy_resource_is_never_taken_from_an_expression(self):
        self.conversation()
        with self.session.output._motion_lock:
            self.consider()
            self.runtime._social_thread.join(2)
            self.assertTrue(self.session.output._motion_lock.locked())
        self.assertFalse(self.plans)
        self.assertEqual(self.rows[-1]['reason'], 'MotionResourceBusy')

    def test_a_right_turn_uses_the_reported_distance_and_the_requested_side(self):
        self.runtime.robot.owner.neck_degrees = lambda: -30.
        self.runtime.camera.latest = lambda at: [face(.98, at - .2, 'bret')]
        self.receipt.turned_deg = 29.
        self.conversation()
        self.consider()
        self.runtime._social_thread.join(2)
        act, = self.actions.recent_acts(None, self.now)
        self.assertIn('29 degrees to your right', act['did'])

    def test_group_disappears_before_dispatch(self):
        self.conversation()
        from r3x.runtime import VoiceRuntime
        self.runtime.camera.latest = lambda at: []
        VoiceRuntime._consider_social_turn(self.runtime, self.now, [face(.02, self.now - .2, 'bret')])
        self.runtime._social_thread.join(2)
        self.assertFalse(self.plans)
        self.assertEqual(self.rows[-1]['status'], 'cancelled')

    def test_shutdown_between_decision_and_dispatch_prevents_the_drive(self):
        self.conversation()
        dispatch = self.session.output.social_drive
        def shutdown(plan, ready):
            self.runtime.stop.set()
            return dispatch(plan, ready)
        self.session.output.social_drive = shutdown
        self.consider()
        self.runtime._social_thread.join(2)
        self.assertFalse(self.plans)
        self.assertEqual(self.rows[-1]['status'], 'cancelled')
        self.assertFalse(self.session.output._motion_lock.locked())

    def test_output_cancel_reaches_the_drive_token(self):
        self.conversation()
        entered = threading.Event()
        def execute(plan, cancel):
            entered.set()
            cancel.event.wait(2)
            cancel.check()
            return self.receipt
        self.runtime.drive.execute = execute
        self.runtime.drive.cancel = lambda: None
        self.session.output.sink = type('Sink', (), {'cancel': lambda self: None})()
        self.consider()
        self.assertTrue(entered.wait(2))
        self.session.output.cancel()
        self.runtime._social_thread.join(2)
        self.assertEqual(self.rows[-1]['status'], 'cancelled')
        self.assertFalse(self.session.output._motion_lock.locked())

    def test_one_easy_turn_in_place_through_the_drive_owner_and_he_can_say_why(self):
        self.conversation()
        self.assertFalse(self.plans)
        self.consider()
        self.runtime._social_thread.join(2)
        plan, = self.plans
        self.assertTrue(plan.turn_in_place_only)
        step, = plan.steps
        self.assertEqual((plan.origin, step.action, step.pace), ('self_initiated', 'turn', 'easy'))
        self.assertGreater(step.degrees, 50.)                      # To his left, where Bret is.
        self.assertEqual([row['status'] for row in self.rows if row['event'] == 'social_turn'], ['starting', 'completed'])
        act, = self.actions.recent_acts(None, self.now)
        self.assertEqual((act['whose_idea'], act['how_it_went']), ('yours', 'done'))
        self.assertIn('craning', act['why'])
        self.now = 130.
        self.consider()
        self.assertEqual(len(self.plans), 1)

    def test_music_a_game_a_calm_setting_or_someone_mid_sentence_keep_the_wheels_still(self):
        blocks = (lambda: setattr(self.runtime, 'music', SimpleNamespaceAudible()),
                  lambda: setattr(self.state.jeopardy, 'active', True),
                  lambda: setattr(self.state.initiative, 'motion_level', lambda now: 'calm'),
                  lambda: setattr(self.runtime, 'speech_confirmed', True),
                  lambda: setattr(self.runtime, 'guarding', lambda: True))
        for block in blocks:
            self.setUp()
            self.conversation()
            block()
            self.consider()
            self.assertFalse(self.plans)

    def test_a_refused_turn_is_not_tried_again_for_ten_minutes(self):
        self.receipt.status, self.receipt.reason, self.receipt.turned_deg = 'refused', 'charging', 0.
        self.conversation()
        self.consider()
        self.runtime._social_thread.join(2)
        self.assertEqual(len(self.plans), 1)
        act, = self.actions.recent_acts(None, self.now)
        self.assertEqual(act['how_it_went'], "it didn't happen")
        self.assertIn('tried to turn', act['did'])
        self.conversation(330)
        self.consider()
        self.assertEqual(len(self.plans), 1)


class SimpleNamespaceEnded:
    def __init__(self, at): self.ended_at = at


class SimpleNamespaceSpeaker:
    def __init__(self, person): self.speaker_id = person


class SimpleNamespaceAudible:
    audible = True


if __name__ == '__main__':
    unittest.main()
