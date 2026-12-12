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
    """Commit only validated gesture receipts. Speech and idle sample the same clock.

    `emit` traces each posture: started, first read by speech and by idle, released, ended.
    """
    def __init__(self, clock: Callable[[], float], emit: Callable[..., None] | None = None):
        self.clock = clock
        self.emit = emit
        self._lock = Lock()
        self._version = 0
        self._current: Expression | None = None
        self._pending: str | None = None
        self._readers: set[str] = set()

    def _end(self, reason: str, rows: list) -> None:
        """Caller holds the lock."""
        current, self._current = self._current, None
        if current:
            rows.append(('ended', current, dict(reason=reason, seconds=round(self.clock() - current.onset, 2))))

    def _trace(self, rows: list) -> None:
        if self.emit:
            for phase, e, extra in rows:
                self.emit('posture', phase=phase, feeling=e.feeling.name, turn_id=e.turn_id,
                          request_id=e.request_id, **extra)

    def clear(self) -> None:
        rows = []
        with self._lock:
            self._version += 1
            self._end('cleared', rows)
            self._pending = None
        self._trace(rows)

    def playback(self, turn_id: str) -> None:
        rows = []
        with self._lock:
            if self._pending is not None and self._pending != turn_id:
                self._version += 1
                self._pending = None
            if self._current and self._current.turn_id != turn_id:
                self._version += 1
                self._end('another_reply', rows)
        self._trace(rows)

    def begin_gesture(self, turn_id: str) -> int:
        rows = []
        with self._lock:
            self._version += 1
            self._end('new_gesture', rows)
            self._pending = turn_id
            version = self._version
        self._trace(rows)
        return version

    def delivered(self, version: int, turn_id: str, request_id: str, feeling: Feeling | None) -> None:
        rows = []
        with self._lock:
            if version != self._version or self._pending != turn_id:
                return
            self._pending = None
            self._version += 1
            if feeling:
                self._current = Expression(turn_id, request_id, self.clock(), feeling)
                self._readers = set()
                rows.append(('started', self._current, dict(strength=feeling.strength)))
        self._trace(rows)

    def finish(self, turn_id: str, completed: bool) -> None:
        rows = []
        with self._lock:
            if self._pending == turn_id:
                self._version += 1
                self._pending = None
            current = self._current
            if current and current.turn_id == turn_id and current.release_at is None:
                self._version += 1
                if completed:
                    self._current = replace(current, release_at=self.clock() + HOLD_SECONDS)
                    rows.append(('released', self._current, dict(fades_over=HOLD_SECONDS + RECOVERY_SECONDS)))
                else:
                    self._end('playback_failed', rows)
        self._trace(rows)

    def sample(self, turn_id: str | None = None) -> Feeling | None:
        """A new reply never borrows the previous line's feeling. Idle can see its recovery."""
        rows = []
        try:
            with self._lock:
                current = self._current
                if not current or (turn_id is not None and current.turn_id != turn_id):
                    return None
                now = self.clock()
                end = current.onset + MAX_SECONDS
                if current.release_at is not None:
                    end = min(end, current.release_at + RECOVERY_SECONDS)
                if now >= end:
                    self._end('faded' if end < current.onset + MAX_SECONDS else 'ceiling', rows)
                    self._version += 1
                    return None
                remaining = min(1., (end - now) / RECOVERY_SECONDS)
                feeling = replace(current.feeling, strength=current.feeling.strength * remaining)
                reader = 'idle' if turn_id is None else 'speech'
                if reader not in self._readers:
                    self._readers.add(reader)
                    rows.append((reader, current, dict(strength=round(feeling.strength, 3),
                                                       seconds=round(now - current.onset, 2))))
                return feeling
        finally:
            self._trace(rows)
