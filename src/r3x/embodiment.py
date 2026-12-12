"""Transient body language owned by CoreState. No devices, timers or stored mood."""
from dataclasses import dataclass, replace
from enum import Enum
from threading import Lock
from typing import Callable, Literal


HOLD_SECONDS = 2.
RECOVERY_SECONDS = 4.
MAX_SECONDS = 45.  # A stalled output worker cannot keep a posture indefinitely.


@dataclass(frozen=True)
class Feeling:
    name: Literal['skeptical', 'delighted', 'deflated']
    strength: float

    @classmethod
    def for_gesture(cls, primitive: str, intensity: str) -> 'Feeling | None':
        if intensity not in ('normal', 'subtle'):
            return None
        k = .5 if intensity == 'subtle' else 1.
        if primitive == 'wiggle':
            return cls('delighted', k)
        if primitive == 'skeptical':
            return cls('skeptical', k)
        if primitive == 'deflated':
            return cls('deflated', k)
        return None

    @property
    def restrained(self) -> bool:
        return self.name != 'delighted'


class VocalCue(Enum):
    """Local performance hints from explicit delivery tags, scoped to one phrase."""
    LAUGH = 'laughs'
    MISCHIEF = 'mischievously'
    SARCASM = 'sarcastic'
    EXCITEMENT = 'excited'

    @property
    def posture(self) -> Feeling | None:
        if self is VocalCue.SARCASM:
            return Feeling('skeptical', .8)
        if self is VocalCue.EXCITEMENT:
            return Feeling('delighted', .85)
        return None


@dataclass(frozen=True)
class Expression:
    turn_id: str
    request_id: str
    onset: float
    feeling: Feeling
    release_at: float | None = None


class Embodiment:
    """Commit only validated gesture receipts. Speech and idle sample the same clock."""
    def __init__(self, clock: Callable[[], float]):
        self.clock = clock
        self._lock = Lock()
        self._version = 0
        self._current: Expression | None = None
        self._pending: str | None = None

    def clear(self) -> None:
        with self._lock:
            self._version += 1
            self._current = None
            self._pending = None

    def playback(self, turn_id: str) -> None:
        with self._lock:
            if self._pending is not None and self._pending != turn_id:
                self._version += 1
                self._pending = None
            if self._current and self._current.turn_id != turn_id:
                self._version += 1
                self._current = None

    def begin_gesture(self, turn_id: str) -> int:
        with self._lock:
            self._version += 1
            self._current = None
            self._pending = turn_id
            return self._version

    def delivered(self, version: int, turn_id: str, request_id: str, feeling: Feeling | None) -> None:
        with self._lock:
            if version != self._version or self._pending != turn_id:
                return
            self._pending = None
            self._version += 1
            if feeling:
                self._current = Expression(turn_id, request_id, self.clock(), feeling)

    def finish(self, turn_id: str, completed: bool) -> None:
        with self._lock:
            if self._pending == turn_id:
                self._version += 1
                self._pending = None
            current = self._current
            if current and current.turn_id == turn_id and current.release_at is None:
                self._version += 1
                self._current = replace(current, release_at=self.clock() + HOLD_SECONDS) if completed else None

    def sample(self, turn_id: str | None = None) -> Feeling | None:
        """A new reply never borrows the previous line's feeling. Idle can see its recovery."""
        with self._lock:
            current = self._current
            if not current or (turn_id is not None and current.turn_id != turn_id):
                return None
            now = self.clock()
            end = current.onset + MAX_SECONDS
            if current.release_at is not None:
                end = min(end, current.release_at + RECOVERY_SECONDS)
            if now >= end:
                self._current = None
                self._version += 1
                return None
            remaining = min(1., (end - now) / RECOVERY_SECONDS)
            return replace(current.feeling, strength=current.feeling.strength * remaining)
