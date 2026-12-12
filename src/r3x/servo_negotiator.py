"""One active Maestro writer and at most one bounded handoff. No worker or command replay."""
from dataclasses import dataclass, field
from threading import Condition, get_ident
import time


# A priority wins the next slot. Only interruptible motion can be asked to yield.
_PRIORITY = {
    'idle': 0, 'dance': 0, 'hand': 1, 'microphone': 1, 'reflex': 2, 'talking': 3,
    'attention': 4, 'gesture': 4, 'pose': 5, 'sentry': 5,
    'operator': 6, 'base_park': 6, 'base_release': 6,
    'startup': 7, 'telepresence_wake': 7, 'park': 8, 'shutdown': 8,
}
_YIELDING = frozenset({'idle', 'dance', 'microphone', 'reflex', 'talking'})
_HANDOFF_SECONDS = .8


@dataclass
class Claim:
    kind: str
    thread: int = field(default_factory=get_ident)
    blocked_by: str | None = None
    interrupted_by: str | None = None
    waited: float = 0.

    @property
    def priority(self):
        return _PRIORITY.get(self.kind, -1)


class ServoNegotiator:
    """The incumbent finishes its hold and releases the bus before a successor enters."""
    def __init__(self, bus_lock):
        self._bus = bus_lock
        self._changed = Condition()
        self.active: Claim | None = None
        self.pending: Claim | None = None

    @property
    def busy(self):
        return self._bus.locked() or self.pending is not None

    def cancel(self):
        with self._changed:
            for claim in (self.active, self.pending):
                if claim:
                    claim.interrupted_by = 'stop'
            self.pending = None
            self._changed.notify_all()

    def acquire(self, claim: Claim, cancel, clock, expires: float, validate=None) -> str | None:
        """Return a refusal reason or transfer exclusive ownership to the caller."""
        with self._changed:
            if self.pending is None and self._bus.acquire(blocking=False):
                self.active = claim
                return None
            current = self.active
            claim.blocked_by = current.kind if current else 'transport'
            if self.pending and claim.priority <= self.pending.priority:
                claim.blocked_by = self.pending.kind
                return 'ServoBusy'
            if claim.priority <= 1:
                return 'ServoBusy'
            if current and (current.thread == claim.thread or claim.priority <= current.priority):
                return 'ServoBusy'
            if not current and not self.pending and claim.kind != 'gesture':
                return 'ServoBusy'
            # Do not reserve a slot for expired, cancelled or superseded work.
            if validate and (reason := validate()):
                return reason
            if cancel.event.is_set():
                return 'ServoCancelled'
            if clock() >= expires:
                return 'StaleServoRequest'
            if self.pending:
                self.pending.interrupted_by = claim.kind
            self.pending = claim
            if current and (current.kind in _YIELDING or
                            (claim.kind in ('shutdown', 'park') and current.kind in ('attention', 'gesture'))):
                current.interrupted_by = claim.kind
            self._changed.notify_all()
            start = time.monotonic()
            try:
                while True:
                    if claim.interrupted_by or cancel.event.is_set():
                        return 'ServoCancelled'
                    left = min(expires - clock(), start + _HANDOFF_SECONDS - time.monotonic())
                    if left <= 0:
                        return 'StaleServoRequest' if clock() >= expires else 'ServoBusy'
                    if self._bus.acquire(blocking=False):
                        self.active = claim
                        return None
                    self._changed.wait(min(.02, left))
            finally:
                claim.waited = time.monotonic() - start
                if self.pending is claim:
                    self.pending = None
                self._changed.notify_all()

    def release(self):
        with self._changed:
            self.active = None
            self._bus.release()
            self._changed.notify_all()
