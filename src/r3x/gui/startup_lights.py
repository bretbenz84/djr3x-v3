"""Dashboard rendering of the LED board's boot sequence (head.cpp and chest.cpp).

Times are monotonic seconds. Use the board's phase boundaries and sound envelope,
with local spark patterns because the board's random seed is not transmitted.
"""
from __future__ import annotations

from bisect import bisect_right
import math
from dataclasses import dataclass


@dataclass
class Startup:
    start: float
    span: float
    hosted: bool
    ready: float | None = None
    sound: float | None = None
    moments: tuple[float, float, float] | None = None
    level: int = 130

    @classmethod
    def begin(cls, now, value):
        span = int(value) if value.isdigit() else 12800
        return cls(now, max(3., min(60., span / 1000)), bool(value))

    def finish(self, now):
        if self.ready is None:
            self.ready = now

    def since_ready(self, now):
        deadline = self.start + self.span + (10 if self.hosted else 0)
        return now - (self.ready if self.ready is not None else deadline)

    def eyes(self, now):
        t = self.since_ready(now)
        if t >= .65:
            return 1.
        return 110/255 if .25 <= t < .32 else 180/255 if .43 <= t < .52 else 0.

    def mouth(self, now, distance, glow):
        import numpy as np
        since = self.since_ready(now)
        if since >= 1.5:
            return glow + (64/255 - glow) * max(0., (3 - since) / 1.5)
        if since >= .9:
            return np.full_like(glow, 64/255)
        elapsed = min(now, now - since)
        heard = elapsed - (self.sound if self.sound is not None else self.start + 1.6)
        wait, grow, end = self.moments or (2., 6.5, self.span - 1.6)
        if since < 0 and (heard < wait or (self.sound is None and now - self.start < 4)):
            return np.zeros_like(glow)

        # Each of the 80 LEDs gets a staggered 360 ms twinkle. Quiet gaps suppress them.
        age = now - self.start
        index = np.arange(80).reshape(10, 8)
        phase = (age + (index * .137) % 2.8) / .36
        loud = max(0., min(1., (self.level - 60) / 100))
        coin = (index * 137 + np.floor(phase) * 71) % 251
        pixels = np.where(coin < loud * 8, (1 - abs(phase % 1 * 2 - 1)) * 96, 0.)
        if heard < grow and since < 0:
            return pixels / 255
        progress = max(0., min(1., (heard - grow) / max(.001, end - grow)))
        reach, level = 150 * progress**2, 18 + 16 * progress
        reach += (315 - reach) * max(0., min(1., since / .65))
        level += (64 - level) * max(0., since / .9)
        behind = reach - distance
        noise = (index * 117 + int(age / .055) * 79) % 251
        pixels[behind >= 0] = level
        spark = (behind > -60) & (behind < 26) & (noise < 52)
        pixels[spark] = 48 + noise[spark] * .8
        return pixels / 255

    def chest(self, now, blocks, random_at):
        """Nine blocks and three bottom-to-top bars. No eighth light holds until READY."""
        age, since = now - self.start, self.since_ready(now)
        opening = .1 + .9 * min(1., age / 4)**2 if since < 0 else 1.
        step = int(age / .085)
        def pixel(rgb, strength, i):
            if since < 0 and random_at(step, i) < .025 * opening:
                return (185, 203, 220)
            return tuple(int(c * strength * opening) for c in rgb)

        for i, color in enumerate(blocks):
            dt = max(age - (self.span - 3 + i * .19), since - i * .06 if since >= 0 else -1)
            # Firmware bootGate: two false starts, then one last dip.
            phase = bisect_right((0, .05, .12, .17, .23, .30, .33), dt)
            gate = (0, 1, 0, .43, 0, 1, .24, 1)[phase]
            blocks[i] = pixel(color, gate, i)
        for col, pace in enumerate((1., .8, .9)):
            body = ((128, 0, 0), (0, 20, 144), (112, 152, 152))[col]
            tip = ((255, 56, 16), (64, 112, 255), (255, 255, 255))[col]
            height = min(7., 1 + min(age, age - since) * pace * 8 / self.span)
            if since < 0:
                height = max(0., height - 1.6 * max(0., math.sin(age * 4 + col * 2))**6)
            else:
                height += (8 - height) * min(1., since / .9)
            for row in range(8):
                blocks.append(pixel(tip if row == math.ceil(height)-1 else body,
                                    min(1., max(0., height-row)), 9 + col*8 + row))
        return blocks
