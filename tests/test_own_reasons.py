"""Owner, November 28 (docs/OWN_THREAD_PROPOSAL.md, step 1): asked why he danced, Rex had no reason to give.

What he did with his wheels, head and arms is kept with his reason and how it went, and the next reply sees it
in right_now.rex.recent_acts. Fake serial, fake clock and scripted model calls only: whether the reply model
answers "why?" well from it is a paid probe's job."""
from copy import deepcopy
from uuid import uuid4

from r3x.actions import Actions, act_words
from r3x.agency import plan_schema
from r3x.contracts import Capture, ToolCall, Transcript
from r3x.output import Delivery
from r3x.proactive import Opportunity
from r3x.semantics import validate
from tests.test_agency_companion import PhysicalPlanTests
from tests.test_memory_core import MemoryFixture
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
        self.assertIn('never invent one', acts['meaning'])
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

