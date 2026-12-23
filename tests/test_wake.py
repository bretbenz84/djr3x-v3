"""Beats wake on conditions Rex chose, watched by the picture of the present; synthetic only."""
from types import SimpleNamespace

from r3x.agency import GIVE_UP_SECONDS
from r3x.contracts import ToolCall
from r3x.output import OutputOwner
from r3x.runtime import VoiceRuntime
from r3x.scenario import SyntheticTTS
from r3x.semantics import grounded_tools
from r3x.session import Session
from tests import test_memory_core as memory_tests
from tests import test_turn_taking as timing_tests
from tests.test_agency_plan import Executor, Planner, draft


def beat(instruction, when, seconds, follows=False):
    return {'kind': 'contribute', 'instruction': instruction, 'evidence_ids': [],
            'wake': {'when': when, 'seconds': seconds}, 'follows_previous': follows}


class WakeTests(memory_tests.MemoryFixture):
    def setup_owner(self, steps):
        self.trace = self.state.trace
        self.executor = Executor(); self.planner = Planner()
        self.planner.choose = lambda facts, cancel: {**draft(), 'steps': steps}
        self.session = Session('session', self.executor, OutputOwner(SyntheticTTS(),
            timing_tests.ClockSink(self.trace), self.trace), self.trace, self.state)
        self.session.agency_planner = self.planner
        self.runtime = VoiceRuntime(SimpleNamespace(), SimpleNamespace(), None, self.session, self.trace)
        self.runtime.started_at = 0
        self.reply_from_someone(90)   # Someone is around and just spoke.

    def tick(self, at):
        self.trace.at = at; self.runtime.audio_seen_at = at
        return self.runtime.proactive_tick()

    def instructions(self):
        return [s.context['agency_step']['instruction'] for s in self.executor.snapshots if s.context.get('agency_step')]

    def reply_from_someone(self, at):
        self.trace.at = at
        self.state.agency.human_spoke(None, at)
        self.session.last_trusted_speech_at = at

    def test_a_held_idea_waits_for_its_moment_and_holds_back_nothing_else(self):
        self.setup_owner([beat('Bring up camping.', 'quiet', 5)])
        self.tick(92)                                    # Planned; then people talk before it runs.
        self.assertEqual(self.executor.snapshots, [])
        self.reply_from_someone(120)
        def waits(snapshot, cancel):
            self.assertIn('wait_for', {d['name'] for d in grounded_tools(snapshot.context)})
            yield ToolCall('w', 'wait_for', {'when': 'answered', 'seconds': 5, 'reason': 'They are mid-story.'})
        self.executor.choose = waits
        self.tick(160)
        agency = self.state.agency
        self.assertEqual(agency.record['cursor'], 0)                       # Not used up, not spoken.
        self.assertEqual([r['wake'] for r in self.trace.rows if r['event'] == 'agency_beat_deferred'],
                         [{'when': 'answered', 'seconds': 5}])
        self.executor.choose = None
        # December 23: in simulated quiet visits a beat like this held everything behind it for four minutes.
        self.assertFalse(agency.idea_waiting(171))
        self.assertIsNone(agency.pressing(171, 80, 5))                     # The director is free to do something else.
        self.reply_from_someone(175)
        self.tick(185)
        step = self.executor.snapshots[-1].context['agency_step']
        self.assertTrue(step['deferred'])
        self.assertNotIn('wait_for', {d['name'] for d in grounded_tools(self.executor.snapshots[-1].context)})

    def test_a_held_idea_whose_moment_never_comes_is_let_go_without_a_model_call(self):
        self.setup_owner([beat('Ask about the trip.', 'quiet', 5), beat('Opine about trips.', 'quiet', 5)])
        self.tick(92)
        agency = self.state.agency
        agency.defer(agency.step(100), {'when': 'answered', 'seconds': 5}, 100)
        self.assertIsNone(agency.pressing(100 + GIVE_UP_SECONDS + 10, 200, 5))
        self.assertEqual(self.executor.snapshots, [])
        self.assertIn('moment_passed', [r['revision_reason'] for r in self.trace.rows if r['event'] == 'agency_step_finished'])
        self.assertTrue(agency.idea_waiting(400))                          # The next idea is there to be used.


class SightingTests(memory_tests.MemoryFixture):
    def test_short_occlusion_is_ignored_but_a_steady_return_can_wake(self):
        from r3x.present import Present
        present = Present()
        for at, samples in [(100, 5), (117, 5), (170, 1), (177, 5)]:
            present.saw_things([dict(label='cup', samples=samples, at=at)], at)
            self.assertEqual(bool(present.changes_since(100, at)), at == 177)
