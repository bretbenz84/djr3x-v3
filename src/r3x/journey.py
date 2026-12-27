"""One requested trip in the room odometer's run-local frame. Nothing persisted."""
from dataclasses import dataclass, field
import math

from .room_map import simplify, thumb_shift, DEG_PER_COLUMN, SHIFT_COLUMNS

MAX_AGE = 600.
ARRIVAL_M = .15
MAX_LEG_M = .65


@dataclass(frozen=True)
class Journey:
    started: float
    start: tuple[float, float, float]
    spot: str | None
    points: tuple[tuple[float, float], ...]
    view: bytes | None = field(repr=False)

    @classmethod
    def capture(cls, started, start, spot, view, odometer):
        end = odometer.pose()
        if not start or not end or odometer.lifted_since(started):
            return None
        path = [start[:2], *(p[1:3] for p in odometer.since(started)), end[:2]]
        if not all(math.isfinite(v) for point in path for v in point) or not math.isfinite(start[2]):
            return None
        if max(math.dist(start[:2], p) for p in path) < .2:
            return None
        # Subdivide each bend independently. Never cut across an inside corner
        # or turn a telemetry jump into an invented straight passage.
        if any(math.dist(a, b) > .4 for a, b in zip(path, path[1:])):
            return None
        points = simplify(path, tolerance=.055)
        return cls(started, start, spot, tuple(points), view)

    def usable(self, now, odometer):
        pose = odometer.pose()
        return bool(pose and all(map(math.isfinite, pose)) and 0 <= now - self.started <= MAX_AGE
                    and not odometer.lifted_since(self.started)
                    and math.dist(pose[:2], self.points[-1]) <= ARRIVAL_M)


def visual_rotation(samples: list[tuple[float, bytes]]) -> float | None:
    """Independent veto only. Require an uninterrupted pan of overlapping, textured views."""
    if len(samples) < 4:
        return None
    rotation = 0.
    for (start, previous), (end, current) in zip(samples, samples[1:]):
        if not 0 < end - start <= .45:
            return None
        match = thumb_shift(current, previous)
        if not match or match[1] < .70 or abs(match[0]) >= SHIFT_COLUMNS * DEG_PER_COLUMN:
            return None
        rotation += match[0]
    return rotation
