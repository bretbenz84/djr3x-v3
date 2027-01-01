"""Live orchestration: bounded capture/ASR queues feeding the shared Session."""
from collections import deque
import re
from queue import Queue, Empty, Full
from dataclasses import replace
import sys
import threading
import time
from uuid import uuid4

from .capture import BeamGain, Endpoint
from .contracts import Cancellation, Cancelled, Capture, ProviderFailure
from .group_turns import TurnQueue
from .laughter import possible_laugh
from .thermal import ThermalGauge, name as thermal_name
from .speakers import VoicePreview
from .session import FRAGMENT_JOIN_SECONDS, is_collision_warning, is_quiet_command, is_stop_command, interrupt_command, opens_with_stop, stop_heard_over

# Voiced time within one utterance before it yields an unheard reply. Live September 28:
# every phantom "Oh."/"Okay." noise capture had <= 0.48 s voiced; real speech >= 0.64 s.
YIELD_VOICED_SECONDS = .5
VOICE_PREVIEW_TIMEOUT = .4  # Yield if the encoder is tied up when playback is ready.
# Voiced time before the head-turn reflex looks up the voice's direction. The
# direction must still be clear (3+ strong samples, one dominant beam), which the
# single-frame noises heard as "Oh." rarely were.
REFLEX_VOICED_SECONDS = .3
# A sound that starts while Rex's own servos move is suspected self-noise until it lasts
# like speech. Live October 3 (30ec1b04): 6 of 10 idle moves were heard as "Okay."/"Oh."
# (0.03-0.42 s voiced); each froze idle motion, several cancelled his own beats and two
# cost a reply call. Real utterances in that run had at least 0.74 s voiced. A suspected
# sound is still captured and transcribed (nothing is discarded); it just does not stop
# his movement or his initiative, and its transcript needs clearer recognition to be trusted.
CONFIRM_RUN_SECONDS = .25      # Continuous voiced time that confirms speech during motion.
CONFIRM_RECENT_SECONDS = .4    # Or this much voiced time within the last second.
SUSPECT_OPEN_SECONDS = 3.5     # A suspected capture open this long gets a still moment to end.
# Require near-certain lexical tokens both to excuse self-noise and to bypass CED.
# This stricter margin above regular Fluid trust needs live motion/voice validation.
CLEAR_TOKEN_CONFIDENCE = .99
# Owner, October 26: a brief sound that CED-Tiny does not hear as a voice is kept but never answered,
# moving or not (his motors, coughs, Max). Longer speech is not checked. docs/VOICE_CHECK.md.
VOICE_CHECK_MAX_VOICED = 1.    # Detected voice under this many seconds makes a sound brief.
NOT_SPEECH_SCORE = .5          # CED-Tiny's voice score below this is not a voice.
# November 15 (7261d8ce): the owner, calling from the hallway behind him, was heard word-perfect as
# "Try the rest." (0.58 s voiced) and "Rex." (0.54 s), and CED-Tiny scored them 0.07 and 0.02; the
# command was never answered. Words recognized perfectly, with this much voice and no suspicion of
# his own motors, are not overruled by it. None of that run's 36 other brief sounds came near (each
# suspected, or recognized at -0.375 or worse), nor September's trusted cough/TV lines (-0.06 at best).
CLEAR_WORDS_VOICED = .4
# The exact spoken shutdown, with his name as recognition often hears it (October 22, 0421a222:
# "Red shut down." was taken as words for someone else and he stayed on).
SHUTDOWN_COMMANDS = frozenset({'shut down', 'shutdown', 'shut down rex'} | {
    f'{name}{sep} shut down' for name in ('rex', 'red', 'wrecks', 'wrex', 'rick', 'rx') for sep in ('', ',')})
# Owner, October 19 (b4ce6464): a shouted "stop" halted the wheels about 1 s after the word
# ended (0.5 s waiting for the end of the sentence, 0.3 s transcription, queueing). While the
# wheels run, a short burst followed by a brief pause is transcribed at once, beside the
# normal capture; a stop word or collision warning halts the drive without waiting for the
# endpoint. Nothing else is acted on early: the full capture still becomes the turn.
STOP_PEEK_SILENCE = .2         # Pause after a short burst before it is checked for "stop".
STOP_PEEK_MAX_VOICED = 1.5     # Longer speech is a sentence, not a stop: normal endpointing.
PET_TALK_SECONDS = 60.         # A pet named this recently is not announced again when it comes into view.
# His own line said a stop word this recently: a stop-word detection may be his voice heard back.
STOP_WORD_OWN_SECONDS = 1.5
# After "Hey Rex" cuts his line (owner, October 25), sound from this long after the word is the
# person's, for this long or until he speaks again; the cut itself takes one playback callback.
WAKE_CUT_SECONDS = .1
WAKE_LISTEN_SECONDS = 3.
WAKE_SPEAKING_AGAIN_SECONDS = .5   # Playing after this long is a new line of his.
# Owner, November 19: his lines were cut mid-sentence by "Hey Rex" heard in his own voice (21 cuts
# over his voice since October 25, scores .61-.998; "Bret, you're..." twice that day). The detector
# score cannot tell them apart, so a wake word over his voice cuts only once the recognizer hears
# "Rex" in the last couple of seconds of sound; his own "Bret" is heard as "Bret".
WAKE_CONFIRM_BEFORE_SECONDS = 2.   # Sound kept before the wake word fired (the words themselves).
WAKE_CONFIRM_AFTER_SECONDS = .3    # Sound waited for after it fired, so the word is whole.
WAKE_HEARD = re.compile(r"\brex\b")
# While the wheels run the board turns everything down (October 25: the processed channel's quietest
# tenth of moving seconds was -55 to -65 dBFS, a still room -47 to -52), and a "stop" from across the
# room rarely lifts the speech detector to its usual .5. A sound this likely to be speech is taken.
DRIVE_SPEECH_PROBABILITY = .3
# How long the idle tick waits for a just-started goal plan before returning to listening.
# Hosted planning takes seconds and finishes in the background; this bounds the pause.
PLANNING_GLANCE_SECONDS = .25
# An unrecognized face as the only face in view this soon after someone known was recognized
# (face or voice) is them from another angle, not a newcomer to ask for a name (October 22).
KNOWN_FACE_TURN_SECONDS = 60.
GREETING_FIRST_SECONDS = 20.   # At startup, a face in view waits this long for its greeting before Rex plans alone.
# Sounds that stop a hello before anyone is known to have spoken; a thrown-away one earns a retry.
NOISE_CUTOFFS = frozenset({'human_speech','capture_queued','turn_queued','recognition_busy'})
SHUTDOWN_WORKER_SECONDS = 2.   # How long shutdown lets signalled workers finish before leaving them.
WAITING_TURNS = 8   # Transcripts kept while the conversation is busy (a long drive), beyond the queue.

class VoiceRuntime:
    def __init__(self, mic, vad, asr, session, trace, silence=0.7, perception=None, recorder=None, *, lull_seconds=8.0, observations=None, scene_observer=None, robot=None, drive=None, keywords=None, turn=None, voice_check=None):
        self.mic, self.vad, self.asr, self.session, self.trace = mic, vad, asr, session, trace
        self.turn = turn             # adapters.turn.SmartTurn: a short pause can end a finished-sounding turn.
        self.voice_check = voice_check   # adapters.voice_check.VoiceCheck: whether a brief sound is a voice.
        self.keywords = keywords     # adapters.keywords.KeywordSpotter, fed every frame.
        self._spotting = None        # When the current drive's stop listening began, or None.
        self._spot_peak = 0.
        self._wake_at = None         # When a wake word last cut his line: later sound is the person's.
        self._wake_listening = None  # [began, {word: peak score}] while he speaks.
        self._keyword_audio = deque()  # (started, ended, pcm) the keyword spotter heard lately.
        self._wake_pending = None    # A wake word over his voice waiting for its last sound.
        self._wake_checking = False  # The recognizer is checking one; others wait for it.
        self.endpoint = Endpoint(session.session_id, silence, self.turn_check if turn else None)
        self.silence = silence       # The usual end-of-speech pause (a Jeopardy clue allows a longer one).
        self._music_off_for = None   # The Jeopardy answer whose think music a voice stopped (not restarted).
        self._music_for = None       # The answer the think music last played for (it resumes there).
        self.beam_gain = BeamGain()  # Channel 1 up to channel 0's level, for answers under the music.
        self._answer_beam = False    # The utterance being heard is on channel 1.
        self.perception, self.recorder = perception, recorder
        self.captures = Queue(maxsize=2)
        self.thermal, self.thermal_seen = ThermalGauge(), None
        # Captures and turns on their way that may be words for Rex: confirmed speech, and a
        # brief sound that recognition then trusted. October 18 (6aaf22aa): 11 of 13 beats cut
        # off in flight were cut off by his own motors heard as "Okay." or "Oh.", so an
        # unconfirmed sound no longer interrupts a beat; its transcript decides.
        self.words_pending = set()
        self.words_lock = threading.Lock()
        self.turns = TurnQueue(maxsize=3)
        # Transcripts waiting for room in turns. October 16 (3af18a12): the speech-recognition
        # worker blocked on a full turns queue during a two-minute drive, so every later capture,
        # "stop" included, was dropped untranscribed. It now keeps listening while these wait.
        self.waiting_turns = deque()
        self._waiting_reported = False
        self.stop = threading.Event()
        self.asr_cancel = Cancellation()
        self.workers = []
        self._preview_worker = None
        self._pending_preview = None
        self._preview_cancel = Cancellation()
        self._last_capture_end = float('-inf')
        self.cancel_before = float("-inf")
        self.control_lock = threading.Lock()
        self.asr_busy = threading.Event()
        from .proactive import Arrivals
        self.arrivals = Arrivals()
        self.peripheral = None   # Wired only with camera and idle head motion.
        self.social_turn = None  # social_turn.SocialTurn: wired only with camera, head and wheels.
        self._social_heard = None
        self._social_thread = None
        self.camera = getattr(perception,'camera',None)
        self.started_at = self.trace.clock()
        self.audio_seen_at = float('-inf')
        self.lull_seconds = lull_seconds
        self.observations,self.scene_observer = observations,scene_observer
        self.robot = robot
        self.drive = drive
        if getattr(robot, 'dance', None) is not None:
            robot.dance.drive = drive
        self._initiative_gate = None
        self.speech_confirmed = False   # The forming capture has lasted like speech, or began in stillness.
        self.sentry = None   # sentry_guard.SentryGuard: while it is on, what Rex hears goes to it first.
        self.dark_room = None     # dark_room.DarkRoomOffer: when to offer a light, with places and the house.
        self.laughter = getattr(getattr(session, 'state', None), 'laughter', None)
        self.room_sounds = None   # room_sounds.RoomSounds: hears every frame, shares fresh evidence with Session.
        self.music = None         # music.AppleMusic: a wake word pauses it, quiet talk lets it play again.
        self._music_quiet_since = float('-inf')   # The last moment the talk it paused for was still going.
        self.depth_watch = None   # depth_watch.DepthSensorWatch: a depth sensor lost or back is said aloud.
        session.on_shutdown = self.conversation_shutdown

    def conversation_shutdown(self, turn_id):
        """The same exit as the spoken "shut down" fast path, chosen by the conversation owner."""
        self.request_shutdown('conversation', turn_id=turn_id)

    def request_shutdown(self, source, **detail):
        """Normal exit from any thread (conversation, the dashboard's Shut Down button)."""
        if self.stop.is_set():
            return
        self.trace.emit('shutdown_requested', source=source, **detail)
        self.stop.set()
        self.cancel()

    def cancel(self, quiet=False):
        if self.music is not None:
            self.music.release_hold('stopped')   # "Stop" over a paused song keeps it paused.
        if self.robot:
            self.robot.idle.stop()
            self.robot.reflex.stop()
            self.robot.owner.release_microphone_hold()
        # Shutdown goes ahead even if a stuck worker holds the control lock.
        from .session import SHUTDOWN_LOCK_SECONDS
        locked = self.control_lock.acquire(timeout=SHUTDOWN_LOCK_SECONDS if self.stop.is_set() else -1)
        try:
            self._preview_cancel.event.set()
            self.cancel_before = self.trace.clock()
            self.session.cancel('shutdown' if self.stop.is_set() else 'explicit_stop',
                                quiet=quiet and not self.stop.is_set())
            self.asr_cancel.event.set()
            with self.words_lock: self.words_pending.clear()
        finally:
            if locked: self.control_lock.release()
        self.trace.emit("input_invalidated", captured_before=self.cancel_before)

    def counting_down(self):
        """Sentry mode's countdown: his own numbers are heard too, and only a call-off word counts."""
        sentry = getattr(self, 'sentry', None)
        return sentry is not None and sentry.echo_allowed()

    def guarding(self):
        sentry = getattr(self, 'sentry', None)
        return sentry is not None and sentry.active

    def enqueue(self, queue, item, kind):
        if kind=='captures' and item[0].echo_risk and not self.counting_down():
            # Echo transitions must not masquerade as queued human work in the
            # proactive guard. Evaluation recording has already kept this PCM.
            self.trace.emit('capture_rejected',capture_id=item[0].capture_id,reason='playback_echo_risk')
            return
        if kind=='turns':
            # Do not discard an already transcribed utterance during a slow request or a long
            # drive, and never stop transcribing for it: a stop must still be heard.
            self.waiting_turns.append(item)
            if len(self.waiting_turns) > WAITING_TURNS:
                # Drop the oldest unclear sound first, then the oldest words.
                drop = next((w for w in self.waiting_turns if not w[1].trusted), self.waiting_turns[0])
                self.waiting_turns.remove(drop)
                self.trace.emit('input_overflow', queue='waiting_turns', policy='drop_oldest_untrusted_first',
                                capture_id=drop[0].capture_id)
            self.flush_turns()
            return
        try:
            queue.put_nowait(item)
            if kind=='captures' and not item[0].self_noise_risk:
                self.words_arriving(item[0].capture_id)
        except Full:
            self.trace.emit("input_overflow", queue=kind, policy="reject_newest")

    def _stop_peek(self, burst, revision):
        """Transcribe sound heard while the wheels run; halt at once on a stop word.

        A short burst is checked after a brief pause, and (owner, October 24: he talks while he
        rolls) so is anything captured while he was speaking, which the conversation never hears:
        his own line's words are set aside first."""
        said_between = getattr(self.session.output, 'said_between', None)
        own = said_between(burst.started_at, burst.ended_at) if said_between else ''
        def run():
            began = self.trace.clock()
            try:
                transcript = self.asr.transcribe(burst, Cancellation())
            except Exception as exc:
                self.trace.emit('stop_peek', status='failed', error_type=type(exc).__name__)
                return
            halt = stop_heard_over(transcript.text, own)
            # October 25 (tools/check_stop_hearing.py): every stop word the recognizer made out of
            # drive noise was an unconfident "Whoa!"; the real stops were mostly confident.
            unsure = halt and not transcript.trusted and set(re.findall(r"[a-z]+", transcript.text.lower())) <= {'whoa', 'oh'}
            halt = halt and not unsure
            acted = (halt and revision == self.session.revision and not self.stop.is_set()
                     and self.drive.moving.is_set())
            if acted:
                self.drive.cancel()   # Wheels first; the conversation's own stop follows.
                self.cancel(quiet=is_quiet_command(transcript.text))
            self.trace.emit('stop_peek', status='halted' if acted else 'stop_word_late' if halt else
                            'unsure_whoa' if unsure else 'not_a_stop',
                            text=transcript.text, min_confidence=transcript.min_confidence, avg_logprob=transcript.avg_logprob, over_own_speech=bool(own),
                            echo_risk=burst.echo_risk, asr_seconds=round(self.trace.clock() - began, 3),
                            after_speech_seconds=round(self.trace.clock() - burst.speech_ended_at, 3))
        threading.Thread(target=run, name='r3x-stop-peek', daemon=True).start()

    def _listen_for_keywords(self, frame):
        """Spoken keywords heard in the sound itself (adapters/keywords.py), beside the speech
        detector and recognizer. "Stop" halts the wheels while they run. "Hey Rex" or "Hey DJ Rex"
        said over him cuts his line so the person can talk (owner, October 25); while the wheels
        run it waits, since only a stop or a warning halts a drive. His own line saying the word
        never counts; sentry mode decides for itself."""
        from .adapters.keywords import WAKE_WORDS
        try:
            # October 25: on channel 0 the board ducks a voice about 20 dB while he plays (V2's Flex
            # measurements), and "Hey Rex" shouted over him never fired; channel 1 is not ducked.
            fired = self.keywords.feed(frame.beam_pcm or frame.pcm)
        except Exception as exc:
            self.trace.emit('keywords_failed', error_type=type(exc).__name__)
            self.keywords = None
            return
        echo_risk = getattr(self.session.output, 'echo_risk', None)
        speaking = bool(echo_risk and echo_risk())
        music_on = bool(self.music is not None and self.music.audible)   # A song from the Music app.
        scores = getattr(self.keywords, 'last_scores', None) or {}
        if speaking or music_on:
            if self._wake_listening is None:
                self._wake_listening = [frame.started_at, {}, 'his_voice' if speaking else 'music']
            peaks = self._wake_listening[1]
            for word in (*WAKE_WORDS, 'stop'):
                peaks[word] = max(peaks.get(word, 0.), scores.get(word, 0.))
        elif self._wake_listening is not None:
            # Evidence for live checks: how close a wake word came while he spoke or music played.
            began, peaks, over = self._wake_listening
            self.trace.emit('wake_word_listened', seconds=round(frame.ended_at - began, 2),
                            channel=1 if frame.beam_pcm is not None else 0, over=over,
                            peaks={w: round(v, 3) for w, v in sorted(peaks.items())})
            self._wake_listening = None
        pcm = frame.beam_pcm or frame.pcm
        self._keyword_audio.append((frame.started_at, frame.ended_at, pcm))
        while self._keyword_audio and self._keyword_audio[0][1] < frame.ended_at - (
                WAKE_CONFIRM_BEFORE_SECONDS + WAKE_CONFIRM_AFTER_SECONDS):
            self._keyword_audio.popleft()
        if self._wake_pending is not None and frame.ended_at >= self._wake_pending['until']:
            if not self.guarding() and not self.stop.is_set():
                self._confirm_wake(self._wake_pending)
            self._wake_pending = None
        moving = self.drive is not None and self.drive.moving.is_set()
        if moving:
            if self._spotting is None:
                self._spotting, self._spot_peak = frame.started_at, 0.
            self._spot_peak = max(self._spot_peak, (getattr(self.keywords, 'last_scores', None) or {}).get('stop', 0.))
        elif self._spotting is not None:
            # Evidence for the next live check: how close a stop came while he rolled.
            self.trace.emit('stop_word_listened', seconds=round(frame.ended_at - self._spotting, 2),
                            peak_score=round(self._spot_peak, 3))
            self._spotting = None
        if not fired or self.guarding() or self.stop.is_set():
            return
        said_between = getattr(self.session.output, 'said_between', None)
        own = (said_between(frame.ended_at - STOP_WORD_OWN_SECONDS, frame.ended_at) if said_between else '') or ''
        if 'stop' in fired and (moving or speaking):
            # Owner, October 25: like "Hey Rex", a "stop" said over his voice is heard on channel 1;
            # standing still it ends his speech exactly as a spoken stop does.
            if re.search(r"\bstop", own.lower()):   # "Stopped.", "I'll stop at the door."
                self.trace.emit('stop_word_heard', status='his_own_line', score=round(fired['stop'], 3))
            else:
                if moving:
                    self.drive.cancel()   # Wheels first; the conversation's own stop follows.
                self.cancel()
                self.trace.emit('stop_word_heard', status='halted' if moving else 'stopped_speech',
                                score=round(fired['stop'], 3), echo_risk=frame.echo_risk)
                return
        wake = next((w for w in fired if w in WAKE_WORDS), None)
        if wake is None:
            return
        if not speaking and music_on:
            # Owner, November 18: the wake words interrupt the music. It pauses at once so the person can
            # talk, and plays again once the talk is quiet (unless they asked to pause or stop it).
            paused = self.music.hold_for_talk('wake_word')
            self.trace.emit('wake_word_heard', word=wake, status='music_paused' if paused else 'nothing_to_interrupt',
                            score=round(fired[wake], 3))
            if paused:
                self._wake_at = frame.ended_at   # What follows is theirs, not the song.
                self._music_quiet_since = frame.ended_at
                self.session.note_speech(frame.ended_at)
                if self.robot:
                    try:
                        self.robot.heard()   # Show he is listening.
                    except Exception as exc:
                        self.trace.emit('listening_cue_skipped', reason='failed:' + type(exc).__name__)
            return
        if not speaking:   # Not over his voice: the words become an ordinary turn.
            self.trace.emit('wake_word_heard', word=wake, status='not_over_his_voice', score=round(fired[wake], 3))
            return
        status = ('driving' if moving else 'his_own_line' if re.search(r"\brex\b", own.lower()) else
                  'already_checking' if self._wake_pending is not None or self._wake_checking else None)
        if status is not None:
            self.trace.emit('wake_word_heard', word=wake, status=status, score=round(fired[wake], 3))
            return
        self._wake_pending = {'word': wake, 'score': round(fired[wake], 3), 'at': frame.ended_at,
                              'until': frame.ended_at + WAKE_CONFIRM_AFTER_SECONDS,
                              'cancel': getattr(self.session, '_cancel', None)}

    def _confirm_wake(self, pending):
        """Cut his line for a wake word only if the recognizer hears "Rex" in the sound around it
        (owner, November 19: never cut mid-sentence by his own voice). His own words in that sound
        never count. Runs beside the listening loop; the line it was heard over must still play."""
        chunks = [c for c in self._keyword_audio if c[1] > pending['at'] - WAKE_CONFIRM_BEFORE_SECONDS]
        if not chunks:
            return
        capture = Capture(uuid4().hex, self.session.session_id, b''.join(c[2] for c in chunks),
                          chunks[0][0], chunks[-1][1], chunks[-1][1], echo_risk=True)
        said_between = getattr(self.session.output, 'said_between', None)
        own = (said_between(capture.started_at, capture.ended_at) if said_between else '') or ''
        self._wake_checking = True
        def run():
            began = self.trace.clock()
            try:
                try:
                    heard = self.asr.transcribe(capture, Cancellation()).text or ''
                except Exception as exc:
                    self.trace.emit('wake_word_heard', word=pending['word'], status='check_failed',
                                    score=pending['score'], error_type=type(exc).__name__)
                    return
                called = bool(WAKE_HEARD.search(heard.lower())) and not WAKE_HEARD.search(own.lower())
                same_line = pending['cancel'] is getattr(self.session, '_cancel', None)
                status = ('not_heard' if not called else 'stopped' if self.stop.is_set() else
                          'nothing_to_interrupt' if not same_line else
                          'interrupted' if self.session.interrupt_speech(pending['word']) else 'nothing_to_interrupt')
                self.trace.emit('wake_word_heard', word=pending['word'], status=status, score=pending['score'],
                                heard=heard, check_seconds=round(self.trace.clock() - began, 3))
                if status == 'interrupted':
                    self._wake_at = pending['at']   # What follows is theirs, not his echo.
                    self.session.note_speech(pending['at'])
                    if self.robot:
                        try:
                            self.robot.heard()   # Show he is listening.
                        except Exception as exc:
                            self.trace.emit('listening_cue_skipped', reason='failed:' + type(exc).__name__)
            finally:
                self._wake_checking = False
        threading.Thread(target=run, name='r3x-wake-check', daemon=True).start()

    def flush_turns(self):
        """Move waiting transcripts into the conversation queue, in order, as room appears."""
        while self.waiting_turns:
            try:
                self.turns.put_nowait(self.waiting_turns[0])
            except Full:
                if not self._waiting_reported:
                    self.trace.emit('transcript_waiting', reason='conversation_queue_full')
                    self._waiting_reported = True
                return
            self.waiting_turns.popleft()
        self._waiting_reported = False

    def words_arriving(self, capture_id):
        with self.words_lock: self.words_pending.add(capture_id)

    def words_settled(self, capture_id):
        with self.words_lock: self.words_pending.discard(capture_id)

    def turn_check(self, pcm):
        """Smart Turn on the capture so far, from the listening loop; None when it cannot judge.

        Not while the wheels run: that speech waits for the drive's end anyway (owner, October 16),
        and a short burst then gets its own stop check at the same 0.2 s, which an early end would skip."""
        if self.drive is not None and self.drive.moving.is_set():
            return None
        began = time.perf_counter()
        try:
            probability = self.turn.finished(pcm)
        except Exception as exc:
            self.trace.emit("provider_failed", capability="turn_detection", error_type=type(exc).__name__)
            return None
        self.trace.emit("turn_check", probability=round(probability, 3), seconds=round(time.perf_counter()-began, 4),
                        audio_seconds=round(len(pcm)/32000, 2))
        return probability

    def voice_score(self, capture):
        """CED-Tiny's score that a brief capture holds a human voice; None when it cannot judge."""
        began = time.perf_counter()
        try:
            score = self.voice_check.voice(capture.pcm)
        except Exception as exc:
            self.trace.emit("provider_failed", capability="voice_check", error_type=type(exc).__name__)
            return None
        self.trace.emit("voice_check", capture_id=capture.capture_id, score=round(score, 3),
                        verdict="voice" if score >= NOT_SPEECH_SCORE else "not_a_voice",
                        seconds=round(time.perf_counter()-began, 4))
        return score

    def words_on_the_way(self):
        """Whether queued or half-recognized audio may still be words for Rex."""
        with self.words_lock: return bool(self.words_pending)

    def _asr_loop(self):
        while not self.stop.is_set():
            self.flush_turns()
            try:
                with self.control_lock:
                    capture, revision = self.captures.get_nowait()
                    self.asr_busy.set()
            except Empty:
                self.stop.wait(.05)
                continue
            if revision != self.session.revision or capture.started_at <= self.cancel_before:
                self.trace.emit("capture_rejected", capture_id=capture.capture_id, reason="cancelled")
                self.words_settled(capture.capture_id)
                self.asr_busy.clear()
                continue
            if capture.echo_risk and not self.counting_down():
                self.trace.emit("capture_rejected", capture_id=capture.capture_id, reason="playback_echo_risk")
                self.words_settled(capture.capture_id)
                self.asr_busy.clear()
                continue
            with self.control_lock:
                if revision != self.session.revision or self.stop.is_set():
                    self.words_settled(capture.capture_id)
                    self.asr_busy.clear()
                    continue
                self.asr_cancel = Cancellation()
            began = self.trace.clock()
            words = False   # A trusted turn under this capture's own id keeps it among the words pending.
            try:
                perceived_turns = self.perception.analyze_many(capture,self.asr_cancel) if self.perception else (None,)
                cued = False   # One listening cue per capture, however many turns it splits into.
                voice = ...    # The capture's voice score, judged at most once (None: could not judge).
                voiced = sum(b-a for a, b in capture.voiced_intervals)
                brief = voiced < VOICE_CHECK_MAX_VOICED
                for perceived in perceived_turns:
                    part = perceived.capture if perceived else capture
                    transcript = perceived.transcript if perceived else self.asr.transcribe(part, self.asr_cancel)
                    if not perceived:
                        self.trace.emit("transcript", capture_id=part.capture_id, original_text=transcript.heard_as or transcript.text,
                            **({"corrected_text": transcript.text} if transcript.heard_as else {}),
                            min_confidence=transcript.min_confidence, avg_logprob=transcript.avg_logprob, trusted=transcript.trusted,
                            asr_seconds=self.trace.clock() - began, queue_seconds=began - part.ended_at)
                    if revision != self.session.revision or self.stop.is_set():
                        self.trace.emit("transcript_rejected", capture_id=part.capture_id, reason="stale")
                        break
                    command = transcript.text.strip().lower().rstrip('.!?')
                    # Sentry mode decides for itself: an intruder's "stop" or "shut down" changes nothing.
                    guarded = self.guarding()
                    shutdown = command in SHUTDOWN_COMMANDS
                    warning = (self.drive is not None and self.drive.moving.is_set()
                               and (is_collision_warning(transcript.text) or opens_with_stop(transcript.text)))
                    clear_tokens = (transcript.min_confidence is not None
                                    and transcript.min_confidence >= CLEAR_TOKEN_CONFIDENCE)
                    if (capture.self_noise_risk and transcript.trusted and not shutdown and not warning
                            and not is_stop_command(transcript.text)
                            and not clear_tokens):
                        # Lower confidence, not a discard: the words stay in the trace and
                        # history evidence, but a brief sound made while his own servos
                        # moved does not become a turn unless it was recognized clearly.
                        transcript = replace(transcript, trusted=False)
                        if perceived:
                            perceived = replace(perceived, transcript=transcript)
                        self.trace.emit('transcript_distrusted', capture_id=part.capture_id,
                                        reason='brief_sound_during_own_motion', min_confidence=transcript.min_confidence, avg_logprob=transcript.avg_logprob)
                    clear = (transcript.trusted and not capture.self_noise_risk and voiced >= CLEAR_WORDS_VOICED
                             and clear_tokens)
                    if (self.voice_check is not None and brief and transcript.text.strip() and not shutdown
                            and not warning and not is_stop_command(transcript.text) and not clear
                            and not (capture.channel and transcript.trusted)):
                        # Channel 1 (a Jeopardy answer, boosted, no noise suppression) is not what the check
                        # learned: it scored clear "Pass." .09-.3 (October 27); words heard clearly there stand.
                        # Trusted or not: an unclear sound during a Jeopardy answer still reaches the
                        # ruling unless it is not a voice at all (owner, October 26).
                        if voice is ...:
                            voice = self.voice_score(capture)
                        if voice is not None and (voice < NOT_SPEECH_SCORE or not transcript.trusted):
                            # Preserve the score for the pending Twenty Questions check. This
                            # never restores general trust or authorizes a Jeopardy ruling.
                            if transcript.trusted:
                                self.trace.emit('transcript_distrusted', capture_id=part.capture_id,
                                                reason='not_a_voice', voice_score=round(voice, 3))
                            transcript = replace(transcript, trusted=False, voice_score=voice,
                                                 not_a_voice=transcript.not_a_voice or voice < NOT_SPEECH_SCORE)
                            if perceived:
                                perceived = replace(perceived, transcript=transcript)
                    if transcript.trusted and command in SHUTDOWN_COMMANDS and not guarded:
                        self.trace.emit('shutdown_requested',source='voice',capture_id=part.capture_id)
                        self.stop.set()
                        self.cancel()
                        break
                    if not guarded and (interrupt_command(transcript) or (transcript.trusted and warning)):
                        # Bypasses a busy conversational generation.
                        if warning:
                            self.trace.emit('collision_warning_stop', capture_id=part.capture_id)
                        if is_quiet_command(transcript.text): self.cancel(quiet=True)
                        else: self.cancel()
                        break
                    else:
                        if self.laughter and not guarded and not self.gaming():
                            if self.laughter.duplicate(part, transcript):
                                self.trace.emit('laugh_duplicate', capture_id=part.capture_id)
                                continue
                            if transcript.trusted and transcript.text.strip() and not possible_laugh(part, transcript):
                                self.laughter.end('words')
                        if self.robot and transcript.trusted and transcript.text.strip() and not cued and not guarded:
                            # Show he heard it while the reply is still being thought of.
                            cued = True
                            try:
                                outcome = self.robot.heard()
                            except Exception as exc:
                                outcome = 'failed:' + type(exc).__name__
                            if outcome != 'started':
                                self.trace.emit('listening_cue_skipped', capture_id=part.capture_id, reason=outcome)
                        if transcript.trusted:
                            # Words, whether or not the sound was confirmed as speech: a beat
                            # still being prepared yields to them (turn_queued).
                            self.words_arriving(part.capture_id)
                            words = words or part.capture_id == capture.capture_id
                        self.enqueue(self.turns, (part, transcript, revision, perceived), "turns")
            except Cancelled:
                self.trace.emit("asr_cancelled", capture_id=capture.capture_id)
            except Exception as exc:
                self.trace.emit("provider_failed", capability="asr", error_type=type(exc).__name__)
            finally:
                if not words: self.words_settled(capture.capture_id)
                self.asr_busy.clear()

    def _laugh_safe(self):
        return (not self.stop.is_set() and not self.guarding() and not self.counting_down()
                and not self._music_playing() and not (self.music and self.music.audible)
                and not (self.drive and self.drive.moving.is_set()) and self.session.state.can_laugh())

    def review_laugh(self, capture, transcript, revision):
        """A nonverbal sound can fail the speech checks. Never promote it to trusted speech."""
        exchange = self.laughter
        if not exchange or not possible_laugh(capture, transcript):
            return False
        output = self.session.output

        def free():
            return (revision == self.session.revision and self._laugh_safe()
                    and not self.words_on_the_way() and not self.speech_in_flight())

        reason = None
        if not free():
            reason = 'unavailable'
        elif output.echo_risk() or capture.started_at < output.echo_until:
            reason = 'playback_risk'
        elif self.trace.clock() - capture.speech_ended_at > 1.4:
            reason = 'stale'
        if reason:
            self.trace.emit('laugh_skipped', capture_id=capture.capture_id, reason=reason)
            return False
        burst = exchange.review(capture, revision, trusted=transcript.trusted)
        if not burst:
            return False
        # The ordinary model may take longer than the preauthorized local response.
        limit = 4. if exchange.choice == 'ask' else 1.4
        def available():
            return free() and self.trace.clock() - burst.end <= limit
        self.session.answer_laugh(burst, available)
        if exchange.choice == 'ask' and exchange.window:
            exchange.end('unavailable')
        return True

    def laugh_tick(self):
        exchange = self.laughter
        if not exchange or not exchange.window:
            return False
        if not self._laugh_safe():
            exchange.end('unavailable')
            return False
        burst = exchange.candidate(self.trace.clock())
        if burst is None:
            return bool(exchange.window and exchange.samples)

        def available():
            # Never take the floor from queued words. A VAD-positive burst can be
            # laughter if the independent acoustic evidence covers all its speech.
            if (not self._laugh_safe() or self.trace.clock()-burst.end > 1.4 or self.words_on_the_way()
                    or self.asr_busy.is_set() or not self.turns.empty() or not self.captures.empty()
                    or self.waiting_turns):
                return False
            intervals = tuple(self.endpoint.intervals)
            return not intervals or exchange.covered(intervals)

        if available():
            self.session.answer_laugh(burst, available)
        return True

    def _turn_loop(self):
        while not self.stop.is_set() and not self.session.closed:
            try:
                capture, transcript, revision, perceived = self.turns.get(timeout=.05)
            except Empty:
                if self.guarding():
                    self.sentry.tick(self.trace.clock())   # Instead of initiative: sentry mode watches.
                elif self.sensor_tick():
                    if self.laughter:
                        self.laughter.end('sensor_notice')
                elif self.laugh_tick():
                    pass
                elif self.gaming():
                    self.game_tick()   # A game's clock instead of his own goals (owner, October 26).
                else:
                    self.endpoint.silence, self.endpoint.early = self.silence, True
                    self.proactive_tick()
                continue
            self.words_settled(capture.capture_id)
            if self.guarding() and self.sentry.hear(capture, transcript, perceived):
                continue
            if self.review_laugh(capture, transcript, revision):
                continue
            delivery = self.session.process_turn(capture, transcript, revision,
                observation=perceived.voice if perceived else None, faces=perceived.faces if perceived else (),
                latest_faces=self.camera.latest if self.camera else None, queued_turns=self.turns.snapshot)
            if self.sentry is not None:
                self.sentry.after_reply(delivery)
        if self.session.closed:
            self.stop.set()

    def sensor_tick(self):
        """A depth sensor dark for a few seconds, or back: he says so in a saved line, when nobody is
        speaking and he is not (owner, November 15). Whether a line was heard."""
        if self.depth_watch is None or self.drive is None:
            return False
        now = self.drive.clock()
        notice = self.depth_watch.due(now, self.drive.depth_sensor_ages(now))
        if notice is None or self.speech_in_flight() or self.session.output.active.is_set():
            return False
        heard = self.session.say_notice(self.depth_watch.line(notice), 'depth_sensor_' + notice.kind,
                                        sensors=list(notice.sensors))
        if not heard:
            if heard is False:
                self.depth_watch.tried(self.drive.clock())   # Started and not heard: owed, but not at once.
            return False
        self.depth_watch.said(notice, self.drive.clock())
        return True

    def gaming(self):
        state = self.session.state
        return state is not None and state.jeopardy.active

    def speech_in_flight(self):
        """Words that may still become a turn: being spoken, waiting for recognition or for the conversation."""
        return bool(self.asr_busy.is_set() or not self.captures.empty() or not self.turns.empty()
                    or self.waiting_turns or (self.speech_confirmed and self.endpoint.frames))

    def music_tick(self, now):
        """The song a wake word paused plays again once the talk has been quiet (owner, November 18). A game
        or sentry mode keeps it paused for good."""
        music = self.music
        self._dance_to_music(music)
        if music is None or not music.held:
            return
        if self.gaming() or self.guarding():
            music.release_hold('jeopardy' if self.gaming() else 'sentry_mode')
            return
        output = self.session.output
        busy = (self.endpoint.frames or self.speech_in_flight()
                or (self.session._processing.locked() and not self.session.preparing_plan)
                or (getattr(output, 'active', None) is not None and output.active.is_set())
                or (getattr(output, 'echo_risk', None) is not None and output.echo_risk()))
        if busy:
            self._music_quiet_since = now
            return
        music.resume_when_quiet(self._music_quiet_since, now)

    def _dance_to_music(self, music):
        """While a song from the Music app is heard he dances to it (owner, November 25), at its BPM or its
        genre's usual tempo. A game or sentry mode never has a song playing."""
        dance = getattr(self.robot, 'dance', None) if self.robot else None
        if dance is None:
            return
        playing = music is not None and music.audible and not self.gaming() and not self.guarding()
        song = music.now if playing else None
        from .dance import beat_seconds
        dance.music(playing, beat_seconds(getattr(song, 'bpm', 0), getattr(song, 'genre', None)) if playing else None,
                    getattr(song, 'song_id', None))

    def game_tick(self):
        """Jeopardy's clock and music while a game is on (owner, October 26)."""
        game = self.session.state.jeopardy
        from .jeopardy import ANSWER_PAUSE_SECONDS
        # "What is... Paris?": a clue allows a thinking pause inside the response (V2: 1.1 s).
        self.endpoint.silence = max(self.silence, ANSWER_PAUSE_SECONDS) if game.answering() else self.silence
        self.endpoint.early = not game.answering()   # "What is..." must not end at a short pause.
        in_flight = self.speech_in_flight()
        self.session.game_tick(self.trace.clock(), in_flight)
        output = self.session.output
        bed = getattr(output, 'bed', None)
        if bed is None or not self.gaming():
            return
        attempt = game.attempt_id()
        # A turn being weighed does not stop it; only a voice, his own line or the end of the wait does.
        want = game.clue_waiting() and attempt != self._music_off_for
        if want and not bed.playing and not in_flight and not output.active.is_set():
            pcm = game.sound('theme')
            at = bed.position if attempt == self._music_for else 0   # After his line mid-clue it picks up.
            if pcm and bed.start(pcm, at):
                self._music_for = attempt
                self.trace.emit('jeopardy_music', status='playing', attempt_id=attempt, resumed=bool(at))
        elif not want and bed.playing:
            bed.stop(wait=False)
            self.trace.emit('jeopardy_music', status='stopped', attempt_id=attempt)

    def _music_playing(self) -> bool:
        bed = getattr(self.session.output, 'bed', None)
        return bool(bed is not None and bed.playing)

    def _listening_frame(self, frame):
        """The audio Rex listens to. While a heard Jeopardy clue waits for its response it is the board's
        channel 1 (echo-cancelled, not turned down while sound plays), as for "stop" and "Hey Rex": on
        channel 0 the think music turned answers down about 20 dB and none came through (owner, October 26,
        second robot game). An utterance stays on the channel it began on."""
        if not self.endpoint.frames:
            game = self.session.state.jeopardy if self.session.state is not None else None
            beam = bool(frame.beam_pcm is not None and game is not None and game.clue_waiting())
            if beam != self._answer_beam and self.vad is not None:
                self.vad.reset()   # Silero's state belongs to the channel it was hearing.
            self._answer_beam = beam
        if self._answer_beam and frame.beam_pcm is not None:
            return replace(frame, pcm=self.beam_gain.apply(frame.beam_pcm))
        return frame

    def voice_over_music(self):
        """Someone is answering: the think music stops for them and stays off for this clue, so what is
        left of the music under their answer does not reach recognition."""
        bed = getattr(self.session.output, 'bed', None)
        if bed is not None and bed.playing:
            bed.stop(wait=False)
            self._music_off_for = self.session.state.jeopardy.attempt_id() if self.session.state else None
            self.trace.emit('jeopardy_music', status='stopped_for_voice', attempt_id=self._music_off_for)

    def observe_visual(self, now):
        if self.camera:
            faces = self.camera.latest(now)
            self.arrivals.observe(faces, now)
            if self.peripheral is not None:
                try:
                    owner = self.robot.owner
                    objects = self.session.state.objects
                    moving = owner.camera_moving or bool(self.drive and self.drive.motion_risk())
                    rows = objects.snapshot(min_samples=1) if objects and not moving else ()
                    self.peripheral.observe(now, faces, rows, owner.neck_degrees(), owner.head_moved_at, moving)
                except Exception as exc:
                    self.peripheral.reset()
                    self.trace.emit('peripheral_observation_failed', error_type=type(exc).__name__)
            if self.social_turn is not None:
                try:
                    self._consider_social_turn(now, faces)
                except Exception as exc:
                    self.social_turn.reset()
                    self.trace.emit('social_turn', status='failed', error_type=type(exc).__name__)
            self.session.check_opportunity()

    def _consider_social_turn(self, now, faces):
        """Turn the body toward people he has been talking with far off to one side (December 12).
        The decision is social_turn.SocialTurn's; the wheels move only through the drive owner's own
        checks, as a self-initiated turn in place, and a spoken stop halts it like any drive."""
        from .drive import DrivePlan, DriveStep
        from .faces import VISIBLE_FACE_MAX_AGE
        social, state, owner, drive = self.social_turn, self.session.state, self.robot.owner, self.drive
        if self._social_thread is not None and self._social_thread.is_alive():
            return
        session = self.session
        revision = session.revision
        current = state.current
        if current and current[0] != self._social_heard:
            self._social_heard = current[0]
            social.spoke(current[4].speaker_id, current[1].ended_at)
        social.replied(session.last_interaction_at)
        if drive.motion_risk() or drive.moving.is_set() or self.guarding():
            social.reset()
            return

        def settled(rows, at):
            return [f for f in rows if not owner.camera_moving and f.get('box')
                    and 0 <= at - f['at'] <= VISIBLE_FACE_MAX_AGE and f['at'] > owner.head_moved_at + .1]

        neck = owner.neck_degrees()

        def available(at):
            return (not self.stop.is_set() and session.revision == revision and not session._processing.locked()
                    and not session.output.echo_risk() and self.speech_quiet(at)
                    and not self.asr_busy.is_set() and self.captures.empty() and self.turns.empty()
                    and not state.jeopardy.active and not (self.music is not None and self.music.audible)
                    and state.initiative.motion_level(at) in ('normal', 'lively') and not owner.holding_requested_look())

        # Keep observing through speech. A lull is required for dispatch only.
        turn = social.consider(now, settled(faces, now), neck, speaking=not available(now))
        if turn is None:
            return

        def ready():
            at = self.trace.clock()
            if not available(at) or self.guarding() or drive.motion_risk() or drive.moving.is_set():
                return False
            latest = settled(self.camera.latest(at), at)
            # A newer frame may have replaced the group or changed the intended angle.
            return social.consider(at, latest, owner.neck_degrees()) == turn

        plan = DrivePlan('social:' + uuid4().hex, (DriveStep('turn', degrees=turn.degrees, pace='easy'),), 'self_initiated',
                         'turn my body to face the people I am talking with', {}, now + 8., turn_in_place_only=True)
        self.trace.emit('social_turn', status='starting', reason=turn.reason, degrees=turn.degrees,
                        faces=turn.faces, neck_deg=round(neck, 1), request_id=plan.request_id)
        def run():
            receipt = session.output.social_drive(plan, ready)
            done = receipt.status == 'completed'
            # A refusal or a stop keeps it away for ten minutes: he does not keep trying.
            social.turned(self.trace.clock(), refused=not done)
            self.trace.emit('social_turn', status=receipt.status, reason=receipt.reason, request_id=plan.request_id,
                            turned_deg=receipt.turned_deg)
            degrees = receipt.turned_deg  # The drive reports magnitude, the step supplies direction.
            did = (f"turned your body about {abs(round(degrees))} degrees to your {'left' if turn.degrees > 0 else 'right'}"
                   if degrees else 'tried to turn your body toward the conversation')
            with session._lock:
                state.actions.note_own_move(did, 'you had been craning your neck to talk with the people on that side',
                                            self.trace.clock(), receipt.status, receipt.reason)
        self._social_thread = threading.Thread(target=run, name='r3x-social-turn', daemon=True)
        self._social_thread.start()

    def speech_quiet(self, now):
        """Nobody is mid-sentence: no capture is forming and the last trusted words ended a moment ago."""
        return not self.speech_confirmed and now - self.session.last_trusted_speech_at >= 2.

    def initiative_gate(self, reason):
        """Report state changes, not every idle poll."""
        if reason != self._initiative_gate:
            self._initiative_gate = reason
            policy = self.session.state.initiative if self.session.state else None
            self.trace.emit('initiative_gate', reason=reason,
                            due_at=policy.agency.due_at if policy and policy.agency and policy.agency.due_at!=float('-inf') else None)

    def proactive_tick(self, _after_planning=False):
        """Rex's own initiative, in priority order (owner direction, October 2):
        people talking come first (they never reach this method's work), a person who
        arrives is greeted, and when nothing is happening Rex pursues his goal. Goals are
        planned in the background; a human turn neither waits for nor discards them."""
        if not self.session.state or self.session.state.frozen:
            self.initiative_gate('state_unavailable_or_frozen')
            return
        now = self.trace.clock()
        with self.control_lock:
            self.arrivals.observe(self.camera.latest(now) if self.camera else (), now)
            present = self.session.state.present
            objects = getattr(self.session.state, 'objects', None)
            rows = objects.snapshot() if objects else ()
            state = self.session.state
            if objects:
                moving = getattr(self.drive, 'moving', None)
                state.observe_household(rows, now, len(self.arrivals.faces), bool(moving and moving.is_set()))
            present.saw_things(rows, now, routine=state.household.background if objects else frozenset())
            initiative = self.session.state.initiative
            agency = self.session.state.agency
            with self.session._lock:
                ended = initiative.expire(now)   # A level set "for the next hour" ends by itself.
            for dial in ended:
                self.trace.emit('conversation_settings_ended', dial=dial)
            present.saw_faces(self.arrivals.faces, now)
            self.session.state.note_visits(now)
            quiet_seconds = min(now-self.started_at, now-self.session.last_trusted_speech_at,
                                now-self.session.last_interaction_at)
            audience, audience_key = self.arrivals.audience_snapshot(now)
            with self.session._lock:
                intentions = self.session.state.conversation_intent
                if intentions.record:
                    from .memory_opportunities import candidates
                    memories = candidates(self.session.state.store, self.arrivals.faces,
                        self.session.state.calendar_today(), limit=128, include_delivered=True,
                        now=self.session.state.wall_clock())
                    intentions.refresh({'faces': self.arrivals.faces,
                        'participation': initiative.context(now)}, [r['claim_id'] for r in memories])
            gate = ('shutdown' if self.stop.is_set() or self.session.closed else
                    'startup' if now-self.started_at < 2 else
                    'audio_unavailable' if not 0 <= now-self.audio_seen_at <= .5 else
                    # Owner, November 18: no talk of his own over a song, or in the pause a wake word made for someone.
                    'music_playing' if self.music is not None and (self.music.audible or self.music.held) else
                    'human_work_pending' if self.asr_busy.is_set() or not self.captures.empty() or
                        not self.turns.empty() or (self.speech_confirmed and bool(self.endpoint.frames)) else
                    'unresolved_speech' if self.session._latest_speech > self.session.resolved_audio_at and
                        now-self.session._latest_speech < self.lull_seconds else
                    'explicit_stop_or_human_floor' if now < self.session.proactive_hold_until else
                    'quiet_requested' if initiative.quiet else
                    'human_floor' if initiative.floor_held(now) else
                    'agency_planner_unavailable' if self.session.agency_planner is None else None)
            if gate:
                self.initiative_gate(gate)
                return
            if quiet_seconds < 2:
                self.initiative_gate('conversation_active')
                return
            planning_only = False
            # People first: a settled new arrival is greeted before any goal work.
            event = self.arrivals.take(self.session.session_id, now, self.session._latest_speech,
                                      self.session.human_turns,
                                      known_just_now=present.recently_recognized(now, KNOWN_FACE_TURN_SECONDS),
                                      stranger_asked=present.stranger_asked(now))
            while self.arrivals.passed_over:
                self.trace.emit('arrival_skipped', track_id=self.arrivals.passed_over.pop(0),
                                reason='unrecognized_view_of_someone_here')
            if event is not None and event.person_id and not present.arriving(event.person_id, now):
                # Seen or heard within the last few minutes: their face was out of view or
                # unrecognized for a while, but this is the same visit, not an arrival to greet
                # again (October 5-13: 6 of 8 greetings went to someone seen under two minutes before).
                self.trace.emit('arrival_skipped', person_id=event.person_id, reason='same_visit')
                event = None
            # Told to talk less (owner, December 5): a line of his own waits until the spacing since his last
            # heard line has passed. A newcomer is still greeted and a dropped reply is still owed.
            last_line = present.last_rex
            spacing = initiative.spacing_left(now, last_line['at'] if last_line else None)
            if event is None and not spacing and present.someone_around(now, self.started_at):
                # Routine sightings stay local. Preserve explicitly requested pet entrances.
                event = present.pet_arrival(self.session.session_id, now, self.session._latest_speech, audience)
                state = getattr(self.session, 'state', None)
                if event is not None:
                    reason = ('ordinary_pet_sighting' if not state else
                              'pet_just_talked_about' if state.pet_just_talked_about(PET_TALK_SECONDS) else
                              'ordinary_pet_sighting' if not state.pet_entrance_due() else None)
                    if reason:
                        self.trace.emit('arrival_skipped', pet=event.target_track, reason=reason)
                        event = None
            # A person's words whose reply was dropped unheard (not for more speech) come next, before
            # his own goal (October 23: the marionette line went unanswered while a goal beat ran).
            from .proactive import Opportunity
            from uuid import uuid4
            free = event is None and getattr(self.session, '_unanswered_turn', None) is None
            if (free and not spacing and quiet_seconds >= self.lull_seconds and not initiative.silent
                    and not state.jeopardy.active and not state.sentry.active):
                # A change in company gets the floor before even an inserted goal.
                person = present.returning_companion(self.arrivals.faces)
                images = ()
                if not self.arrivals.faces and state.scene_observer and present.solitude_ready():
                    view = state.scene_observer.snapshot(True)
                    if view and view[1] and present.solitude_ready(view[1][-1].at):
                        images = view[1][-1:]
                if images or person:
                    event = Opportunity(uuid4().hex, self.session.session_id, now, None, person, self.arrivals.faces,
                        self.session._latest_speech, bool(person), 'welcome_back' if person else 'self_talk',
                        state.conversation_source, quiet_seconds, scene_images=images, audience_key=audience_key)
            if free and event is None:
                if not present.someone_around(now, self.started_at):
                    self.initiative_gate('nobody_around')
                    return
                if spacing:
                    # Nothing planned or prepared meanwhile either: a goal written now would be stale by then.
                    self.initiative_gate('talk_spacing')
                    return
                with self.session._lock:
                    agency.adopt_prepared(now)   # A plan written ahead follows the last beat at once.
                    from .hypotheticals import QUIET_SECONDS
                    if quiet_seconds >= QUIET_SECONDS and present.here(None, now):
                        # One "Do you ever think..." per quiet stretch (owner, October 23), for someone in view.
                        agency.long_quiet(now)
                    # Something in the room that was not there before, or is gone (owner, December 3 and 4): his next beat.
                    places = getattr(self.session.state, 'places', None)
                    news = places.change_to_mention() if places is not None and hasattr(places, 'change_to_mention') else None
                    if news:
                        from .session import change_beat
                        if agency.insert_beat(change_beat(news), now, new_thing=list(news['things']),
                                              missing_thing=bool(news['gone'])):
                            news['queued'] = True
                            self.session.state.director.noticed(now)
                    # A dark room with a light of his that is off (owner, December 4): he offers, once.
                    offer = self.dark_room.poll() if self.dark_room is not None and not news else None
                    if offer:
                        from .session import dark_room_beat
                        if agency.insert_beat(dark_room_beat(offer), now, dark_room=offer['room_id']):
                            self.dark_room.made(offer['room_id'])
                            self.trace.emit('dark_room_offer', room=offer['room'], lights=offer['lights'])
                    # Something that happened to him this visit that nobody has said a word about (December 12):
                    # one beat, once, and at most one in ten minutes.
                    owner = self.session.state
                    if not news and not offer and hasattr(owner, 'experience_to_mention'):
                        alone = next((p for p in list(present.recognized) if present.alone_with(p, now)), None)
                        lived = owner.experience_to_mention(alone)
                        if lived:
                            from .session import lived_beat
                            if agency.insert_beat(lived_beat(lived), now, lived=lived['id']):
                                owner.experience_mentioned(lived['id'])
                                self.trace.emit('experience_beat', experience_id=lived['id'])
                planning = self.session.planning_active()
                if agency.needs_plan(now) and not planning:
                    if (agency.ending_reason(now) in {'startup', 'restart'} and now - self.started_at < GREETING_FIRST_SECONDS
                            and self.arrivals.greeting_pending()):
                        # October 22: a goal planned in the first seconds was replaced by the greeting's own
                        # plan 9 s later, one planner call wasted every startup. Someone in view is greeted first.
                        self.initiative_gate('greeting_first')
                        return
                    from .agency import PLAN_MIN_INTERVAL_SECONDS
                    planning_only = (now >= agency.planner_retry_at and not _after_planning and
                                     now-agency.plan_started >= PLAN_MIN_INTERVAL_SECONDS)
                elif agency.wants_next_plan(now) and not planning and not _after_planning:
                    planning_only = True  # Fresh ideas, written while he carries on.
                if not planning_only:
                    # He never waits for a plan: the director has something for this moment with or without one.
                    with self.session._lock:
                        ready = agency.pressing(now, quiet_seconds, self.lull_seconds)
                    if ready is None:
                        if quiet_seconds < self.lull_seconds or not agency.due(now):
                            self.initiative_gate('conversation_active')
                            return
                        ready = self.session.feel_like(now, quiet_seconds, state.in_group())
                    if not ready:
                        self.initiative_gate('biding_his_time' if agency.waiting is None else 'goal_waiting:' + str(agency.waiting))
                        return
            source = self.session.state.conversation_source
            if event is None:
                event = Opportunity(uuid4().hex,self.session.session_id,now,None,None,audience,
                    self.session._latest_speech,False,'reconsideration',source,quiet_seconds,
                    audience_key=audience_key)
            # Coalesce perception into the next beat. Each feed item/frame no longer
            # creates its own model attempt or consumes a conversation budget.
            cues = ()
            company_change = event.kind in {'self_talk', 'welcome_back'}
            if self.observations and not company_change:
                # Interest news is searched and offered only for the recognized people in view.
                from .news import interest_topics
                from .observations import news_moment
                with self.session._lock:
                    topics = interest_topics(self.session.state.store, self.arrivals.faces)
                    news = news_moment(event.kind, present.someone_around(now, self.started_at),
                                       now - self.session.last_trusted_speech_at,
                                       self.session.state.since_news_spoken())
                self.observations.want_topics(topics)
                cues = tuple(c for c in self.observations.candidates(topics=topics, news=news)
                             if self.session.state.observation_available(c.public(), self.arrivals.faces))
            # The planner gets the current frame even when it was already offered or the view
            # is unchanged; review October 3 found it planning blind after the first goal.
            scene = (self.scene_observer.snapshot(True) if planning_only else
                     self.scene_observer.snapshot()) if self.scene_observer and not company_change else None
            event = replace(event, public_cues=cues, scene_id=scene[0] if scene else None,
                            scene_images=scene[1] if scene else event.scene_images)
            if self.observations and not planning_only and not company_change:
                self.observations.attempted([c.cue_id for c in cues])
            if scene and not planning_only:
                self.scene_observer.attempted(scene[0])
            revision = self.session.revision
            self.initiative_gate('preparing_goal' if planning_only else 'greeting' if event.kind in {'visual_arrival','pet_arrival'} else 'pursuing_goal')
        self.trace.emit('agency_preparation_opportunity' if planning_only else 'proactive_opportunity',event_id=event.event_id,kind=event.kind,
                        face_track_id=event.target_track,person_id=event.person_id)
        # Faces in view when the beat began: a newcomer is one more face, not a new track ID.
        def company(at):
            # A tiny or weak detection (a portrait, a false positive) is not a newcomer.
            return [f for f in self.arrivals.faces if 0 <= at-f['at'] <= 1.5 and
                    (f.get('identity') or (f.get('face_width_px') or 48) >= 48)]
        # December 23 (2439f5c1): Bret's blurred face dropped out and came back, and twice a line to JT was thrown
        # away as if someone had walked in. A second person seen this lately was already here.
        from .present import HERE_SECONDS
        visible_at_start = max(len(event.faces), len(company(now)), 2 if now - present.company_at <= HERE_SECONDS else 1)
        def valid():
            nonlocal invalidation_reason
            # Sample the producer timestamp before the clock: a microphone frame
            # arriving between these reads must not look like future audio.
            audio_seen_at = self.audio_seen_at
            now = self.trace.clock()
            audio_age = now-audio_seen_at
            # The camera worker may have published a newer analyzed frame since
            # the main loop last polled. Validate the latest evidence, not that
            # older polling snapshot. This reads cache only; no device work.
            self.arrivals.observe(self.camera.latest(now) if self.camera else (),now)
            present.saw_faces(self.arrivals.faces, now)
            intention = self.session.state.conversation_intent.record
            from .conversation_intent import audience
            # A committed silent move (wheels or a pose) finishes like audible speech: its own
            # motor noise and camera reframe must not cancel it. A spoken stop still halts it.
            committed = self.session.motion_committed
            intent_audience_changed = (not committed and intention is not None and intention.source_id == event.event_id
                and intention.audience != audience({'faces':self.arrivals.faces})
                and (self.session._audience_bound_output or bool(intention.memory_ids)))
            memory_person = self.session._memory_subject
            fresh = company(now)
            known = {f.get('identity') for f in fresh if f.get('identity')}
            question_track = self.session._question_track
            question_lost = False
            if question_track and not any(f['track_id'] == question_track for f in fresh):
                # The camera renumbers one face every few seconds. The question still has its
                # person when someone of the same identity (or, for a stranger, any unrecognized
                # face) is in view; it is lost when they are gone or replaced by someone known.
                asked = next((f.get('identity') for f in event.faces if f['track_id'] == question_track), None)
                question_lost = not any(f.get('identity') == asked for f in fresh)
            # Motor noise is short; only sustained speech interrupts a move already under way.
            spoke = (self.session._resumed_speech > event.speech_marker if committed else
                     self.session._latest_speech != event.speech_marker)
            # Queued audio interrupts a beat still being prepared only while it may be words:
            # confirmed speech, or a brief sound recognition then trusted. His own motors heard
            # as "Okay." are recognized, found unreliable and never answered; the beat goes on.
            words = not committed and self.words_on_the_way()
            reason = ('intent_audience_changed' if intent_audience_changed else
                      'shutdown' if self.stop.is_set() else
                      'human_speech' if spoke else
                      'capture_queued' if words and not self.captures.empty() else
                      'turn_queued' if words and not self.turns.empty() else
                      'recognition_busy' if words and self.asr_busy.is_set() else
                      'audio_timestamp_ahead' if audio_age<0 else
                      'audio_stale' if audio_age>.5 else
                      # Identity, not track IDs: renumbered faces of the same person are the same visit.
                      'arrival_left' if (not committed and event.kind=='visual_arrival' and
                          not self.arrivals.still_present(event, now)) else
                      # observe() already filters by the camera's measured frame cadence.
                      'companion_left' if (event.kind == 'welcome_back' and
                          (len(self.arrivals.faces) != 1 or
                           self.arrivals.faces[0].get('identity') != event.person_id)) else
                      'goal_person_left' if (not committed and self.session.agency_scope=='audience' and
                          not agency.subject_present(now)) else
                      'question_target_left' if (not committed and question_lost) else
                      # Private material waits when someone else joins or replaces its person.
                      'audience_changed_or_stale' if (not committed and (self.session._audience_bound_output or
                          self.session.agency_scope=='audience') and (
                          (memory_person and known and memory_person not in known) or
                          len(fresh) > visible_at_start)) else None)
            if reason and not invalidated.is_set():
                invalidation_reason = reason
                invalidated.set()
                self.trace.emit('proactive_invalidated',event_id=event.event_id,kind=event.kind,
                                reason=reason,audio_age_seconds=audio_age)
            return reason is None
        invalidated = threading.Event()
        invalidation_reason = None
        human_turns = self.session.human_turns
        result = self.session.process_opportunity(event,revision,valid,planning_only=planning_only)
        if planning_only:
            # Planning normally takes seconds and continues in the background. A goal that is
            # ready almost at once is acted on in this same tick when the lull allows.
            self.session.join_planning(PLANNING_GLANCE_SECONDS)
            if not self.session.planning_active():
                return self.proactive_tick(_after_planning=True) or result
            return result
        self.arrivals.finished(event,result,cut_off_turns=human_turns if invalidation_reason in NOISE_CUTOFFS else None)
        if event.kind == 'visual_arrival' and result.status not in {'rejected'}:
            with self.session._lock:
                current = agency.record if agency.applicable(self.trace.clock()) else None
                if not (event.person_id and current and current.get('subject_person') == event.person_id):
                    # A person arriving is the more interesting goal: plan the visit with them.
                    agency.replace('person_arrived', {'person_id': event.person_id, 'track_id': event.target_track})
        if result.status == "interrupted" and not planning_only:
            agency.due_at = max(agency.due_at, self.trace.clock() + self.lull_seconds)
        self.trace.emit('proactive_opportunity_done',event_id=event.event_id,kind=event.kind,status=result.status,medium=result.medium,
                        delivered=bool(result.completed_text),failed=result.error)
        return result

    def _preview_onset(self, frame):
        """One CAM++ window beside ASR, never on the microphone thread."""
        encoder = getattr(self.perception, 'encoder', None)
        if not (self.session._processing.locked() or self.words_on_the_way() or self.asr_busy.is_set()
                or not self.turns.empty() or not self.captures.empty()):
            return None
        if (not encoder or frame.ended_at - self._last_capture_end > FRAGMENT_JOIN_SECONDS
                or not self.endpoint.intervals or self._preview_worker and self._preview_worker.is_alive()):
            return None
        start = self.endpoint.intervals[0][0]
        frames = [f for f in self.endpoint.frames if f.ended_at > start] + [frame]
        if frame.ended_at - start > 2. or any(f.echo_risk for f in frames):
            return None
        capture = Capture(uuid4().hex, self.session.session_id, b''.join(f.pcm for f in frames),
                          start, frame.ended_at, frame.ended_at, motion_risk=any(f.motion_risk for f in frames),
                          voiced_intervals=tuple((a-start, b-start) for a,b in self.endpoint.intervals)
                          + ((frame.started_at-start, frame.ended_at-start),))
        preview = VoicePreview(frame.ended_at)
        cancel = self._preview_cancel = Cancellation()
        self.session.note_speech(frame.ended_at, preview=preview)
        began = time.monotonic()
        self._pending_preview = preview, began + VOICE_PREVIEW_TIMEOUT

        def run():
            voice = None
            try:
                voice = encoder.analyze(capture, cancel)
                if voice and capture.motion_risk:
                    voice = replace(voice, motion=True)
            except Cancelled:
                pass
            except Exception as exc:
                self.trace.emit('voice_preview_failed', error_type=type(exc).__name__)
            finally:
                elapsed = time.monotonic() - began
                usable = not cancel.event.is_set() and elapsed <= VOICE_PREVIEW_TIMEOUT
                self.session.finish_preview(preview, voice if usable else None)
                self.trace.emit('voice_preview', seconds=elapsed, onset=preview.at, motion=capture.motion_risk,
                                available=bool(usable and voice and voice.embedding))

        self._preview_worker = threading.Thread(target=run, name='r3x-voice-preview', daemon=True)
        self._preview_worker.start()
        return preview

    def start_workers(self):
        def guarded(target):
            try:
                target()
            except BaseException as exc:
                self.stop.set()
                self.session.closed = True
                self.asr_cancel.event.set()
                try:
                    self.session.cancel('shutdown' if self.stop.is_set() else 'explicit_stop')
                    self.trace.emit("worker_stuck",worker=threading.current_thread().name,reason=type(exc).__name__)
                except Exception:
                    print("Core worker stopped: "+type(exc).__name__,file=sys.stderr)
        for name, target in (("asr", self._asr_loop), ("conversation", self._turn_loop)):
            thread = threading.Thread(target=guarded,args=(target,), name="r3x-" + name, daemon=True)
            self.workers.append(thread)
            thread.start()

    def run(self):
        from .input_health import InputHealth
        health = InputHealth(self.trace,getattr(self.mic,'device_name','configured_microphone'))
        self.start_workers()
        self.trace.emit("listening", controls="Enter or 'stop' cancels; say 'shut down', type 'quit', or Ctrl-C to exit")
        previous_dropped = (0, 0)
        previous_end = None
        previous_echo = False
        preview = None
        vad_fresh_at = None
        direction = getattr(self.perception, 'direction', None)
        reflexed = False
        failure = None
        peeked = False           # This utterance was already checked for a stop while rolling.
        run = 0.                 # Continuous voiced time ending at the latest frame.
        from collections import deque
        recent = deque()         # (ended_at, seconds) of voiced frames in the last second.
        next_resources = 0.
        next_visual = 0.
        # Nonblocking terminal input is polled alongside frames; no orphan stdin worker.
        import select
        try:
            while not self.stop.is_set():
                if self._pending_preview:
                    sample, deadline = self._pending_preview
                    if not sample.pending:
                        self._pending_preview = None
                    elif time.monotonic() >= deadline:
                        self._preview_cancel.event.set()
                        self.session.finish_preview(sample, None)
                        self._pending_preview = None
                if self.robot:
                    frames = self.endpoint.frames
                    # Confirmed speech stills him to listen. A suspected sound does not,
                    # unless it keeps the capture open: then a still moment lets it end.
                    capturing = bool(frames) and (self.speech_confirmed or
                        self.audio_seen_at - frames[0].started_at >= SUSPECT_OPEN_SECONDS)
                    conversation_busy = self.session._processing.locked() and not self.session.preparing_plan
                    # Idle life continues while he thinks or works; it stays calm then
                    # (no view-changing head moves, the microphone arm at rest).
                    working = (conversation_busy or self.asr_busy.is_set() or not self.captures.empty()
                               or not self.turns.empty())
                    self.robot.before_frame(capturing=capturing or conversation_busy, calm=working, allow_idle=(
                        not capturing and not self.guarding()   # Sentry mode: the arms stop moving completely.
                        # Only while the wheels turn: the second after a drive is not a reason to sit still.
                        and not (self.drive is not None and self.drive.moving.is_set()
                                 and not getattr(self.drive, 'dancing', False))
                        and self.trace.clock()-self.audio_seen_at<=.5))
                now = self.trace.clock()
                if now>=next_visual:
                    self.observe_visual(now)
                    self.music_tick(now)
                    next_visual = now+.25
                if now>=next_resources:
                    import resource
                    usage = resource.getrusage(resource.RUSAGE_SELF)
                    heat = self.thermal.level()
                    self.trace.emit("resources",peak_rss_bytes_macos=usage.ru_maxrss,
                                    user_cpu_seconds=usage.ru_utime,system_cpu_seconds=usage.ru_stime,
                                    captures_queued=self.captures.qsize(),turns_queued=self.turns.qsize(),
                                    threads=threading.active_count(),thermal=thermal_name(heat))
                    if heat != self.thermal_seen:
                        # The Mac has no fan: "moderate" and "heavy" are when everything slows (thermal.py).
                        self.trace.emit("thermal_pressure",level=thermal_name(heat),was=thermal_name(self.thermal_seen))
                        self.thermal_seen = heat
                    next_resources = now+(10 if heat else 30)   # Watched more closely while hot.
                if sys.stdin.isatty() and select.select([sys.stdin], [], [], 0)[0]:
                    command = sys.stdin.readline().strip().lower()
                    if command in {"quit", "exit", "shut down", "shutdown"}:
                        break
                    if command in {"", "stop", "cancel"}:
                        self.cancel()
                frame = self.mic.read()
                if frame is None:
                    continue
                if self._wake_at is not None:
                    # A wake word cut his line: past the moment the sound stops, what is heard is the
                    # person's, not his echo, until he starts another line.
                    output = self.session.output
                    if (frame.started_at - self._wake_at > WAKE_LISTEN_SECONDS or
                            (getattr(output, 'active', None) is not None and output.active.is_set()
                             and frame.started_at > self._wake_at + WAKE_SPEAKING_AGAIN_SECONDS)):
                        self._wake_at = None
                    elif frame.echo_risk and frame.started_at >= self._wake_at + WAKE_CUT_SECONDS:
                        frame = replace(frame, echo_risk=False)
                # ADC timestamps can run slightly ahead of monotonic time after
                # the audio device changes streams. Liveness cannot be newer than
                # receipt; preserve original frame times for capture/attribution.
                self.audio_seen_at = min(frame.ended_at, self.trace.clock())
                if self.guarding():
                    self.sentry.audio(frame)   # The last ten seconds wait for a face to arrive.
                if self.room_sounds is not None:
                    bed = getattr(self.session.output, 'bed', None)
                    self.room_sounds.feed(frame, rex_sound=bool(bed is not None and bed.playing)
                                          or bool(self.music is not None and self.music.audible),
                                          wheels=self.drive is not None and self.drive.moving.is_set(),
                                          guarding=self.guarding())
                if self.recorder and frame.started_at>=self.started_at:
                    try:
                        path=self.recorder.record_input(frame)
                        if path:self.trace.emit('input_diagnostic_saved',path=str(path))
                    except Exception as exc:
                        self.trace.emit('recording_failed',kind='input_diagnostic',error_type=type(exc).__name__)
                counts = (self.mic.dropped, self.mic.status_errors)
                if counts != previous_dropped or (previous_end is not None and frame.started_at - previous_end > .05):
                    self.trace.emit("capture_gap", dropped=counts[0], status_errors=counts[1],
                        gap_seconds=frame.started_at-previous_end if previous_end is not None else None,
                        utterance_discarded=bool(self.endpoint.frames))
                    if self.laughter:
                        self.laughter.end('gap')
                        self.laughter.detector.gap()
                    preview = None
                    self.endpoint.reset()
                    self.speech_confirmed = False
                    self.vad.reset()
                    previous_dropped = counts
                previous_end = frame.ended_at
                if frame.started_at <= self.cancel_before:
                    preview = None
                    self.endpoint.reset()
                    self.speech_confirmed = False
                    continue
                if self.laughter:
                    self.laughter.detector.feed(frame, self.laughter.window)
                # Silero's recurrent state drifted numb after long echo/servo noise
                # (September 27: live 2 speech frames where a fresh model found 30).
                # Reset when playback ends and every 4 s of quiet with nothing pending;
                # the 1 s pre-roll keeps any onset the fresh state has to re-learn.
                frame = self._listening_frame(frame)
                if (previous_echo and not frame.echo_risk) or (not self.endpoint.frames and
                        vad_fresh_at is not None and frame.started_at - vad_fresh_at >= 4.):
                    self.vad.reset()
                    vad_fresh_at = frame.started_at
                if vad_fresh_at is None or self.endpoint.frames:
                    vad_fresh_at = frame.started_at
                previous_echo = frame.echo_risk
                speech = self.vad.is_speech(frame.pcm)
                if speech and not self._answer_beam and not frame.echo_risk and not self._music_playing():
                    self.beam_gain.observe(frame)   # Both channels hear the same voice, neither turned down.
                if (not speech and not frame.echo_risk and self.drive is not None and self.drive.moving.is_set()
                        and (getattr(self.vad, 'last_probability', None) or 0.) >= DRIVE_SPEECH_PROBABILITY):
                    speech = True
                if self.keywords is not None:
                    self._listen_for_keywords(frame)
                seconds = frame.ended_at - frame.started_at
                run = run + seconds if speech else 0.
                while recent and frame.ended_at - recent[0][0] > 1.:
                    recent.popleft()
                if speech:
                    if not frame.echo_risk and not (self.drive and self.drive.moving.is_set()):
                        onset = getattr(self.session.output, 'note_possible_speech', None)
                        if onset:
                            onset()
                    recent.append((frame.ended_at, seconds))
                    if (not frame.motion_risk or frame.echo_risk or run >= CONFIRM_RUN_SECONDS
                            or sum(s for _, s in recent) >= CONFIRM_RECENT_SECONDS):
                        self.speech_confirmed = True
                if speech and self.robot and self.speech_confirmed:
                    # Speech stops decorative idle motion so the rest is heard cleanly.
                    # Existing echo/hold guards still exclude it from learning.
                    self.robot.note_speech()
                health.observe(frame,speech,self.endpoint.frames,
                    vad_probability=getattr(self.vad,'last_probability',None),
                    wheels_moving=self.drive is not None and self.drive.moving.is_set())
                if (speech and self.speech_confirmed and not frame.echo_risk
                        and not (self.drive is not None and self.drive.moving.is_set())):
                    # Motor noise or talk while the wheels run does not yield the plan;
                    # the capture still becomes a turn, and a spoken stop still halts.
                    voiced = (self.endpoint.voiced if self.endpoint.frames else 0.) + frame.ended_at - frame.started_at
                    if self.endpoint.voiced < YIELD_VOICED_SECONDS <= voiced:
                        preview = self._preview_onset(frame)
                    if preview is None:
                        self.session.note_speech(frame.ended_at, sustained=voiced >= YIELD_VOICED_SECONDS)
                    elif frame.ended_at > preview.at:
                        self.session.note_speech(frame.ended_at, preview=preview)
                    self.voice_over_music()
                    if self.robot and direction and not reflexed and voiced >= REFLEX_VOICED_SECONDS:
                        began = self.endpoint.frames[0].started_at if self.endpoint.frames else frame.started_at
                        evidence = direction.during(began, frame.ended_at)
                        if evidence['status'] == 'observed':
                            reflexed = True   # Once per utterance, from its first clear bearing.
                            outcome = self.robot.reflex.face(evidence['bearing_deg'])
                            if outcome != 'started':
                                self.trace.emit('voice_reflex_skipped', reason=outcome,
                                                bearing_deg=round(evidence['bearing_deg'], 1))
                confirmed = self.speech_confirmed
                capture = self.endpoint.push(frame, speech)
                if (not capture and not peeked and not speech and self.endpoint.frames
                        and self.drive is not None and self.drive.moving.is_set()
                        and 0 < self.endpoint.voiced <= STOP_PEEK_MAX_VOICED
                        and frame.ended_at - self.endpoint.last_speech >= STOP_PEEK_SILENCE):
                    peeked = True
                    burst = self.endpoint.frames
                    self._stop_peek(Capture(uuid4().hex, self.session.session_id, b''.join(f.pcm for f in burst),
                                            burst[0].started_at, self.endpoint.last_speech, burst[-1].ended_at,
                                            echo_risk=any(f.echo_risk for f in burst), motion_risk=True),
                                    self.session.revision)
                if (capture and capture.echo_risk and not peeked and not self.counting_down()
                        and self.drive is not None and self.drive.moving.is_set()):
                    # Said over his own line as he rolls: the conversation rejects it as echo,
                    # so only the stop check hears it.
                    self._stop_peek(capture, self.session.revision)
                if capture or not self.endpoint.frames:
                    preview = None
                if not self.endpoint.frames:
                    reflexed = False
                    peeked = False
                    self.speech_confirmed = False
                if capture:
                    device = getattr(self.mic,"source_device",getattr(self.mic,"device_name","configured_microphone"))
                    capture = replace(capture,self_noise_risk=not confirmed,channel=1 if self._answer_beam else 0,
                                      device=device.replace('channel=0', 'channel=1') if self._answer_beam else device)
                    if self.robot:
                        capture = replace(capture,robot_microphone_hold=self.robot.capture_held(capture))
                    if self.drive is not None:
                        capture = replace(capture,wheels_risk=self.drive.moved_during(capture.started_at,capture.speech_ended_at))
                    if self.recorder:
                        self.recorder.save(capture)
                    self.trace.emit("capture", capture_id=capture.capture_id,
                        started_at=capture.started_at, ended_at=capture.ended_at,
                        speech_ended_at=capture.speech_ended_at, truncated=capture.truncated,
                        echo_risk=capture.echo_risk, motion_risk=capture.motion_risk,
                        self_noise_risk=capture.self_noise_risk, wheels_risk=capture.wheels_risk,
                        pcm_bytes=len(capture.pcm), ended_by=capture.ended_by,
                        vad_voiced_seconds=sum(b-a for a,b in capture.voiced_intervals),
                        robot_microphone_hold=capture.robot_microphone_hold,
                        **({'channel': 1, 'beam_gain': round(self.beam_gain.gain, 2)} if capture.channel else {}))
                    if not capture.echo_risk:
                        self._last_capture_end = capture.ended_at
                    self.enqueue(self.captures, (capture, self.session.revision), "captures")
        except KeyboardInterrupt:
            pass
        except Exception as exc:
            # A stalled microphone or device error ends the run: record why.
            failure = exc
            self.trace.emit('runtime_failed', error_type=type(exc).__name__,
                            reason=str(exc) if isinstance(exc, ProviderFailure) else None)
            raise
        finally:
            try:
                self.close()
            except ProviderFailure:
                # Workers stuck behind a wedged sound system: the original failure (a stalled
                # microphone) still decides how the process ends, so the supervisor relaunches.
                if failure is None:
                    raise

    def close(self):
        self.stop.set()
        self.cancel()
        self.mic.cancel()
        if getattr(self, 'sentry', None) is not None:
            try:
                self.sentry.close()   # Finishes a recording before the servos park.
            except Exception as exc:
                self.trace.emit('sentry', status='close_failed', error_type=type(exc).__name__)
        if self.recorder:
            try:
                path=self.recorder.close()
                if path:self.trace.emit('input_diagnostic_saved',path=str(path))
            except Exception as exc:
                self.trace.emit('recording_failed',kind='input_diagnostic',error_type=type(exc).__name__)
        # Cooperative workers stop within this; a stuck one is left behind and the process
        # exits without it (the hardware still parks first).
        deadline = time.monotonic() + SHUTDOWN_WORKER_SECONDS
        workers = list(self.workers)
        for worker in (getattr(self, '_preview_worker', None), getattr(self, '_social_thread', None)):
            if worker is not None:
                workers.append(worker)
        for worker in workers:
            worker.join(max(0, deadline - time.monotonic()))
        stuck = [w.name for w in workers if w.is_alive()]
        output_worker = self.session.output_worker
        if output_worker is not None and output_worker.is_alive():
            stuck.append(output_worker.name)
        if stuck:
            self.trace.emit("worker_stuck", workers=stuck)
            raise ProviderFailure("RuntimeWorkersDidNotStop")
        self.session.closed = True
