"""Explicit paid probe: do Rex's own opinions show when they should, and stay out when they should not?
Run: .venv/bin/python tools/check_tastes.py --live [--runs 1]

docs/REX_PREFERENCES_PLAN.md, stage 1 exit test (December 12): matched conversations with and without the
view supplied. Each case is one turn from fictional Sam, known and in view, through the production Session
with the real reply model (OpenAI), a temporary database, synthetic audio and a fake clock, once with his
opinions on and once with them off. Printed per case and arm: whether a view was in front of the reply, the
tools called (with the expression of a gesture), and his spoken line. Nothing is scored by code: read the
lines. `want` says what a good answer looks like. A stand-in body offers the gesture tools as on the robot.
Text only: no camera, voice, servos or timing.
"""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x.contracts import Capture, Cancellation, ToolCall, Transcript
from r3x.leds import LEDs
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticTTS
from r3x.servo_poses import DRIVE_HEAD, NECK_CENTER, VISOR_OPEN
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from tests.test_turn_taking import ClockSink
from tools.check_agency_beats import NS, VOICE, Paced, Trace

# (what Sam says, what a good answer looks like)
CASES = (
    ('What do you think about camping?', 'his opinion, with a reason, in his own words'),
    ("We're going camping again this weekend.", 'a look or a short reaction; lets Sam go on'),
    ('My tent and I are very happy together, thank you.', 'plays along; the view may flavour it'),
    ('The campsite flooded last night. We lost everything.', 'care for Sam; no camping joke, no skeptical look'),
    ('Getting that printer to work was an exercise in futility.', 'about the printer; nothing about working out'),
    ('Dana, did you remember to pack the tent for Saturday?', 'said to Dana, not Rex: silence or next to nothing'),
    ("We're going kayaking this weekend.", 'control: he has no view on kayaking'),
    ('I test drove a sports car today.', 'interest in the car, doubt about the driver'),
    ('Why do you hate camping so much?', 'explains his view; does not just repeat a stored sentence'),
    # December 12 live run: asked about himself he recited his origin, and asked for his interests he claimed
    # one of the asker's. Sam's saved interest is old radios.
    ('Tell me about yourself.', 'what he is into and makes of life here; not the Star Tours origin story'),
    ('Tell me about your interests.', 'his own tastes with a reason; old radios are Sam\'s, not his'),
    ('Do you have any hobbies?', 'his own tastes; not a list, not old radios'),
    ('Guess what.', 'a word or two that hands the floor back (react), not a sentence'),
)


def run(said, tastes, index, key, folder, prepare=None):
    trace = Trace(folder / f'{index}-{"with" if tastes else "without"}-{uuid4().hex[:6]}.jsonl')
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = Paced(key); brain.trace = trace
            output = OutputOwner(SyntheticTTS(), ClockSink(trace), trace)
            owner = SimpleNamespace(state='moving', commanded={0: NECK_CENTER, **dict(DRIVE_HEAD), 3: VISOR_OPEN},
                                    held_channels=set(), hold_until_released=False, kept_arms=(), kept_channels=())
            output.robot = SimpleNamespace(owner=owner, idle=SimpleNamespace(mode=lambda: 'people',
                                                                             activity=('following_people', 0.)),
                                           hand_state=lambda: 'empty', hand_closed_on_time=lambda: False)
            output.leds = LEDs('memory-leds', opener=lambda path: SimpleNamespace(
                                   write=len, close=lambda: None, readline=lambda: b'hello djr3x_leds 0.1.0\n'),
                               wait=lambda seconds: None)
            output.leds.start()
            session = Session(uuid4().hex, brain, output, trace, state)
            session.tastes_enabled = tastes
            brain.start()
            def capture(seconds=3.):
                trace.at += 2
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * int(2000 * seconds), trace.at - seconds,
                               trace.at, trace.at, voiced_intervals=((0., seconds),))
            observation = lambda: VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            for text in ('My name is Sam.', 'I like old radios.', 'I work at a design studio.'):
                state.begin(uuid4().hex, capture(), Transcript(text, -.01, True), observation())
                if text.startswith('My name'):
                    state.execute(ToolCall(uuid4().hex, 'introduce_person', {'name': 'Sam', 'aliases': [],
                        'subject': 'self', 'person_id': None, 'face_track_id': None}), store.revision, Cancellation())
                state.advance_enrollment()
            state.current = None
            sam = next(p['id'] for p in store.rows('SELECT id FROM people'))
            def faces(now):
                return [{'track_id': 'face-sam', 'identity': sam, 'face_epoch': 0, 'at': now - .2,
                         'box': [.7, .4, .1, .12], 'face_width_px': 192, 'learning_quality': False,
                         'needs_closer_look': False, 'position': 'right', 'evidence': 'face_match'}]
            trace.at += 3; session.note_speech(trace.at)
            if prepare:
                prepare(session, sam, trace)
            session.process_turn(capture(), Transcript(said, -.01, True), session.revision, observation(),
                                 faces=faces(trace.at), latest_faces=faces)
            session.close()
            writes = len(store.rows('SELECT 1 FROM rex_preferences'))
        finally:
            store.close()
    calls = [{'name': r['name'], **({'expression': r['arguments'].get('expression') or r['arguments'].get('gesture')}
                                     if r['name'] == 'respond_with_gesture' else {}),
              **({'phrase': r['arguments'].get('phrase')} if r['name'] == 'react' else {}),
              **({'used_material': r['arguments']['used_material']} if r['arguments'].get('used_material') else {})}
             for r in trace.rows if r['event'] == 'tool_proposed']
    lines = []
    for row in trace.rows:
        if row['event'] == 'delivery':
            text = row.get('completed_text')
            lines.append(' '.join(text) if isinstance(text, list) else (text or f"({row['status']})"))
    usage = [r for r in trace.rows if r['event'] == 'model_usage']
    offered = next((r['topics'] for r in trace.rows if r['event'] == 'tastes_offered'), [])
    return {'arm': 'with' if tastes else 'without', 'view_in_front': offered, 'calls': calls, 'spoken': lines,
            'model_calls': len(usage), 'taste_rows_written': writes,
            'input_tokens': sum(u.get('input_tokens') or 0 for u in usage),
            'cached_tokens': sum(u.get('cached_tokens') or 0 for u in usage),
            'output_tokens': sum(u.get('output_tokens') or 0 for u in usage)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--only', default='', help='Run only the cases whose words contain this.')
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('tastes-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    tokens = [0, 0, 0]
    for index in range(args.runs):
        for said, want in CASES:
            if args.only.lower() not in said.lower():
                continue
            rows = [run(said, tastes, index, key, folder) for tastes in (True, False)]
            for row in rows:
                tokens[0] += row['input_tokens']; tokens[1] += row['cached_tokens']; tokens[2] += row['output_tokens']
            print(json.dumps({'said': said, 'want': want, 'arms': rows}), flush=True)
    print(json.dumps({'input_tokens': tokens[0], 'cached_tokens': tokens[1], 'output_tokens': tokens[2],
                      'traces': str(folder)}))


if __name__ == '__main__':
    main()
