"""A short reaction is a complete reply. No network, audio device or live model."""

from r3x.adapters.hosted import ElevenLabsTTS
from r3x.contracts import Capture, ToolCall, Transcript, Cancelled
from r3x.embodiment import VocalCue
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink
from r3x.semantics import grounded_tools, validate
from r3x.session import Session
from tests.test_adapters import Client, Response
from tests.test_feelings import Sway
from tests.test_memory_core import MemoryFixture
from tests.test_voice_core import Brain


class ReactionTests(MemoryFixture):
    def setUp(self):
        super().setUp()
        self.voice = ElevenLabsTTS('test-key', 'test-voice')
        self.voice.client = Client(Response(chunks=[bytes(128)]))
        self.motion = Sway()
        self.brain = Brain()
        output = OutputOwner(self.voice, SyntheticSink(), self.state.trace, speech_motion=self.motion)
        self.session = Session('session', self.brain, output, self.state.trace, self.state)
        self.addCleanup(self.session.close)

    def react(self, phrase):
        n = str(self.brain.calls)
        self.brain.text = ToolCall('react-' + n, 'react', {'phrase': phrase})
        return self.session.process_turn(Capture(n, 'session', bytes(1024), 98, 99, 99.6),
            Transcript('The dog gave me a parking ticket.', -.01, True), self.session.revision)

    def test_short_replies_are_the_only_words_sent_and_heard(self):
        phrases = ['I see', 'Indeed', 'ha ha ha ha', 'Ha!', 'Aww', 'Pooey', 'Bah-humbug', 'Totally', 'Yessir',
                   'Seriously?', 'No way!', 'Oh, please.', 'Ugh.', 'Good grief.', 'Here we go.',
                   'Heh heh.', 'Priceless.', 'Classic.', 'Oh?', 'Go on.', 'Do tell.',
                   'Bummer.', 'Oh, rats.', 'Typical.', 'Naturally.', 'Obviously.', "You're welcome.",
                   'Oooooh!', 'Yippee!', 'Fantastic!', 'Wow!', 'Oh dear.', 'Aww.', "That's rough.",
                   'Hmmmm.', 'Uh-huh.', 'Is that so?', 'Whatever.', 'Fine.', 'So be it.',
                   'Excuse me?!', 'How rude!', 'The nerve!', 'Precisely.', 'Absolutely.', 'You betcha.',
                   'Uh-oh.', 'Oh boy.', 'Yikes!', 'Oh, absolutely.']
        for phrase in phrases:
            result = self.react(phrase)
            self.assertEqual(result.status, 'completed', result.error)
            self.assertEqual(result.completed_text, [phrase])
            self.assertIsNone(result.completed_reaction)
            self.assertEqual(self.session.history[-1]['content'], phrase)
        self.assertEqual([kw['json']['text'] for _, kw in self.voice.client.calls], phrases)
        self.assertEqual(self.brain.calls, len(phrases))

    def test_wordless_reactions_play_once_without_spoken_words(self):
        sounds = ['sighs', 'snorts', 'groans', 'gasps', 'gasps dramatically']
        for sound in sounds:
            result = self.react(f'[{sound.upper()}]')
            self.assertEqual(result.status, 'completed', result.error)
            self.assertEqual(result.completed_reaction, sound)
            self.assertEqual(result.completed_text, [])
            self.assertIsNotNone(self.session.reply_focus(result.completed_at))
            self.assertNotIn('laugh alone', self.session.history[-1]['content'])
        self.assertEqual([kw['json']['text'] for _, kw in self.voice.client.calls],
                         [f'[{sound}] ...' for sound in sounds])   # Alone, the service refuses the tag.
        self.assertEqual(self.motion.quiet, [True, False, False, False, False])
        self.assertEqual(self.motion.cues, [None] * len(sounds))
        self.assertEqual(self.brain.calls, len(sounds))

    def test_laugh_alone_starts_one_motion_and_returns_the_floor(self):
        result = self.react('[laughs]')
        self.assertEqual(result.status, 'completed', result.error)
        self.assertEqual(result.completed_reaction, 'laughs')
        self.assertEqual(result.completed_text, [])
        self.assertEqual([kw['json']['text'] for _, kw in self.voice.client.calls], ['[laughs] ...'])
        self.assertEqual(self.brain.calls, 1)
        self.assertEqual(self.motion.cues, [VocalCue.LAUGH])
        self.assertEqual(self.motion.events, ['start', 'stop'])
        self.assertFalse(self.session.output.active.is_set())
        self.assertIsNotNone(self.session.reply_focus(result.completed_at))
        self.assertEqual(self.session.history[-1]['role'], 'developer')
        self.assertIn('laugh alone', self.session.history[-1]['content'])
        receipt, = [row for row in self.state.trace.rows if row['event'] == 'delivery']
        self.assertEqual((receipt['completed_text'], receipt['completed_reaction']), ('', 'laughs'))
        self.assertEqual(self.react('Ha!').completed_text, ['Ha!'])
        self.assertEqual(self.brain.calls, 2)

    def test_a_reaction_said_before_plays_from_disk_and_a_speaking_mode_says_it_live(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from r3x.startup_audio import StartupAudio
        with TemporaryDirectory() as folder:
            saved = StartupAudio(self.voice, SyntheticSink(), Path(folder).resolve())
            self.session.saved_reaction = saved.reaction
            sent = lambda: [kw['json']['text'] for _, kw in self.voice.client.calls]
            first = self.react('[sighs]')                       # Not saved yet: said live, saved behind it.
            saved._warm_thread.join(5)
            self.assertEqual(sent(), ['[sighs] ...', '[sighs] ...'])
            again = self.react('[sighs]')
            self.assertEqual(sent(), ['[sighs] ...', '[sighs] ...'])   # No request for the second sigh.
            for result in (first, again):
                self.assertEqual((result.status, result.completed_reaction), ('completed', 'sighs'))
            self.assertEqual(self.motion.cues, [None, None])
            self.voice.mode_voices = {'pride': 'pride-voice'}
            self.voice.modes = lambda: ('pride',)
            self.assertEqual(self.react('[sighs]').status, 'completed')
            self.assertEqual(len(sent()), 3)                     # Another voice is on: not his saved sigh.
            saved.stop()

    def test_every_reviewed_laugh_is_a_single_sound_with_no_synthesis(self):
        import wave
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from r3x.laughs import LaughLibrary, LAUGHS, REVIEWED
        from r3x.startup_audio import StartupAudio
        from r3x.output import speech_text
        # Owner, December 23: no whispering, even if a model writes the tag.
        self.assertEqual(speech_text('[whispers] I do like that telescope.'), 'I do like that telescope.')
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            audio = StartupAudio(self.voice, SyntheticSink(), root)
            library = audio.laughs = LaughLibrary(root, root)
            self.session.saved_reaction = audio.reaction
            self.session.reviewed_laughs = audio.reviewed_laughs
            choices = {f'{i:02}': tag for i, tag in enumerate(LAUGHS)}
            takes = {n: bytes([int(n)])*128 for n in choices}
            for n, pcm in takes.items():
                with wave.open(str(root / (n+'.wav')), 'wb') as clip:
                    clip.setparams((1, 2, 22050, 0, 'NONE', 'NONE'))
                    clip.writeframes(pcm)
            self.assertFalse(self.react('[laughs diabolically]').has_reply)
            library.save(choices, takes)
            self.assertEqual(set(audio.reviewed_laughs()), set(REVIEWED))
            for n, tag in choices.items():
                with self.subTest(tag=tag):
                    line = f'[{tag}]'
                    if tag in REVIEWED:
                        self.assertEqual(speech_text(line+' Hi.'), 'Hi.')
                    self.assertEqual(audio.reaction(line), takes[n])
                    result = self.react(line)
                    self.assertEqual((result.status, result.completed_text, result.completed_reaction),
                                     ('completed', [], tag))
                    self.assertEqual(self.motion.cues[-1], VocalCue(tag))
            self.assertEqual(len(self.motion.cues), 16)
            self.assertFalse(self.voice.client.calls)
            self.voice.borrowed = lambda: 'borrowed'
            self.assertFalse(audio.reviewed_laughs())
            self.assertIsNone(audio.reaction('[laughs diabolically]'))
            for _ in range(2):
                self.assertEqual(self.react('[chuckles]').status, 'completed')
            self.assertEqual(len({kw['json']['seed'] for _, kw in self.voice.client.calls}), 2)
            self.voice.borrowed = lambda: None
            library.save({}, takes)
            self.assertFalse(audio.reviewed_laughs())
            self.assertFalse(self.react('[laughs diabolically]').has_reply)

    def test_shipped_laughs_and_saved_reassignments_rotate_across_restarts(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from r3x.laughs import LaughLibrary
        from r3x.startup_audio import StartupAudio
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            library = LaughLibrary(root)
            takes = library.recordings('laughs hard')
            self.assertGreaterEqual(len(takes), 2)
            self.assertEqual(set(takes), set(library.groups()['laughs hard']))
            for tag in library.groups():
                self.assertEqual(set(library.recordings(tag)), set(library.groups()[tag]))
            chosen = list(takes)[:2]
            library.save({n: 'laughs knowingly' for n in chosen}, takes)
            def play():
                return StartupAudio(self.voice, SyntheticSink(), root).reaction('[laughs knowingly]')
            played = [play() for _ in range(6)]
            self.assertEqual(set(played), {takes[n] for n in chosen})
            self.assertTrue(all(a != b for a,b in zip(played, played[1:])))
            self.assertFalse(self.voice.client.calls)
            with self.assertRaises(ValueError):
                library.save({chosen[0]: 'giggles'}, {chosen[0]: b'changed'})
            self.assertEqual(set(library.recordings('laughs knowingly')), set(chosen))

    def test_replay_can_find_the_listener_again_after_a_wordless_laugh(self):
        from r3x.body_replay import Replay
        from tests.test_body_replay import frame, face
        self.react('[laughs]')
        receipt, = [row for row in self.state.trace.rows if row['event'] == 'delivery']
        turn = receipt['turn_id']
        rows = [{'at': 0., 'event': 'turn', 'trusted': True, 'turn_id': turn},
                {'at': .1, 'event': 'speaker_evidence', 'speaker_id': 'speaker', 'turn_id': turn},
                {'at': .5, 'event': 'playback_started', 'turn_id': turn},
                dict(receipt, at=1.), frame(1.25, face(.5, 1.25, 'speaker'))]
        self.assertEqual(Replay(rows).run()['reply_focus'], {'found': 1})

    def test_stale_or_silenced_reactions_are_rejected_before_playback(self):
        self.begin('The dog gave me a parking ticket.')
        phrase = {'phrase': 'Ha!'}
        self.assertEqual(self.call('react', phrase, revision=-1).reason, 'StaleStateRevision')
        self.state.initiative.silent = True
        self.assertEqual(self.call('react', phrase).reason, 'ReactionUnavailable')
        self.assertFalse(self.voice.client.calls)

    def test_interrupted_laugh_is_not_recorded_as_finished(self):
        class Cut(SyntheticSink):
            def play(self, chunks, cancel, on_start):
                super().play(chunks, cancel, on_start)
                raise Cancelled()
        self.session.output.sink = Cut()
        result = self.react('[laughs]')
        self.assertEqual(result.status, 'interrupted')
        self.assertFalse(result.has_reply)
        self.assertFalse(any('laugh alone' in row.get('content', '') for row in self.session.history))

    def test_no_audio_does_not_complete_a_laugh(self):
        self.voice.client = Client(Response())
        result = self.react('[laughs]')
        self.assertEqual(result.status, 'failed')
        self.assertFalse(result.has_reply)
        self.assertFalse(self.motion.events)

    def test_both_reply_adapters_return_one_reaction_without_streaming_partial_words(self):
        from r3x.adapters.hosted import OpenAIBrain
        from r3x.contracts import Cancellation, Snapshot
        from tests.test_claude_replies import brain, stream, HEARD
        item = {'type': 'function_call', 'call_id': 'c', 'name': 'react', 'arguments': '{"phrase":"Ha!"}'}
        openai = OpenAIBrain('fixture')
        openai.client = Client(Response([{'type': 'response.output_item.done', 'output_index': 0, 'item': item},
                                         {'type': 'response.completed'}]))
        claude = brain(stream(('tool', 'c', 'react', ['{"phrase":"Ha', '!"}'])))
        snapshot = Snapshot('s', 't', 0, HEARD, context={'source_turn_id': 't'}, tools_enabled=True,
                            stream_tool_text=True)
        for model in (openai, claude):
            call, = model.reply(snapshot, Cancellation())
            self.assertEqual((call.name, call.arguments), ('react', {'phrase': 'Ha!'}))

    def test_signature_line_is_exact_and_rests_only_after_playback(self):
        from r3x.signature_lines import REST_SECONDS
        phrase = "I've got a very bad feeling about this!"
        self.state.wall_clock = lambda: 1000.
        self.voice.client = Client(Response())
        self.assertEqual(self.react(phrase).status, 'failed')
        self.assertIn('bad_feeling', self.state.context()['signature_lines_ready'])
        self.voice.client = Client(Response(chunks=[bytes(128)]))
        self.assertEqual(self.react(phrase).completed_text, [phrase])
        self.assertEqual([kw['json']['text'] for _, kw in self.voice.client.calls], [phrase])
        self.assertNotIn('bad_feeling', self.state.context()['signature_lines_ready'])
        # Even a stale offer cannot spend the same line twice.
        from r3x.contracts import Cancellation
        call = ToolCall('again', 'react', {'phrase': phrase})
        result = self.state.execute(call, self.store.revision, Cancellation(),
                                    context={'signature_lines_ready': ['bad_feeling']})
        self.assertEqual(result.reason, 'SignatureLineUnavailable')
        self.state.wall_clock = lambda: 1000. + REST_SECONDS
        self.assertEqual(self.react(phrase.replace("'", '’')).completed_text, [phrase])

    def test_offers_and_limits(self):
        def offers(context):
            return any(tool['name'] == 'react' for tool in grounded_tools({'source_turn_id': 'turn', **context}))
        self.assertTrue(offers({}))
        for context in ({'trigger': 'conversation_lull'}, {'sentry': True},
                        {'participation': {'silent_until_released': True}}):
            self.assertFalse(offers(context))
        for phrase in ('', '   ', 'Here is a longer sentence.', '[laughs] Really?', '[excited]',
                       '[groans] [gasps]', '[gasps] Wow!', '[bogus]', 'A' * 41, 'A\nB'):
            with self.assertRaises(ValueError):
                validate('react', {'phrase': phrase})
