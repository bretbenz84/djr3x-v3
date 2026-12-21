"""Timing and acoustic evidence for the ordinary reply, never a participation decision."""
from collections import deque
from dataclasses import dataclass
from queue import Queue
from weakref import ref

from .addressee import clear_source
from .contracts import Capture, Transcript
from .history import Exchange, TurnHistory
from .speakers import VoiceObservation, distinct_voice


class TurnQueue(Queue):
    def snapshot(self):
        """Copy references once. Never take a turn away from the normal state owner."""
        if not self.mutex.acquire(blocking=False):
            return ()  # ASR is publishing. The words still get their own turn.
        try:
            return tuple(self.queue)
        finally:
            self.mutex.release()


@dataclass(frozen=True)
class RecentTurn:
    turn_id: str
    end: float
    voice: VoiceObservation
    exchange: ref[Exchange]
    person_id: str | None


class GroupTurns:
    """Compare against a few nearby exchanges without keeping a second transcript."""
    def __init__(self):
        self.recent: deque[RecentTurn] = deque(maxlen=3)

    def view(self, turn_id: str, capture: Capture, transcript: Transcript, voice: VoiceObservation,
             history: TurnHistory, queued: tuple, revision: int, window: float, person_id: str | None = None) -> dict:
        if not clear_source(capture, transcript) or not voice or not voice.embedding:
            return {}
        earlier, later = [], []
        for prior in self.recent:
            age = capture.speech_ended_at - prior.end
            if not 0 <= age <= 15:
                continue
            exchange = prior.exchange()
            if (exchange and not exchange.private_to and any(t is exchange for t in history.turns)
                    and (prior.person_id != person_id if prior.person_id and person_id
                         else distinct_voice(prior.voice, voice))):
                earlier.append({'turn_id': prior.turn_id, 'seconds_ago': round(age, 1)})
        self.recent.append(RecentTurn(turn_id, capture.speech_ended_at, voice, ref(history.turns[-1]), person_id))
        # Only completed, already queued speech. Each capture still goes through
        # its own speaker attribution and normal conversation turn.
        for part, words, rev, perceived in queued:
            gap = part.speech_ended_at - capture.ended_at
            if (rev == revision and part.session_id == capture.session_id and 0 < gap <= window
                    and perceived and clear_source(part, words) and not part.self_noise_risk
                    and words.text.strip() and len(words.text) <= 240 and distinct_voice(voice, perceived.voice)):
                later.append({'seconds_later': round(gap, 1), 'words': words.text})
        if not earlier and not later:
            return {}
        return {'earlier_other_voice': earlier, 'later_other_voice': later}
