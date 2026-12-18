"""Idle life: slow, staggered movement through the sole servo executor whenever Rex is not talking.

Owner, October 3 (run 30ec1b04): between lines Rex sat motionless, then every servo moved
at once (one request every 4-9 s of quiet, cancelled by most noises: 15 moves in ten
minutes). Each body part now keeps its own unhurried rhythm, and a phrase moves the one
to three parts that are due, each starting a little after the last, with a short breath
between phrases. The head belongs to the gaze:

- following people (the default): it keeps the nearest face in view with V2's
  proportional centring (gain 0.5 and a dead zone, hardware/servos.py at fb96f08), framed
  in the upper part of the picture so the camera sees the person and not only their face,
  and breaks eye contact with a side glance every 7-13 s (V2's gaze engine). The owner
  found V2's constant tracking creepy.
- a fresh peripheral cue can borrow the head for one brief look between exchanges.
  A completed glance returns toward the previous heading unless higher priority work intervenes.
- holding a direction: after the conversation model chose where to look (look_left,
  look_down, a silent look), the head stays there with small living movement until the
  model looks back at people, someone speaks, or DIRECTION_SECONDS pass. A look a person
  asked for stays as long as the servo owner holds it (October 23), speech included.
- listening (listen): once a person has finished and what they said is understood, the head
  cocks to one side and a touch down wherever the gaze points, for LISTEN_HOLD_SECONDS or until
  he answers. Owner, November 24: this cue had been a request of its own that held every other
  servo still, so he sat frozen from the moment a person spoke until his answer; the arms now go
  on moving gently beside it. While a person is talking idle is still stopped (note_speech).

With nobody in view it looks around the room. This aims the head only; it attributes no
speaker and identifies nobody.
"""
from dataclasses import asdict
import math
import random
import threading

from .contracts import Cancellation, ProviderFailure
from .drive_space import neck_pulse
from .gaze import FACE_Y, framing_pitch
from .peripheral import GLANCE_DEG as PERIPHERAL_DEG
from .servo_poses import (DRIVE_HEAD, HEAD, HEAD_PAIR, HEAD_SMALL, IDLE_CHANNELS, LISTEN_DIP, LISTEN_HOLD_SECONDS,
                          LISTEN_TILT, LOOK_NECK_DEG, NECK_CENTER, NECK_PER_DEG, PITCH_SMALL, TILT_SMALL,
                          IdlePhrase, feeling_targets, degrees_from_pitch, head_pose, head_pulses, pitch_from_degrees)
from .servos import ServoRequest

# Seconds between one part's moves. An arm moves all of its joints together (owner,
# October 12), so each arm is one part.
# The head keeps a short rhythm while the arms rest independently. During a bout
# the poker arm still sways in each phrase so its tail motion stays continuous.
PART_SECONDS = {'head': (.75, 1.4), 'visor': (4., 9.), 'hero': (3.5, 6.5), 'poker': (0., 0.),
                'throttle': (3., 5.5)}
# The hero arm's shoulder joins its move at most this often: it carries the microphone
# array, and each swing invalidates the bearing and the voice-learning hold.
SWING_SECONDS = (30., 60.)
# Owner, October 13 (later): constant swaying was too much. The tail sways back and forth
# for a bout, settles back to its awake pose, rests still, then sways again.
TAIL_SWAY_SECONDS = (10., 25.)
TAIL_REST_SECONDS = (25., 50.)
# Owner, October 21: the throttle arm held half-raised looks like a person straining. It moves
# in short bouts (between bouts it was the old 5-11 s rhythm), then lowers and rests.
THROTTLE_BOUT_MOVES = (1, 3)
THROTTLE_REST_SECONDS = (11., 20.)
# Owner, October 21: when a line ended every arm froze for seconds; it read as alive, then
# suddenly not. The arms run on, then idle carries the liveliness of talking and lets it fade:
# energy 1 as speech ends, e^(-t/AFTER_SPEECH_SECONDS) after, shortening part rhythms and moves.
AFTER_SPEECH_SECONDS = 6.
PHRASE_PARTS = 3
DIRECTION_SECONDS = 30.      # A model-chosen look lasts this long unless changed sooner.
POSE_REST_SECONDS = 8.       # Rex's own arm pose (a reach, a visor move) stays put this long.
FACE_GAIN = .5               # V2 FACE_TRACKING_CENTERING_GAIN.
NECK_DEAD_DEG = 5.           # V2's 60 px dead zone, about this much of the wide camera.
FACE_LOST_SECONDS = 4.       # Keep looking where a face just was before scanning the room.
# Owner, October 21 (Microduck's look-around): a room look goes somewhere clearly new, and
# about one in four comes back to straight ahead. Each move's pace is servo_poses.eased_head_beat.
SCAN_APART_DEG = 12.
SCAN_CENTRE_CHANCE = .25
# Leave more room for actual peripheral activity between spontaneous looks.
DOUBLE_TAKE_GAP = 90.        # A second look at a new arrival, at most this often.
GLANCE_EVERY = (7., 13.)
GLANCE_DEG = (15., 30.)
SCAN_EVERY = (10., 18.)
# Owner, December 5: a person can ask him to fidget less (conversation_settings idle_motion). Each
# level stretches the waits between idle moves, glances and room looks, and the rests of the poker
# and throttle arms; still moves no arm or visor and keeps the head on people, without glances or
# room looks. Talking motion is not idle and is never changed by it.
PACE_STRETCH = {'lively': .7, 'normal': 1., 'calm': 2.5, 'still': 2.5}


class IdleMotion:
    def __init__(self, owner, *, rng=None):
        self.owner = owner
        self.rng = rng or random.Random()
        self.trace = None
        self.reply_focus = lambda now: None
        self._last_focus_at = None
        self.face = None           # (optional reply focus) -> {'neck': pulse centring the face, 'y': 0..1, 'at': seen} or None
        self.busy = lambda: False  # True while talking motion owns the servos: idle never competes with it.
        self.feeling = lambda: None  # Read-only view of the last delivered expression.
        self.mood = lambda: None     # A bias on ordinary movement, never a held expression.
        self.pace = lambda: 'normal'   # The level a person set (PACE_STRETCH), read from the state owner.
        self.waiting_since = lambda: None   # Start of the current wait for the first reply output.
        self.peripheral = None
        self.may_glance = lambda now: True
        self._return_look = None
        self._second_look = None   # A double take: on the way back, look again.
        self._double_at = float('-inf')
        self._lock = threading.Lock()
        self._thread = None
        self._cancel = None
        self._allowed = False
        self._resume = float('inf')
        self._index = 0
        self._due = {}
        self._swing_at = None      # When the hero arm's next move may include the array shoulder.
        self._tail_until = None    # When the poker arm's bout of swaying ends; None while it rests.
        self._throttle_left = None   # Throttle moves left in this bout; 0 lowers it to rest.
        self._spoke_at = float('-inf')   # When Rex's last line finished playing.
        self._rest = {}            # part -> time until which Rex's own pose is left alone
        self.gaze = 'people'
        self._anchor = None        # Head pulses of a model-chosen look.
        self._anchor_until = float('-inf')
        self._glance_at = None
        self._glance_until = float('-inf')
        self._scan_at = float('-inf')
        self._scan_neck = NECK_CENTER       # Where the last room look pointed.
        self._face_at = float('-inf')
        # A face it was following when idle paused (talking, listening, work) is not lost while idle could
        # not watch: the wait starts again when it takes the head back. October 31 (f6d5a0b7): one frame
        # without Bret's face right after a line sent the head off on a room look, "nobody in view".
        self._paused_at = float('-inf')
        self._watching_since = float('-inf')
        self._cock = 0.                    # A gentle attentive head cock while following a face...
        self._cock_until = float('-inf')   # ...held until then...
        self._cock_at = float('-inf')      # ...and next begun then.
        self._wake_until = float('-inf')   # After a drive: alive even while he listens or works.
        self._listen_until = float('-inf')   # The 'I heard you' cock lasts until then (listen)...
        self._listen_pose = (0., 0.)         # ...at this pitch and side tilt.
        self._wake_at = float('-inf')
        # What the head is doing and since when, for Rex's own sense of where he is looking
        # (October 14, 1662b007: asked "what are you looking at?" he could only describe the view).
        self.activity = ('following_people', float('-inf'))
        self._arm_counts = {}
        self._counts = {}          # Phrase outcomes since the last summary row.
        self._report_at = float('-inf')
        self.closed = False

    # Gaze ----------------------------------------------------------------
    def mode(self, now=None):
        now = self.owner.clock() if now is None else now
        if self.gaze == 'direction' and now >= self._anchor_until and not self.owner.holding_requested_look():
            self.look_at_people()
        return self.gaze

    def _doing(self, kind, now):
        if self.activity[0] != kind:
            self.activity = (kind, now)

    def look_at_people(self):
        self.gaze, self._anchor = 'people', None
        self._glance_at, self._glance_until = None, float('-inf')   # Back to them now, not after a glance.

    def hold_direction(self, now=None):
        """The model chose where to look: stay there, alive but not wandering off."""
        now = self.owner.clock() if now is None else now
        commanded = self.owner.commanded
        self._anchor = {ch: commanded.get(ch, default) for ch, default in ((0, NECK_CENTER), *DRIVE_HEAD)}
        self.gaze, self._anchor_until = 'direction', now + DIRECTION_SECONDS
        self.owner.gaze_pitch = head_pose(self._anchor)[0]

    def expressive_tilt(self):
        """Carry a self-chosen cock into face following without pinning pitch or bearing."""
        now = self.owner.clock()
        self._cock = head_pose(self.owner.commanded)[1]
        self._cock_until = now + 3.
        self._cock_at = now + 10.
        self._due['head'] = now
        self._glance_until, self._glance_at = float('-inf'), None

    def posed(self, channels, own, now=None):
        """A pose just ran. Rex's own head look becomes the held direction; his own arm
        pose rests briefly before idle movement takes that part again. A person's request
        is already protected by the servo owner's hold."""
        now = self.owner.clock() if now is None else now
        channels = set(channels)
        if channels.intersection(IDLE_CHANNELS['head']):
            self.hold_direction(now)
        if own:
            for part, owned in IDLE_CHANNELS.items():
                if part != 'head' and channels.intersection(owned):
                    self._rest[part] = now + POSE_REST_SECONDS

    def listen(self) -> str:
        """What a person said is understood: the head cocks to show he heard, as idle's next head
        move, and the arms carry on beside it. A phrase under way steps aside so the cock comes now."""
        with self._lock:
            if self.closed or self.owner.state != 'active':
                return 'unavailable'
            commanded = self.owner.commanded
            if set(HEAD_PAIR).intersection(self.owner.held_channels):
                return 'head_held'   # A person's held pose, or the drive stance.
            now = self.owner.clock()
            pitch, tilt = head_pose(commanded) if set(HEAD_PAIR).issubset(commanded) else (0., 0.)
            # On the side of a lean the head already has (October 21: cocking away from it swung
            # the head across, left then right, as a person went on talking); straight, either side.
            side = (1 if tilt > 0 else -1) if abs(tilt) > .1 else self.rng.choice((-1, 1))
            self._listen_pose = (pitch - self.rng.uniform(*LISTEN_DIP), side * self.rng.uniform(*LISTEN_TILT))
            self._listen_until = now + LISTEN_HOLD_SECONDS
            self._due['head'] = float('-inf')   # First in the next phrase, ahead of any arm that is due.
            if self._thread is not None and self._thread.is_alive():
                self._cancel.event.set()
                self._thread.join(timeout=2.)
                if self._thread.is_alive():
                    raise ProviderFailure('IdleMotionStillActive')
                self._thread = None
            if self._allowed:
                self._resume = now
            if self.trace:
                self.trace.emit('listening_cue', side=side, tilt=round(self._listen_pose[1], 3))
            return 'started'

    def listening(self, now=None):
        return (self.owner.clock() if now is None else now) < self._listen_until

    def _head(self, now, calm):
        """The gaze's head targets, cocked while he shows he heard (listen)."""
        waiting = self.waiting_since() if calm else None
        if (waiting is not None and now - waiting >= 1. and not self.listening(now)
                and self.mode(now) == 'people' and not self.owner.holding_requested_look()
                and set(HEAD).issubset(self.owner.commanded)):
            # Ease out of the listening cock on the same side. Keep the neck aimed
            # and vary lift slightly even on a long wait. Never accumulate tilt.
            pose = self.owner.commanded
            pitch, tilt = head_pose(pose)
            lean = math.copysign(self.rng.uniform(.13, .18), tilt)
            tilt += max(-.1, min(.1, lean - tilt))
            step = self.rng.randint(25, 60)
            lift = pose[1] + (step if pose[1] <= dict(DRIVE_HEAD)[1] else -step)
            return ((0, pose[0]), (1, lift), *head_pulses(pitch, tilt).items()), 0.
        targets, dwell = self._gaze(now, calm)
        if not self.listening(now):
            return targets, dwell
        commanded = self.owner.commanded
        level = dict(DRIVE_HEAD)
        aimed = {**{ch: commanded.get(ch, level.get(ch, NECK_CENTER)) for ch in HEAD}, **dict(targets)}
        pitch, tilt = self._listen_pose
        cocked = head_pulses(pitch + self.rng.uniform(-.015, .015), tilt + self.rng.uniform(-.03, .03))
        return ((0, aimed[0]), (1, aimed[1]), *cocked.items()), dwell

    def _gaze(self, now, calm, focused=False):
        """Head targets for this phrase, or () for a small drift where it already points.

        The head is a neck pulse, a lift pulse, and a pitch and side tilt for the two head
        servos (fractions of their measured travel, servo_poses.head_pulses)."""
        commanded = self.owner.commanded
        level = dict(DRIVE_HEAD)
        current = {ch: commanded.get(ch, level.get(ch, NECK_CENTER)) for ch in HEAD}
        pitch, tilt = head_pose(current)
        rng = self.rng
        def look(neck, lift, pitch, tilt):
            if calm:
                # During conversation work the camera view must stay settled: small moves only.
                neck = max(current[0] - HEAD_SMALL[0] + 20, min(current[0] + HEAD_SMALL[0] - 20, neck))
                lift = max(current[1] - HEAD_SMALL[1] + 20, min(current[1] + HEAD_SMALL[1] - 20, lift))
                pitch = max(pitch0 - PITCH_SMALL, min(pitch0 + PITCH_SMALL, pitch))
                tilt = max(tilt0 - TILT_SMALL, min(tilt0 + TILT_SMALL, tilt))
            return ((0, neck), (1, lift), *head_pulses(pitch, tilt).items())
        pitch0, tilt0 = pitch, tilt
        def near(anchor, neck=60, lift=50, pitch_by=.03, tilt_by=.06):
            anchor_pitch, anchor_tilt = head_pose(anchor)
            return look(anchor[0] + rng.randint(-neck, neck), anchor.get(1, level[1]) + rng.randint(-lift, lift),
                        anchor_pitch + rng.uniform(-pitch_by, pitch_by), anchor_tilt + rng.uniform(-tilt_by, tilt_by))
        if self.mode(now) == 'direction':
            self._doing('holding_chosen_direction', now)
            return near(self._anchor), 0.
        reply = self.reply_focus(now)
        aim = None
        if self.face:
            try:
                aim = self.face(reply) if reply else self.face()
            except Exception:
                aim = None   # Looking around needs no face.
        pace = self._pace()
        stretch, still = PACE_STRETCH[pace], pace == 'still'
        engaged = focused or reply is not None or self.listening(now) or (aim is not None and aim.get('engaged', False))
        fresh = aim is not None and aim.get('at', now) > self.owner.head_moved_at + .1
        if fresh and (abs(aim['y'] - FACE_Y) >= .2 or abs(aim['neck'] - current[0]) >= 18 * NECK_PER_DEG):
            engaged = True   # Reframe a large displacement before taking a social glance.
        if aim is not None:
            self._face_at = now
        if engaged:
            # Drop a pending or in-flight diversion. A fresh interval starts after engagement.
            self._glance_at, self._glance_until = None, float('-inf')
        elif aim is not None and self._glance_at is None:
            self._glance_at = now + rng.uniform(*GLANCE_EVERY) * stretch
        if now < self._glance_until:
            return (), 0.          # Still looking away; drift there.
        if fresh:
            if not engaged and now >= self._glance_at and not calm and not still:
                # Break eye contact like V2's gaze engine: 15-30 degrees aside, level or a
                # little down, never up, with a slight cock of the head, then back.
                self._glance_until = now + rng.uniform(1.4, 2.8)
                self._glance_at = self._glance_until + rng.uniform(*GLANCE_EVERY) * stretch
                self._doing('glancing_away', now)
                neck = aim['neck'] + rng.choice((-1, 1)) * rng.uniform(*GLANCE_DEG) * NECK_PER_DEG
                glance_pitch = pitch_from_degrees(degrees_from_pitch(pitch) - rng.uniform(0., 5.))
                return look(neck, current[1], glance_pitch, tilt + rng.choice((-1, 1)) * rng.uniform(.1, .25)), 0.
            self._doing('following_people', now)
            error = aim['neck'] - current[0]
            neck = current[0]
            if abs(error) > NECK_DEAD_DEG * NECK_PER_DEG:
                neck += FACE_GAIN * error
            else:
                if 'absolute_pitch' in aim:
                    neck = aim['neck']  # Keep simulated movement centred on the fixed target.
                if not engaged:
                    neck += rng.randint(-300, 300)
            if focused:
                # A posture's pitch offset must never become the next framing baseline.
                pitch = self.owner.gaze_pitch or 0.
            # A fixed webcam supplies an absolute target. Only the head-mounted
            # camera sees the remaining error after the previous correction.
            pitch = aim['absolute_pitch'] if 'absolute_pitch' in aim else framing_pitch(pitch, aim['y'])
            self.owner.gaze_pitch = pitch
            # Attentive listening, as a dog does: every 10-25 s the head settles into a gentle
            # cock to one side for 3-8 s, then straightens (owner, October 10: a little more tilt).
            if now >= self._cock_at:
                self._cock = rng.choice((-1, 1)) * rng.uniform(.15, .3)
                self._cock_until = now + rng.uniform(3., 8.)
                self._cock_at = self._cock_until + rng.uniform(10., 25.)
            tilt = (self._cock if now < self._cock_until else 0.) + rng.uniform(-.05, .05)
            if reply and reply.question:
                # Keep a gentle lean on the same side while leaving room for an answer.
                tilt = math.copysign(rng.uniform(.1, .16), tilt0)
            pitch += rng.uniform(-.04, .04)   # A living nod and lean around the framing, never a fixed stare.
            return look(neck, level[1] + rng.randint(-110, 110), pitch, tilt), 0.
        if reply:
            # Missing or pre-move frame. Keep the neck bearing, with small living movement.
            self._watching_since = now
            return near(current, neck=0), 0.
        if engaged or aim is not None or now - max(self._face_at, self._watching_since) <= FACE_LOST_SECONDS:
            return (), 0.          # Waiting for a fresh look at them.
        # Nobody in view: look around the room now and then (V2's scan leaned downward,
        # where seated people are), drifting in place between looks.
        self._glance_at = None
        if now >= self._scan_at and not calm and not still:
            self._scan_at = now + rng.uniform(*SCAN_EVERY) * stretch
            self.owner.gaze_pitch = None
            self._doing('looking_around_the_room', now)
            vertical = rng.uniform(-.3, 1.)           # Negative looks up, positive down.
            neck = self._scan_neck = self._somewhere_new()
            tilt = 0. if neck == NECK_CENTER else rng.uniform(-.3, .3)
            return look(neck, level[1] - vertical * 200, -vertical * .65, tilt), rng.uniform(.4, 1.2)
        return (), 0.

    def _somewhere_new(self):
        """Where the next room look points: now and then straight ahead again, otherwise
        anywhere in range, but never just beside the last look (Microduck's look-around)."""
        def draw():
            if self.rng.random() < SCAN_CENTRE_CHANCE:
                return NECK_CENTER
            return NECK_CENTER + self.rng.uniform(-LOOK_NECK_DEG, LOOK_NECK_DEG) * NECK_PER_DEG
        away = lambda neck: abs(neck - self._scan_neck)
        best = draw()
        for _ in range(8):
            if away(best) >= SCAN_APART_DEG * NECK_PER_DEG:
                break
            best = max(best, draw(), key=away)
        return best

    def _pace(self):
        try:
            pace = self.pace()
        except Exception:
            return 'normal'   # Fidgeting never waits on the conversation.
        return pace if pace in PACE_STRETCH else 'normal'

    def energy(self, now):
        """1 as a line of speech ends, fading toward 0 (AFTER_SPEECH_SECONDS)."""
        return math.exp(-max(0., now - self._spoke_at) / AFTER_SPEECH_SECONDS)

    def after_speech(self):
        """Let sent arm targets finish. Preserve the throttle's existing bout and rest."""
        with self._lock:
            if self.closed:
                return
            now = self.owner.clock()
            self._spoke_at, self._allowed, self._resume = now, True, now
            self._listen_until = float('-inf')   # He has answered: the cock is over.
            self._resumed(now)
            if self.feeling():
                self._due['head'] = now
            # A phrase boundary must not wake the throttle or replay a stale target.
            for part in ('hero', 'throttle'):
                self._due[part] = max(self._due.get(part, now), now + .9)
            for part, after in (('poker', .1), ('visor', .3)):
                self._due[part] = min(self._due.get(part, now + after), now + after)
            if self._tail_until is None:
                self._tail_until = now + self.rng.uniform(*TAIL_SWAY_SECONDS)

    def _compose(self, now, calm):
        held = set(self.owner.held_channels)
        pace = self._pace()
        stretch = PACE_STRETCH[pace]
        energy = self.energy(now)
        reply = self.reply_focus(now)
        if reply and reply.at != self._last_focus_at:
            # Only final playback confirms the handoff. Intermediate phrases also
            # call after_speech, so do not trigger it from that callback.
            self._last_focus_at = reply.at
            self._due['head'] = float('-inf')
            self._return_look = None
        if reply and reply.question and now - reply.at > 1.:
            energy = 0.   # Let the first arm movement finish, then make space for the answer.
        # A deliberate look, listening cue or settled camera wins over body language.
        expressive = not calm and pace != 'still' and not self.listening(now) and self.mode(now) == 'people'
        feeling = self.feeling() if expressive else None
        mood = self.mood() if expressive and not feeling and not (reply and reply.question) else None
        if mood:
            energy = energy * (1 - mood.strength) if mood.restrained else max(energy, mood.strength)
        if feeling:
            # Sample recovery often enough that a slow idle rhythm cannot hide the whole fade.
            self._due.setdefault('head', now)
            if feeling.restrained:
                energy = 0.
            else:
                energy = max(energy, feeling.strength)
        for part, span in PART_SECONDS.items():
            # First times are spread out so startup is not one synchronized move.
            self._due.setdefault(part, now + self.rng.uniform(0., span[1] if part != 'head' else .5))
        if self._swing_at is None:
            self._swing_at = now + self.rng.uniform(0., SWING_SECONDS[1])
        due = sorted((at, part) for part, at in self._due.items()
                     if at <= now and now >= self._rest.get(part, float('-inf'))
                     and (not feeling or part in ('head', 'visor') or (part == 'poker' and not feeling.restrained))
                     and not held.intersection(IDLE_CHANNELS[part]) and (pace != 'still' or part == 'head'))
        if not due:
            return None
        chosen = []
        for _, part in due:
            # After the speech run-on, stagger the two reaching arms. Keep the
            # continuous tail sway independent. Deferred parts retain their due time.
            if part in ('hero', 'throttle') and ('hero' in chosen or 'throttle' in chosen):
                continue
            chosen.append(part)
            if len(chosen) >= PHRASE_PARTS + round(energy):
                break
        # The array stays put while Rex listens or works, and while a person has told him to keep his arms still.
        swing = ('hero' in chosen and now >= self._swing_at and not calm
                 and not getattr(self.owner, 'hold_until_released', False))
        if swing:
            self._swing_at = now + self.rng.uniform(*SWING_SECONDS)
        if (feeling and 'head' in chosen and 'visor' not in chosen
                and 3 not in held and now >= self._rest.get('visor', 0.)):
            chosen.append('visor')
        if 'head' in chosen:
            chosen.insert(0, chosen.pop(chosen.index('head')))   # The gaze answers first.
        wait, parts = 0., []
        for part in chosen:
            parts.append((part, round(wait, 2)))
            wait += self.rng.uniform(.2, .8) * (1 - .6 * energy)
            # Reaching arms keep their own cadence as a line trails off.
            span = PART_SECONDS[part]
            rhythm = 1. if part in ('hero', 'throttle') else 1 - .7 * energy
            self._due[part] = now + self.rng.uniform(*span) * rhythm * (
                1. if part == 'head' else stretch)   # The head keeps following people at its own pace.
        if feeling and 'head' in chosen:
            self._due['head'] = min(self._due['head'], now + 1.)
        settle = False
        if 'poker' in chosen:
            if self._tail_until is None:
                self._tail_until = now + self.rng.uniform(*TAIL_SWAY_SECONDS)   # A bout begins.
            elif now >= self._tail_until:
                settle, self._tail_until = True, None
                self._due['poker'] = now + self.rng.uniform(*TAIL_REST_SECONDS) * stretch
        lower = False
        if 'throttle' in chosen:
            if self._throttle_left is None:
                self._throttle_left = self.rng.randint(*THROTTLE_BOUT_MOVES)
            if self._throttle_left <= 0:
                lower, self._throttle_left = True, self.rng.randint(*THROTTLE_BOUT_MOVES)
                self._due['throttle'] = now + self.rng.uniform(*THROTTLE_REST_SECONDS) * stretch
            else:
                self._throttle_left -= 1
        visor = None
        if feeling:
            # Reuse fresh face centring. A missing face holds the current bearing.
            aim, dwell = self._gaze(now, calm, focused=True) if 'head' in chosen else ((), 0.)
            targets, visor = feeling_targets(feeling, self.owner.gaze_pitch or 0.)
            neck = dict(aim).get(0, self.owner.commanded.get(0, NECK_CENTER))
            head = ((0, neck), *targets.items()) if 'head' in chosen else ()
        else:
            head, dwell = self._head(now, calm) if 'head' in chosen else ((), 0.)
            if mood and head:
                # Keep the gaze, tilt and natural variations. Blend toward an absolute lift
                # so a series of small movements cannot ratchet him to the travel limit.
                targets, _ = feeling_targets(mood, 0.)
                head = tuple((ch, (value + targets[1]) / 2 if ch == 1 else value) for ch, value in head)
        return IdlePhrase(tuple(parts), tuple((ch, round(value)) for ch, value in head), dwell, swing, settle,
                          throttle_rest=lower, energy=round(energy, 3), feeling_visor=visor,
                          steady_neck=reply is not None, listening='head' in chosen and self.listening(now))

    # Scheduling -----------------------------------------------------------
    def _stop(self):
        if self._cancel:
            self._cancel.event.set()
        if self._thread:
            self._thread.join(timeout=2.)
            if self._thread.is_alive():
                raise ProviderFailure('IdleMotionStillActive')
            self._thread = None
        self._return_look = self._second_look = None
        if self._allowed:
            self._paused_at = self.owner.clock()
        self._allowed = False

    def _resumed(self, now):
        if self._face_at > float('-inf') and self._face_at >= self._paused_at - FACE_LOST_SECONDS:
            self._watching_since = now

    def stop(self):
        with self._lock:
            self._stop()

    def close(self):
        with self._lock:
            self.closed = True
            self._stop()

    def wake(self, seconds=6., delay=0.):
        """The wheels just stopped: the head goes back to the people now and the other parts
        resume, without the usual pause and while the throttle arm is still returning.

        Owner, October 3 (twice): after a drive everything waited for the arm to un-park.
        Releasing the servos was not enough: idle movement waited two seconds to resume and
        stayed still whenever he was listening or answering, which is most moments after a
        drive. For these few seconds neither stills him; the arm is moving anyway.

        delay: seconds of stillness first. October 5: a picture asked for after a drive
        failed because the head set off wandering 10 ms after the wheels stopped and the
        camera counted as moving for the whole capture window."""
        with self._lock:
            if self.closed: return
            now = self.owner.clock()
            self._wake_at, self._wake_until, self._resume, self._allowed = now + delay, now + delay + seconds, now + delay, True
            for part in ('head', 'visor', 'hero', 'poker'):
                self._due[part] = now + delay
            self._rest.clear()
            self._scan_at = now + delay  # With nobody in view he looks around at once.
            if not delay and not self.busy():
                self._start(now, calm=False)

    def tick(self, allowed: bool, calm: bool = False):
        with self._lock:
            if self.closed: return
            now = self.owner.clock()
            if self._wake_at <= now < self._wake_until and not self.busy():
                allowed, calm = True, False
            if not allowed:
                self._stop()
                return
            if self.trace and now >= self._report_at and not (self._thread and self._thread.is_alive()):
                # One row per phrase would be about 40 a minute; summarize every half minute.
                if self._counts:
                    self.trace.emit('idle_motion_summary', phrases=dict(self._counts), gaze=self.gaze,
                                    arm_changes=dict(self._arm_counts))
                self._arm_counts = {}
                self._counts, self._report_at = {}, now + 30.
            if self._thread is not None:
                if self._thread.is_alive(): return
                self._thread = None
                # A breath between phrases; the microphone hold renews in this gap.
                self._resume = now + self.rng.uniform(.15, .35)
                return
            if not self._allowed:
                self._allowed = True
                # The usual pause before idle takes over again, but not when it is to show he heard.
                self._resume = now if self.listening(now) else now + self.rng.uniform(.6, 1.2)
                self._resumed(now)
            self._start(now, calm)

    def _peripheral_phrase(self, now, calm):
        """A head-only phrase. The return is conditional on the first request's receipt."""
        if self.peripheral is None:
            return None
        owner = self.owner
        pace = self._pace()
        if (calm or pace == 'still' or self.reply_focus(now) or self.listening(now) or self.feeling() or self.mode(now) != 'people'
                or owner.holding_requested_look() or owner.held_channels.intersection(HEAD)
                or now < self._rest.get('head', 0.) or now < self._wake_until
                or not self.may_glance(now)):
            self._return_look = self._second_look = None
            return None
        if self._second_look:
            version, at, home, cue = self._second_look
            self._second_look = None
            if version != owner.version or now - at > 2.:
                return None
            return IdlePhrase((('head', 0.),), self._glance_targets(cue, -1)), cue, home, 'second_look'
        if self._return_look:
            version, at, home, cue, second = self._return_look
            if version != owner.version or now - at > 3.:
                self._return_look = None
                return None
            if now - at < .85:
                return None
            seen, anchor = self.peripheral.recheck(cue, now, at)
            if not seen and now - at < (1.3 if cue.label == 'face' else 2.1):
                return None   # The slower object pass gets one chance. Never chase a lost cue.
            self._return_look = None
            self.peripheral.checked(cue, seen)
            if anchor is not None:
                home = tuple((ch, neck_pulse(anchor) if ch == 0 else value) for ch, value in home)
            if self.trace:
                self.trace.emit('peripheral_recheck', nearby_detection=seen, fresh_return_face=anchor is not None)
            self._glance_at = now + self.rng.uniform(*GLANCE_EVERY) * PACE_STRETCH[pace]
            self._scan_at = now + self.rng.uniform(*SCAN_EVERY) * PACE_STRETCH[pace]
            # A double take (December 12): a face or pet that has just arrived and is still there on
            # the second check gets one more look on the way back, at most once in DOUBLE_TAKE_GAP.
            again = (seen and not second and cue.reason == 'arrival'
                     and now - self._double_at >= DOUBLE_TAKE_GAP * PACE_STRETCH[pace])
            return IdlePhrase((('head', 0.),), home), cue, home if again else None, 'look_back' if again else 'return'
        if now < self._glance_until or not set(HEAD).issubset(owner.commanded):
            return None
        neck = owner.neck_degrees()
        cue = self.peripheral.take(now, neck, owner.head_moved_at, PACE_STRETCH[pace])
        if cue is None:
            return None
        home = tuple((ch, owner.commanded[ch]) for ch in HEAD)
        return IdlePhrase((('head', 0.),), self._glance_targets(cue, 1)), cue, home, 'notice'

    def _glance_targets(self, cue, lean):
        owner = self.owner
        neck = owner.neck_degrees()
        turn = max(-PERIPHERAL_DEG, min(PERIPHERAL_DEG, cue.bearing-neck))
        pitch, _ = head_pose(owner.commanded)
        dip = max(-.22, min(.15, (.5-cue.y)*.7))
        return ((0, neck_pulse(neck+turn)), (1, owner.commanded[1]),
                *head_pulses(pitch+dip, lean * (.09 if turn > 0 else -.09)).items())

    def _start(self, now, calm):
        """Begin the next phrase if the owner is free and a part is due (the lock is held)."""
        if self._thread is not None and self._thread.is_alive():
            return
        if (now < self._resume or self.owner.state != 'active' or self.owner.busy or self.busy()
                or getattr(self.owner, '_base_held', False)):
            return
        glance = self._peripheral_phrase(now, calm)
        if glance:
            phrase, cue, home, stage = glance
        elif self._return_look:
            return   # Let the camera settle without an intervening idle phrase.
        else:
            previous_bout = self._throttle_left
            phrase = self._compose(now, calm)
        if phrase is None:
            return
        self._index += 1
        request = ServoRequest(f'idle:{self._index}', self.owner.version, 'idle', now + 30., idle=phrase)
        token = self._cancel = Cancellation()
        def run():
            result = self.owner.execute(request, token)
            for part, _ in phrase.parts:
                if part not in ('hero', 'throttle', 'poker'):
                    continue
                if set(IDLE_CHANNELS[part]).intersection(result.changed_channels):
                    self._arm_counts[part] = self._arm_counts.get(part, 0) + 1
                elif not glance and part != 'poker' and result.status == 'cancelled':
                    # Speech often wins before a delayed lane sends anything.
                    # Don't spend a whole rest on a motion that never started.
                    self._due[part] = now
                    if part == 'throttle':
                        self._throttle_left = previous_bout
            if glance:
                if (result.status == 'pulses_reached' and result.completed_lanes
                        and 0 in result.changed_channels and not token.event.is_set()):
                    if stage == 'look_back':
                        self._second_look, self._double_at = (result.version, result.at, home, cue), result.at
                        self._doing('returning_from_glance', result.at)
                    elif home:
                        if stage == 'notice':
                            self.peripheral.glanced(cue, result.at, self.owner.neck_degrees())
                        self._return_look = (result.version, result.at, home, cue, stage == 'second_look')
                        self._doing('peripheral_' + cue.reason, result.at)
                    else:
                        self._doing('returning_from_glance', result.at)
                if self.trace:
                    self.trace.emit('peripheral_glance', phase=stage,
                                    cue_reason=cue.reason, source=cue.label, bearing_deg=round(cue.bearing, 1),
                                    observation_age=round(now-cue.at, 2), **asdict(result))
            key = result.status if result.status != 'rejected' else 'rejected:' + str(result.reason)
            self._counts[key] = self._counts.get(key, 0) + 1
            if self.trace and result.status == 'failed':
                self.trace.emit('idle_motion', parts=[part for part, _ in phrase.parts], **asdict(result))
        self._thread = threading.Thread(target=run, name='r3x-idle-motion', daemon=True)
        self._thread.start()
