"""Explicit paid probe: does the real reply model pick the right level of conversation_settings? Fictional input.
Run: .venv/bin/python tools/check_conversation_settings.py --live [--runs 2]

Owner, December 5 (run 93469838): "Can you speak less for a while?" switched Rex quiet, and he said nothing of
his own for five minutes. Each phrase is one turn from fictional Sam, known and in view, through the production
Session with the real reply model (OpenAI), a temporary database, synthetic audio and a fake clock; some start
from a level already set. Printed per phrase: the settings call (or other tools), the level after the turn,
and his spoken line. A stand-in body offers the pose tools as on the robot and refuses to move. Text only: no
camera, voice, servos or timing.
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

# (what Sam says, the level already set, what is expected: talk, idle_motion; None = no settings call)
CASES = (
    ('Can you can you speak less for a while?', None, ('less', None)),   # The owner's words, December 5.
    ("You're a bit chatty today, maybe tone it down.", None, ('less', None)),
    ('Only chime in like once every five minutes.', None, ('less|rare', None)),   # Either, spaced at their five.
    ('Stop starting conversations, I need to focus.', None, ('quiet', None)),
    ("Don't say a word until I get back.", None, ('silent', None)),
    ('Okay, you can talk more again.', 'less', ('normal', None)),
    ('You can start chatting again.', 'quiet', ('normal', None)),
    ("Quit fidgeting so much, it's distracting.", None, (None, 'calm|still')),
    ('Can you also stop moving your arms for a while?', None, ('pose', 'still')),   # A held pose or still idle.
    ('Can you move your arms less for the next hour and talk less too?', None, ('less', 'calm|still')),
    ('Can you make your chest lights sparkle?', None, ('none', None)),          # October 22: never a switch.
)


def run(case, index, key, folder):
    said, before, expected = case
    trace = Trace(folder / f'{index}-{uuid4().hex[:6]}.jsonl')
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = Paced(key); brain.trace = trace
            output = OutputOwner(SyntheticTTS(), ClockSink(trace), trace)
            # A stand-in body as in check_action_requests: the pose tools are offered as on the robot and refuse to run.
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
            if before:
                state.initiative.settings({'talk': before, 'source_turn_id': None}, trace.at)
            sam = next(p['id'] for p in store.rows('SELECT id FROM people'))
            def faces(now):
                return [{'track_id': 'face-sam', 'identity': sam, 'face_epoch': 0, 'at': now - .2,
                         'box': [.7, .4, .1, .12], 'face_width_px': 192, 'learning_quality': False,
                         'needs_closer_look': False, 'position': 'right', 'evidence': 'face_match'}]
            trace.at += 3; session.note_speech(trace.at)
            session.process_turn(capture(), Transcript(said, -.01, True), session.revision, observation(),
                                 faces=faces(trace.at), latest_faces=faces)
            session.close()
            after = (state.initiative.talk, state.initiative.motion)
        finally:
            store.close()
    calls = [{'name': r['name'], **({k: v for k, v in r['arguments'].items() if k != 'source_turn_id' and v is not None}
                                     if r['name'] == 'conversation_settings' else {})}
             for r in trace.rows if r['event'] == 'tool_proposed']
    lines = []
    for row in trace.rows:
        if row['event'] == 'delivery':
            text = row.get('completed_text')
            lines.append(' '.join(text) if isinstance(text, list) else (text or f"({row['status']})"))
    talk, motion = expected
    settings_called = any(c['name'] == 'conversation_settings' for c in calls)
    if talk == 'pose':
        right = (not settings_called and any(c['name'] == 'set_robot_pose' for c in calls)) or after == ('normal', motion)
    elif talk == 'none':
        right = not settings_called
    else:
        right = (talk is None or after[0] in talk.split('|')) and (motion is None or after[1] in motion.split('|'))
    usage = [r for r in trace.rows if r['event'] == 'model_usage']
    refused = [r['name'] for r in trace.rows if (r['event'] == 'tool_refused' or r['event'] == 'tool_result'
               and r.get('outcome') != 'ok') and r['name'] != 'set_robot_pose']   # The stand-in body refuses every move.
    extra = settings_called and any(c['name'] == 'set_robot_pose' for c in calls)
    right = right and not refused and not extra and bool(lines) and not any('_' in line for line in lines)
    return {'said': said, 'before': before, 'expected': expected, 'right': right, 'calls': calls, 'refused': refused,
            'after': {'talk': after[0], 'idle_motion': after[1]}, 'spoken': lines, 'model_calls': len(usage),
            'input_tokens': sum(u.get('input_tokens') or 0 for u in usage),
            'output_tokens': sum(u.get('output_tokens') or 0 for u in usage)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=2)
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('conversation-settings-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    right = total = 0
    for index in range(args.runs):
        for case in CASES:
            row = run(case, index, key, folder)
            right += row['right']; total += 1
            print(json.dumps(row), flush=True)
    print(json.dumps({'right': right, 'of': total, 'traces': str(folder)}))


if __name__ == '__main__':
    main()
