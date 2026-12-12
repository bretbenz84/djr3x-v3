"""Short-lived, anonymous visual cues for a head glance. No frame storage or identity inference."""
from collections import deque
from dataclasses import dataclass, replace
import math
from threading import Lock

from .drive_space import image_bearing, neck_pulse, NECK_PULSES_PER_DEG
from .faces import PERSON_MIN_PX, VISIBLE_FACE_MAX_AGE
from .present import PET_LABELS

# The existing face and object workers sample about every .5 and 1.5 seconds.
OBJECT_AGE = 2.25
EDGE_DEG = 21.          # Outer quarter or so of the horizontal picture.
MOTION_DEG = 9.         # Larger than small idle sway and detector jitter.
GLANCE_DEG = 22.        # A glance toward something, never a promise to centre it.
COOLDOWN = 12.
HABITUATION = 60.
# Screens show moving faces, and furniture does not move: its box only shifts with the detector.
# Replay of 278 sessions, December 12: 4 of 72 glances were at a couch that "moved".
IGNORED = frozenset({'person', 'tv', 'laptop', 'couch', 'chair', 'bed', 'bench', 'dining table', 'potted plant',
                     'refrigerator', 'oven', 'microwave', 'sink', 'toilet'})
NOTICED_SECONDS = 120.   # How long a glance stays in his sense of the moment.


@dataclass(frozen=True)
class Cue:
    reason: str
    bearing: float
    y: float
    at: float
    label: str
    anchor: float | None = None


@dataclass(frozen=True)
class _Sighting:
    label: str
    bearing: float
    y: float
    at: float
    first: float
    track: str | None
    reason: str | None = None


class PeripheralAttention:
    """The session's visual shortlist. Only the idle owner consumes a cue."""
    def __init__(self):
        self._lock = Lock()
        self._seen: list[_Sighting] = []
        self._visible: list[_Sighting] = []
        self._recent = deque(maxlen=16)
        self._since = None
        self._after = float('-inf')
        self._noticed = deque(maxlen=4)   # What he actually glanced at: for his own awareness only.

    def reset(self, *, new_session=False):
        with self._lock:
            if new_session:
                self._recent.clear()
                self._noticed.clear()
                self._after = float('-inf')
            self._seen.clear()
            self._visible.clear()
            self._since = None

    def observe(self, now, faces, objects, neck_deg, moved_at, moving=False):
        """Poll existing detections. Re-reading the same cached frame adds no evidence."""
        with self._lock:
            if moving or moved_at + .5 > self._after:
                self._seen.clear()
                self._visible.clear()
                self._since = None
                self._after = max(self._after, moved_at + .5, now + .5 if moving else float('-inf'))
            if moving or now < self._after:
                return
            if self._since is None:
                self._since = now
            old = [s for s in self._seen if now - s.at <= 8.]
            fresh = []
            for rows, face in ((faces, True), (objects, False)):
                for row in rows[:12]:
                    box, at = row.get('box'), row.get('at')
                    age = VISIBLE_FACE_MAX_AGE if face else OBJECT_AGE
                    if (not box or len(box) != 4 or at is None or not self._after < at <= now
                            or now - at > age or row.get('recently_seen')):
                        continue
                    if not all(math.isfinite(v) and 0 <= v <= 1 for v in box) or min(box[2:]) <= 0:
                        continue
                    if face and row.get('face_width_px') is not None and row['face_width_px'] < PERSON_MIN_PX:
                        continue
                    label = 'face' if face else row.get('label')
                    if not face and (not label or label in IGNORED or row.get('score', 0.) < .6):
                        continue
                    bearing, y = image_bearing(box, neck_deg), box[1] + box[3]/2
                    track = row.get('track_id' if face else 'target_id')
                    # Match by place too. A renumbered stationary track is still familiar.
                    nearby = [s for s in old if s.label == label and abs(s.y-y) < .24
                              and abs(s.bearing-bearing) <= (22 if (track and track == s.track) or label in PET_LABELS else 8)]
                    prior = min(nearby, key=lambda s: abs(s.bearing-bearing), default=None)
                    if prior:
                        old.remove(prior)
                    if prior and at <= prior.at:
                        fresh.append(prior)
                        continue
                    first, reason = at, None
                    if prior and at - prior.at <= age + .5:
                        first = prior.first
                        # Only distinct settled frames count. Ordinary objects need actual
                        # displacement on a continuous track, never just a new detector label.
                        shifted = abs(prior.bearing-bearing) >= MOTION_DEG
                        if shifted and (face or label in PET_LABELS or track and track == prior.track):
                            reason = 'movement'
                        elif first >= self._since + (1. if face else 1.8) and at-first <= 3.:
                            reason = 'arrival' if face or label in PET_LABELS else None
                    elif prior:
                        first = prior.first   # A brief disappearance is not a new arrival.
                    if abs(bearing-neck_deg) < EDGE_DEG:
                        reason = None
                    fresh.append(_Sighting(label, bearing, y, at, first, track, reason))
            # A missing detection withdraws its cue immediately, but leaves a short
            # familiarity history. Keep only bounded spatial data from this view.
            self._visible = fresh
            self._seen = fresh + [replace(s, reason=None) for s in sorted(old, key=lambda s: -s.at)[:24]]

    def take(self, now, neck_deg, moved_at, stretch=1.) -> Cue | None:
        with self._lock:
            if moved_at + .5 > self._after or self._since is None:
                return None
            if self._recent and now - self._recent[-1][0] < COOLDOWN * stretch:
                return None
            choices = []
            for s in self._visible:
                if not s.reason or not 0 <= now - s.at <= (VISIBLE_FACE_MAX_AGE if s.label == 'face' else OBJECT_AGE):
                    continue
                if abs(s.bearing-neck_deg) < EDGE_DEG or abs(neck_pulse(s.bearing)-neck_pulse(neck_deg)) < 6*NECK_PULSES_PER_DEG:
                    continue
                if any(now - when < HABITUATION and label == s.label and abs(bearing-s.bearing) < 18
                       for when, label, bearing in self._recent):
                    continue
                choices.append(s)
            if not choices:
                return None
            best = max(choices, key=lambda s: (s.label == 'face', s.label in PET_LABELS,
                                               s.reason == 'movement', s.at))
            self._recent.append((now, best.label, best.bearing))
            anchor = min((s.bearing for s in self._visible if s.label == 'face'
                          and now-s.at <= VISIBLE_FACE_MAX_AGE and abs(s.bearing-neck_deg) < 10),
                         key=lambda b: abs(b-neck_deg), default=None)
            return Cue(best.reason, best.bearing, best.y, best.at, best.label, anchor)

    def recheck(self, cue: Cue, now: float, arrived: float) -> tuple[bool, float | None]:
        """Only the new, settled view can refine the return. A location never establishes identity."""
        with self._lock:
            rows = [s for s in self._visible if arrived + .5 < s.at <= now and now-s.at <= VISIBLE_FACE_MAX_AGE]
            nearby = any(s.label == cue.label and abs(s.bearing-cue.bearing) < 12 for s in rows)
            anchors = [s.bearing for s in rows if s.label == 'face' and cue.anchor is not None
                       and abs(s.bearing-cue.anchor) < 9]
            return nearby, anchors[0] if len(anchors) == 1 else None

    def glanced(self, cue: Cue, now: float, neck_deg: float):
        """The head did turn toward this cue. Kept two minutes, anonymous: a label and a side."""
        with self._lock:
            self._noticed.append({'label': cue.label, 'side': 'left' if cue.bearing > neck_deg else 'right',
                                  'reason': cue.reason, 'at': now, 'still_there': None})

    def checked(self, cue: Cue, seen: bool):
        with self._lock:
            for row in reversed(self._noticed):
                if row['label'] == cue.label and row['still_there'] is None:
                    row['still_there'] = seen
                    break

    def noticed(self, now: float) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._noticed if 0 <= now - row['at'] <= NOTICED_SECONDS]
