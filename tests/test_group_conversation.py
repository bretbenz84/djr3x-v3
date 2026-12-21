"""One conversational decision per ordinary turn with synthetic voices and providers."""
import json
from uuid import uuid4

from r3x.contracts import Capture, Transcript
from r3x.group_turns import TurnQueue
from r3x.perception import PerceivedTurn
from r3x.speakers import VoicePreview
from tests import test_claude_replies as wire, test_memory_core as memory
from tests.test_addressee import silent
from tests.test_curiosity import CuriosityFixture, say


class GroupConversation(CuriosityFixture):
    def setUp(self):
        super().setUp()
        self.turns = TurnQueue(maxsize=3)

    def words(self, line, at, vector, trusted=True):
        capture = Capture(uuid4().hex, 'session', bytes(32000), at-1, at, at,
                          voiced_intervals=((0., 1.),))
        words = Transcript(line, -.01, trusted)
        return capture, words, self.session.revision, PerceivedTurn(capture, words, memory.observation(vector, 1.))

    def deliver(self, item):
        capture, words, revision, perceived = item
        return self.session.process_turn(capture, words, revision, perceived.voice, queued_turns=self.turns.snapshot)

    def test_unresolved_similar_voices_keep_both_sources(self):
        self.start(say('At noon.'))
        self.session.note_speech(200.6)
        first = self.deliver(self.words('Rex, when do we leave?', 200, memory.A))
        self.assertEqual(first.status, 'interrupted')
        self.deliver(self.words('Dad, where is my coat?', 202, (.3, .953939, 0.)))
        snapshot, = self.brain.snapshots
        self.assertEqual([m['content'] for m in snapshot.messages if m['role']=='user'],
                         ['Rex, when do we leave?', 'Dad, where is my coat?'])

    def test_similar_enrolled_voices_are_separate_in_group_context(self):
        other = (.3, .953939, 0.)
        self.enroll('Morgan')
        self.enroll('Jo', other)
        self.start(say('At noon.'), say('At the gate.'))
        self.deliver(self.words('When?', 200, memory.A))
        self.deliver(self.words('Where?', 202, other))
        first, second = self.brain.snapshots
        self.assertEqual(second.context['group_exchange']['earlier_other_voice'],
                         [{'turn_id': first.turn_id, 'seconds_ago': 2}])

    def separated_after_yield(self, enrolled):
        other = (.3, .953939, 0.)
        self.enroll('Morgan')
        if enrolled:
            self.enroll('Jo', other)
        self.start()
        self.session.note_speech(200.6)
        self.assertEqual(self.deliver(self.words('Rex, when do we leave?', 200, memory.A)).status, 'interrupted')
        self.brain.lines.append(say('At noon.'))
        result = self.deliver(self.words('My wife loves camping.', 202, other))
        snapshot, = self.brain.snapshots
        self.assertEqual([m['content'] for m in snapshot.messages if m['role']=='user'],
                         ['Rex, when do we leave?', 'My wife loves camping.'])
        self.assertEqual(snapshot.context['current_utterance'], 'My wife loves camping.')
        self.assertTrue(any('unanswered' in m.get('content', '') for m in snapshot.messages
                            if m.get('role') == 'developer'))
        self.assertEqual(result.completed_text, ['At noon.'])

    def test_different_identified_speakers_do_not_merge_after_yield(self):
        self.separated_after_yield(True)

    def test_unknown_second_voice_is_not_a_continuation_by_default(self):
        self.separated_after_yield(False)

    def test_alternating_questions_side_talk_and_rejoining_without_faces(self):
        self.start(say('At noon.'), say('Yes, bring a coat.'), silent('other_addressee'), say('At the gate.'))
        for at, voice, line, expected in [
            (99, memory.A, 'Rex, when do we leave?', 'completed'),
            (101, memory.B, 'And should I bring a coat?', 'completed'),
            (103, memory.C, 'Dad, where is the remote?', 'suppressed'),
            (106, memory.A, 'Rex, where do we meet?', 'completed')]:
            self.assertEqual(self.deliver(self.words(line, at, voice)).status, expected)
        first, second, aside, back = self.brain.snapshots
        self.assertNotIn('group_exchange', first.context)
        self.assertEqual(second.context['group_exchange']['earlier_other_voice'],
                         [{'turn_id': first.turn_id, 'seconds_ago': 2}])
        self.assertEqual(len(aside.context['group_exchange']['earlier_other_voice']), 2)
        self.assertEqual([r['turn_id'] for r in back.context['group_exchange']['earlier_other_voice']],
                         [second.turn_id, aside.turn_id])
        self.assertIn({'role': 'user', 'content': 'Dad, where is the remote?'}, back.messages)
        self.assertFalse(self.store.claims())

    def test_ready_clarification_is_context_and_later_gets_its_own_decision(self):
        self.start(say('The south gate opens at noon.'), silent('no_response_needed'))
        extra = self.words('The south gate.', 99, memory.B)
        self.turns.put_nowait(extra)
        self.deliver(self.words('Rex, when does the gate open?', 97, memory.A))
        first, = self.brain.snapshots
        self.assertEqual(first.context['current_utterance'], 'Rex, when does the gate open?')
        self.assertNotIn('The south gate.', str(first.messages))
        self.assertEqual(first.context['group_exchange']['later_other_voice'],
                         [{'seconds_later': 2, 'words': 'The south gate.'}])
        self.assertEqual(self.deliver(self.turns.get_nowait()).status, 'suppressed')
        self.assertEqual(len(self.brain.snapshots), 2)
        second = self.brain.snapshots[-1]
        self.assertTrue(second.context['reply_timing']['human_preceded_previous_reply'])
        self.assertIn('The south gate opens at noon.', str(second.messages))
        self.assertEqual(second.context['current_utterance'], 'The south gate.')
        for brain in (wire.OpenAIBrain('fixture'), wire.ClaudeBrain('fixture')):
            payload = json.loads(wire.PromptCopyTests().payload(brain, first.context))
            self.assertIn('The south gate.', str(payload['input']))
            self.assertIn('other_addressee', str(payload['input']))

    def test_stream_of_other_voices_cannot_restart_generation_or_mutate_the_request(self):
        self.start()
        requests = []
        def reply(snapshot, cancel):
            requests.append(snapshot)
            for i in range(10):
                at = 100 + i * 1.5
                vector = memory.B if i % 2 else memory.C
                preview = VoicePreview(at)
                self.session.note_speech(at, preview=preview)
                self.session.finish_preview(preview, memory.observation(vector))
                if not self.turns.full():
                    self.turns.put_nowait(self.words('Where are the plates?', at, vector))
                cancel.check()
            yield say('At noon.')
        self.brain.reply = reply
        result = self.deliver(self.words('Rex, when do we leave?', 98, memory.A))
        self.assertEqual(result.completed_text, ['At noon.'])
        self.assertEqual(len(requests), 1)
        self.assertNotIn('group_exchange', requests[0].context)
        self.assertEqual(self.turns.qsize(), 3)

    def test_one_voice_stale_and_untrusted_words_do_not_change_the_prompt(self):
        self.start(say('Yes.'), say('At noon.'))
        self.deliver(self.words('Are you ready?', 95, memory.A))
        self.turns.put_nowait(self.words('What?', 100, memory.B, trusted=False))
        self.turns.put_nowait(self.words('I forgot.', 101, memory.A))
        self.turns.put_nowait(self.words('Much later.', 110, memory.B))
        self.deliver(self.words('What time?', 99, memory.A))
        self.assertEqual(len(self.brain.snapshots), 2)
        for snapshot in self.brain.snapshots:
            self.assertNotIn('group_exchange', snapshot.context)

    def test_only_live_history_and_current_revision_count(self):
        self.start(say('At noon.'), say('At the gate.'))
        self.deliver(self.words('When?', 95, memory.A))
        self.session.history.turns[-1].private_to = 'someone'
        self.session.history.audience_changed(None)
        old = self.words('At the house?', 101, memory.C)
        self.turns.put_nowait((*old[:2], -1, old[-1]))
        self.deliver(self.words('Where?', 99, memory.B))
        self.assertNotIn('group_exchange', self.brain.snapshots[-1].context)

    def test_busy_asr_cannot_hold_the_reply_for_a_queue_snapshot(self):
        self.start(say('At noon.'))
        self.turns.put_nowait(self.words('When?', 100, memory.B))
        with self.turns.mutex:
            result = self.deliver(self.words('Rex, when do we leave?', 98, memory.A))
        self.assertEqual(result.completed_text, ['At noon.'])
        self.assertEqual(self.turns.qsize(), 1)
