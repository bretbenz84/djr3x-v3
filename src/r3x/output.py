"""The sole speech owner. Generated text is never a delivery receipt."""
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Full, Queue
import re
import threading
import time

from .contracts import Cancellation, Cancelled, ProviderFailure, Sink, TTS
from .performance import Performance
from .embodiment import Feeling, VocalCue, SYNTHESIZED_SOUNDS, reaction_sound
from .laughs import REVIEWED
from .leds import FEELING_LIGHTS, LightPerformance


# No whispers (owner, December 23: "I hate him whispering. It's really creepy."): not offered to the models,
# and dropped here if one writes the tag anyway, so the line is said in his ordinary voice.
QUIET_TAGS = frozenset({'sighs', 'exhales'})
TAGS = QUIET_TAGS.union(SYNTHESIZED_SOUNDS, ('curious',), (item.value for item in VocalCue if item.value not in REVIEWED))


def speech_text(text: str) -> str:
    """Tag filtering is output syntax, never language interpretation."""
    count = 0
    def tag(match):
        nonlocal count
        if match.group(1).lower() in TAGS and count < 2:
            count += 1
            return match.group(0)
        return ""
    return re.sub(r"\[([^\]]*)\]", tag, text).strip()


def voice_motion(text: str) -> tuple[bool, VocalCue | None]:
    """Read only the leading tags retained by speech_text. Quiet overrides an accent."""
    if (tag := reaction_sound(text)) in REVIEWED:
        return False, VocalCue(tag)
    cue = None
    while text.startswith('['):
        tag, end, rest = text[1:].partition(']')
        if not end:
            break
        tag = tag.lower()
        if tag in QUIET_TAGS:
            return True, None
        if cue is None:
            cue = next((item for item in VocalCue if item.value == tag), None)
        text = rest.lstrip()
    return False, cue


def plain_text(text: str) -> str:
    return re.sub(r"\[[^\]]*\]", "", text).strip()


class Phrases:
    """Bounded speech chunks while the one model generation is still streaming."""
    def __init__(self):
        self.pending = ""

    def add(self, delta: str) -> list[str]:
        self.pending += delta
        chunks = []
        while self.pending:
            # Only a mark followed by whitespace ends a phrase: mid-stream, "1." may be the
            # start of "1.42" (October 3: "rolled 1. 42 meters" was heard as forty-two meters).
            cut = next((m.end() for m in re.finditer(r"[.!?]\s", self.pending)
                        if m.end() >= 25), 0)
            if not cut and len(self.pending) >= 320:
                cut = self.pending.rfind(" ", 0, 320)
                if cut < 1:
                    cut = 320
            if not cut:
                break
            chunks.append(self.pending[:cut].strip())
            self.pending = self.pending[cut:]
        return chunks

    def finish(self) -> str:
        result, self.pending = self.pending.strip(), ""
        return result


@dataclass
class Delivery:
    status: str = "requested"
    completed_text: list[str] = field(default_factory=list)
    first_audio_at: float | None = None
    error: str | None = None
    underruns: int = 0
    medium: str = "audio"
    gestures: list[dict] = field(default_factory=list)
    completed_at: float | None = None
    lights: list[dict] = field(default_factory=list)
    music: str | None = None   # 'started', or why a song he announced did not start.
    completed_reaction: str | None = None  # A wordless phrase, separate from the transcript.

    def complete_phrase(self, text: str) -> str:
        words = plain_text(text)
        if words:
            self.completed_text.append(words)
        elif sound := reaction_sound(text):
            self.completed_reaction = sound
        return words

    @property
    def has_reply(self) -> bool:
        return bool(self.completed_text or self.completed_reaction)


@dataclass(frozen=True)
class MusicCue:
    """Start the music a request prepared ('start') or carry on with the paused song ('resume'), once
    everything queued ahead of it, his announcement above all, has been heard (owner, November 18)."""
    cue: str


# Said in place of a song that would not start, so an announcement is never left hanging.
MUSIC_FAILED_LINE = "Huh. My turntable just skipped. The Music app isn't playing along right now."


@dataclass
class ClonedPhrase:
    """Words performed in another voice: a prepared Take from the voice cloner."""
    text: str
    take: object
    voice: str


@dataclass(frozen=True)
class Sound:
    """A sound effect played between lines (Jeopardy's stings and Final music, October 26). Not words: it is
    never heard text. While it plays the microphone is gated as for his speech, so it is not taken for a person."""
    name: str
    pcm: bytes


class MusicBed:
    """A looping clip under the room: Jeopardy's think music while players answer (October 26). It plays on
    the speech sink without gating the microphone, so answers are still heard, and the output owner stops it
    before anything else plays (one stream at a time). stop(wait=False) is safe from the listening loop.
    start(pcm, at) begins at a byte offset, so a clip stopped for his line can pick up where it was."""
    PIECE = 1024

    def __init__(self, sink, trace=None):
        self.sink, self.trace = sink, trace
        self._thread = None
        self._stop = threading.Event()
        self._cancel = Cancellation()
        self.position = 0   # Offset of the piece last handed to the sink (a little ahead of what is heard).

    @property
    def playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self, pcm: bytes, at: int = 0) -> bool:
        if self.playing or not pcm:
            return False
        self.stop()
        self._stop, self._cancel = threading.Event(), Cancellation()
        stop, cancel = self._stop, self._cancel
        at -= at % 2   # Whole 16-bit samples.
        self.position = first = at if 0 <= at < len(pcm) else 0
        def pieces():
            nonlocal first
            while not stop.is_set():
                for i in range(first, len(pcm), self.PIECE):
                    if stop.is_set():
                        return
                    self.position = i
                    yield pcm[i:i + self.PIECE]
                first = 0
        def run():
            try:
                self.sink.play(pieces(), cancel, lambda at: None, visualize=False)
            except Cancelled:
                pass
            except Exception as exc:   # Music never fails the game.
                if self.trace:
                    self.trace.emit('music_bed_failed', error_type=type(exc).__name__)
        self._thread = threading.Thread(target=run, name='r3x-music-bed', daemon=True)
        self._thread.start()
        return True

    def stop(self, wait=True) -> None:
        """The clip ends where it is and the stream drains its last fraction of a second and stops the way
        every line does. Cutting it off mid-stream is how the board's microphone went silent (September 27,
        AUHAL -50) and, on the third Jeopardy game (October 26), its restart hung and Rex froze, servos and
        all; the cut-off is kept only for a stream that does not drain within a second."""
        thread = self._thread
        self._stop.set()
        if thread is None or not wait:
            return
        thread.join(1.)
        if thread.is_alive():
            self._cancel.event.set()
            thread.join(1.)
        if not thread.is_alive():
            self._thread = None


@dataclass(frozen=True)
class AccentLine:
    """One line in a speaking mode's voice (voice_mode line, October 25); the next is his own again."""
    text: str
    mode: str


@dataclass(frozen=True)
class FortuneLine:
    """The fortune teller's line (owner, November 27): Rex's own voice through fortune_voice's crystal ball,
    a little slower and lower with a soft echo."""
    text: str


class FillerLoop:
    """V2's "thinking" chirps while an impression renders: cycled short effects on the
    speech sink, started only when nothing else is playing and stopped the moment the
    take is ready. Never marks echo risk; the microphone keeps listening."""
    ASSETS = Path(__file__).resolve().parents[2] / 'assets' / 'audio' / 'effects'
    GAIN = .5
    PIECE = 1024

    def __init__(self, sink, trace=None):
        self.sink, self.trace = sink, trace
        self._thread = None
        self._stop = threading.Event()
        self._cancel = Cancellation()

    @classmethod
    def clips(cls):
        import wave
        from array import array
        import random
        clips = []
        for path in sorted(cls.ASSETS.glob('thinking-*.wav')):
            with wave.open(str(path), 'rb') as clip:
                if clip.getnchannels() != 1 or clip.getsampwidth() != 2 or clip.getframerate() != 22050:
                    continue
                samples = array('h', clip.readframes(clip.getnframes()))
                for i in range(len(samples)):
                    samples[i] = int(samples[i] * cls.GAIN)
                clips.append(samples.tobytes())
        random.shuffle(clips)
        return clips

    def start(self):
        try:
            clips = self.clips()
        except (OSError, ValueError):
            clips = []
        if not clips:
            return False
        gap = b'\0' * (2 * 22050 // 2)   # Half a second between chirps.
        def pieces():
            while not self._stop.is_set():
                for clip in clips:
                    for pcm in (clip, gap):
                        for i in range(0, len(pcm), self.PIECE):
                            if self._stop.is_set():
                                return
                            yield pcm[i:i + self.PIECE]
        def run():
            try:
                self.sink.play(pieces(), self._cancel, lambda at: None, visualize=False)
            except Cancelled:
                pass
            except Exception as exc:   # A filler never fails the impression.
                if self.trace:
                    self.trace.emit('filler_sound_failed', error_type=type(exc).__name__)
        self._thread = threading.Thread(target=run, name='r3x-filler', daemon=True)
        self._thread.start()
        return True

    def stop(self, now=False):
        thread, self._thread = self._thread, None
        if thread is None:
            return
        self._stop.set()
        if now:
            self._cancel.event.set()
        thread.join(1.)
        if thread.is_alive():
            self._cancel.event.set()
            thread.join(1.)


# A look waits this long for words already playing (a lead-in is one short line).
INSPECTION_WAIT_SECONDS = 8.
# Owner, October 24: he talks while he rolls, in short lines only. A stop said over his voice is
# harder to catch, so more words than this still to say when a drive starts are said first, and the
# wheels wait for them (one short sentence: about 4 s, a metre at top speed).
ROLLING_WORDS = 14
# His own lines this close to a stretch of captured sound may be in it (the stop check sets them aside).
OWN_LINE_MARGIN_S = 1.


class SpeechMark:
    """Queued behind speech that must be heard before a drive starts; set when reached."""
    def __init__(self):
        self.reached = threading.Event()


def spoken_text(item) -> str:
    """The words of a queued output item (a phrase, a performance, a cloned or canned line)."""
    text = item if isinstance(item, str) else getattr(item, 'text', None)
    return plain_text(text) if isinstance(text, str) else ''


class OutputOwner:
    def __init__(self, tts: TTS, sink: Sink, trace, *, attention=None, gestures=None, inspection=None,
                 speech_motion=None, leds=None, robot=None, drive=None, cloner=None):
        self.tts, self.sink, self.trace = tts, sink, trace
        self.cloner = cloner     # Optional voice cloner for model-chosen impressions.
        self.voice_clones = None # ElevenLabs clones for "impersonate me" (November 19); set at composition.
        self.attention = attention
        self.gestures = gestures
        self.embodiment = None   # Session binds the state owner when present.
        self.inspection = inspection
        self.robot = robot
        self.speech_motion = speech_motion
        self.leds = leds
        self.drive = drive
        self.drive_unavailable = None  # Reason when configured wheels failed to start.
        self._motion_lock = threading.Lock()
        self.active = threading.Event()
        self.echo_until = 0.
        self._onset_until = 0.
        # Talking motion and the drive (owner, October 24: he talks while he rolls). A line's
        # full talking motion holds the motion resource; beside a drive only the visor moves and
        # the drive keeps the resource.
        self._talk_guard = threading.Lock()
        self._talk = None          # 'full' or 'visor' while a line's talking motion runs.
        # An expression started beside a line (express): its workers, whether a line is playing, and
        # whether one of them handed the line its talking motion back.
        self._expressing = []
        self._expressions_due = 0   # Reserve the handoff before spawning an expression worker.
        self._resume_guard = threading.Lock()
        self._line_playing = False
        self._quiet_line = False
        self._talk_resumed = False
        # The feeling this reply's expression carries, shown on the lights too (owner, November 15):
        # a light pattern name while it lasts. The guard keeps a line starting its lights and an
        # expression arriving beside it from missing each other.
        self._feeling = None
        self._feeling_guard = threading.Lock()
        self._driving = False
        self._social_cancel = None
        self._saying = None        # The output item being said now.
        self.lines = deque(maxlen=8)   # [started, ended or None, words] of his recent lines.
        self.bed = None            # MusicBed under the room (Jeopardy), stopped before anything plays.
        self.music = None          # music.AppleMusic: paused before he talks, started after an announcement.

    def execute_inspection(self, request, cancel, valid):
        if self.inspection is None:
            raise ProviderFailure('InspectionUnavailable')
        # October 16 (511ce677): both looks failed at once because the lead-in ("Let me look.")
        # was still playing with its talking motion. Wait for it, briefly, instead.
        deadline = time.monotonic() + INSPECTION_WAIT_SECONDS
        while not self._motion_lock.acquire(timeout=.05):
            cancel.check()
            if time.monotonic() > deadline:
                return {'request_id':request.request_id,'status':'failed','medium':'simulation',
                        'stage':'movement','motion_status':'not_completed','reason':'MotionResourceBusy'}, ()
        try:
            return self.inspection.execute(request,cancel,valid)
        finally:
            self._motion_lock.release()

    def execute_pose(self, name, cancel, request_id, *, hold_pose=True, delivery=None, turn_id=None):
        if self.robot is None: raise ProviderFailure('RobotPoseUnavailable')
        with self._motion_lock:
            cancel.check()
            if name == 'wink':
                self._wink_eye(delivery, turn_id or request_id)   # One eye dark as the head cocks.
            return self.robot.execute_pose(name,cancel,request_id,**({} if hold_pose else {'hold_pose':False}))

    def _wink_eye(self, delivery, turn_id):
        """Owner, November 21: a wink is one eye dark for a moment (the LED board times it) as the head
        cocks slightly. A dark board never stops the move; with no lights the head still cocks."""
        if self.leds is None:
            return
        try:
            self.leds.wink()
            status, reason = 'commands_sent', None
        except Exception as exc:
            status, reason = 'failed', str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__
        if delivery is not None:
            self._light_result(delivery, turn_id, None, status, reason, pattern='wink')
        else:
            self.trace.emit('led_delivery', turn_id=turn_id, request_id=turn_id+':feeling', pattern='wink', status=status,
                            reason=reason, at=self.trace.clock(), medium='serial', evidence='commands_only_display_unverified')

    def sentry_motion(self, move, cancel, wait=0.):
        """A sentry body move (robot_servos.sentry_*), never while talking motion or another move owns
        the servos. Returns its receipt, or None when the motion resource stayed busy."""
        if self.robot is None:
            raise ProviderFailure('RobotPoseUnavailable')
        acquired = self._motion_lock.acquire(timeout=wait) if wait else self._motion_lock.acquire(blocking=False)
        if not acquired:
            return None
        try:
            cancel.check()
            return move(self.robot, cancel)
        finally:
            self._motion_lock.release()

    def execute_attention(self, intent, cancel):
        if self.attention is None:
            raise ProviderFailure('AttentionUnavailable')
        cancel.check()
        if not self._motion_lock.acquire(blocking=False):
            raise ProviderFailure('MotionResourceBusy')
        try:
            receipt = self.attention.execute(intent, cancel)
            cancel.check()
            return receipt
        finally:
            self._motion_lock.release()

    def _gesture(self, performance, cancel, turn_id, delivery):
        from dataclasses import asdict, replace
        from .performance import GestureReceipt
        gesture = performance.gesture
        started = self.trace.clock()
        acquired = False
        try:
            cancel.check()
            if started >= gesture.expires_at or not performance.valid():
                raise ProviderFailure('GestureEvidenceStale')
            if gesture.primitive == 'wink':
                self._wink_eye(delivery, turn_id)   # The eye winks even if the head cannot move.
            if self.gestures is None:
                raise ProviderFailure('GestureUnavailable')
            acquired = self._motion_lock.acquire(blocking=False)
            if not acquired:
                raise ProviderFailure('MotionResourceBusy')
            # Speech commitment must not exempt a later physical gesture from
            # human priority or target freshness. Its token does not erase heard audio.
            def gesture_allowed():
                cancel.check()
                return performance.valid()
            motion_cancel = Cancellation(guard=gesture_allowed)
            if self.embodiment:
                version = self.embodiment.begin_gesture(turn_id)
                gesture = replace(gesture, follow_through=self.embodiment.signature(
                    Feeling.for_gesture(gesture.primitive, gesture.intensity)))
            receipt = self.gestures.execute(gesture, motion_cancel)
            motion_cancel.check()
            cancel.check()
            if not performance.valid():
                raise ProviderFailure('GestureEvidenceStale')
            if (not isinstance(receipt, GestureReceipt) or receipt.request_id != gesture.request_id or
                receipt.medium != getattr(self.gestures,'medium','simulation') or
                not started <= receipt.at <= self.trace.clock() or receipt.at >= gesture.expires_at):
                raise ProviderFailure('InvalidGestureReceipt')
            if receipt.status in ('rejected', 'failed', 'cancelled'):
                raise ProviderFailure(receipt.reason or receipt.status)
            if receipt.status != ('pulses_reached' if receipt.medium=='controller' else 'simulated'):
                raise ProviderFailure('InvalidGestureReceipt')
            performance.delivered()
            if self.embodiment:
                self.embodiment.delivered(version, turn_id, gesture.request_id, gesture.follow_through,
                                          signature_moved=receipt.signature_moved)
        except Cancelled:
            receipt = GestureReceipt(gesture.request_id, 'cancelled', self.trace.clock(), medium=getattr(self.gestures,'medium','simulation'), reason='TurnCancelled')
        except Exception as exc:
            receipt = GestureReceipt(gesture.request_id, 'failed', self.trace.clock(),
                medium=getattr(self.gestures,'medium','simulation'), reason=str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
        finally:
            if acquired:
                self._motion_lock.release()
        row = {**asdict(receipt), 'primitive':gesture.primitive, 'target':gesture.target,
               'intensity':gesture.intensity, 'timing':performance.timing}
        delivery.gestures.append(row)
        self.trace.emit('gesture_delivery', turn_id=turn_id, **row)
        cancel.check()

    def express(self, performance, cancel, turn_id, delivery):
        """Start an expression now, beside whatever line is being made or played.

        Owner, November 15: told he had new wheels, he showed nothing. A line whose words stream ahead
        of the rest of its tool call had its expression queued behind those words, so in about half of
        the October gestures the feeling showed after the line was over. The line's talking motion
        gives way to the expression and takes over again when it ends; run() waits for it."""
        def work():
            try:
                with self._talk_guard:
                    swaying = self._talk == 'full'
                if swaying:
                    self._stop_talking(turn_id, False)
                self._gesture_with_lights(performance, cancel, turn_id, delivery)
            except Cancelled:
                return
            finally:
                with self._talk_guard:
                    self._expressions_due -= 1
            with self._resume_guard:
                if self._line_playing and not self._talk_resumed and not cancel.event.is_set():
                    self._talk_resumed = self._start_talking(turn_id, cancel)
        worker = threading.Thread(target=work, name='r3x-expression', daemon=True)
        with self._talk_guard:
            self._expressions_due += 1
        self._expressing.append(worker)
        try:
            worker.start()
        except Exception:
            self._expressing.remove(worker)
            with self._talk_guard:
                self._expressions_due -= 1
            raise

    def _feeling_of(self, performance):
        """The light pattern for an expression's feeling, or None for a plain one or no lights."""
        return FEELING_LIGHTS.get(performance.gesture.primitive) if self.leds and performance else None

    def _gesture_with_lights(self, performance, cancel, turn_id, delivery):
        """An expression that is not a line's own start: beside a line already being said the line's
        lights change to its feeling, and with no line playing the eyes, mouth glow and chest react
        for as long as the move takes. Later phrases of this reply keep the feeling."""
        feeling, token = self._feeling_of(performance), None
        if feeling:
            try:
                with self._feeling_guard:
                    self._feeling = feeling
                    changed = self.leds.feel(feeling)
                    token = None if changed else self.leds.react(feeling)
                if changed:
                    self._light_result(delivery, turn_id, None, 'commands_sent', pattern=feeling)
            except Exception as exc:
                self._light_result(delivery, turn_id, None, 'failed',
                                   str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__, pattern=feeling)
        try:
            self._gesture(performance, cancel, turn_id, delivery)
        finally:
            if token is not None:
                self._finish_lights(token, None, delivery, turn_id, pattern=feeling)

    def _light_result(self, delivery, turn_id, request, status, reason=None, pattern=None):
        row = dict(request_id=request.request_id if request else turn_id+(':feeling' if pattern else ':speaking'),
            pattern=request.pattern if request else pattern or 'neutral',status=status,reason=reason,
            at=self.trace.clock(),medium='serial',evidence='commands_only_display_unverified')
        delivery.lights.append(row)
        self.trace.emit('led_delivery',turn_id=turn_id,**row)

    def _begin_lights(self, light, cancel, feeling=None):
        cancel.check()
        if not self.leds: raise ProviderFailure('LEDUnavailable')
        if light and (not light.valid() or self.trace.clock()>=light.request.expires_at):
            raise ProviderFailure('StaleLEDRequest')
        return self.leds.begin(light.request.pattern if light else feeling or 'neutral',
            speaking=light is None or light.timing=='during_speech',
            request=light.request if light else None)

    def _finish_lights(self, token, light, delivery, turn_id, status=None, pattern=None):
        try:
            result = self.leds.finish(token)
            self._light_result(delivery,turn_id,light.request if light else None,
                status if result=='commands_sent' and status else result, pattern=pattern)
        except Exception as exc:
            self._light_result(delivery,turn_id,light.request if light else None,'failed',
                               str(exc) if isinstance(exc,ProviderFailure) else type(exc).__name__, pattern=pattern)

    def _light_demo(self, light, cancel, delivery, turn_id):
        token = None
        status = None
        try:
            if light.request.pattern=='blink':
                result = self.leds.blink(light.request,cancel,light.valid)
                self._light_result(delivery,turn_id,light.request,result)
                return
            token = self._begin_lights(light,cancel)
            deadline = self.leds.clock()+light.request.duration
            while self.leds.clock()<deadline:
                cancel.check()
                if not light.valid(): raise ProviderFailure('StaleLEDRequest')
                self.leds.wait(min(.05,deadline-self.leds.clock()))
        except Cancelled:
            status = 'cancelled'
            if token is None:
                self._light_result(delivery,turn_id,light.request,status)
        except Exception as exc:
            status = 'failed'
            if token is None:
                self._light_result(delivery,turn_id,light.request,status,type(exc).__name__)
        finally:
            if token is not None: self._finish_lights(token,light,delivery,turn_id,status)
        cancel.check()

    def await_take(self, take, cancel: Cancellation, *, filler: bool, timeout: float = 60.) -> bool:
        """Wait for a prepared cloned take; play the thinking filler meanwhile when asked.

        The caller has let any preceding phrase finish, so the sink is free for the
        filler. Returns True when the take rendered; False carries take.error.
        """
        loop = None
        deadline = time.monotonic() + timeout
        try:
            while not take.ready.wait(.05):
                cancel.check()
                if time.monotonic() > deadline:
                    take.close()
                    take.error = take.error or 'ImpersonationPreparationTimeout'
                    return False
                if filler and loop is None and not self.active.is_set():
                    loop = FillerLoop(self.sink, self.trace)
                    if not loop.start():
                        loop = None
                        filler = False
            cancel.check()
            return take.error is None
        finally:
            if loop is not None:
                loop.stop(now=cancel.event.is_set())

    def note_possible_speech(self) -> None:
        # Five microphone frames of grace, renewed by speech. Even during
        # motion, let VAD accumulate evidence before we mark input as echo.
        self._onset_until = time.monotonic() + .16

    def _wait_for_onset(self, cancel: Cancellation, turn_id: str) -> None:
        start = time.monotonic()
        if start >= self._onset_until or cancel.is_committed():
            return
        self.trace.emit("playback_deferred", turn_id=turn_id, reason="possible_speech")
        # Allow the normal 0.5 s continuation test to run. Noise alone
        # cannot cancel a reply or hold the output worker indefinitely.
        while time.monotonic() < min(self._onset_until, start + .65):
            cancel.event.wait(.01)
            cancel.check()

    def echo_risk(self) -> bool:
        return self.active.is_set() or self.trace.clock() < self.echo_until

    def music_audible(self) -> bool:
        """A song from the Music app is coming out of his speaker."""
        return bool(self.music is not None and self.music.audible)

    def _music_gives_way(self) -> None:
        """One stream at a time: a line of his pauses the song, which plays again when the talk is quiet."""
        if self.music is not None:
            self.music.hold_for_talk('his_line')

    def _start_music(self, cue, cancel, turn_id, delivery) -> bool:
        """The song after his announcement. False when it did not start (the cover line is said instead)."""
        if self.music is None:
            delivery.music = 'MusicUnavailable'
            self.trace.emit('music_cue', turn_id=turn_id, cue=cue.cue, status='unavailable')
            return False
        began = self.trace.clock()
        try:
            state = self.music.begin(cue.cue, cancel)
        except ProviderFailure as exc:
            delivery.music = str(exc)
            self.trace.emit('music_cue', turn_id=turn_id, cue=cue.cue, status='failed', reason=str(exc),
                            seconds=round(self.trace.clock() - began, 2))
            return False
        delivery.music = 'started'
        self.trace.emit('music_cue', turn_id=turn_id, cue=cue.cue, status='started', state=state,
                        seconds=round(self.trace.clock() - began, 2))
        return True

    def cancel(self) -> None:
        if self.embodiment:
            self.embodiment.clear()
        social = self._social_cancel
        if social is not None:
            social.event.set()
        if self.drive:
            self.drive.cancel()  # Stop the wheels first; speech cancellation follows.
        if self.speech_motion:
            self.speech_motion.cancel()
        self.sink.cancel()
        interrupt = getattr(self.tts, 'interrupt', None)
        if interrupt:
            interrupt()   # A stalled network read must not outlive a stop or shutdown.

    def words_ahead(self, phrases: Queue) -> int:
        """Words still to be said before anything queued now: the line being said (all of it) and the queue."""
        with phrases.mutex:
            queued = list(phrases.queue)
        return sum(len(spoken_text(item).split()) for item in (self._saying, *queued) if item is not None)

    def said_between(self, start: float, end: float) -> str:
        """Rex's own words in the lines playing (or about to) between these times."""
        return ' '.join(words for began, ended, words in list(self.lines)
                        if began <= end + OWN_LINE_MARGIN_S and (ended is None or ended >= start - OWN_LINE_MARGIN_S))

    def start_drive(self, action, phrases: Queue, cancel: Cancellation, turn_id: str) -> None:
        """Run a drive plan beside speech (owner, October 24: he talks while he rolls).

        The arms tuck and the wheels start while the line already playing goes on, and later
        lines play while he rolls. When more than ROLLING_WORDS are still to be said, they are
        said first and the wheels wait, as before. action.done is set once the drive is over."""
        mark = None
        if self.words_ahead(phrases) > ROLLING_WORDS:
            mark = SpeechMark()
            put_phrase(phrases, mark, cancel)
        threading.Thread(target=self._drive, args=(action, cancel, turn_id, mark),
                         name='r3x-drive', daemon=True).start()

    def social_drive(self, plan, ready):
        """Run on the runtime worker. A spontaneous turn never waits for or displaces a performance."""
        from .drive import DriveAction
        action = DriveAction(plan)
        cancel = Cancellation()
        self._social_cancel = cancel
        try:
            self._drive(action, cancel, None, ready=ready)
            return action.receipt
        finally:
            self._social_cancel = None

    def _drive(self, action, cancel, turn_id, mark=None, *, ready=None):
        from .drive import DriveReceipt
        owned = False
        try:
            if mark is not None:
                while not mark.reached.wait(.05):
                    cancel.check()
            if self.drive is None:
                action.receipt = DriveReceipt(action.plan.request_id, 'failed', 'DriveUnavailable')
                return
            with self._talk_guard:
                if ready is not None:
                    if self._talk or self._expressions_due or not self._motion_lock.acquire(blocking=False):
                        action.receipt = DriveReceipt(action.plan.request_id, 'refused', 'MotionResourceBusy')
                        return
                    owned = self._driving = True
                elif self._talk == 'full':
                    # A line is playing with its full talking motion: the head and arms are the
                    # drive's now, the visor carries the rest of the line.
                    try:
                        self.speech_motion.stop()
                    except Exception as exc:
                        self.trace.emit('talking_motion', turn_id=turn_id, status='failed', reason=type(exc).__name__)
                    else:
                        self._talk, owned, self._driving = None, True, True   # Its motion resource passes on.
                        self._talk_beside_drive(turn_id, cancel)
            if not owned:
                owned = self._motion_lock.acquire(timeout=5.)
                if not owned:
                    action.receipt = DriveReceipt(action.plan.request_id, 'refused', 'MotionResourceBusy')
                    return
                with self._talk_guard:
                    self._driving = True
            if ready is not None:
                if not ready():
                    action.receipt = DriveReceipt(action.plan.request_id, 'cancelled', 'SocialTurnNoLongerCurrent')
                    return
                cancel.check()
            action.receipt = self.drive.execute(action.plan, cancel)
        except Cancelled:
            action.receipt = DriveReceipt(action.plan.request_id, 'cancelled', 'stop_requested')
        except Exception as exc:
            action.receipt = DriveReceipt(action.plan.request_id, 'failed',
                                          str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
        finally:
            with self._talk_guard:
                if owned:
                    self._driving = False
                    self._motion_lock.release()
            action.done.set()

    def _talk_beside_drive(self, turn_id, cancel) -> bool:
        """Visor-only talking motion for a line beside a drive (the caller holds _talk_guard)."""
        try:
            cancel.check()
            self.speech_motion.start(turn_id, cancel, visor_only=True)
        except Exception as exc:
            self.trace.emit('talking_motion', turn_id=turn_id, status='failed', reason=type(exc).__name__)
            return False
        self._talk = 'visor'
        return True

    def _start_talking(self, turn_id, cancel, cue=None) -> bool:
        """Talking motion for a line that began playing; True when this line now owns it."""
        if not self.speech_motion:
            return False
        with self._talk_guard:
            if self._talk:
                return False   # A worker that would not stop keeps the resource reserved.
            if self._driving:
                return self._talk_beside_drive(turn_id, cancel)
            if self._expressions_due or not self._motion_lock.acquire(blocking=False):
                return False
            try:
                cancel.check()
                self.speech_motion.start(turn_id, cancel, quiet=self._quiet_line, cue=cue)
            except Exception as exc:
                self._motion_lock.release()
                self.trace.emit('talking_motion', turn_id=turn_id, status='failed', reason=type(exc).__name__)
                return False
            self._talk = 'full'
            return True

    def _stop_talking(self, turn_id, finished) -> None:
        """The line ended: its talking motion stops (finished: it played to its end)."""
        from dataclasses import asdict
        with self._talk_guard:
            talk = self._talk
            if talk is None:
                return
            try:
                motion_receipt = self.speech_motion.stop(finished=finished)
            except Exception as exc:
                # Keep the resource reserved if the worker did not stop.
                self.trace.emit('talking_motion', turn_id=turn_id, status='failed', reason=type(exc).__name__)
                return
            self._talk = None
            if talk == 'full':
                self._motion_lock.release()
        if motion_receipt:
            self.trace.emit('talking_motion', turn_id=turn_id, **asdict(motion_receipt))

    def _play_sound(self, sound: Sound, cancel: Cancellation, turn_id: str) -> None:
        """A sound effect: the room's microphone is gated while it plays, as for his speech."""
        if self.bed is not None:
            self.bed.stop()
        self._music_gives_way()
        def pieces():
            for i in range(0, len(sound.pcm), 4096):
                cancel.check()
                if i == 0:
                    self.active.set()
                yield sound.pcm[i:i + 4096]
        played = False
        try:
            self.sink.play(pieces(), cancel, lambda at: None, visualize=False)
            played = not cancel.event.is_set()
        finally:
            self.echo_until = self.trace.clock() + .3
            self.active.clear()
            self.trace.emit('sound_played', turn_id=turn_id, sound=sound.name, completed=played,
                            seconds=round(len(sound.pcm) / 2 / 22050, 2))

    def run(self, phrases: Queue, cancel: Cancellation, turn_id: str, delivery: Delivery) -> None:
        performance = None
        light = None
        sounds = getattr(self.drive, 'sounds', None)   # The wheels' whir shares this sink.
        hushed = False
        try:
            while True:
                self._saying = None
                cancel.check()
                try:
                    text = phrases.get(timeout=.05)
                except Empty:
                    if hushed:
                        sounds.resume()   # Nothing more to say for now: the whir comes back.
                        hushed = False
                    continue
                if text is None:
                    break
                if isinstance(text, SpeechMark):
                    text.reached.set()   # Everything ahead of it was said: a waiting drive may go.
                    continue
                if isinstance(text, Sound):
                    if sounds and not hushed:
                        sounds.hush()
                        hushed = True
                    self._play_sound(text, cancel, turn_id)
                    continue
                if isinstance(text, MusicCue):
                    if self._start_music(text, cancel, turn_id, delivery):
                        continue
                    text = MUSIC_FAILED_LINE   # Never an announcement left hanging over silence.
                self._saying = text
                light = text if isinstance(text,LightPerformance) else None
                if light:
                    text = light.text or ''
                    if light.timing=='before_speech':
                        self._light_demo(light,cancel,delivery,turn_id)
                        light = None
                    if not text:
                        delivery.status,delivery.medium = 'suppressed','none'
                        continue
                performance = text if isinstance(text, Performance) else None
                if performance:
                    text = performance.text
                cloned = text if isinstance(text, ClonedPhrase) else None
                if cloned:
                    text = cloned.text
                accent = text if isinstance(text, AccentLine) else None
                if accent:
                    text = accent.text
                fortune = text if isinstance(text, FortuneLine) else None
                if fortune:
                    text = fortune.text
                prerecorded = getattr(text, 'pcm', None)   # Cached canned line (the ready line, an out-of-credit notice).
                if prerecorded is not None:
                    text = text.text
                # Only a validated standalone recording can carry this private playback tag.
                if prerecorded is None or reaction_sound(text) not in REVIEWED:
                    text = speech_text(text)
                if not text:
                    if performance:
                        # Its words were already streamed ahead as plain phrases (October 14,
                        # step 5): the gesture follows them on its own.
                        try:
                            self._gesture_with_lights(performance, cancel, turn_id, delivery)
                        except ProviderFailure as exc:
                            self.trace.emit('gesture_failed', turn_id=turn_id, reason=str(exc))
                    continue
                self.trace.emit("speech_generated", turn_id=turn_id, text=text,
                                **({'voice': cloned.voice} if cloned else {}),
                                **({'voice_mode': accent.mode} if accent else {}),
                                **({'delivery': 'fortune_teller'} if fortune else {}))
                quiet, cue = voice_motion(text)
                synthesis_at = self.trace.clock()
                first_pcm_at = None
                talking_started = False
                light_token = None
                light_attempted = False
                playing, talking_lock = False, threading.Lock()
                def start_talking(cue=None):
                    nonlocal talking_started
                    if not talking_started:
                        talking_started = self._start_talking(turn_id, cancel, cue)
                gesture_worker = None
                gesture_pending = False
                line_feeling = None       # The light pattern this line began in, for its receipt.
                if performance and performance.timing == 'with_speech' and not light:
                    with self._feeling_guard:
                        self._feeling = self._feeling_of(performance) or self._feeling
                if performance and performance.timing == 'with_speech':
                    # October 11: finishing the gesture before asking for audio delayed
                    # first audio by about 2.6 s. The gesture now runs while the line is
                    # synthesized and played; talking motion takes over once it ends.
                    gesture_pending = True
                    def gesture_alongside(performance=performance):
                        nonlocal gesture_pending
                        try:
                            self._gesture(performance, cancel, turn_id, delivery)
                        except Cancelled:
                            return
                        with talking_lock:
                            gesture_pending = False
                            if playing and not cancel.event.is_set():
                                start_talking()
                    gesture_worker = threading.Thread(target=gesture_alongside, name='r3x-gesture', daemon=True)
                    gesture_worker.start()
                if self.leds: self.leds.clear_pcm()
                def chunks():
                    nonlocal first_pcm_at
                    stream = (iter((prerecorded,)) if prerecorded is not None else
                              cloned.take.chunks(cancel) if cloned else
                              self.tts.synthesize(text,cancel,mode=accent.mode) if accent else self.tts.synthesize(text,cancel))
                    if fortune:
                        from .fortune_voice import crystal_ball
                        stream = crystal_ball(stream, getattr(self.tts, 'sample_rate', 22050))
                    try:
                        for chunk in stream:
                            cancel.check()  # Speech may have resumed during the TTS request.
                            if first_pcm_at is None:
                                self._wait_for_onset(cancel, turn_id)
                                while cancel.checking_voice.is_set() and not cancel.is_committed():
                                    cancel.event.wait(.01)
                                    cancel.check()
                                first_pcm_at = self.trace.clock()
                                # Network generation is silent. Gate capture only
                                # once PCM can enter the playback queue.
                                self.active.set()
                                self.trace.emit("tts_first_pcm",turn_id=turn_id,tts_first_pcm_seconds=first_pcm_at-synthesis_at)
                            yield chunk
                    finally:
                        close = getattr(stream,"close",None)
                        if close:
                            close()
                def started(at):
                    nonlocal light_token, light_attempted, playing, line_feeling
                    if self.embodiment:
                        self.embodiment.playback(turn_id)
                    delivery.first_audio_at = delivery.first_audio_at or at
                    delivery.status = "started"
                    self.trace.emit("playback_started", turn_id=turn_id, at_device=at,
                                    playback_queue_seconds=at-first_pcm_at if first_pcm_at is not None else None)
                    if self.leds:
                        light_attempted = True
                        try:
                            with self._feeling_guard:
                                line_feeling = None if light else self._feeling
                                light_token = self._begin_lights(light,cancel,line_feeling)
                        except Exception as exc:
                            self._light_result(delivery,turn_id,light.request if light else None,'failed',
                                               str(exc) if isinstance(exc,ProviderFailure) else type(exc).__name__,pattern=line_feeling)
                    if cue is VocalCue.KNOWING and not (light or performance or self._expressing or line_feeling or self._driving):
                        self._wink_eye(delivery, turn_id)
                    with talking_lock:
                        playing = True
                        with self._resume_guard:
                            # Only quiet survives an explicit gesture taking over mid-line.
                            # A late hand-back must never replay the opening accent.
                            self._quiet_line = quiet
                            self._line_playing = True
                        if not gesture_pending:
                            start_talking(None if performance or self._expressing else cue)
                played_out = False   # The whole line played: talking motion winds down, not freezes.
                if self.bed is not None:
                    self.bed.stop()   # One stream at a time: the think music gives way to him.
                self._music_gives_way()
                if sounds and not hushed:
                    sounds.hush()   # Owner, October 24: the whir goes quiet while he talks.
                    hushed = True
                line = [synthesis_at, None, plain_text(text)]
                self.lines.append(line)   # His own words, set aside when stop is listened for over them.
                try:
                    receipt = self.sink.play(chunks(), cancel, started)
                    played_out = not cancel.event.is_set()
                finally:
                    line[1] = self.trace.clock()
                    with talking_lock:
                        playing = False
                    if light_token is not None:
                        self._finish_lights(light_token,light,delivery,turn_id,
                            'cancelled' if cancel.event.is_set() else None,pattern=line_feeling)
                    elif light and not light_attempted:
                        self._light_result(delivery,turn_id,light.request,'cancelled','PlaybackNotStarted')
                    with self._resume_guard:
                        self._line_playing = self._quiet_line = False
                        resumed, self._talk_resumed = self._talk_resumed, False
                    if talking_started or resumed:   # Its own, or handed back after an expression.
                        self._stop_talking(turn_id, played_out)
                    if first_pcm_at is not None:
                        self.echo_until = self.trace.clock() + .3
                    self.active.clear()
                    if gesture_worker is not None:
                        gesture_worker.join()
                    if hushed and phrases.empty():
                        sounds.resume()
                        hushed = False
                if not plain_text(text):   # No words. A sound alone needs a completed playback receipt.
                    if not played_out:
                        raise Cancelled()
                    if first_pcm_at is None or receipt.frames <= 0:
                        raise ProviderFailure('EmptySpeech')
                words = delivery.complete_phrase(text)
                delivery.completed_at = receipt.completed_at
                delivery.underruns += receipt.underruns
                self.trace.emit("phrase_completed", turn_id=turn_id, text=words,
                                frames=receipt.frames, underruns=receipt.underruns,
                                completed_at=receipt.completed_at, **({'voice': cloned.voice} if cloned else {}))
                cancel.check()
                if performance and performance.timing == 'after_speech':
                    self._gesture_with_lights(performance, cancel, turn_id, delivery)
                performance = None
            cancel.check()
            if delivery.status != "suppressed":
                delivery.status = "completed" if delivery.has_reply or delivery.music == 'started' else "failed"
            if delivery.status == "failed":
                delivery.error = "EmptySpeech"
        except Cancelled:
            delivery.status = "interrupted"
        except Exception as exc:
            delivery.status = "failed"
            delivery.error = str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__
            cancel.event.set()  # Stop further model text on output failure.
        finally:
            if performance and not any(r['request_id']==performance.gesture.request_id for r in delivery.gestures):
                from dataclasses import asdict
                from .performance import GestureReceipt
                row = {**asdict(GestureReceipt(performance.gesture.request_id, 'cancelled', self.trace.clock(),
                        medium=getattr(self.gestures,'medium','simulation'), reason='SpeechNotCompleted')), 'primitive':performance.gesture.primitive,
                        'target':performance.gesture.target,'intensity':performance.gesture.intensity,
                        'timing':performance.timing}
                delivery.gestures.append(row)
                self.trace.emit('gesture_delivery',turn_id=turn_id,**row)
            self.active.clear()
            self._saying = None
            workers, self._expressing = self._expressing, []
            for worker in workers:
                worker.join()   # An expression started beside the line: its receipt belongs to this delivery.
            if self.embodiment:
                # A feeling shown without a word (session._flicker) lingers like one that came with a line.
                shown = delivery.status == 'suppressed' and any(
                    g['status'] in ('pulses_reached', 'simulated') for g in delivery.gestures)
                self.embodiment.finish(turn_id, (delivery.status == 'completed' or shown) and not cancel.event.is_set())
            with self._feeling_guard:
                felt, self._feeling = self._feeling, None   # The feeling lasts the reply, no longer...
            if felt and self.leds:
                try:
                    self.leds.settle()                       # ...and the eyes do not keep it after.
                except ProviderFailure as exc:
                    self.trace.emit('led_settle_failed', turn_id=turn_id, reason=str(exc))
            if hushed:
                sounds.resume()
            self.trace.emit("delivery", turn_id=turn_id, status=delivery.status,
                            medium=delivery.medium,
                            completed_text=" ".join(delivery.completed_text), error=delivery.error,
                            completed_reaction=delivery.completed_reaction,
                            partial_phrase_text=None, underruns=delivery.underruns)


def put_phrase(queue: Queue, value: str | Performance | None, cancel: Cancellation) -> None:
    while True:
        cancel.check()
        try:
            queue.put(value, timeout=.05)
            return
        except Full:
            continue


class TextOutput:
    """Explicit silent replay output. Never creates an audio delivery receipt."""
    # No hardware adapters: the session reads these like OutputOwner's (October 10: the
    # hosted drive-planning check failed every turn on a missing 'attention').
    attention = gestures = inspection = drive = music = None

    def __init__(self,trace):
        self.trace = trace

    def music_audible(self):
        return False

    def cancel(self):
        pass

    def run(self,phrases,cancel,turn_id,delivery):
        if delivery.status != "suppressed":
            delivery.medium = "text"
        try:
            while True:
                cancel.check()
                try:
                    value = phrases.get(timeout=.05)
                except Empty:
                    continue
                if value is None:
                    break
                if isinstance(value, Sound):
                    self.trace.emit("sound_played", turn_id=turn_id, sound=value.name, completed=False, medium="text")
                    continue
                if isinstance(value, MusicCue):
                    # Replay and scenarios play nothing; a test's music stand-in records the cue.
                    music = getattr(self, 'music', None)
                    try:
                        if music is None:
                            raise ProviderFailure('MusicUnavailable')
                        music.begin(value.cue, cancel)
                        delivery.music = 'started'
                    except ProviderFailure as exc:
                        delivery.music = str(exc)
                    self.trace.emit('music_cue', turn_id=turn_id, cue=value.cue, status=delivery.music, medium='text')
                    continue
                words = delivery.complete_phrase(value)
                self.trace.emit("text_reply", turn_id=turn_id, text=words, audio_played=False,
                                completed_reaction=delivery.completed_reaction)
            if delivery.status != "suppressed":
                delivery.status = "completed" if delivery.has_reply or delivery.music == 'started' else "failed"
        except Cancelled:
            delivery.status = "interrupted"
