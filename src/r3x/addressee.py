"""Short-lived evidence that a human turn was meant for someone else.

Only an accepted decision by the conversation owner starts an aside. It belongs
to the exchange, never a voice, face or named individual. No persistent data.
"""
from __future__ import annotations

from dataclasses import dataclass

from .contracts import Capture, Transcript

# December 17: 20.7 s from "I was talking to Max" to the next words to him.
# Separate from the 20 s limit on postponing Rex's own proactive conversation.
ASIDE_SECONDS = 25.

ELSEWHERE = frozenset({'talking_to_animal', 'other_addressee', 'background_conversation', 'device_speech'})

# While the audience is ambiguous let the model explicitly choose silence or
# rejoin in words. In particular, neither looking nor moving is a way to ask.
# Stop and power-down have their own priority paths in the runtime.
CONVERSATIONAL = frozenset({
    'remain_silent', 'respond_with_intent', 'conversation_feedback', 'conversation_settings',
    'shut_down', 'systems_status', 'weather', 'calendar', 'personal_history', 'recall', 'recall_conversations',
})


def called_rex(text: str) -> bool:
    """A call at the edge of the utterance can offer actions again. The model
    must still decide who was addressed. A name in the middle is insufficient."""
    line = ' '.join(text.casefold().split()).strip(' .?!')
    for name in ('rex', 'dj rex', 'r3x', 'dj r3x'):
        if line.endswith(', ' + name):
            return True
        for greeting in ('', 'hey ', 'hey, ', 'okay ', 'ok '):
            call = greeting + name
            if line == call or line.startswith((call + ',', call + '!', call + '?', call + '.')):
                return True
            if line.startswith(call + ' '):
                # Speech recognition often omits the comma. Keep common third-person
                # references ("Rex was ...") distinct from "Rex would you ...".
                tail = line[len(call)+1:].split()
                if tail[0] in {'can', 'could', 'will', 'would', 'should', 'did', 'do'}:
                    return tail[1:2] == ['you']
                return tail[0] not in {'is', 'was', 'has', 'said', 'says', 'can’t', "can't", 'does'}
    return False


def clear_source(capture: Capture, transcript: Transcript) -> bool:
    return (transcript.trusted and not capture.echo_risk and not capture.truncated
            and capture.overlap is not True)


def guarded(context: dict) -> bool:
    aside = context.get('side_conversation')
    return bool(aside and not aside['called_rex'])


@dataclass(frozen=True)
class Aside:
    source_turn: str
    reason: str
    at: float

    def for_turn(self, capture: Capture, transcript: Transcript) -> dict | None:
        # Use capture time, so backlogged words still belong to their exchange.
        age = capture.speech_ended_at - self.at
        if not 0 <= age < ASIDE_SECONDS:
            return None
        return {'reason': self.reason, 'seconds_ago': round(age, 1),
                'called_rex': clear_source(capture, transcript) and called_rex(transcript.text)}
