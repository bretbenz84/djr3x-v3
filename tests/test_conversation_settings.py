"""Owner, December 5 (run 93469838): "Can you speak less for a while?" could only switch Rex quiet, and
he said nothing of his own for five minutes. conversation_settings sets how much he talks and fidgets
on his own. Synthetic data, scripted providers and fake clocks through the production owners; no
hardware, network or models."""
import random
import unittest
from uuid import uuid4

from r3x.contracts import ToolCall
from r3x.idle_motion import PACE_STRETCH, PART_SECONDS, IdleMotion
from r3x.proactive import Arrivals, Initiative
from r3x.semantics import grounded_tools
from r3x.servos import ServoOwner
from tests import test_memory_core as memory_tests
from tests import test_october22_repairs as october22, test_proactive_core as core
from tests.test_proactive import face
from tests.test_servos import Clock, PulsePort
from tests.test_voice_core import Brain

plan_of = october22.plan_of


def settings(talk=None, every=None, motion=None, minutes=None):
    """A model that changes the setting, then says one line about it."""
    def choose(snapshot, cancel):
        if snapshot.context.get('initiative_changed'):
            yield 'Fine, I will ration myself.'
        else:
            yield ToolCall(uuid4().hex, 'conversation_settings', {
                'talk': talk, 'every_minutes': every, 'idle_motion': motion, 'for_minutes': minutes,
                'source_turn_id': snapshot.context['source_turn_id']})
    return choose


class TalkLessTests(memory_tests.MemoryFixture):
    setup_owner, tick, say = october22.PacingTests.setup_owner, october22.PacingTests.tick, october22.PacingTests.say

    def notes(self):
        return [m['content'] for s in self.executor.snapshots for m in s.messages if m.get('role') == 'developer']

    def last_line(self):
        return self.state.present.last_rex['at']

    def test_speak_less_spaces_his_own_lines_but_never_stops_them(self):
        self.setup_owner()
        self.planner.choose = lambda facts, cancel: plan_of(6)
        self.assertEqual(self.tick(100).status, 'completed')             # His own lines come every few seconds...
        result = self.say('Can you speak less for a while?', settings(talk='less'))
        self.assertEqual(result.completed_text, ['Fine, I will ration myself.'])   # The change is heard.
        self.assertEqual((self.state.initiative.talk, self.state.initiative.quiet), ('less', False))
        self.assertIn('once every 3 minutes', self.notes()[-1])
        spoken = self.last_line()
        requests = len(self.planner.requests)
        for later in (20, 60, 120, 175):
            self.assertIsNone(self.tick(spoken + later))                  # ...now none inside three minutes,
        self.assertIn('talk_spacing', [r['reason'] for r in self.trace.rows if r['event'] == 'initiative_gate'])
        self.assertEqual(len(self.planner.requests), requests)            # and no goal is planned meanwhile.
        self.assertEqual(self.tick(spoken + 181).status, 'completed')     # Then one comes: less, not silence.
        self.assertIsNone(self.tick(self.last_line() + 60))

    def test_the_line_after_a_change_is_plain_words_unless_it_released_him(self):
        # Paid probes, December 5: offered tools there, the line came through conversation_feedback ("conversation_settings"
        # once), an accent, an empty joint move, or hold_arms, freezing arms that were only asked to fidget less.
        self.setup_owner()
        self.tick(100)
        self.say('Quit fidgeting and talk less.', settings(talk='less', motion='calm'))
        after = self.executor.snapshots[-1].context
        self.assertEqual(after['initiative_changed'], 'changed')
        self.assertEqual(grounded_tools(after), [])
        self.say('Stop starting conversations.', settings(talk='quiet'))
        self.say('You can talk again, and tell me a joke.', settings(talk='normal'))
        released = self.executor.snapshots[-1].context
        self.assertEqual(released['initiative_changed'], 'released')    # October 22: the rest still gets its tool.
        offered = {d['name'] for d in grounded_tools(released)}
        self.assertIn('respond_with_intent', offered)
        self.assertFalse(offered & {'conversation_settings', 'remain_silent', 'conversation_feedback'})

    def test_a_person_is_answered_at_once_while_he_talks_less(self):
        self.setup_owner()
        self.tick(100)
        self.say('Talk less, please.', settings(talk='less'))
        before = len(self.executor.snapshots)
        result = self.say('Rex, what is the telescope for?')
        self.assertEqual(result.status, 'completed')                      # Replies are never spaced.
        self.assertEqual(len(self.executor.snapshots), before + 1)

    def test_a_number_sets_the_spacing_and_a_time_limit_ends_it(self):
        self.setup_owner()
        self.tick(100)
        self.say('Only chime in every five minutes for the next ten minutes.', settings(every=5, minutes=10))
        initiative = self.state.initiative
        self.assertEqual((initiative.talk, initiative.talk_every), ('less', 300.))   # A number alone means less.
        participation = initiative.context(self.trace.at)
        self.assertEqual((participation['own_line_every_minutes'], participation['talk_minutes_left']), (5, 10))
        self.assertIn('for about 10 minutes', self.notes()[-1])
        spoken = self.last_line()
        self.assertIsNone(self.tick(spoken + 240))
        self.tick(spoken + 601)                                            # Ten minutes on: back to normal.
        self.assertEqual(initiative.talk, 'normal')
        self.assertIn('talk', [r['dial'] for r in self.trace.rows if r['event'] == 'conversation_settings_ended'])

    def test_quiet_is_one_level_of_the_same_tool_and_normal_releases_it(self):
        self.setup_owner()
        self.planner.choose = lambda facts, cancel: plan_of(4)
        self.tick(100)
        self.say('Stop starting conversations.', settings(talk='quiet'))
        self.assertTrue(self.state.initiative.quiet)
        self.assertIn('switched yourself to quiet', self.notes()[-1])
        self.assertIsNone(self.tick(self.trace.at + 400))                 # Nothing of his own, however long.
        self.say('You can talk again.', settings(talk='normal'))
        self.assertEqual((self.state.initiative.talk, self.state.initiative.quiet), ('normal', False))
        self.assertIn('chime in again', self.notes()[-1])

    def test_be_quiet_still_switches_him_quiet_without_the_model(self):
        self.setup_owner()
        self.state.initiative.talk = 'less'
        self.session.cancel('explicit_stop', quiet=True)
        self.assertEqual(self.state.initiative.talk, 'quiet')

    def test_a_change_with_nothing_set_or_a_number_on_quiet_is_refused(self):
        self.setup_owner()
        self.tick(100)
        self.say('Hmm.', settings())
        self.assertEqual(self.state.initiative.talk, 'normal')
        self.assertIn('NoConversationSettingChanged', self.notes()[-1])
        self.say('Be quiet, every five minutes.', settings(talk='quiet', every=5))
        self.assertEqual(self.state.initiative.talk, 'normal')
        self.assertIn('EveryMinutesNeedsLessOrRare', self.notes()[-1])

    def test_the_tool_is_a_persons_and_never_offered_on_his_own_beats(self):
        self.setup_owner()
        self.tick(100)
        beat = self.executor.snapshots[-1].context
        self.assertNotIn('conversation_settings', {d['name'] for d in grounded_tools(beat)})
        self.say('Hello.')
        self.assertIn('conversation_settings', {d['name'] for d in grounded_tools(self.executor.snapshots[-1].context)})


class GreetingWhileTalkingLessTests(memory_tests.MemoryFixture):
    setup_core, visible = core.InitiativeCoreTests.setup_core, core.InitiativeCoreTests.visible

    def test_a_newcomer_is_still_greeted_but_a_lull_waits(self):
        self.setup_core()
        self.state.initiative.settings({'talk': 'less', 'source_turn_id': None}, 0.)
        self.state.present.rex_said('Something I said.', 100.)
        self.visible(108)
        self.runtime.proactive_tick()
        self.assertEqual(self.brain.calls, 0)                              # A lull of his own waits...
        self.runtime.arrivals = Arrivals()
        for at in (104, 105, 106, 107, 108):
            self.runtime.arrivals.observe([face(at, track='newcomer')], at)
        greeted = Brain('Hello there.')
        self.session.brain = greeted
        self.runtime.proactive_tick()
        self.assertEqual(greeted.calls, 1)                                 # ...a newcomer is greeted.
        self.assertEqual(greeted.snapshots[-1].context['trigger'], 'visual_arrival')


class PolicyTests(unittest.TestCase):
    def test_levels_expire_on_their_own_and_a_restart_starts_normal(self):
        policy = Initiative()
        self.assertEqual((policy.talk, policy.motion), ('normal', 'normal'))
        policy.settings({'talk': 'silent', 'idle_motion': 'calm', 'for_seconds': 600., 'source_turn_id': 't'}, 0.)
        self.assertTrue(policy.silent and policy.quiet)
        self.assertEqual(policy.motion_level(599.), 'calm')
        self.assertEqual(policy.motion_level(600.), 'normal')
        self.assertEqual(policy.expire(600.), ['talk', 'idle_motion'])
        self.assertFalse(policy.quiet)
        self.assertEqual(Initiative().talk, 'normal')

    def test_spacing_counts_from_his_last_heard_line(self):
        policy = Initiative()
        self.assertEqual(policy.spacing_left(100., 90.), 0.)
        policy.settings({'talk': 'rare', 'source_turn_id': 't'}, 0.)
        self.assertEqual(policy.spacing_left(100., 90.), 590.)
        self.assertEqual(policy.spacing_left(100., None), 0.)              # Nothing said yet: nothing to space.
        policy.quiet = True
        self.assertEqual(policy.spacing_left(100., 90.), 0.)               # Quiet is its own gate.


class IdlePaceTests(unittest.TestCase):
    def setUp(self):
        self.port, self.clock = PulsePort(), Clock()
        self.owner = ServoOwner(lambda: self.port, medium='simulation', clock=self.clock,
                                wait=self.clock.wait, rng=random.Random(12))
        self.owner.start()
        self.addCleanup(self.owner.close)
        self.idle = IdleMotion(self.owner, rng=random.Random(1))
        self.addCleanup(self.idle.close)

    def phrase(self, pace):
        self.idle.pace = lambda: pace
        now = self.clock()
        for part in PART_SECONDS:
            self.idle._due[part] = now
        self.idle._spoke_at = float('-inf')
        phrase = self.idle._compose(now, False)
        return phrase, {part: self.idle._due[part] - now for part, _ in phrase.parts}

    def test_calm_waits_longer_between_idle_moves(self):
        _, normal = self.phrase('normal')
        _, calm = self.phrase('calm')
        for part in set(normal) & set(calm) - {'head', 'poker'}:
            self.assertGreaterEqual(calm[part], PART_SECONDS[part][0] * PACE_STRETCH['calm'])
            self.assertLessEqual(normal[part], PART_SECONDS[part][1])

    def test_still_moves_no_arm_or_visor(self):
        for _ in range(5):
            phrase, _ = self.phrase('still')
            self.assertEqual([part for part, _ in phrase.parts], ['head'])

    def test_a_broken_pace_reader_is_normal(self):
        def broken():
            raise RuntimeError('state unavailable')
        self.idle.pace = broken
        self.assertEqual(self.idle._pace(), 'normal')


if __name__ == '__main__':
    unittest.main()
