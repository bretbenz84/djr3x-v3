"""Ephemeral room evidence and one conditional performance owned by CoreState."""
from collections import deque
from dataclasses import dataclass
from threading import RLock
from uuid import uuid4


@dataclass(frozen=True)
class Reading:
    epoch: int
    end: float
    scores: tuple[float, ...]   # 160 ms bins, up to 24.
    levels: tuple[float, ...]   # 50 ms RMS levels, dBFS.
    seconds: float


# Order from the December 14 listening experiment. A local edit can remove or
# reassign a recording, so each step also requires its original reviewed tag.
STEPS = ('83','85','82','84','81','88','87','86','89','90','16','19','09','06','30','28','26')
TAGS = ('chuckles',)*5 + ('laughs',)*5 + ('laughs hard',)*4 + ('laughs uncontrollably',)*3
# Invitations are broader than the recordings ranked for matching. A nervous,
# relieved or sheepish laugh must never be treated as an invitation.
PLAYFUL_REACTIONS = frozenset(TAGS) | {'laughs playfully', 'snickers', 'snort laughs'}
THRESHOLDS = (0,24,28,31,33,35,37,40,43,46,50,55,59,63,68,72,77)
ENERGY_DB = (-30,-29.6,-29.2,-28.8,-28.4,-28,-27.5,-27,-26,-25,-23,-22,-21,-20,-19,-18.5,-17)


@dataclass(frozen=True)
class Burst:
    epoch: int
    start: float
    end: float
    duration: float
    level: float
    pulses: int
    confidence: float
    score: int
    rank: int
    strength: int


def measure(epoch, samples, floor, confidence, prior=None):
    # One observation per 50 ms, even where four overlapping windows saw it.
    times = sorted(samples)
    levels = sorted(samples.values(), reverse=True)
    level = levels[int(.15*len(levels))]
    duration = len(times)*.05
    pulses, last, valley = 0, float('-inf'), float('-inf')
    for t in times:
        value = samples[t]
        if t-last > 3 and value >= level-9 and value > valley+4:
            pulses += 1
            last, valley = t, value
        valley = min(valley, value)
        if t+1 not in samples:
            valley = float('-inf')
    loudness = min(1., max(0., (level-max(floor+6, -54))/32))
    score = round(55*loudness + 30*min(1., duration/2.4) + 15*min(1., (pulses-1)/5))
    strength = score
    if duration < .4:
        strength = min(score-7, 46)
    elif duration < .6:
        strength = min(score, 54)
    elif duration < 1.1:
        strength = min(score, 66)
    if duration >= .75:
        strength = max(strength, 35)
    if duration >= 1.4:
        strength = max(strength, 50)
    rank = max(i for i, threshold in enumerate(THRESHOLDS) if threshold <= max(0, strength))
    if prior and rank == prior.rank and times[0]/20 - prior.end < 5:
        change = strength - prior.strength
        if not change and abs(duration-prior.duration) >= .2:
            change = duration-prior.duration
        neighbor = rank + (change > 0) - (change < 0)
        if 0 <= neighbor < len(TAGS) and TAGS[neighbor] == TAGS[rank]:
            rank = neighbor
    return Burst(epoch, times[0]/20, (times[-1]+1)/20, duration, level, pulses,
                 confidence, score, rank, strength)


def marker(text: str) -> bool:
    # Only a hint to check the audio. A single "ha", real words and commands all survive.
    parts = text.casefold().replace(',', ' ').strip(' .!?').split()
    return (parts in ([], ['[laughter]'], ['[laughs]'], ['(laughter)']) or
            2 <= len(parts) <= 12 and all(p in ('ha', 'haha', 'hahaha') for p in parts) or
            parts in (['haha'], ['hahaha'], ['hahahaha']))


def possible_laugh(capture, transcript):
    """Ask for an acoustic check, never authorize a reply from words."""
    return (bool(transcript.text.strip(' .!?')) and marker(transcript.text)
            and marker(transcript.heard_as or '') and not capture.echo_risk
            and not capture.overlap and not capture.truncated and not capture.wheels_risk
            and not capture.channel and not capture.parent_capture_id
            and capture.sample_rate == 16000 and capture.ended_by != 'playback_boundary')


def active_bins(reading, after, floor):
    origin = reading.end - len(reading.levels) * .05
    for i, score in enumerate(reading.scores):
        if score < .85:
            continue
        start = max(after, origin + i*.16)
        end = min(reading.end, origin + (i+1)*.16)
        for j, level in enumerate(reading.levels):
            center = origin + .025 + j*.05
            if start <= center < end and level > floor+7:
                yield start, end, score, round(center*20-.5), level


def covers(observed, intervals):
    """Every voiced interval needs independent high-confidence coverage."""
    if not intervals:
        return False
    spans = sorted((a-.08, b+.08) for a,b in observed)
    for start, end in intervals:
        if end <= start:
            return False
        for a,b in spans:
            if a <= start < b:
                start = b
        if start < end:
            return False
    return True


class LaughExchange:
    """Only the conversation worker may claim a reply. ASR may withdraw it."""
    def __init__(self, detector, trace):
        self.detector, self.trace = detector, trace
        self.lock = RLock()
        self.window = None
        self.epoch = 0
        self.playing = None
        self.observed = deque(maxlen=256)
        self.summary = None
        self.history = []
        self.samples = {}
        self.failed = False
        self.last_review = float("-inf")

    def arm(self, choice, turn_id, revision, at):
        with self.lock:
            if choice not in ('chuckle_once', 'laugh_along') or self.failed:
                return
            self.turn_id, self.revision, self.choice = turn_id, revision, choice
            self.deadline = at + 20
            self.history = []
            self._open(at)
            self.trace.emit('laugh_armed', turn_id=turn_id, choice=choice, after=at)

    def _open(self, at):
        self.epoch += 1
        self.samples = {}
        self.confidence = 0.
        self.latest = at
        self.floor = -65.
        self.window = self.epoch, at, min(self.deadline, at+6.)

    def end(self, reason):
        with self.lock:
            if self.window or self.playing:
                self.trace.emit('laugh_end', reason=reason, turn_id=self.turn_id, rounds=len(self.history))
            self.window = None
            if self.playing:
                self.playing.event.set()
                self.playing = None
            if reason in ('stop', 'gap'):
                self.epoch += 1
                self.observed.clear()
                self.summary = None

    def _observe(self, r: Reading):
        epoch, after, _ = self.window
        if r.epoch != epoch or r.end <= self.latest:
            return
        self.latest = r.end
        self.trace.emit('laugh_inference', turn_id=self.turn_id, epoch=epoch, end=r.end,
                        score=round(max(r.scores), 4), seconds=r.seconds, skipped=self.detector.skipped)
        if max(r.scores) < .85:
            # Exclude synthetic padding and loud bursts from the background estimate.
            quiet = sorted(v for v in r.levels if -95 < v < -40)
            if quiet and not self.samples:
                self.floor = max(-76., min(-45., quiet[len(quiet)//4]))
            return
        for start, end, score, tick, level in active_bins(r, after, self.floor):
            self.samples[tick] = level
            self.confidence = max(self.confidence, score)
            if score >= .95 and (not self.observed or self.observed[-1] != (start, end)):
                self.observed.append((start, end))

    def review(self, capture, revision, *, trusted):
        """One bounded pass over a laugh-only capture on the turn worker, never the ASR thread."""
        with self.lock:
            epoch, window = self.epoch, self.window
            if self.failed or self.playing or capture.ended_at <= self.last_review:
                return None
            self.last_review = capture.ended_at
        # Preserve the end of a long laugh. Align to 50 ms and pad short input on the left.
        pcm = capture.pcm[-128000:]
        size = max(32000, ((len(pcm)+1599)//1600)*1600)
        try:
            reading = self.detector.analyze(epoch, capture.ended_at, pcm.rjust(size, b'\0'))
        except Exception as exc:
            self.trace.emit('provider_failed', capability='laughter_capture', error_type=type(exc).__name__)
            return None
        samples = {}
        peak = 0.
        spans = set()
        for start, end, score, tick, level in active_bins(reading, capture.started_at, -65.):
            if score >= .95:
                spans.add((start, end))
            samples[tick] = level
            peak = max(score, peak)
        self.trace.emit('laugh_review', capture_id=capture.capture_id, score=round(max(reading.scores), 4),
                        active=len(samples)*.05, seconds=reading.seconds, armed=bool(window))
        if trusted and not covers(spans, [(capture.started_at+a, capture.started_at+b)
                                          for a,b in capture.voiced_intervals]):
            self.trace.emit('laugh_skipped', capture_id=capture.capture_id, reason='incomplete_coverage')
            return None
        with self.lock:
            if epoch != self.epoch or window != self.window or self.playing or self.failed:
                return None
            if len(samples) < 3 or self.trace.clock() - (max(samples)+1)/20 > 1.4:
                self.trace.emit('laugh_skipped', capture_id=capture.capture_id,
                                reason='weak_evidence' if len(samples) < 3 else 'stale')
                return None
            if window and (self.revision != revision or min(samples)/20 < window[1]):
                return None
            if window and (min(samples)/20 > window[1]+4 or self.trace.clock() > window[2]):
                self.end('expired')
            if not self.window:
                # An independent laugh must earn a conversational decision. No
                # permission to play or rearm is inherited from an earlier line.
                self.review_capture_id = capture.capture_id
                self.turn_id, self.revision, self.choice = uuid4().hex, revision, 'ask'
                self.history = []
                self.deadline = capture.ended_at + 20
                self._open(capture.started_at)
            return measure(self.epoch, samples, -65., peak, self.history[-1][0] if self.history else None)

    def _drain(self):
        while self.window and self.detector.results:
            self._observe(self.detector.results.popleft())

    def covered(self, intervals):
        """Absolute voiced times only. Require evidence throughout, not just at onset."""
        with self.lock:
            self._drain()
            return covers(self.observed, intervals)

    def duplicate(self, capture, transcript):
        return (not capture.overlap and not capture.truncated and not capture.echo_risk
                and marker(transcript.text) and marker(transcript.heard_as or '')
                and self.covered([(capture.started_at+a, capture.started_at+b)
                                  for a,b in capture.voiced_intervals]))

    def candidate(self, now):
        with self.lock:
            if not self.window:
                return None
            if self.detector.failure:
                self.failed = True
                self.trace.emit('provider_failed', capability='laughter', error_type=self.detector.failure)
                self.end('provider_failed')
                return None
            self._drain()
            epoch, after, until = self.window
            if now > until or (now > after+4.4 and not self.samples):
                self.end('expired')
                return None
            if len(self.samples) < 2:
                return None
            burst = measure(epoch, self.samples, self.floor, self.confidence,
                            self.history[-1][0] if self.history else None)
            if burst.start > after+4:
                self.end('stale')
                return None
            if now-burst.end > 1.4:
                # A short early sound may age out while speech still has the floor.
                # Discard it without losing the rest of the original onset window.
                if now < after+4:
                    self.trace.emit('laugh_skipped', turn_id=self.turn_id, reason='stale',
                                    age=now-burst.end, active=burst.duration)
                    self.samples.clear()
                    self.confidence = 0.
                else:
                    self.end('stale')
                return None
            if now-burst.end < .35 and burst.end-burst.start < 1.85:
                return None
            if self.latest < burst.end+.12 and burst.end-burst.start < 1.85:
                return None
            return burst

    def claim(self, burst, revision, cancel):
        with self.lock:
            if not self.window or self.epoch != burst.epoch or self.revision != revision:
                return False
            self.window = None
            self.playing = cancel
            return True

    def delivered(self, burst, tag, at, cancel) -> bool:
        with self.lock:
            if self.playing is not cancel or cancel.event.is_set():
                return False
            self.playing = None
            self.history.append((burst, tag))
            self.summary = (at, {'source_turn': self.turn_id, 'room_laughter': [
                {'started_at': b.start, 'ended_at': b.end, 'intensity': b.score, 'rex_played': t}
                for b,t in self.history]})
            if self.choice in ('laugh_along', 'ask') and len(self.history) < 4 and at < self.deadline:
                self.choice = 'laugh_along'
                self._open(at)
            else:
                self.trace.emit('laugh_end', reason='completed', turn_id=self.turn_id, rounds=len(self.history))
            return True

    def take_summary(self, now):
        with self.lock:
            item, self.summary = self.summary, None
            return item[1] if item and now-item[0] <= 30 else None
