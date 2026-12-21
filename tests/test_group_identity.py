"""Two people, one enrolled. Synthetic camera, audio, output and drive receipts."""
from types import SimpleNamespace
import json

from r3x.contracts import Cancellation, Capture, ToolCall, Transcript
from r3x.drive import DriveReceipt
from r3x.field_guide import facts_to_send
from r3x.gaze import ReplyFocus, reply_choice
from r3x.output import OutputOwner
from r3x.portrait import portrait, closer_target
from r3x.robot_servos import RobotServos
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.servo_poses import VISOR_UP, head_pose
from r3x.session import Session
from tests.test_face_identity import face, sample, FNS
from tests.test_memory_core import MemoryFixture, A, B, NS, observation
from tests.test_semantic_session import Brain
from tests.test_servos import Clock, PulsePort


def guest():
    return dict(face(97, B), box=[.48, .34, .04, .1], face_width_px=81)


def target():
    return dict(kind='face', target_id='face-a', bearing_deg=0, approx_range_m=2.,
                path={'direct_approach':'clear'})


class GroupIdentity(MemoryFixture):
    def test_failed_name_guess_and_motion_do_not_attach_the_host_to_the_guest(self):
        host = self.enroll('Morgan', A)
        row = guest()
        self.state.begin('guest', Capture('c','session',bytes(96000),200,203,203,motion_risk=True),
                         Transcript("You don't remember my name?",0.,True),observation(B),[row])
        result = self.call('introduce_person',dict(name='Morgan', aliases=[], subject='self',
                                                     person_id=host,face_track_id='face-a'))
        self.assertEqual(result.outcome,'rejected')
        self.assertIsNone(self.state.context()['speaker']['speaker_id'])
        self.assertIsNone(self.state.context()['faces'][0]['person_hypothesis'])
        self.assertFalse(self.store.face_profiles(FNS))
        self.assertEqual(set(self.store.profiles(NS)), {host})

    def test_moving_voice_can_follow_an_unnamed_turn_without_seeding_a_profile(self):
        self.begin('I am trying to get the light working.', B)
        key = self.state.current[4].track_id
        self.state.begin('noisy',Capture('c','session',bytes(96000),120,123,123,motion_risk=True),
                         Transcript('Is it any better?',0.,True),observation(B))
        speaker = self.state.context()['speaker']
        self.assertEqual(speaker['possible_anonymous_track'],key)
        self.assertIsNone(speaker['speaker_id'])
        self.assertIsNone(speaker['track_id'])
        self.assertEqual(len(self.state.tracker.tracks[key].references),1)
        self.assertFalse(self.state.tracker.anonymous_match(observation(A),124))

    def test_mention_recovers_relationship_without_promoting_a_candidate(self):
        context = dict(speaker={'speaker_id':'a','candidates':[('a',.8)]}, current_utterance='This is Jo.',
            people=[dict(id='a',name='Morgan'),dict(id='b',name='Jordan',aliases=['Jo'])],
            claims=[dict(id='c',subject_id='a',predicate='partner',value='Jordan',mentions_id='b',status='accepted')],
            personal_memory={'person_id':'a','interests_and_facts':[{'id':'c'}]})
        shown = facts_to_send(context)
        self.assertEqual(shown['known_connections'][0]['subject'],'Morgan')
        self.assertNotIn('candidates',shown['speaker'])
        context['claims'][0]['status']='candidate'
        self.assertNotIn('known_connections',facts_to_send(context))

    def test_off_camera_speaker_is_not_the_visible_listener(self):
        other = face(0, identity='host')
        beam = {'status':'observed','bearing_deg':-35}
        self.assertEqual(reply_choice([other],0,None,beam,group=True).source,'voice_bearing')
        self.assertIsNone(reply_choice([other],0,'guest',None).face)
        self.assertIs(reply_choice([other],0,'host',beam,group=True).face,other)
        self.assertIsNone(ReplyFocus(1,True,None,None,group=True).aim([other],0))
        self.assertIsNotNone(ReplyFocus(1,True,None,'face-a',group=True).aim([other],0))

    def test_portrait_waits_for_settling_and_rejects_another_face(self):
        clock, port = Clock(), PulsePort()
        robot = RobotServos('fake',open_port=lambda:port,clock=clock,wait=clock.wait)
        robot.owner.wait=clock.wait
        self.addCleanup(robot.close)
        robot.start()
        robot.open_eyes()
        original = dict(robot.owner.commanded)
        seen = []
        def during(start, end):
            self.assertEqual(port.pose[3], VISOR_UP)
            self.assertLess(head_pose(port.pose)[0], head_pose(original)[0])
            seen.append((start,end))
            return [dict(guest(),at=end,_samples=(sample(start-.1,B),sample(end,vector)))]
        camera = SimpleNamespace(latest=lambda now:[dict(guest(),at=now)],during=during)
        for vector in (A, B):
            view = portrait(robot,camera,guest(),Cancellation(),'portrait')
            self.assertEqual(view is not None, vector==B)
            self.assertEqual(port.pose[3],original[3])
        self.assertTrue(seen)
        self.assertGreaterEqual(view.at,seen[-1][0])

    def test_unfinished_errand_prevents_offer(self):
        self.check_blocked_approach('errand')

    def test_pose_held_after_offer_prevents_announcement(self):
        self.check_blocked_approach('pose')

    def check_blocked_approach(self, blocker):
        from tests.test_drive import base_setup
        clock, fake, drive, world = base_setup(self)
        drive.start()
        self.addCleanup(drive.close)
        world.people.append(('face-a', None, 2.6, 0.))
        if blocker == 'errand':
            drive._errand_until = clock()+90
        def propose(snapshot):
            if blocker == 'pose':
                drive._pose_held = lambda: True
            return ToolCall('intro','introduce_person',dict(name='Jordan',aliases=[],subject='self',
                person_id=None,face_track_id='face-a',closer_line='Let me get closer.'))
        brain = Brain(propose)
        output = OutputOwner(SyntheticTTS(),SyntheticSink(),self.state.trace,drive=drive)
        session = Session('session',brain,output,self.state.trace,self.state)
        self.addCleanup(session.close)
        session.portrait = lambda *a: None
        receipt = session.process_turn(Capture('c','session',bytes(96000),97,100,100,robot_microphone_hold=True),
            Transcript('My name is Jordan.',0.,True),0,observation(B),[guest()])
        self.assertEqual('closer_face' in brain.requests[0].context, blocker == 'pose')
        self.assertNotIn('Let me get closer.', receipt.completed_text)
        self.assertFalse(drive.history)

    def test_slow_approach_after_the_announcement_then_save_the_settled_face(self):
        events = []
        class Drive:
            def cancel(self): pass
            def plan_availability(self, origin): return True, None
            def context(self, *args, **kwargs):
                return dict(available=True,origin='requested',targets=[target()])
            def execute(self,plan,cancel):
                events.append(plan)
                return DriveReceipt(plan.request_id,'completed')
        class Sink(SyntheticSink):
            def play(self,*args,**kwargs):
                result = super().play(*args,**kwargs)
                events.append('heard')
                return result
        call = ToolCall('intro','introduce_person',dict(name='Jordan',aliases=[],subject='self',
            person_id=None,face_track_id='face-a',closer_line='Let me get closer for a better look.'))
        brain = Brain(lambda snapshot:call)
        output = OutputOwner(SyntheticTTS(),Sink(),self.state.trace,drive=Drive())
        session = Session('session',brain,output,self.state.trace,self.state)
        self.addCleanup(session.close)
        def take(*args):
            events.append('picture')
            return sample(104,B)
        session.portrait = take
        receipt = session.process_turn(Capture('c','session',bytes(96000),97,100,100,robot_microphone_hold=True),
            Transcript('My name is Jordan.',0.,True),0,observation(B),[guest()])
        self.assertEqual(receipt.status,'completed',receipt)
        self.assertEqual(events[0],'heard')
        self.assertEqual(events[2:],['picture','heard'])
        step = events[1].steps[0]
        self.assertEqual((step.action,step.pace,step.target,step.stop_at_m),('approach','slow','face-a',1.2))
        self.assertEqual(events[1].origin,'self_initiated')
        result = json.loads(brain.requests[-1].continuation[-1]['output'])
        self.assertEqual(result['data']['face_samples_saved'],1)
        self.assertFalse(self.store.profiles(NS))
        self.assertTrue(self.store.face_profiles(FNS))

    def test_no_closer_offer_for_a_crowd_a_blocked_path_or_a_different_target(self):
        for faces, offered in [([guest(),face(97,key='other')],target()),([guest()],dict(target(),path={})),
                               ([guest()],dict(target(),target_id='different'))]:
            self.assertIsNone(closer_target(dict(faces=faces,drive=dict(available=True,targets=[offered]))))

    def test_a_second_introduction_vetoes_carry_and_does_not_label_an_ambiguous_face(self):
        from tests.test_speaker_presence import MOTION_MASKED
        self.enroll('Morgan')
        self.begin('Listen to me for a moment.')
        self.begin('I brought someone with me.')
        self.state.begin('intro', Capture('g','session',bytes(32000),160,161,161,robot_microphone_hold=False),
                         Transcript('My name is Jo.',0.,True), observation(B,.75),[guest()])
        intro = self.call('introduce_person',dict(name='Jordan',aliases=['Jo'],subject='self',
                                                  person_id=None,face_track_id='face-a'))
        self.assertEqual(intro.data['voice_status'],'awaiting_usable_audio')
        self.assertFalse(intro.data['face_target_allowed'])
        self.assertIsNone(self.state.context()['faces'][0]['person_hypothesis'])
        self.state.begin('next',Capture('t','session',bytes(96000),170,173,173,motion_risk=True),
                         Transcript('I like pineapple.',0.,True), observation(MOTION_MASKED))
        self.assertTrue(self.state.context()['group_conversation'])
        self.assertIsNone(self.state.context()['speaker']['speaker_id'])
        claim = self.call('record_claim',dict(subject_id=None,predicate='likes',value='pineapple',
                                               kind='self_report',source_turn_id='next'))
        self.assertEqual(claim.outcome,'rejected')
        self.assertEqual(self.store.claims(include_candidates=True), [])

    def test_unidentified_turn_does_not_send_the_nearest_enrolled_id_as_a_suggestion(self):
        from tests.test_context_diet import send
        context = dict(source_turn_id='t', current_utterance='Did you forget my name?', claims=[],
                       speaker={'state':'unresolved','speaker_id':None,'candidates':[['weak-match',.28]]})
        payload, _ = send(context)
        request = json.dumps(payload['input'])
        self.assertNotIn('weak-match',request)
        self.assertIn('THIS voice is unidentified',request)

    def test_rejected_guess_cannot_reappear_as_a_match_in_the_tool_followup(self):
        from r3x.output import TextOutput
        host = self.enroll('Morgan')
        brain = Brain(lambda _:ToolCall('wrong','introduce_person',dict(name='Morgan',aliases=[],
            subject='self',person_id=host,face_track_id='face-a')))
        session = Session('session',brain,TextOutput(self.state.trace),self.state.trace,self.state)
        self.addCleanup(session.close)
        session.process_turn(Capture('g','session',bytes(96000),200,203,203,motion_risk=True),
            Transcript('Did you forget my name?',0.,True),0,observation(B),[guest()])
        self.assertEqual(len(brain.requests),2)
        reply = brain.requests[-1]
        self.assertEqual(json.loads(reply.continuation[-1]['output'])['outcome'],'rejected')
        self.assertIsNone(reply.context['speaker']['speaker_id'])
        self.assertIsNone(reply.context['faces'][0]['person_hypothesis'])
        self.assertIn('introduction was rejected',reply.messages[-1]['content'])
        self.assertFalse(self.store.face_profiles(FNS))
