"""One explicitly started motion owner, with versioned requests and pulse receipts.

RobotServos supplies this owner only after explicit live handoff. The supplied port
must have exclusive ownership and bounded I/O. No automatic reconnect or replay.
"""
from dataclasses import dataclass, replace
import math
import random
import threading
import time
from typing import Callable

from .adapters.maestro import Maestro, Port
from .contracts import Cancellation, Cancelled, ProviderFailure
from .providers import Capability
from .gaze import SpeakerAim
from .servo_negotiator import Claim, ServoNegotiator
from .dance import dance_lanes
from .embodiment import Feeling, VocalCue
from .servo_poses import (throttle_parks_nowhere, POKER_TWIST, HERO_FINGERS, FINGERS_CLOSED, HAND_STEPS, LIMITS, THROTTLE, THROTTLE_HAND, HEAD, PAIRS, POKER, lifecycle_lanes, motion_profiles, base_lanes,
                          talking_lanes, idle_lanes, throttle_clear, validate_pose, pose_lanes, reflex_lanes, NAMED_POSES,
                          sentry_lanes, telepresence_wake_lanes,
                          UNPOWERED_REST, expressive_lanes, IdlePhrase, ARM_HOLD, GESTURES, DRIVE_JOINTS, wake_arm_lanes,
                          VISOR_RAISE_SECONDS, visor_over_eyes, talking_visor, poker_near_obstacle, POKER_NEAR_OBSTACLE)

BASE_HELD = frozenset({*HEAD, 4, 6, *POKER, *THROTTLE})   # Neck, head, hero elbow, poker arm/elbow/wrist, throttle (its hand moves on).
# The arms the drive stance moved: walked back after the wheels stop. The throttle hand is not among
# them (owner, November 20: it moves freely with the arm folded).
ARM_RETURN = frozenset({4, 6, *POKER, *THROTTLE})
POKER_LIMITED = 'PokerArmLimitedByObstacle'   # Receipt reason: moved, inside POKER_NEAR_OBSTACLE only.
HOLD_YIELD_SECONDS = 90.   # A human-requested pose blocks Rex's own movement this long.
# Owner ruling October 23: a look a person asked for holds until he has answered from it, and about
# this long after, even when they speak. October 31 (f6d5a0b7): asked to look left and up, his head
# stayed there 41 s, through his answer and on, until "resume normal operations": a person's head pose
# was held like an arm pose, until released. The head is now held only while their look lasts.
LOOK_HOLD_SECONDS = 20.
# Requests that only run once he is awake (after startup, before park).
AWAKE_KINDS = frozenset({'talking', 'idle', 'pose', 'reflex', 'base_park', 'base_release',
                         'attention', 'gesture', 'operator', 'sentry', 'dance'})
SETTLE_SECONDS = .5   # Motion risk lasts this long after the servos stop.
# Owner, October 21: at the end of a line every arm froze mid-move. When a line finishes
# normally the arms and visor run on to the targets already sent (the head and microphone arm
# are still held); motion risk covers that run.
COAST = frozenset({3, 4, 5, 6, *THROTTLE, *POKER, *THROTTLE_HAND, POKER_TWIST, HERO_FINGERS})
COAST_SECONDS = 2.
# October 25 (c5ad0deb): loading the impression voice held the interpreter for 0.4 s. An idle
# move's send then raised a write timeout (pyserial checks its deadline after the bytes have
# gone out) and every later servo move was refused, the shutdown park included; the board was
# fine. A send timeout or a short reply is a hiccup when the board answers every channel again.
LINK_HICCUPS = frozenset({'SerialTimeoutException', 'MaestroShortRead'})


@dataclass(frozen=True)
class SpeechPosture:
    """Immutable gaze and body cues for one talking cycle."""
    neck: int | None = None
    pitch: float | None = None
    flair: bool = False
    quiet: bool = False
    feeling: Feeling | None = None
    cue: VocalCue | None = None
    arms: bool = True


@dataclass(frozen=True)
class ServoRequest:
    request_id: str
    version: int
    kind: str
    expires_at: float
    first_look: str = 'left'
    pose: str | dict[int, int] | None = None
    target: str = 'unfocused'
    primitive: str = 'tilt'
    intensity: str = 'subtle'
    hold_seconds: float = .5
    idle: IdlePhrase | None = None  # Idle: which parts move in this phrase and where the gaze points
    hold_pose: bool = True        # Human poses persist; agency poses never acquire a hold.
    travel_seconds: float = 0.    # Sentry head moves: the curve's length (0: timed by its size).
    look: bool = False            # Operator head moves at a person's look pace (telepresence aiming).
    arms_home: bool = False       # Park/shutdown: the poker arm's swing comes home too (a telepresence call).
    keep_arms: frozenset[str] = frozenset()   # Startup: reaching arms left in until their space reads clear.
    skip_arms: frozenset[str] = frozenset()
    arms_only: bool = False   # Proximity tuck while stationary, without a drive hold.
    speech: SpeechPosture = SpeechPosture()
    follow_through: Feeling | None = None
    dance: object | None = None   # Dance: one phrase (dance.DancePhrase).
    hand_return: bool = False   # Autonomous hand work waits its turn, unlike a requested pose.


@dataclass(frozen=True)
class ServoReceipt:
    request_id: str
    status: str
    version: int
    at: float
    medium: str
    completed_lanes: tuple[int, ...] = ()
    reason: str | None = None
    evidence: str = 'controller_output_pulses_only'
    changed_channels: tuple[int, ...] = ()


class ServoOwner:
    capability = Capability('servos', 'maestro-injected', 'bounded lifecycle and talking motion',
                            resources=('exclusive injected Maestro transport',),
                            shutdown='cancel; explicit park request; close (never implicit motion)')

    def __init__(self, open_port: Callable[[], Port], *, medium: str,
                 clock=time.monotonic, wait=None, rng=None, wiring=None):
        if medium not in {'simulation', 'controller'}:
            raise ValueError('InvalidServoMedium')
        self.open_port, self.medium, self.clock = open_port, medium, clock
        self.wiring = wiring   # servo_wiring.load() for the real board: the channel each servo id is on.
        self.rng = rng or random.Random()
        self._cancel = threading.Event()
        self.wait = wait or self._cancel.wait
        self._lock = threading.Lock()
        self.negotiator = ServoNegotiator(self._lock)
        self.on_conflict = None
        self._bus: Maestro | None = None
        self.state = 'new'
        self.version = 0
        self.held_channels = set()
        self.pose_held_at = float('-inf')  # When a human-requested pose hold was last set.
        self.hold_until_released = False   # "Leave your hand there until I say": no 90-second yield.
        # The throttle fingers closed on something a person gave him (owner, November 20): they stay
        # closed through aged holds, release_poses and the drive stance until he is told to let go.
        self.grip_channels: frozenset[int] = frozenset()
        self._base_held = False
        self._drive_skipped = frozenset()
        self._arm_returning = False        # The throttle arm is walking back to rest after a drive.
        # The channels that return is moving: every drive-stance arm right after a drive, only
        # the kept arm's own channels when it comes out later. Nothing else may command them.
        self._returning_channels: frozenset[int] = frozenset()
        # Arms left at their drive stance after a drive because something was within their
        # reach (October 11). Their channels stay held until the drive owner sees the space
        # clear and returns them, or the next drive or shutdown takes them.
        self.kept_arms: frozenset[str] = frozenset()
        self._after_drive = False
        self._wake_began = None       # The clock time the wake's moves began, while it runs.
        self.arm_return_route = None  # How the last arm return went out: 'wake_stretch' or 'direct'.
        self._arm_cancel = threading.Event()
        self._arm_wait = wait or self._arm_cancel.wait
        self._visor_cancel = threading.Event()
        self._visor_wait = wait or self._visor_cancel.wait
        self.visor_talking = False   # talk_visor is moving the visor with a line beside a drive.
        self._hero_at = self._throttle_at = float('-inf')
        self._talking_head_origin: dict[int, int] | None = None
        self._motion = threading.Event()
        self.motion_until = 0.
        self.coasting = frozenset()   # Channels a cancellation lets run on to their sent targets (COAST).
        self.microphone_hold = (0., 0.)
        self.on_motion = lambda: None
        self.on_camera_motion = lambda moving, request_id, kind: None
        self.camera_moving = False
        self.commanded: dict[int, int] = {}   # Last pulses sent or read back; camera bearings use the neck.
        self.gaze_pitch: float | None = None     # Pitch the idle gaze last chose (a face, a held look); None is level.
        self.microphone_moved_until = 0.       # Channel 7 carries the microphone array.
        self.microphone_still_since = float('-inf')  # When the array arm last stopped moving.
        self.head_moved_at = float('-inf')     # When the head last finished a view-changing move.
        self.head_moved_by: str | None = None  # The kind of request that made that move (reflex, pose, idle...).
        # October 23 (1e626e07): asked to look left and find the duckling droid, his head was pulled
        # back to the speaker by the voice reflex before each look. A look a person asked for is kept
        # until this time (the session sets it), and where it pointed is remembered to look again.
        self.look_hold_until = float('-inf')
        self.requested_look: dict | None = None   # {'pose': head pulses, 'where', 'why', 'at'}
        self.look_channels: set[int] = set()      # Head channels held only while that look lasts.
        self.energized_channels: tuple[int, ...] = ()  # Channels that were off at start.
        # Dashboard manual override: only operator poses (and park/shutdown) run while set.
        self.operator = False
        self.on_packet = []   # Observers of every packet written to the Maestro (dashboard display).

    def start(self) -> None:
        with self._lock:
            if self.state != 'new':
                raise ProviderFailure('ServoStartAlreadyAttempted')
            self.state = 'starting'
            try:
                self._bus = Maestro(self.open_port(), self.wiring)
                self._bus.observers = self.on_packet
                readback = self._energize_unpowered(self._bus.positions(LIMITS))
                self.commanded = dict(readback)
                self.state = 'ready'
            except Exception:
                self.state = 'faulted'
                if self._bus:
                    self._bus.close()
                raise

    def _energize_unpowered(self, readback: dict[int, int]) -> dict[int, int]:
        """Hold channels that read 0 (off since power-up) where they hang unpowered.

        After the robot is switched off every servo is limp at its unpowered rest
        pose, so the first pulse each gets is that pose ("stay where you are"), as
        V2 did. Live readings are kept; a live out-of-range reading still rejects
        before anything is written.
        """
        self.energized_channels = tuple(sorted(ch for ch, value in readback.items() if value == 0))
        if not self.energized_channels:
            validate_pose(readback)
            return readback
        rest = dict(UNPOWERED_REST)
        if self.grip_channels:
            rest[15] = FINGERS_CLOSED   # Still holding something from the last run (hand_hold.held).
        targets = {ch: rest[ch] for ch in self.energized_channels}
        for pair in PAIRS:   # The throttle arm, the head pair and the poker elbow/wrist move together.
            if set(targets).intersection(pair):
                targets.update({ch: readback[ch] or rest[ch] for ch in pair})
        pose = {**readback, **targets}
        validate_pose(pose)
        self._bus.profiles({ch: (10, 2) for ch in self.energized_channels})
        self._bus.targets(targets)
        # The board applies new targets on its next 20 ms servo period; until then
        # a just-energized channel still reads 0.
        for _ in range(50):
            if all(self._bus.positions(self.energized_channels).values()):
                return pose
            self.wait(.02)
        raise ProviderFailure('UnpoweredServoPulseNotApplied')

    def cancel(self) -> None:
        self.negotiator.cancel()
        self._cancel.set()
        self._arm_cancel.set()
        self._visor_cancel.set()
        self.release_microphone_hold()

    def microphone_moving(self) -> bool:
        return self.clock() < self.microphone_moved_until

    def neck_degrees(self) -> float:
        from .drive_space import neck_degrees
        from .servo_poses import NECK_CENTER
        return neck_degrees(self.commanded.get(0, NECK_CENTER))

    @property
    def kept_channels(self) -> set[int]:
        return {ch for arm in self.kept_arms for ch in DRIVE_JOINTS[arm]}

    def motion_risk(self) -> bool:
        return (self._motion.is_set() or self._arm_returning or self.visor_talking
                or self.clock() < self.motion_until)

    @property
    def busy(self) -> bool:
        """A servo request, including a quiet hold, owns the board."""
        return self.negotiator.busy

    def grip_strip(self, request) -> frozenset[int]:
        """The channels this request may not move while the hand holds something (owner, November 20:
        idle movement must not let it go). The hand's own steps and moves move them; the park at
        shutdown folds the arm but leaves the fingers closed; a person's arm pose and the drive stance may move the arm but never the fingers or
        wrist; idle, talking, gestures, release_poses and Rex's own poses move neither."""
        if not self.grip_channels:
            return frozenset()
        if request.kind in {'park', 'shutdown'}:
            # The arm parks folded, as it holds; the fingers stay closed for the next launch.
            return frozenset(self.grip_channels & set(THROTTLE_HAND))
        if request.kind == 'pose' and (request.pose in HAND_STEPS or request.request_id.startswith('hand:')):
            return frozenset()
        strip = self.grip_channels & set(THROTTLE_HAND)
        # Sentry's stance and its arm held out at an intruder are his own, not a person's arm pose
        # (review, November 20: on guard the arm unfolded with what he held).
        person_arm = (request.kind == 'pose' and request.hold_pose and request.pose != 'release_poses'
                      and not request.request_id.startswith('sentry:'))
        if not (person_arm or request.kind == 'base_park'):
            strip |= self.grip_channels & set(THROTTLE)
        return frozenset(strip)

    def human_hold_active(self):
        """A pose a person asked for blocks Rex's own movement only while it is recent.

        Review October 3: one "look right" (often chosen by the reply model itself) left a
        hold that refused every self-initiated pose and drive until someone said to release
        it. A hold now yields to his own initiative after HOLD_YIELD_SECONDS; requests from
        people and "release" work as before."""
        return bool(self.held_channels) and (self.hold_until_released or
                                             self.clock() - self.pose_held_at < HOLD_YIELD_SECONDS)

    def yield_stale_hold(self):
        """Drop an aged pose hold before Rex's own beat; a recent one stays."""
        kept = self.kept_channels
        if (self.held_channels - kept and not self.human_hold_active() and not self.busy
                and not self._base_held and not self._arm_returning):  # Never the drive stance or a returning arm.
            # A shut visor stays shut: let go, idle motion would drift it open without a word.
            # Rex raises it himself when he wants to see again (may_raise_visor).
            shut = {3} if 3 in self.held_channels and visor_over_eyes(self.commanded) else set()
            self.held_channels.intersection_update(kept | shut | self.grip_channels)   # An arm kept clear of an obstacle stays.
            return True
        return False

    def may_raise_visor(self):
        """A person shut his visor and has asked nothing newer of him for a while: he may raise it."""
        return (visor_over_eyes(self.commanded) and not self.hold_until_released
                and self.clock() - self.pose_held_at >= VISOR_RAISE_SECONDS)

    def holding_requested_look(self) -> bool:
        return self.clock() < self.look_hold_until

    def hold_look(self, channels, seconds=LOOK_HOLD_SECONDS):
        """A person pointed his head (or asked about where it points): these head channels stay
        held, against talking, idle and his own moves, while the look lasts and no longer."""
        channels = set(channels) & set(HEAD)
        if not channels or self._base_held:   # The drive stance already holds the head.
            return
        self.held_channels.update(channels)
        self.look_channels |= channels
        self.look_hold_until = max(self.look_hold_until, self.clock() + seconds)

    def release_expired_look(self) -> bool:
        """The look is over: its head channels go back to the gaze, talking and idle."""
        if not self.look_channels or self.holding_requested_look() or self._base_held:
            return False
        self.held_channels.difference_update(self.look_channels)
        self.look_channels = set()
        return True

    def end_requested_look(self):
        self.look_hold_until = float('-inf')
        self.release_expired_look()

    def release_microphone_hold(self):
        self.microphone_hold = (0., 0.)

    def microphone_held_during(self, start, end):
        ready, expires = self.microphone_hold
        return 0 < ready <= start <= end <= expires

    def refresh_microphone_hold(self):
        """Bounded 30-second lease, centered before any qualifying robot capture.

        The hold is about the array arm (channel 7) resting at its calibrated centre.
        Other joints' idle movement does not move the array and no longer releases the
        hold (October 3: with continuous idle motion it would never have been valid);
        their noise is judged separately per capture (motion_risk). Idle excursions of
        channel 7 itself invalidate the hold; learning waits for recentering and a new
        settled hold.
        """
        if self.operator or self.clock() < self.microphone_hold[1] or self.busy:
            return
        claim = Claim('microphone')
        if self.negotiator.acquire(claim, None, self.clock, float('inf')):
            return
        try:
            if self.state != 'active' or not self._bus or 7 in self.held_channels:
                return
            center = sum(LIMITS[7]) // 2
            current = self._bus.positions((7,))[7]
            validate_pose({7:current})
            if abs(current-center) <= 2:
                now = self.clock()
                self.microphone_hold = (max(now, self.microphone_still_since+1.5), now+30.)
                return
            if claim.interrupted_by or self.motion_risk():
                return   # Recentre once the other joints have settled.
            self._motion.set()
            self.on_motion()
            self._bus.profiles({7:(22,6)})
            self._bus.targets({7:center})
            self.commanded[7] = center
            self.microphone_moved_until = self.clock() + 5.5
            deadline = self.clock() + 5.
            while abs(self._bus.positions((7,))[7]-center)>2:
                if claim.interrupted_by or self._cancel.is_set() or self.clock() >= deadline:
                    # No microphone lease this time; the array arm is held where it stopped. A
                    # slow or stopped recentre is not a broken link: later moves still run.
                    self._hold({7})
                    self.release_microphone_hold()
                    return
                self.wait(.025)
            now = self.clock()
            self.motion_until = now + 1.5
            self.microphone_still_since = now
            self.microphone_hold = (now+1.5, now+30.)
        except Exception as exc:
            self.release_microphone_hold()
            reason = str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__
            if self._link_hiccup(reason).endswith(':BoardAnswered'):
                try:
                    self._hold({7})   # No lease this time; later moves still run.
                    return
                except Exception:
                    pass
            self.state = 'faulted'
            raise
        finally:
            self._motion.clear()
            self.negotiator.release()

    def close(self) -> None:
        self.cancel()
        if not self._lock.acquire(timeout=2.):
            raise ProviderFailure('ServoWorkerStillActive')
        try:
            if self._bus:
                self._bus.close()
            self.state = 'closed'
        finally:
            self._lock.release()

    def execute(self, request: ServoRequest, cancel: Cancellation) -> ServoReceipt:
        completed = set()
        changed = set()
        def receipt(status, reason=None):
            return ServoReceipt(request.request_id, status, self.version, self.clock(),
                                self.medium, tuple(sorted(completed)), reason,
                                changed_channels=tuple(sorted(changed)))
        def admission_error():
            if self.operator != (request.kind == 'operator') and request.kind not in {'park', 'shutdown'}:
                return 'OperatorOverride' if self.operator else 'OperatorOverrideOff'
            if (request.version != self.version or not request.request_id or
                    not math.isfinite(request.expires_at) or self.clock() >= request.expires_at):
                return 'StaleServoRequest'
            return None

        # Evaluate caller guards outside the arbitration lock. Validate the version
        # before asking a move to yield and again after the transfer.
        if self.busy:
            try:
                cancel.check()
            except Cancelled:
                return receipt('cancelled', 'ServoCancelled')
        claim = Claim('hand' if request.hand_return else request.kind)
        reason = self.negotiator.acquire(claim, cancel, self.clock, request.expires_at, admission_error)
        if reason:
            result = receipt('cancelled' if reason == 'ServoCancelled' else 'rejected', reason)
            self._report_conflict(request, claim, reason)
            return result
        previous = self.state
        touched = set()
        accepted = False
        limited = False   # A kept poker arm came out only as far as its obstacle allows.
        reframed = False
        coasted = False   # Cancelled with arms left running on to their targets.
        try:
            if self.state not in {'ready', 'active', 'stopped'} or self._bus is None:
                return receipt('rejected', 'ServoUnavailableOrParked')
            if reason := admission_error():
                return receipt('rejected', reason)
            if request.kind in AWAKE_KINDS and self.state != 'active':
                return receipt('rejected', {'idle':'IdleRequiresCompletedStartup','talking':'TalkingRequiresCompletedStartup','pose':'PoseRequiresCompletedStartup'}.get(request.kind,'BaseMotionRequiresCompletedStartup'))
            # A telepresence call's short wake stands in for the startup (telepresence_wake_lanes).
            if request.kind in {'startup', 'telepresence_wake'} and self.state != 'ready':
                return receipt('rejected', 'StartupAlreadyConsumed')
            if claim.interrupted_by:
                raise Cancelled()
            self._cancel.clear()
            cancel.check()
            current = self._bus.positions(LIMITS)
            validate_pose(current)
            lanes = (talking_lanes(current, self._talking_head_origin, self.held_channels, request.speech.neck,
                                   request.speech.pitch, self.rng, request.speech.flair, request.speech.quiet,
                                   request.speech.feeling, request.speech.cue, request.speech.arms,
                                   (self.clock() - self._hero_at, self.clock() - self._throttle_at)) if request.kind == 'talking' else
                     idle_lanes(current,self.rng,self.held_channels,request.idle) if request.kind == 'idle' else
                     expressive_lanes(current,request.kind,request.target,request.primitive,request.intensity,
                                      request.hold_seconds,self.held_channels,request.follow_through) if request.kind in {'attention','gesture'} else
                     pose_lanes(request.pose,current,further=request.hold_pose) if request.kind == 'pose' else
                     pose_lanes(dict(request.pose),current,further=request.look) if request.kind == 'operator' else
                     reflex_lanes(request.pose) if request.kind == 'reflex' else
                     dance_lanes(current, request.dance, self.held_channels | self.kept_channels | self.grip_channels)
                     if request.kind == 'dance' else
                     sentry_lanes(request.pose, current, request.travel_seconds) if request.kind == 'sentry' else
                     base_lanes(request.kind, current, request.skip_arms, arms_only=request.arms_only) if request.kind in {'base_park','base_release'} else
                     telepresence_wake_lanes(current) if request.kind == 'telepresence_wake' else
                     lifecycle_lanes(request.kind, current, request.first_look, request.arms_home, request.keep_arms))
            strip = self.grip_strip(request)
            if strip:
                # Holding something (owner, November 20): nothing but the hand's own steps opens the fingers.
                lanes = tuple(lane for lane in (tuple(beat for beat in (
                    replace(beat, targets=tuple((ch, v) for ch, v in beat.targets if ch not in strip))
                    for beat in lane) if beat.targets) for lane in lanes) if lane)
            if self._arm_returning and (request.kind in {'base_park', 'park', 'shutdown'} or any(
                    ch in self._returning_channels for lane in lanes for beat in lane for ch, _ in beat.targets)):
                # The arms are still returning from their drive stance; callers that need
                # them (the next drive, shutdown, an arm pose) wait for the return first.
                return receipt('rejected', 'ServoBusy')
            kept = self.kept_channels
            if kept and request.kind == 'pose' and request.pose == 'release_poses':
                # December 23 (b0d0a3e0): asked to bring his head down, the whole release was refused
                # because the arms were kept clear. They stay where they are; the rest is released.
                lanes = tuple(lane for lane in (tuple(beat for beat in (
                    replace(beat, targets=tuple((ch, v) for ch, v in beat.targets if ch not in kept))
                    for beat in lane) if beat.targets) for lane in lanes) if lane)
            if 'poker' in self.kept_arms and request.kind not in {'base_park', 'park', 'shutdown'} and any(
                    ch in POKER for lane in lanes for beat in lane for ch, _ in beat.targets):
                # Owner, November 24: beside an obstacle the poker elbow and forearm come out a
                # little (POKER_NEAR_OBSTACLE); the swing stays put and the arm stays kept.
                asked = [dict(beat.targets) for lane in lanes for beat in lane]
                limited = any(6 in t or (12 in t and not all(POKER_NEAR_OBSTACLE[ch][0] <= t[ch] <= POKER_NEAR_OBSTACLE[ch][1]
                                                               for ch in (12, 13))) for t in asked)
                lanes = poker_near_obstacle(lanes, current)
                kept = kept - set(POKER)
            if kept and request.kind not in {'base_park', 'park', 'shutdown'} and any(
                    ch in kept for lane in lanes for beat in lane for ch, _ in beat.targets):
                # Owner, October 11: an arm with something within its reach stays tucked.
                return receipt('rejected', 'ArmKeptClearOfObstacle:' + ','.join(sorted(self.kept_arms)))
            if request.kind == 'pose' and not request.hold_pose:
                channels = {ch for lane in lanes for beat in lane for ch, _ in beat.targets}
                own_visor = request.pose in ('visor_up', 'visor_normal') and self.may_raise_visor()
                if request.pose == 'release_poses' or (
                        (channels & self.held_channels) - self.kept_channels and self.human_hold_active() and not own_visor):
                    return receipt('rejected', 'AgencyCannotOverrideHeldPose')
                self.held_channels.difference_update(channels - self.kept_channels)  # An aged hold gives way; a kept arm stays kept.
            if claim.interrupted_by:
                raise Cancelled()
            self.version += 1
            if request.kind == 'pose' and request.pose == 'visor_normal':
                self.held_channels.discard(3)   # Back to its usual place: speech and idle move it again.
            elif request.kind == 'pose' and request.pose == 'glass_down':
                # The toast is over: the raised arm is idle and talking motion's again (a kept arm stays kept).
                self.held_channels.difference_update(set(THROTTLE) - self.kept_channels)
            elif request.kind == 'pose' and request.hold_pose and request.pose not in ('release_poses', *GESTURES):  # dict poses too
                self.held_channels.update(ch for lane in lanes for beat in lane for ch, _ in beat.targets)
                self.pose_held_at = self.clock()
                if request.pose == 'hold_arms':
                    # October 3: "leave that hand there until I say you can move it" was
                    # answered by moving the hand to another pose. This holds every arm where
                    # it is, with no time limit, until release_poses.
                    self.held_channels.update(ARM_HOLD)
                    self.hold_until_released = True
            if request.kind == 'base_park' and not request.arms_only:
                self._drive_skipped = request.skip_arms
                # Talking/idle lanes skip held channels while the base drives.
                self.held_channels.update(BASE_HELD)
                self._base_held = True
                self.kept_arms = frozenset()   # The stance holds them; the release decides again.
            accepted = True
            if request.kind == 'startup':
                # The arms the wake leaves in are kept, as after a drive: held, so idle and talking
                # leave them, until the drive owner reads their space clear (owner, November 17).
                # Kept from the wake's first moment (owner, November 21: an arm with clear space
                # comes out while he wakes): return_arm runs beside this request and ends an arm's keep.
                self.kept_arms = frozenset(request.keep_arms)
                self.held_channels.update(self.kept_channels)
            if any(ch == 7 for lane in lanes for beat in lane for ch, _ in beat.targets):
                self.release_microphone_hold()   # Only the array arm's own movement ends its hold.
            self._motion.set()
            self.state = 'parking' if request.kind in {'park', 'shutdown'} else 'moving'
            # Each lane owns disjoint channels. One loop owns every wire operation.
            indices = [0] * len(lanes)
            active = {}
            resting = {}   # (lane, beat) -> when a staggered beat may start
            began = self.clock()   # Beats timed on the request's own clock (Beat.at) count from here.
            if request.kind == 'startup':
                self._wake_began = began   # An arm that comes out while he wakes keeps the same clock (return_arm).
            while len(completed) < len(lanes) or active:
                cancel.check()
                if claim.interrupted_by or self._cancel.is_set():
                    raise Cancelled()
                now = self.clock()
                if now >= request.expires_at:
                    raise ProviderFailure('ServoRequestExpired')
                for lane_id, lane in enumerate(lanes):
                    if lane_id in completed:
                        # Keep sweeping while the last repeated head or arm move drains.
                        # Once only the visor remains, finish its stroke and return.
                        sweeping = bool(active) and 3 in dict(lane[0].targets)
                        # An accent happens once, even if the visor takes longer than the head.
                        if (request.kind != 'talking' or request.speech.cue is not None
                                or request.speech.feeling is not None
                                or any(ch in (4, 5, *THROTTLE, *THROTTLE_HAND, HERO_FINGERS) for ch, _ in lane[0].targets)
                                or (len(completed) == len(lanes) and lane_id not in active and not sweeping)):
                            continue
                    if lane_id not in active:
                        beat = lane[indices[lane_id]]
                        if beat.at is not None and now < began + beat.at:
                            continue
                        if beat.wait > 0 and now < resting.setdefault((lane_id, indices[lane_id]), now + beat.wait):
                            continue
                        targets = dict(beat.targets)
                        observed = self._bus.positions(targets)
                        validate_pose(observed)
                        changes = {ch for ch,value in targets.items() if abs(observed[ch]-value)>2}
                        if beat.throttle_duration and not throttle_clear(observed, targets):
                            raise ProviderFailure('ThrottleRouteChanged')
                        self._bus.profiles(motion_profiles(beat, observed))
                        cancel.check()
                        if claim.interrupted_by or self._cancel.is_set():
                            raise Cancelled()
                        if self.clock() >= request.expires_at:
                            raise ProviderFailure('ServoRequestExpired')
                        if set(HEAD).intersection(changes) and beat.reframes:
                            reframed = True
                            if not self.camera_moving:
                                self.camera_moving = True
                                self.on_camera_motion(True, request.request_id, request.kind)
                        touched.update(targets)  # Include partially sent batches on failure.
                        self._bus.targets(targets)
                        if request.kind in ('idle', 'talking'):
                            if changes.intersection((4, 5)):
                                self._hero_at = self.clock()
                            if changes.intersection(THROTTLE):
                                self._throttle_at = self.clock()
                        changed.update(changes)
                        self.commanded.update(targets)
                        if 7 in targets:
                            self.microphone_moved_until = float('inf')
                            self.on_motion()   # The array moved: earlier bearings no longer apply.
                        active[lane_id] = [now + 25., None]
                    beat = lane[indices[lane_id]]
                    deadline, arrived = active[lane_id]
                    observed = self._bus.positions(dict(beat.targets))
                    if all(abs(observed[ch] - value) <= 2 for ch, value in beat.targets):
                        if arrived is None:
                            arrived = self.clock()
                            active[lane_id][1] = arrived
                        if self.clock() >= arrived + beat.dwell:
                            indices[lane_id] += 1
                            del active[lane_id]
                            if indices[lane_id] == len(lane):
                                completed.add(lane_id)
                                if request.kind == 'talking':
                                    indices[lane_id] = 0  # Fast lanes repeat while slower ones finish.
                    else:
                        active[lane_id][1] = None
                        if self.clock() >= deadline:
                            # Name the channels still short of their targets: the board's own
                            # stored channel range clamps a target outside it, so the pulse
                            # never arrives (first live run October 10: shutdown head lane).
                            lagging = ','.join(f'ch{ch}@{observed[ch]}->{value}' for ch, value in beat.targets
                                               if abs(observed[ch] - value) > 2)
                            raise ProviderFailure('ServoArrivalTimeout:' + lagging)
                if len(completed) < len(lanes) or active:
                    self.wait(.025)
            cancel.check()
            if claim.interrupted_by or self._cancel.is_set():
                raise Cancelled()
            if self.clock() >= request.expires_at:
                raise ProviderFailure('ServoRequestExpired')
            self.state = 'parked' if request.kind in {'park', 'shutdown'} else 'active'
            if request.kind == 'pose' and request.pose == 'release_poses':
                self.held_channels.clear()
                self.hold_until_released = False
                self.held_channels.update(self.kept_channels | self.grip_channels)   # What he holds stays held.
                if self._arm_returning:
                    self.held_channels.update(self._returning_channels)
            if request.kind == 'base_release':
                self.held_channels.difference_update(BASE_HELD)
                self._base_held = False
            if request.kind == 'startup':
                self._talking_head_origin = self._bus.positions(HEAD)
            left_out = (request.kind in {'park', 'shutdown', 'base_park'}
                        and 'throttle' not in request.skip_arms and throttle_parks_nowhere(current))
            if request.kind == 'base_park' and request.arms_only:
                tucked = frozenset(DRIVE_JOINTS) - request.skip_arms
                self.kept_arms |= tucked - ({'throttle'} if left_out else set())
                self.held_channels.update(self.kept_channels)
            if left_out:
                if request.kind == 'base_park' and not request.arms_only:
                    self._drive_skipped |= {'throttle'}
                # Everything else parked; the throttle arm had no clear route and stayed where it was.
                return receipt('pulses_reached', 'ThrottleArmLeftWhereItWas')
            return receipt('pulses_reached', POKER_LIMITED if limited else None)
        except (Cancelled, KeyboardInterrupt):
            if accepted:
                try:
                    coasted = bool(touched & self.coasting)
                    self._hold(touched - self.coasting)
                    self.state = 'active' if request.kind in AWAKE_KINDS else 'stopped'
                except Exception:
                    self.state = 'faulted'
                    return receipt('failed', 'ServoCancelHoldFailed')
            return receipt('cancelled', 'ServoCancelled')
        except ValueError as exc:
            if accepted:
                self.state = 'faulted'
                return receipt('failed', str(exc))
            return receipt('rejected', str(exc))
        except Exception as exc:
            self.state = 'faulted'
            # A working link can hold on timeout. A failed link is never retried.
            reason = self._link_hiccup(str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
            hiccup = reason.endswith(':BoardAnswered')
            if hiccup or reason.split(':')[0] in {'ServoArrivalTimeout', 'ServoRequestExpired', 'ThrottleRouteChanged'}:
                try:
                    self._hold(touched)
                    if hiccup and not accepted:
                        self.state = previous   # Nothing was sent: as before the request.
                    elif request.kind in AWAKE_KINDS:
                        # October 15 (24279950): one hero-elbow timeout refused every servo move
                        # until restart. The hold just went over the wire, so the link works: the
                        # joint stays where it stopped and the rest of him carries on.
                        self.state = 'active'
                    elif hiccup:
                        self.state = 'stopped'   # A fresh park (shutdown's) still runs.
                except Exception:
                    reason += ':HoldFailed'
            return receipt('failed', reason)
        finally:
            try:
                if self.camera_moving:
                    self.camera_moving = False
                    self.on_camera_motion(False, request.request_id, request.kind)
            finally:
                if accepted:
                    self.motion_until = self.clock() + SETTLE_SECONDS + (COAST_SECONDS if coasted else 0.)
                    if self.microphone_moved_until == float('inf'):
                        self.microphone_moved_until = self.motion_until
                        self.microphone_still_since = self.clock()
                    if reframed:
                        self.head_moved_at = self.clock()
                        self.head_moved_by = request.kind
                    self._motion.clear()
                if request.kind == 'startup':
                    self._wake_began = None
                self.negotiator.release()
                self._report_conflict(request, claim, 'admitted')

    def _report_conflict(self, request, claim, decision):
        if self.on_conflict and (claim.blocked_by or claim.interrupted_by):
            try:
                self.on_conflict(request_id=request.request_id, kind=claim.kind, blocked_by=claim.blocked_by,
                                 yielded_to=claim.interrupted_by, waited_ms=round(claim.waited*1000),
                                 decision=decision)
            except Exception:
                pass  # A trace failure cannot change a physical receipt.

    def interrupt_arm_return(self):
        """Stop the unfolding lanes, leaving the held channels for a checked retraction."""
        self._arm_cancel.set()

    def begin_arm_return(self) -> None:
        """The drive is over: free the head at once.

        Owner, October 3: after every drive the head and the other servos stayed frozen
        until the throttle arm had finished un-parking. Only the arms the stance moved
        stay held now, until return_arm has walked them back to their awake poses
        (October 10: the poker arm had been let go here and never came back)."""
        self._arm_cancel.clear()
        self._arm_returning = True
        self._after_drive = self._base_held
        if self._base_held:   # Not when a kept arm comes out later: a person's held look stays.
            self.held_channels.difference_update(BASE_HELD - ARM_RETURN)
            self._base_held = False
            self._returning_channels = ARM_RETURN
        else:
            # A kept arm comes out on its own. October 15 (24279950): this walk also sent the
            # hero elbow home while an idle phrase was moving it; the two fought over the joint
            # for 25 s. Only the kept arm's channels move now, and they are still held, so
            # nothing else is commanding them.
            self._returning_channels = frozenset(self.kept_channels)

    def return_arm(self, keep=frozenset()) -> ServoReceipt:
        """Walk the arms the drive stance moved back to their awake poses beside other motion.

        keep: arms with something within their reach (owner, October 11). They stay
        at their drive stance, held, and become kept_arms; a later call without them (the
        drive owner saw the space clear) walks them back from there.

        The throttle arm goes from its drive park to rest; the hero elbow and the poker arm,
        elbow and wrist go back to their mid points (owner, October 10: after a drive the
        poker arm stayed raised and parked). Runs outside the single-request lock: its
        channels are held, so no other request commands them (execute rejects one that
        would), and the bus takes each wire exchange whole. The lanes advance together,
        each beat waiting for its own arrival; the routes and their clearance checks are
        base_lanes' own."""
        changed, done = set(), False
        def receipt(status, reason=None):
            return ServoReceipt('base-release', status, self.version, self.clock(), self.medium,
                                (0,) if status == 'pulses_reached' else (), reason,
                                changed_channels=tuple(sorted(changed)))
        try:
            if self.state not in {'active', 'moving'} or self._bus is None:
                return receipt('rejected', 'ServoUnavailableOrParked')
            if self.operator:
                return receipt('rejected', 'OperatorOverride')   # The arms stay put; a later clear check retries.
            current = self._bus.positions(sorted(ARM_RETURN))
            keep = frozenset(keep)
            # Later, the arms already out (and the hero elbow) belong to idle and talking again.
            # Holding something, the throttle stays folded at its drive park (owner, November 20).
            holding = frozenset({'throttle'}) if self.grip_channels & set(THROTTLE) else frozenset()
            # While he is still waking (owner, November 21): a small stretch in step with the wake,
            # ending at the same awake poses, in place of the whole unfold at once.
            wake_began, stretch = self._wake_began, None
            if wake_began is not None and not self._after_drive:
                stretch = wake_arm_lanes(current, self.kept_arms - keep - holding, self.clock() - wake_began)
            self.arm_return_route = 'wake_stretch' if stretch else 'direct'
            lanes = (stretch if stretch else
                     base_lanes('base_release', current, keep | holding | self._drive_skipped) if self._after_drive else
                     base_lanes('base_release', current, frozenset(DRIVE_JOINTS) - (self.kept_arms - keep) | holding))
            indices = [0] * len(lanes)
            active = {}   # lane -> arrival deadline
            while any(index < len(lane) for index, lane in zip(indices, lanes)):
                if self._arm_cancel.is_set():
                    raise Cancelled()
                resting = False
                for lane_id, lane in enumerate(lanes):
                    if indices[lane_id] >= len(lane):
                        continue
                    beat = lane[indices[lane_id]]
                    targets = dict(beat.targets)
                    if lane_id not in active:
                        if beat.at is not None and wake_began is not None and self.clock() < wake_began + beat.at:
                            resting = True   # Its moment in the wake has not come.
                            continue
                        observed = self._bus.positions(targets)
                        validate_pose(observed)
                        if set(THROTTLE).issubset(targets) and not throttle_clear(observed, targets):
                            raise ProviderFailure('ThrottleRouteChanged')
                        self._bus.profiles(motion_profiles(beat, observed))
                        self._bus.targets(targets)
                        changed.update(ch for ch, value in targets.items() if abs(observed[ch]-value) > 2)
                        self.commanded.update(targets)
                        active[lane_id] = self.clock() + 25.
                        continue
                    observed = self._bus.positions(targets)
                    if all(abs(observed[ch] - value) <= 2 for ch, value in targets.items()):
                        indices[lane_id] += 1
                        del active[lane_id]
                    elif self.clock() >= active[lane_id]:
                        lagging = ','.join(f'ch{ch}@{observed[ch]}->{value}' for ch, value in targets.items()
                                           if abs(observed[ch] - value) > 2)
                        raise ProviderFailure('ServoArrivalTimeout:' + lagging)
                if active or resting:
                    self._arm_wait(.025)
            done = True
            return receipt('pulses_reached')
        except Cancelled:
            try:
                self._hold(set(self._returning_channels))
            except Exception:
                self.state = 'faulted'
                return receipt('failed', 'ServoCancelHoldFailed')
            return receipt('cancelled', 'ServoCancelled')
        except ValueError as exc:
            return receipt('rejected', str(exc))
        except Exception as exc:
            reason = self._link_hiccup(str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
            if reason.endswith(':BoardAnswered') or reason.split(':')[0] in {'ServoArrivalTimeout', 'ThrottleRouteChanged'}:
                try:
                    self._hold(set(self._returning_channels))
                    # The link works (the hold went out): the arm stays where it stopped and is
                    # Rex's again, instead of every later servo move being refused.
                    done = True
                    return receipt('failed', reason)
                except Exception:
                    reason += ':HoldFailed'
            self.state = 'faulted'
            return receipt('failed', reason)
        finally:
            if done:
                self.held_channels.difference_update(ARM_RETURN)
                self.kept_arms = keep
                self.held_channels.update(self.kept_channels | self.grip_channels)
            self.motion_until = max(self.motion_until, self.clock() + .5)
            self._arm_returning = False
            self._returning_channels = frozenset()

    def talk_visor(self, cancel: Cancellation, finished=lambda: False) -> ServoReceipt:
        """Owner, October 24: he talks while he rolls. The drive stance holds the head and arms,
        so the visor alone moves with the line, beside the drive's own requests (the arm park, a
        look, the arm return).

        Runs outside the single-request lock, like return_arm: the visor is held meanwhile, so
        talking and idle lanes leave it alone, and the bus takes each wire exchange whole. It moves
        until cancel; when finished() (the line played to its end) the visor runs on to its last
        target, otherwise it holds where it is. A visor a person posed or shut is never moved."""
        changed = set()
        def receipt(status, reason=None):
            return ServoReceipt('talk-visor', status, self.version, self.clock(), self.medium,
                                (0,) if status == 'pulses_reached' else (), reason,
                                changed_channels=tuple(sorted(changed)))
        def check():
            if self._visor_cancel.is_set():
                raise Cancelled()
            cancel.check()
        if self.state not in {'active', 'moving'} or self._bus is None:
            return receipt('rejected', 'ServoUnavailableOrParked')
        if self.operator:
            return receipt('rejected', 'OperatorOverride')
        if 3 in self.held_channels or self.visor_talking:
            return receipt('rejected', 'VisorHeld')
        self._visor_cancel.clear()
        self.visor_talking = True
        self.held_channels.add(3)
        try:
            while True:
                check()
                for beat in talking_visor(self.rng, self._bus.positions((3,))[3]):
                    check()
                    targets = dict(beat.targets)
                    observed = self._bus.positions(targets)
                    validate_pose(observed)
                    self._bus.profiles(motion_profiles(beat, observed))
                    self._bus.targets(targets)
                    changed.update(ch for ch, value in targets.items() if abs(observed[ch] - value) > 2)
                    self.commanded.update(targets)
                    deadline = self.clock() + 25.
                    while True:
                        self._visor_wait(.025)
                        check()
                        if abs(self._bus.positions(targets)[3] - targets[3]) <= 2:
                            break
                        if self.clock() >= deadline:
                            raise ProviderFailure('ServoArrivalTimeout:ch3')
        except Cancelled:
            if finished():
                return receipt('pulses_reached')
            try:
                self._hold({3})
            except Exception:
                self.state = 'faulted'
                return receipt('failed', 'ServoCancelHoldFailed')
            return receipt('cancelled', 'ServoCancelled')
        except ValueError as exc:
            return receipt('rejected', str(exc))
        except Exception as exc:
            reason = self._link_hiccup(str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
            if reason.startswith('ServoArrivalTimeout') or reason.endswith(':BoardAnswered'):
                try:
                    self._hold({3})   # The link works: the visor stays where it stopped.
                    return receipt('failed', reason)
                except Exception:
                    reason += ':HoldFailed'
            self.state = 'faulted'
            return receipt('failed', reason)
        finally:
            self.held_channels.discard(3)
            self.visor_talking = False
            self.motion_until = max(self.motion_until, self.clock() + SETTLE_SECONDS +
                                    (COAST_SECONDS if finished() else 0.))

    def _link_hiccup(self, reason: str) -> str:
        """Name a send timeout or short reply by whether the board then answers every channel.

        Three tries a fifth of a second apart ride out a stall still under way. Nothing is
        resent: the caller holds the joints that were moving where the board says they are."""
        if reason not in LINK_HICCUPS or self._bus is None:
            return reason
        for attempt in range(3):
            try:
                validate_pose(self._bus.positions(LIMITS))
                return reason + ':BoardAnswered'
            except Exception:
                if attempt < 2:
                    self.wait(.2)
        return reason + ':NoAnswer'

    def _hold(self, channels: set[int]) -> None:
        if channels and self._bus:
            for pair in PAIRS:
                if channels.intersection(pair):
                    channels.update(pair)
            pose = self._bus.positions(sorted(channels))
            validate_pose(pose)
            self._bus.targets(pose)
            self.commanded.update(pose)


class TalkingMotion:
    """Output-owned worker; audio callbacks only start/cancel, never write serial.

    Stop/join this worker before requesting park or yielding the transport. Failed
    or rejected beats terminate the worker; no reconnect or automatic recovery.
    """
    def __init__(self, owner: ServoOwner):
        self.owner = owner
        self._thread = None
        self._token = None
        self.result = None
        self.before_start = lambda: None
        self.after_speech = lambda: None   # A line played to its end (RobotServos: idle carries on).
        self.gaze = None   # callable -> fresh SpeakerAim, initial neck pulse or None
        self.feeling = lambda turn_id: None
        self._flair_turn = None
        self._expressive_turn = None
        self.flair = None  # callable -> True while pride mode is on (the state owner's voice modes)
        self.visor_only = False   # Beside a drive: only the visor moves (ServoOwner.talk_visor).
        self._finished = False

    def start(self, turn_id: str, cancel: Cancellation, visor_only: bool = False, *,
              quiet: bool = False, cue: VocalCue | None = None) -> None:
        self.before_start()
        if self._thread is not None:
            raise ProviderFailure('TalkingMotionAlreadyActive')
        def valid():
            cancel.check()
            return True
        self._token = Cancellation(guard=valid)
        self.result = None
        self.visor_only, self._finished = visor_only, False
        if visor_only:
            # The drive stance holds the head and arms; the line moves the visor alone.
            def run_visor():
                self.result = self.owner.talk_visor(self._token, lambda: self._finished)
            self._thread = threading.Thread(target=run_visor, name='r3x-talking-visor', daemon=True)
            self._thread.start()
            return
        posture = SpeechPosture(None, self.owner.gaze_pitch, bool(self.flair and self.flair()), quiet)
        def run():
            index = 0
            anchor = posture
            while not self._token.event.is_set():
                try:
                    aim = self.gaze() if self.gaze else None
                except Exception:
                    aim = None
                if isinstance(aim, SpeakerAim):
                    anchor = replace(anchor, neck=aim.neck, pitch=aim.pitch)
                elif index == 0:
                    anchor = replace(anchor, neck=aim)   # Direction fallback only at onset.
                feeling = self.feeling(turn_id)
                # A receipt-backed posture wins. Delivery tags never enter shared state.
                accent = cue if not feeling and not quiet else None
                if accent:
                    feeling = accent.posture
                # A laugh or glance gives way to restrained motion on longer phrases.
                speech = replace(anchor, feeling=feeling, cue=accent if index == 0 else None,
                                 quiet=quiet or (accent is not None and feeling is None and index > 0))
                # Theatrical flourishes and emotional accents stay once per turn.
                # Ordinary gestures follow actual arm activity across phrases.
                if feeling:
                    speech = replace(speech, arms=not quiet and self._expressive_turn != turn_id)
                    if not quiet:
                        self._expressive_turn = turn_id
                elif speech.flair and not speech.quiet and not accent:
                    speech = replace(speech, flair=self._flair_turn != turn_id)
                    self._flair_turn = turn_id
                self.result = self.owner.execute(ServoRequest(
                    f'{turn_id}:talk:{index}', self.owner.version, 'talking',
                    self.owner.clock() + 30., speech=speech), self._token)
                if self.result.status != 'pulses_reached' or not self.result.completed_lanes:
                    break
                index += 1
        self._thread = threading.Thread(target=run, name='r3x-talking-motion', daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        if self._token:
            self._token.event.set()

    def stop(self, finished: bool = False) -> ServoReceipt | None:
        """finished: the line played to its end. The arms then run on instead of freezing and
        idle life takes over at once. Otherwise (interrupted, a pose, a drive) all is held."""
        talking = self._thread is not None
        self._finished = finished
        if finished and talking and not self.visor_only:
            self.owner.coasting = COAST
        try:
            self.cancel()
            if self._thread:
                self._thread.join(timeout=2.)
                if self._thread.is_alive():
                    raise ProviderFailure('TalkingMotionStillActive')
                self._thread = None
        finally:
            self.owner.coasting = frozenset()
        if finished and talking:
            self.after_speech()
        return self.result
