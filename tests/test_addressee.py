"""Side conversations through Session, state and output. All voices and devices are synthetic."""
from uuid import uuid4
import json

from r3x.contracts import Capture, Transcript, ToolCall, ToolText
from r3x.semantics import grounded_tools
from tests import test_memory_core as memory, test_drive_session as drive, test_claude_replies as wire
from tests.test_curiosity import CuriosityFixture, say


def silent(reason='talking_to_animal'):
    return ToolCall(uuid4().hex, 'remain_silent', {'reason': reason, 'intent_update': None,
                                                  'invitation_update': None, 'next_opportunity': None})


def names(view):
    return {d['name'] for d in grounded_tools(view)}


class AsideTests(CuriosityFixture):
    def turn(self, text, after=5., trusted=True):
        self.trace.at += after
        at = self.trace.at
        capture = Capture(uuid4().hex, 'session', bytes(96000), at-3, at, at, voiced_intervals=((0., 3.),))
        self.session.note_speech(at)
        return self.session.process_turn(capture, Transcript(text, -.01, trusted), self.session.revision,
                                         memory.observation(memory.A))

    def test_december_17_reprimand_continues_across_pauses_and_correction(self):
        # Replay timings at the human turns. An inspection and an unsolicited wink are
        # proposed anyway, like the live replies. Neither should get as far as output.
        self.start(silent(), ToolCall('look', 'inspect_visual_memory', {}), silent(),
                   ToolCall('wink', 'respond_with_gesture', {}), silent(),
                   drive.drive_call(dict(drive.step('go_to'), description='home'), text='On it.'))
        for words, gap in [('Max, come here.', 5), ('What is that?', 6.1), ('I was talking to Max.', 8.6),
                           ('That is a no-no, Max.', 20.7), ('No, no.', 8.8), ('Go home.', 8.4)]:
            reply = self.turn(words, gap)
            self.assertEqual(reply.status, 'suppressed', (words, reply.error))
            self.assertFalse(reply.completed_text)
        self.assertEqual(len(self.brain.snapshots), 6)
        self.assertNotIn('side_conversation', self.brain.snapshots[0].context)
        for s in self.brain.snapshots[1:]:
            self.assertIn('side_conversation', s.context, s.context['current_utterance'])
            self.assertEqual(s.context['side_conversation']['reason'], 'talking_to_animal')
            self.assertFalse(s.stream_tool_text)
            self.assertTrue({'remain_silent', 'respond_with_intent'} <= names(s.context))
            self.assertFalse({'drive_base', 'inspect_visual_memory', 'respond_with_gesture'} & names(s.context))
        self.assertFalse(any(r['event'] in {'playback_started', 'gesture_delivery', 'photo_inspection',
                                            'drive_result', 'drive_rejected'} for r in self.trace.rows))
        self.assertFalse(self.store.claims())

    def test_both_providers_offer_a_conversation_without_an_action_or_change_to_the_cached_tools(self):
        self.start(silent('other_addressee'), silent('other_addressee'))
        self.turn('Dad, can you help me?')
        self.turn('What is that?')
        context = self.brain.snapshots[-1].context
        for brain in (wire.OpenAIBrain('fixture'), wire.ClaudeBrain('fixture')):
            payload = json.loads(wire.PromptCopyTests().payload(brain, context))
            self.assertIn('Go home', str(payload['input']))
            self.assertEqual(payload['tool_choice']['mode'], 'required')
            self.assertTrue({'drive_base', 'inspect_visual_memory'} <= {d['name'] for d in payload['tools']})
            self.assertFalse({'drive_base', 'inspect_visual_memory'} &
                             {d['name'] for d in payload['tool_choice']['tools']})
            self.assertIn('remain_silent', {d['name'] for d in payload['tool_choice']['tools']})

    def test_direct_reply_reopens_normal_turns_without_a_name(self):
        self.start(silent('other_addressee'), say('I was halfway through the bit about the pilots.'), say('Yes.'))
        self.turn('Dad, look over here.')
        reply = self.turn('Back to your story. Where were you?')
        self.assertEqual(reply.status, 'completed', reply.error)
        self.assertIn('side_conversation', self.brain.snapshots[-1].context)
        self.turn('What made them leave?')
        self.assertNotIn('side_conversation', self.brain.snapshots[-1].context)
        self.assertTrue(self.brain.snapshots[-1].stream_tool_text)

    def test_a_mention_in_conversation_and_an_unfinished_thought_do_not_start_an_aside(self):
        self.start(say('What happened?'), silent('unfinished_thought'), say('Ouch.'))
        self.turn('I was at the park with Max today.')
        self.turn('And he ran right into')
        self.turn('my leg.')
        self.assertFalse(any(s.context.get('side_conversation') for s in self.brain.snapshots))

    def test_untrusted_noise_cannot_reset_expiry_or_invite_rex_back(self):
        self.start(silent('background_conversation'), silent('no_response_needed'), say('Hello.'))
        self.turn('How was your interview, Sam?')
        self.turn('Rex!', 12, trusted=False)
        self.turn('Do you want Rex to come too?', 5)
        self.assertFalse(self.brain.snapshots[-1].context['side_conversation']['called_rex'])
        self.turn('Hello.', 9)
        self.assertNotIn('side_conversation', self.brain.snapshots[-1].context)
        self.assertEqual(len(self.brain.snapshots), 3)

    def test_a_rejected_silence_cannot_change_the_floor(self):
        self.begin('Sam, come here.')
        self.assertEqual(self.call('remain_silent', {'reason':'other_addressee'},
                                   revision=self.store.revision+1).outcome, 'rejected')
        self.begin('What is that?')
        self.assertNotIn('side_conversation', self.state.context())

    def test_a_correction_takes_effect_even_when_it_was_his_first_clue(self):
        self.start(say('Which way?'), silent('other_addressee'), silent('other_addressee'))
        self.turn('Come this way.')
        self.turn('I was talking to my dad.')
        self.session.history.clear()   # A camera result can evict the original exchange.
        self.turn('Over here.', 21)
        self.assertEqual(self.brain.snapshots[-1].context['side_conversation']['reason'], 'other_addressee')

    def test_resolving_the_human_exchange_releases_only_its_own_hold(self):
        self.begin('Dad, do you know what time it is?')
        self.call('remain_silent', {'reason': 'other_addressee'})
        ref = self.state.initiative.feedback[-1]['id']
        self.begin('It is six oclock.', memory.B)
        result = self.call('conversation_feedback', {'action': 'floor_resolved', 'topic': None,
            'reference_id': ref, 'text': None, 'source_turn_id': self.state.current[0]})
        self.assertEqual(result.outcome, 'ok', result.reason)
        self.begin('How are you?')
        self.assertNotIn('side_conversation', self.state.context())

    def test_claude_offering_a_motor_action_anyway_does_not_retry_or_stream_its_words(self):
        self.start(silent())
        self.turn('Max, come here.')
        made = wire.brain(wire.stream(('tool', 'call', 'drive_base', ['{"say_before":"Right away."}']), stop='tool_use'))
        self.session.brain = made
        reply = self.turn('Go home.')
        self.assertEqual(reply.status, 'suppressed', reply.error)
        self.assertFalse(reply.completed_text)
        self.assertEqual(len(made.client.calls), 1)
        self.assertFalse(any(r['event'] in {'drive_rejected', 'drive_result', 'playback_started'}
                             for r in self.trace.rows))

    def test_openai_cannot_start_a_second_inspection_during_an_address_correction(self):
        from tests.test_adapters import Client, Response
        self.start(silent())
        self.turn('Max, come here.')
        made = wire.OpenAIBrain('fixture')
        made.client = Client(Response([{'type':'response.output_item.done',
            'item': {'type': 'function_call', 'call_id': 'check', 'name': 'inspect_visual_memory',
                     'arguments': json.dumps({'say_first': 'Checking now.'})}}, {'type':'response.completed'}]))
        self.session.brain = made
        reply = self.turn('I was talking to Max.')
        self.assertEqual(reply.status, 'suppressed', reply.error)
        self.assertFalse(reply.completed_text)
        self.assertEqual(len(made.client.calls), 1)
        self.assertFalse(any(r['event'] in {'photo_inspection', 'playback_started'} for r in self.trace.rows))
        self.session.brain = self.brain
        self.brain.lines.append(silent())
        self.turn('That is a no-no, Max.', after=21)
        self.assertIn('side_conversation', self.brain.snapshots[-1].context)

    def test_noise_cannot_start_an_aside_and_a_restart_retains_no_aside(self):
        self.begin('Max, sit.', trusted=False)
        self.call('remain_silent', {'reason': 'talking_to_animal'})
        self.begin('What is that?')
        self.assertNotIn('side_conversation', self.state.context())
        self.call('remain_silent', {'reason': 'talking_to_animal'})
        restarted = memory.CoreState(self.store, memory.SpeakerTracker(memory.NS), self.trace)
        self.assertIsNone(restarted.aside)
        self.assertEqual(self.store.people(), [])

    def test_uninvited_commentary_cannot_leak_as_raw_speech(self):
        self.start(silent('device_speech'), 'The next left looks good.', silent('device_speech'))
        self.turn('Continue on Main Street.')
        reply = self.turn('Turn left in 800 feet.')
        self.assertEqual(reply.status, 'suppressed')
        self.assertFalse(reply.completed_text)
        self.turn('You have arrived.')
        self.assertEqual(self.brain.snapshots[-1].context['side_conversation']['reason'], 'device_speech')


class MovementTests(memory.MemoryFixture):
    setup_drive = drive.DriveSessionTests.setup_drive
    turn = drive.DriveSessionTests.turn
    rows = drive.DriveSessionTests.rows

    def test_even_a_ready_base_and_streamed_words_wait_for_a_direct_command(self):
        self.setup_drive(silent(), inspection=True)
        self.turn('Max, come here.')
        move = drive.drive_call(drive.step('turn', degrees=-17.), text='Turning.')
        def choose(snapshot, cancel):
            self.brain.snapshots.append(snapshot)
            yield ToolText('drive', 'drive_base', 'Turning.', True)
            yield move
        self.brain.reply = choose
        for words in ('Go home.', 'Will you tell Rex to turn?', 'Rex was turning.', 'Turn right.'):
            receipt = self.turn(words)
            self.assertEqual(receipt.status, 'suppressed', (words, receipt.error))
            self.assertFalse(receipt.completed_text)
            self.assertFalse({'drive_base', 'inspect_view'} & names(self.brain.snapshots[-1].context))
        self.assertFalse(self.rows('drive_result') or self.rows('drive_rejected') or self.rows('playback_started'))
        reply = self.turn('Hey Rex, turn right a touch.')
        self.assertEqual(reply.completed_text, ['Turning.'])
        self.assertIn('drive_base', names(self.brain.snapshots[-1].context))
        self.assertEqual(len(self.rows('drive_result')), 1)
        self.assertEqual(self.rows('drive_result')[0]['status'], 'completed')
        self.assertIsNone(self.state.aside)
        self.assertEqual(len(self.brain.snapshots), 6)
