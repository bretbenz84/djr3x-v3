"""The fortune teller's voice (owner, November 27, after run 3010103e: "The fortune teller feature needs to have
changes to the TTS to sound a little more thematic").

Rex keeps his own ElevenLabs voice, and the speech owner runs the fortune's PCM through a crystal ball: it is
played a little slower (SLOWER), which also sets it a little lower, and a soft echo (ECHOES) trails each word, as
if it came from the ball. Done here on the Mac, after the leveling, so it needs no other voice, model or request,
costs nothing and starts as quickly as any line. Stream-safe: chunks in, chunks out, the echo's tail at the end.
"""
from array import array
from collections.abc import Iterable, Iterator
import math
import sys

SLOWER = .92                         # Input samples read per output sample: 8 % slower and lower.
ECHOES = ((.21, .30), (.42, .12))    # (seconds behind, gain) of each echo of the slowed voice.
DRY = .85                            # The voice itself; with the echoes the peak stays within a leveled take's room.


def _pcm(values) -> bytes:
    out = array('h', (max(-32768, min(32767, round(v))) for v in values))
    if sys.byteorder != 'little':
        out.byteswap()
    return out.tobytes()


class CrystalBall:
    """16-bit mono PCM in, the same voice slowed and echoed out. Plain Python: a fortune is a few seconds."""

    def __init__(self, sample_rate: int):
        self.delays = [(round(seconds * sample_rate), gain) for seconds, gain in ECHOES]
        self.longest = max(d for d, _ in self.delays)
        self.pending: list[float] = []           # Input not yet read past (the resampler's look-ahead).
        self.position = 0.                       # Where the next output sample is read, into pending.
        self.past = [0.] * self.longest          # The last slowed samples, for the echoes.
        self.odd = b''                           # Half a sample left over from a chunk.

    def feed(self, chunk: bytes) -> bytes:
        data = self.odd + chunk
        whole = len(data) // 2 * 2
        self.odd = data[whole:]
        samples = array('h', data[:whole])
        if sys.byteorder != 'little':
            samples.byteswap()
        pending = self.pending
        pending.extend(samples)
        last = len(pending) - 1                  # Interpolation needs the sample after each point.
        slowed, at = [], self.position
        while at < last:
            i = int(at)
            f = at - i
            slowed.append(pending[i] * (1 - f) + pending[i + 1] * f)
            at += SLOWER
        drop = int(at) if slowed else 0
        self.pending, self.position = pending[drop:], at - drop
        return self._echo(slowed) if slowed else b''

    def finish(self) -> bytes:
        """The last of the voice, then the echoes dying away."""
        tail = self.pending[math.floor(self.position):]
        self.pending, self.position = [], 0.
        return (self._echo(tail) if tail else b'') + self._echo([0.] * self.longest)

    def _echo(self, slowed: list[float]) -> bytes:
        joined = self.past + slowed
        base = self.longest
        taps = [(base - delay, gain) for delay, gain in self.delays]
        out = [DRY * x + sum(gain * joined[start + n] for start, gain in taps) for n, x in enumerate(slowed)]
        self.past = joined[-self.longest:]
        return _pcm(out)


def crystal_ball(chunks: Iterable[bytes], sample_rate: int) -> Iterator[bytes]:
    ball = CrystalBall(sample_rate)
    for chunk in chunks:
        out = ball.feed(chunk)
        if out:
            yield out
    tail = ball.finish()
    if tail:
        yield tail
