"""When turning the body toward the conversation is worth the wheels. A decision only.

Rex's neck reaches 39 degrees each side. Talking for a while with someone near that limit
leaves him craned and his body pointed at nobody. This decides, from faces the camera sees
and who has been speaking, when one turn in place would put the people in front of him.
It never uses a microphone bearing (owner, December 6), never approaches, never identifies
anyone and never moves anything itself: the drive owner validates and executes the turn.
"""
from dataclasses import dataclass

from .drive_space import image_bearing

COMFORT_DEG = 24.        # Beyond this the head is working near the end of its travel.
SUSTAIN_SECONDS = 20.    # The people have stayed off to that side this long...
MAX_VIEW_GAP = 4.        # Allow a brief recognition flicker or head movement.
EXCHANGES = 2            # ...and this many of their turns were heard meanwhile.
RECENT_SPEECH = 25.      # The conversation is still going.
LULL_SECONDS = 2.5       # Never while someone is talking: wheels are loud and move the microphones.
GAP_SECONDS = 180.       # At most one such turn in three minutes.
GAP_AFTER_STOP = 600.    # A person stopping or refusing it keeps it away much longer.


@dataclass(frozen=True)
class Turn:
    degrees: float       # Positive is to his left, matching image_bearing.
    reason: str
    faces: int


class SocialTurn:
    def __init__(self):
        self.reset()
        self._sound_at = float('-inf')
        self._not_before = float('-inf')

    def reset(self):
        self._since, self._side, self._heard = None, 0, 0
        self._people = frozenset()
        self._last_view = self._spoke_at = float('-inf')

    def spoke(self, person, ended_at):
        """A person's turn ended. Only an identified speaker counts toward engagement."""
        self._sound_at = max(self._sound_at, ended_at)
        if person in self._people and self._since <= ended_at <= self._last_view + MAX_VIEW_GAP:
            self._spoke_at = max(self._spoke_at, ended_at)
            self._heard += 1

    def replied(self, at):
        self._sound_at = max(self._sound_at, at)

    def turned(self, now, refused=False):
        self._not_before = now + (GAP_AFTER_STOP if refused else GAP_SECONDS)
        self.reset()

    def consider(self, now, faces, neck_deg, speaking=False) -> Turn | None:
        """faces: fresh boxes from a settled camera. Returns a turn, or None to stay put."""
        if now - self._last_view > MAX_VIEW_GAP:
            self.reset()
        people = frozenset(f['identity'] for f in faces if f.get('identity'))
        if not people or any(f.get('identity_carried') for f in faces):
            return None
        observed = min(f['at'] for f in faces if f.get('identity'))
        if observed < self._last_view or not 0 <= now - observed <= MAX_VIEW_GAP:
            return None
        bearings = [image_bearing(f['box'], neck_deg) for f in faces]
        side = 1 if min(bearings) > COMFORT_DEG else -1 if max(bearings) < -COMFORT_DEG else 0
        if side == 0:
            # Somebody is within comfortable reach: the body already faces the group well enough.
            self.reset()
            return None
        if side != self._side or people != self._people:
            self.reset()
            self._since, self._side, self._people = observed, side, people
            self._last_view = observed
            return None
        self._last_view = observed
        if (speaking or now < self._not_before or observed - self._since < SUSTAIN_SECONDS
                or self._heard < EXCHANGES or now - self._spoke_at > RECENT_SPEECH
                or now - self._sound_at < LULL_SECONDS):
            return None
        # Face the middle of the people there, so the head can address each of them.
        middle = (min(bearings) + max(bearings)) / 2
        return Turn(round(middle, 1), 'craned_at_one_person' if len(faces) == 1 else 'craned_at_the_group', len(faces))
