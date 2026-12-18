"""Completed exchanges, body language and a thought aloud. No live I/O."""
from types import SimpleNamespace

from r3x.contracts import ToolCall
from r3x.scene import SceneImage
from r3x.semantics import grounded_tools
from tests import test_agency_plan as plans, test_claude_replies as wire
from tests.test_curiosity import CuriosityFixture, say
from tests.test_memory_core import MemoryFixture
from tests.test_proactive import face


def reply(text, feeling):
    call = say(text)
    call.arguments['feeling_after'] = feeling
    return call


class Feelings(CuriosityFixture):
    def test_his_feeling_reaches_the_next_decision_and_settles_on_serious_news(self):
        self.start(reply('First light! I want to see that.', 'excited'),
                   reply('I am here with you.', 'settled'), say('Of course.'))
        self.hear('The telescope is finally working.')
        self.hear('I got some really sad news today.')
        picture = self.brain.snapshots[1].context['right_now']
        self.assertEqual(picture['rex']['mood']['feeling'], 'excited')
        self.assertIsNone(self.state.mood.posture())
        self.hear('Can we talk?')
        self.assertNotIn('mood', self.brain.snapshots[-1].context['right_now'].get('rex', {}))
        self.assertEqual(len(self.brain.snapshots), 3)

    def test_softens_by_exchange_and_a_new_session_starts_fresh(self):
        self.start(reply('I love our little traditions.', 'affectionate'), say('Sure.'))
        self.hear('Our annual ritual.')
        strength = self.state.mood.posture().strength
        self.trace.at += 900
        self.assertEqual(self.state.mood.posture().strength, strength)
        self.hear('Pass the time with me.')
        self.assertLess(self.state.mood.posture().strength, strength)
        self.start()
        self.assertIsNone(self.state.mood.describe())

    def test_a_cut_off_line_text_simulation_or_wrong_line_cannot_change_mood(self):
        from r3x.output import Delivery
        call = reply('What a shame.', 'disappointed')
        for i, change in enumerate(({'status': 'interrupted'}, {'medium': 'text'}, {'underruns': 1},
                                    {'completed_text': ['Something else.']})):
            data = {'status': 'completed', 'completed_at': 1., 'completed_text': ['What a shame.'], **change}
            self.state.mood.answered(str(i), Delivery(**data), [call])
            self.assertIsNone(self.state.mood.describe())
        self.state.mood.answered('heard', Delivery(status='completed', completed_at=2.,
                                completed_text=['What a shame.']), [call])
        self.assertEqual(self.state.mood.describe()['feeling'], 'disappointed')

    def test_rejected_proposal_cannot_create_a_feeling(self):
        self.start(reply('Nice.', 'not_a_mood'))
        self.hear('How was that?')
        self.assertIsNone(self.state.mood.describe())


class WalkAway(MemoryFixture):
    setup_owner = plans.PlanTests.setup_owner
    tick = plans.PlanTests.tick

    def setUp(self):
        super().setUp()
        self.setup_owner()
        self.sam = self.enroll(name='Sam')
        self.present = self.state.present
        self.session.last_trusted_speech_at = 90
        self.state.agency.human_spoke(self.sam, 90)
        seen = face(91, self.sam, 'a')
        self.present.saw_faces([seen], 91)
        self.present.camera_view([seen], 91)
        self.present.rex_said('Our secret telescope project.', 93)
        self.present.camera_view([], 94)
        self.state.scene_observer = SimpleNamespace(snapshot=lambda offered:
            ('scene', (SceneImage('fresh', self.trace.at, 'data:image/png;base64,synthetic'),)))
        self.line = 'All this glorious legroom. No legs.'
        self.executor.choose = lambda s, c: iter([reply(self.line, 'lonely')])

    def test_one_impersonal_line_then_back_to_his_plan(self):
        result = self.tick(100)
        self.assertEqual(result.completed_text, [self.line], self.trace.rows[-10:])
        beat = self.executor.snapshots[-1]
        self.assertTrue(beat.context['self_talk'])
        self.assertFalse(beat.messages)
        self.assertNotIn('Sam', str(beat.context))
        self.assertEqual(len(beat.images), 1)
        self.assertEqual({t['name'] for t in grounded_tools(beat.context)}, {'remain_silent', 'respond_with_intent'})
        for brain in (wire.OpenAIBrain('k'), wire.ClaudeBrain('k')):
            body = wire.PromptCopyTests().payload(brain, beat.context)
            self.assertIn('think aloud', body)
            self.assertNotIn('Our secret telescope project', body)
        self.assertEqual(self.state.mood.describe()['feeling'], 'lonely')
        self.assertEqual(self.present.unanswered, 0)
        last = self.present.describe(101)['conversation']['rex_last_line']
        self.assertIn('no answer expected', last['what_became_of_it'])
        self.assertEqual(self.state.initiative.outcomes[-1]['response'], 'not_applicable')
        self.assertFalse(self.store.rows('SELECT * FROM conversation_exchanges'))
        self.present.camera_view([face(103, self.sam, 'b')], 103)
        self.present.camera_view([], 104)
        self.executor.choose = lambda s, c: iter([ToolCall('s', 'remain_silent', {'reason': 'no_response_needed'})])
        self.tick(115)
        self.assertEqual(len(self.executor.snapshots), 2)
        self.assertNotIn('self_talk', self.executor.snapshots[-1].context)

    def test_a_queued_topic_cannot_take_the_walk_away_or_return(self):
        agency = self.state.agency
        agency.install(plans.draft(), '[]', {}, ['contribute'], agency.revision, 94)
        self.assertTrue(agency.insert_beat('Ask about the telescope.', 95))
        self.tick(100)
        self.assertTrue(self.executor.snapshots[-1].context.get('self_talk'))
        self.show(self.sam, 120)
        self.executor.choose = lambda s, c: iter([reply('Where did you sneak off to?', 'happy')])
        self.tick(120)
        self.assertTrue(self.executor.snapshots[-1].context.get('welcome_back'))
        self.assertEqual(agency.record['cursor'], 0)
        self.assertTrue(agency.record['steps'][0]['inserted'])

    def test_a_new_exchange_renews_the_opportunity_without_planning(self):
        self.state.mood.laughed_together('laugh', 'laughs hard')
        self.tick(100)
        self.assertFalse(self.planner.requests)
        mood = self.executor.snapshots[0].context['right_now']['rex']['mood']
        self.assertEqual(mood['feeling'], 'happy')
        self.state.agency.human_spoke(self.sam, 110)
        self.session.last_trusted_speech_at = 110
        self.present.camera_view([face(111, self.sam, 'new')], 111)
        self.present.rex_said('Nice to have you back.', 112)
        self.present.camera_view([], 114)
        self.executor.choose = lambda s, c: iter([reply('My acoustics just improved.', 'bored')])
        self.tick(125)
        self.assertTrue(self.executor.snapshots[-1].context.get('self_talk'))
        self.assertEqual(self.state.mood.describe()['feeling'], 'bored')

    def show(self, person, at):
        seen = face(at, person, 'new')
        self.present.camera_view([seen], at)
        self.runtime.camera = SimpleNamespace(latest=lambda now: [seen])

    def test_final_words_out_of_view_and_same_visit_return_before_the_next_goal(self):
        self.present.camera_view([face(95, None)], 95)
        self.present.camera_view([], 96)
        self.state.agency.human_spoke(self.sam, 97)
        self.session.last_trusted_speech_at = 97
        self.present.rex_said('One drink coming up.', 99)
        self.present.camera_view([], 100)
        self.state.agency.due_at = 999
        self.assertEqual(self.tick(110).completed_text, [self.line])
        self.show(None, 114)
        self.assertIsNone(self.present.returning_companion(self.runtime.camera.latest(114)))
        self.show(self.sam, 128)
        question = 'Where did that little adventure take you?'
        self.executor.choose = lambda s, c: iter([reply(question, 'happy')])
        self.assertEqual(self.tick(128).completed_text, [question])
        beat = self.executor.snapshots[-1]
        self.assertTrue(beat.context['welcome_back'])
        self.assertFalse(beat.messages)
        self.assertNotIn('Sam', str(beat.context))
        self.assertFalse(self.planner.requests)
        for brain in (wire.OpenAIBrain('k'), wire.ClaudeBrain('k')):
            self.assertIn('genuinely curious', wire.PromptCopyTests().payload(brain, beat.context))
        self.show(self.sam, 140)
        self.assertIsNone(self.present.returning_companion(self.runtime.camera.latest(140)))

    def test_different_company_ends_the_return_question(self):
        self.tick(100)
        self.show('other', 105)
        self.show(self.sam, 110)
        self.assertIsNone(self.present.returning_companion(self.runtime.camera.latest(110)))

    def test_their_own_topic_comes_first(self):
        self.tick(100)
        self.show(self.sam, 110)
        self.present.heard(self.sam, 111)
        self.assertIsNone(self.present.returning_companion(self.runtime.camera.latest(111)))

    def test_return_question_is_cancelled_when_they_step_out_again(self):
        self.tick(100)
        self.show(self.sam, 120)
        def gone(snapshot, cancel):
            self.runtime.camera = None
            self.present.camera_view([], 121)
            yield reply('Where were you?', 'happy')
        self.executor.choose = gone
        self.assertFalse(self.tick(120).completed_text)
        self.assertEqual(self.state.mood.describe()['feeling'], 'lonely')

    def test_return_uses_the_freshness_of_the_actual_camera(self):
        self.tick(100)
        seen = dict(face(118, self.sam), fresh_for=3.5)
        self.present.camera_view([seen], 118)
        self.runtime.camera = SimpleNamespace(latest=lambda now: [seen])
        self.executor.choose = lambda s, c: iter([reply('Did you find adventure?', 'happy')])
        self.assertEqual(self.tick(120).completed_text, ['Did you find adventure?'])

    def test_an_ordinary_plan_still_sees_his_mood(self):
        self.state.mood.laughed_together('laugh', 'laughs hard')
        self.show(self.sam, 100)
        self.tick(100)
        self.assertEqual(self.planner.requests[0]['right_now']['rex']['mood']['feeling'], 'happy')

    def test_quiet_blocks_the_offer(self):
        self.state.initiative.quiet = True
        self.assertIsNone(self.tick(100))
        self.assertFalse(self.executor.snapshots)
        self.assertFalse(self.planner.requests)

    def test_return_before_playback_cancels_the_line(self):
        def back(snapshot, cancel):
            self.present.camera_view([face(101, self.sam, 'b')], 101)
            yield reply(self.line, 'lonely')
        self.executor.choose = back
        self.assertFalse(self.tick(100).completed_text)
        self.assertIsNone(self.state.mood.describe())

    def test_visible_quiet_listener_and_stale_image_do_not_get_self_talk(self):
        self.present.camera_view([face(99, self.sam, 'b')], 99)
        self.assertIsNone(self.present.take_solitude(100))
        self.present.camera_view([], 101)
        self.assertIsNone(self.present.take_solitude(95))
        self.assertIsNotNone(self.present.take_solitude(102))

    def test_no_question_can_replace_the_aside(self):
        self.executor.choose = lambda s, c: iter([reply('Where are you?', 'lonely')])
        self.assertFalse(self.tick(100).completed_text)
        self.assertIsNone(self.state.mood.describe())

    def test_no_action_can_replace_the_aside(self):
        self.executor.choose = lambda s, c: iter([ToolCall('x', 'shut_down', {})])
        self.assertFalse(self.tick(100).completed_text)
        self.assertFalse(self.session.closed)

    def test_the_model_can_pass(self):
        self.executor.choose = lambda s, c: iter([ToolCall('s', 'remain_silent', {'reason': 'no_response_needed'})])
        self.assertEqual(self.tick(100).status, 'suppressed')
        self.assertIsNone(self.state.mood.describe())
        self.assertIsNone(self.present.take_solitude(105))
        self.show(self.sam, 110)
        self.assertIsNone(self.present.returning_companion(self.runtime.camera.latest(110)))
