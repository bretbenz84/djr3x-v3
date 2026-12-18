"""Rex's own session mood. Only delivered events change it. No person or dialogue is stored."""
from dataclasses import dataclass
from threading import Lock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .contracts import ToolCall
    from .output import Delivery

from .embodiment import Feeling


# Reuse existing postures at a fraction of the strength of a deliberate gesture.
POSTURES = {'happy': 'amused', 'excited': 'delighted', 'affectionate': 'warm',
            'disappointed': 'deflated', 'bored': 'skeptical', 'lonely': 'deflated'}
AFTER = {'type': ['string', 'null'], 'enum': [None, 'settled', *POSTURES],
         'description': 'How this exchange changes YOUR mood beyond this line. Usually null. '
                        'settled to let go of an earlier feeling, especially when things turn serious. '
                        'Never rate a person or infer how they feel.'}


@dataclass(frozen=True)
class Mood:
    name: str
    strength: float
    cause: str


class Disposition:
    """One bounded feeling carried into the next decision and the ordinary idle pose."""
    def __init__(self, trace):
        self.trace = trace
        self._lock = Lock()
        self._current: Mood | None = None
        self._last = None

    def clear(self):
        with self._lock:
            self._current = self._last = None

    def _change(self, turn_id: str, name: str | None, cause: str, amount: float) -> None:
        with self._lock:
            if turn_id == self._last:
                return
            self._last = turn_id
            old = self._current
            if name == 'settled':
                new = None
            elif name in POSTURES:
                strength = amount + (old.strength if old and old.name == name else 0.)
                new = Mood(name, min(1., round(strength, 2)), cause)
            elif old and old.strength > .2:
                new = Mood(old.name, round(old.strength - .2, 2), old.cause)
            else:
                new = None
            self._current = new
        if old != new:
            self.trace.emit('mood_changed', turn_id=turn_id, reason=cause,
                            feeling=new.name if new else 'settled', strength=new.strength if new else 0.)

    def laughed_together(self, turn_id: str, tag: str):
        amount = {'chuckles': .25, 'laughs hard': .5, 'laughs uncontrollably': .65}.get(tag, .35)
        self._change(turn_id, 'happy', 'shared laughter', amount)

    def answered(self, turn_id: str, delivery: 'Delivery', calls: list['ToolCall'], *, self_talk=False) -> None:
        from .output import plain_text
        if (delivery.status != 'completed' or delivery.medium != 'audio' or delivery.underruns
                or not delivery.completed_text or delivery.completed_at is None):
            return
        name = None
        if len(calls) == 1 and calls[0].name in ('respond_with_intent', 'respond_with_gesture'):
            args = calls[0].arguments
            text = args.get('text')
            if not isinstance(text, str) or plain_text(text).split() != ' '.join(delivery.completed_text).split():
                return
            name = args.get('feeling_after')
        if name not in AFTER['enum']:
            return
        cause = 'a moment to myself' if self_talk else 'the exchange' if name else 'conversation moved on'
        self._change(turn_id, name, cause, .55)

    def describe(self) -> dict[str, str] | None:
        with self._lock:
            mood = self._current
        if mood:
            return {'feeling': mood.name, 'how_much': 'a little' if mood.strength < .4 else
                    'very' if mood.strength >= .8 else 'noticeably', 'from': mood.cause}

    def posture(self) -> Feeling | None:
        with self._lock:
            mood = self._current
        if mood:
            pose = 'delighted' if mood.name == 'happy' and mood.strength >= .8 else POSTURES[mood.name]
            return Feeling(pose, mood.strength * .65)


def valid_company_line(call: 'ToolCall', *, self_talk: bool) -> bool:
    """Only the welcome back can ask a question. Neither line can act or save facts."""
    args = call.arguments
    if call.name == 'remain_silent':
        return args.get('reason') == 'no_response_needed' and all(
            value is None for key, value in args.items() if key != 'reason')
    text = args.get('text')
    return (call.name == 'respond_with_intent' and isinstance(text, str)
            and 0 < len(text.strip()) <= 180 and text.count('?') <= (0 if self_talk else 1)
            and all(value is None for key, value in args.items() if key not in ('text', 'feeling_after')))
