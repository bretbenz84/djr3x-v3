"""Owner, November 28 (docs/OWN_THREAD_PROPOSAL.md, step 1): asked why he danced, Rex had no reason to give.

What he did with his wheels, head and arms is kept with his reason and how it went, and the next reply sees it
in right_now.rex.recent_acts. Fake serial, fake clock and scripted model calls only: whether the reply model
answers "why?" well from it is a paid probe's job."""
from copy import deepcopy
import json
from uuid import uuid4

from r3x.actions import Actions, act_words
from r3x.agency import plan_schema
from r3x.contracts import Capture, ToolCall, Transcript
from r3x.output import Delivery
from r3x.proactive import Opportunity
from r3x.semantics import validate
from tests.test_agency_companion import PhysicalPlanTests
from tests.test_memory_core import MemoryFixture
from tests import test_agency_plan
from tests.test_agency_plan import Planner, draft

REASON = 'Bret had gone quiet, so I tried to cheer the room up with my moves.'


class OwnReasonTests(MemoryFixture):
    setup_pose = PhysicalPlanTests.setup_pose

    def ask_why(self, start):
        self.brain.text = 'Felt like it.'
        self.session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), start, start + 1, start + 1.6),
                                  Transcript('Why did you do that?', -.01, True), self.session.revision)
        return (self.brain.snapshots[-1].context['right_now'].get('rex') or {}).get('recent_acts')

    def own_dance(self, purpose_in_call=None):
        self.setup_pose()
        value = draft()
        value['steps'] = [{**value['steps'][0], 'kind': 'pose', 'instruction': 'Do a little arm dance, silently.',
                           'purpose': REASON}]
        planner = Planner()
        planner.choose = lambda facts, cancel: deepcopy(value)
        self.session.agency_planner = planner
        self.brain.text = ToolCall('pose', 'set_robot_pose', {'poses': ['arm_dance'], 'look_after': None, 'say_before': None,
                                                              'text': None, 'purpose': purpose_in_call})
        self.session.process_opportunity(Opportunity('own', 'session', self.state.trace.clock(), None, None, (),
                                                     float('-inf'), False, 'reconsideration'), 0, lambda: True)
        return planner

    def test_his_own_dance_keeps_the_planned_reason_and_the_next_reply_sees_it(self):
        planner = self.own_dance()
        self.assertEqual(self.state.agency.record['outcomes'][0]['status'], 'completed')
        self.assertEqual(self.state.agency.record['steps'][0]['purpose'], REASON)
        acts = self.ask_why(self.clock() + 5)
        self.assertEqual(len(acts['acts']), 1)
        act = acts['acts'][0]
        self.assertEqual((act['did'], act['whose_idea'], act['why'], act['how_it_went']),
                         ('moved: arm dance', 'yours', REASON, 'done'))
        self.assertNotIn('their_words', act)
        self.assertIn('never borrow one', acts['meaning'])
        self.assertIn('purpose', plan_schema()['properties']['steps']['items']['required'])
        self.assertEqual(len(planner.requests), 1)

    def test_a_reason_the_performer_writes_replaces_the_planned_one(self):
        self.own_dance(purpose_in_call='The beat was too good to sit still for.')
        act = self.ask_why(self.clock() + 5)['acts'][0]
        self.assertEqual(act['why'], 'The beat was too good to sit still for.')

    def test_a_move_someone_asked_for_keeps_their_words_and_no_invented_reason(self):
        self.setup_pose()
        self.brain.text = ToolCall('p', 'set_robot_pose', {'poses': ['tilt_left'], 'look_after': None, 'say_before': None,
                                                           'text': 'Like this?', 'purpose': None})
        self.session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), 98., 99., 99.6),
                                  Transcript('Tilt your head.', -.01, True), self.session.revision)
        act = self.ask_why(self.clock() + 5)['acts'][0]
        self.assertEqual((act['did'], act['whose_idea'], act['their_words']),
                         ('moved: tilt left', 'in reply to what someone said', 'Tilt your head.'))
        self.assertNotIn('why', act)

    def test_nothing_is_shown_once_it_is_ten_minutes_old(self):
        self.own_dance()
        self.clock.wait(700)
        self.assertIsNone(self.ask_why(self.clock()))


class RecordTests(MemoryFixture):
    setup_pose = PhysicalPlanTests.setup_pose

    def finish(self, actions, audience, general, at, status='pulses_reached'):
        actions.begin(uuid4().hex, 'set_robot_pose', 'x', 't', audience, at, did='moved: wave', why='To say hi.',
                      own=True, general=general)
        actions.observed({'status': status})
        actions.finish(Delivery(status='completed', medium='none'), at + 1)

    def test_a_private_reason_stays_with_its_audience_and_a_general_one_goes_anywhere(self):
        actions = Actions()
        self.finish(actions, '["person:bret"]', False, 10.)
        self.assertEqual(len(actions.recent_acts('["person:bret"]', 20.)), 1)
        self.assertEqual(actions.recent_acts('["person:jeremy"]', 20.), [])
        self.finish(actions, '["person:bret"]', True, 12.)
        self.assertEqual(len(actions.recent_acts('["person:jeremy"]', 20.)), 1)

    def test_how_it_went_comes_from_the_receipts_in_words(self):
        actions = Actions()
        self.finish(actions, '[]', True, 10., status='cancelled')
        self.finish(actions, '[]', True, 12., status='rejected')
        self.assertEqual([a['how_it_went'] for a in actions.recent_acts('[]', 20.)],
                         ['stopped before it finished', "it didn't happen"])

    def test_spoken_gestures_are_the_line_s_feeling_not_acts(self):
        actions = Actions()
        actions.begin('g', 'respond_with_gesture', 'x', 't', '[]', 1., did='nodded', own=True)
        actions.finish(Delivery(status='completed', medium='audio'), 2.)
        self.assertEqual(actions.recent_acts('[]', 3.), [])

    def test_his_own_move_with_no_reason_says_so_outright(self):
        actions = Actions()
        actions.begin('t', 'drive_base', 'x', 't', '[]', 1., did='turned left 90 degrees', own=True)
        actions.observed({'status': 'completed'})
        actions.finish(Delivery(status='completed', medium='none'), 2.)
        self.assertEqual(actions.recent_acts('[]', 3.)[0]['why'], 'none in particular')

    def test_drive_and_look_acts_read_as_plain_words(self):
        self.assertEqual(act_words('drive_base', {'steps': [
            {'action': 'turn', 'direction': 'left', 'degrees': 90, 'meters': None, 'target': None, 'description': None},
            {'action': 'approach', 'direction': None, 'degrees': None, 'meters': None, 'target': 'nearest_person',
             'description': None}]}), 'turned left 90 degrees, then rolled over to nearest person')
        self.assertEqual(act_words('shift_attention', {'target': 'people'}), 'looked back at the people')

    def test_the_pose_tool_takes_a_reason_and_scripted_poses_need_none(self):
        base = {'poses': ['wave'], 'look_after': None, 'say_before': None, 'text': None}
        validate('set_robot_pose', base)
        validate('set_robot_pose', {**base, 'purpose': None})
        validate('set_robot_pose', {**base, 'purpose': 'To say hi to Max.'})
        with self.assertRaises(ValueError):
            validate('set_robot_pose', {**base, 'purpose': ' '})

    def test_a_planned_step_with_a_bad_reason_is_refused(self):
        self.setup_pose()
        value = draft()
        value['steps'][0]['purpose'] = 7
        from r3x.agency import capabilities_for
        with self.assertRaisesRegex(ValueError, 'InvalidAgencyPurpose'):
            self.state.agency.install(value, '[]', {}, capabilities_for({}), self.state.agency.revision,
                                      self.state.trace.clock())


class RefusedOwnMoveTests(MemoryFixture):
    """November 28 probe: on a look beat the performer chose set_robot_pose look_left; the state owner's
    OnlyHisOwnVisorThisBeat refusal failed the whole turn instead of letting the beat go."""
    setup_pose = PhysicalPlanTests.setup_pose

    def run_beat(self, kind, poses):
        self.setup_pose()
        value = draft()
        value['steps'] = [{**value['steps'][0], 'kind': kind, 'instruction': 'Quietly look left.',
                           'purpose': 'I want to see what is over there.'}, value['steps'][1]]
        planner = Planner()
        planner.choose = lambda facts, cancel: deepcopy(value)
        self.session.agency_planner = planner
        self.brain.text = ToolCall('pose', 'set_robot_pose', {'poses': poses, 'look_after': None, 'say_before': None,
                                                              'text': None, 'purpose': 'I want to see what is over there.'})
        return self.session.process_opportunity(Opportunity('own', 'session', self.state.trace.clock(), None, None, (),
                                                            float('-inf'), False, 'reconsideration'), 0, lambda: True)

    def test_a_refused_pose_on_his_own_beat_is_let_go_quietly_and_the_goal_goes_on(self):
        result = self.run_beat('pose', ['hand_take'])   # Holding something is only ever a person's request.
        events = [r['event'] for r in self.state.trace.rows]
        self.assertNotIn('turn_failed', events)
        self.assertEqual((result.status, result.medium, result.completed_text), ('suppressed', 'none', []))
        refused = [r for r in self.state.trace.rows if r['event'] == 'tool_refused']
        self.assertEqual(refused[-1]['reason'], 'HandStepsOnlyWhenAsked')
        record = self.state.agency.record
        self.assertEqual((record['cursor'], record['outcomes'][0]['status']), (1, 'skipped'))
        self.assertEqual(record['outcomes'][0]['revision_reason'], 'ToolRejected:HandStepsOnlyWhenAsked')
        self.assertIsNone(self.state.agency.ending_reason(self.state.trace.clock()))   # The goal goes on.
        self.assertEqual(self.state.actions.recent_acts('[]', self.state.trace.clock()), [])   # Nothing was done.

    def test_a_head_pose_on_a_look_beat_is_the_probe_case(self):
        from r3x.agency import capabilities_for
        self.setup_pose()
        if 'look' not in capabilities_for({'attention_enabled': True}):
            self.skipTest('look beats unavailable')
        result = self.run_beat('look', ['look_left'])
        self.assertNotIn('turn_failed', [r['event'] for r in self.state.trace.rows])
        self.assertEqual(result.status, 'suppressed')



class ThreadTests(MemoryFixture):
    """Step 2 (owner, November 28): the reply sees what Rex is up to in his own words, how long, and what he dropped
    before it and why. Never a beat's direction: shown one on October 3, he performed it instead of answering."""
    setup_owner = test_agency_plan.PlanTests.setup_owner
    tick = test_agency_plan.PlanTests.tick

    def human(self, text):
        at = self.trace.at + 10
        self.trace.at = at
        self.session.process_turn(Capture(uuid4().hex, 'session', bytes(1024), at - 2, at - 1, at - .4),
                                  Transcript(text, -.01, True), self.session.revision)
        return self.executor.snapshots[-1].context.get('agency_plan')

    def test_a_reply_sees_what_he_is_up_to_in_his_own_words_but_never_a_beat(self):
        self.setup_owner()
        self.tick(100)
        shown = self.human('What are you up to over there?')
        self.assertEqual(shown['in_your_words'], draft()['narrative'])
        self.assertEqual(shown['since'], 'under a minute ago')
        self.assertIn('Never something to do now instead of answering them', shown['meaning'])
        text = json.dumps(shown)
        for step in draft()['steps']:
            self.assertNotIn(step['instruction'], text)
        self.assertNotIn('before_this', shown)

    def test_what_he_dropped_and_why_comes_with_the_next_goal(self):
        agency = self.state.agency
        agency.load()
        agency.install(draft(), '[]', {}, ['contribute'], agency.revision, 100)
        agency.replace('ignored')
        nxt = draft()
        nxt['subject'] = 'the plant by the window'
        agency.install(nxt, '[]', {}, ['contribute'], agency.revision, 110)
        shown = agency.summary(111)
        self.assertEqual(shown['before_this'], {'subject': 'a waltz for three-legged droids',
                                                'why_it_ended': 'nobody picked it up, so you let it go'})

    def test_a_dropped_goal_about_one_person_is_shown_only_on_their_turns(self):
        agency = self.state.agency
        agency.load()
        agency.present.saw_faces([{'track_id': 'a', 'identity': 'one', 'at': 100}], 100)
        private = draft()
        private['scope'] = 'audience'
        agency.install(private, '["person:one"]', {}, ['contribute'], agency.revision, 100, subject_person='one')
        agency.install(draft(), '[]', {}, ['contribute'], agency.revision, 102)   # Replaces it.
        self.assertEqual(agency.summary(103, audience_person='one', recognized=['one'])['before_this']['why_it_ended'],
                         'you moved on to something new')
        self.assertNotIn('before_this', agency.summary(103, audience_person=None, recognized=[None]))
        self.assertNotIn('before_this', agency.summary(103, audience_person='two', recognized=['two']))

    def test_a_restart_and_a_stand_in_beat_say_nothing_he_chose(self):
        agency = self.state.agency
        agency.load()
        agency.install(draft(), '[]', {}, ['contribute'], agency.revision, 100)
        agency.replace('new_session')
        agency.install_recovery_step('[]', agency.revision, 110, ['contribute'])
        shown = agency.summary(111)
        self.assertNotIn('in_your_words', shown)
        self.assertNotIn('before_this', shown)


class OneActTests(MemoryFixture):
    """Step 3 (owner, November 28): one act of several parts. A trip may begin and end with moves of the head, arms
    and visor, through the one servo owner; the arms never move while the wheels turn (October 24 ruling)."""
    from tests import test_drive_session as _drive
    setup_drive = _drive.DriveSessionTests.setup_drive
    turn = _drive.DriveSessionTests.turn

    def setup_both(self, call, robot=True):
        from r3x.robot_servos import RobotServos
        from tests.test_servos import Clock as ServoClock, PulsePort
        self.setup_drive(call)
        if robot:
            servo_clock, self.port = ServoClock(), PulsePort()
            self.robot = RobotServos('fake', open_port=lambda: self.port, clock=servo_clock, wait=servo_clock.wait)
            self.robot.owner.wait = servo_clock.wait
            self.robot.start()
            self.robot.open_eyes()
            self.addCleanup(self.robot.close)
            self.output.robot = self.robot
            self.drive.servos = self.robot

    def order(self):
        return [(r['event'], r.get('pose'), r.get('with_trip'), r.get('status')) for r in self.state.trace.rows
                if r['event'] in {'robot_pose_result', 'drive_receipt'}]

    def call(self, before=None, after=None, meters=.5, text='On my way.'):
        from tests.test_drive_session import drive_call, step
        call = drive_call(step('move', meters=meters), text=text)
        call.arguments.update(poses_before=before, poses_after=after)
        return call

    def test_a_nod_as_he_sets_off_and_a_wave_on_arrival_come_in_order_around_the_trip(self):
        self.setup_both(self.call(before=['nod'], after=['wave']))
        delivery = self.turn('Come over here and say hi.')
        self.assertEqual(delivery.status, 'completed')
        self.assertEqual(self.order(), [('robot_pose_result', 'nod', 'before', 'pulses_reached'),
                                        ('drive_receipt', None, None, 'completed'),
                                        ('robot_pose_result', 'wave', 'after', 'pulses_reached')])
        notes = [m['content'] for m in self.session.history.messages() if m.get('role') == 'developer']
        self.assertTrue(any('"with_trip": "after"' in n and '"pose": "wave"' in n for n in notes))
        acts = self.state.actions.recent_acts('[]', self.state.trace.clock())
        self.assertEqual(acts[-1]['did'], 'moved: nod, then rolled forward 0.5 m, then moved: wave')

    def test_no_moves_on_arrival_when_the_trip_stopped_short(self):
        self.setup_both(self.call(after=['wave'], meters=1.))
        self.fake.block_after = .2   # Something in the way after a few inches.
        self.turn('Come over here.')
        receipt = next(r for r in self.state.trace.rows if r['event'] == 'drive_receipt')
        self.assertEqual(receipt['status'], 'partial')
        self.assertFalse(any(r.get('with_trip') for r in self.state.trace.rows if r['event'] == 'robot_pose_result'))

    def test_without_servos_a_trip_with_moves_is_refused_before_anything_moves(self):
        self.setup_both(self.call(after=['wave']), robot=False)
        self.turn('Come over here and wave.')
        rejected = [r for r in self.state.trace.rows if r['event'] == 'drive_rejected']
        self.assertEqual(rejected[0]['reason'], 'RobotPoseUnavailable')
        self.assertFalse(any(r['event'] == 'drive_receipt' for r in self.state.trace.rows))

    def test_a_hand_step_a_dance_or_the_visor_over_his_eyes_is_not_offered_in_a_trip(self):
        from tests.test_drive_session import drive_call, step
        args = drive_call(step('move', meters=.5)).arguments
        validate('drive_base', {**args, 'poses_before': ['wave'], 'poses_after': ['throttle_offer', 'tilt_left']})
        validate('drive_base', args)   # Older callers send neither.
        for bad in (['hand_take'], ['dance'], ['visor_down'], ['glass_up'], ['wave'] * 5):
            with self.assertRaises(ValueError, msg=bad):
                validate('drive_base', {**args, 'poses_after': bad})
