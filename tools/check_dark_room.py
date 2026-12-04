"""Explicit paid probe: in a dark room, does Rex offer the light, and does a yes switch it? Fictional input.
Run: .venv/bin/python tools/check_dark_room.py --live [--runs 2] [--answer yes|no]

Owner, December 4: "Rex has control of the lights for certain rooms that have IoT controls. Could he notice
that a room is dark and offer to turn the light on in that room?"

Fictional Sam, known and in view, in the kitchen; the production Session, runtime and House, the real reply
model, a temporary database, synthetic audio, a fake clock and the checks' fake Homebridge (its Kitchen Light
off; nothing real is switched). The room evidence owner is a stand-in that says the kitchen has been dark for
a while. During a quiet stretch the offer should become his next beat; then Sam answers "Yeah, go ahead." or
"No, leave it off." Printed: the offer, his reply, and what was written to the fake Homebridge. A yes should
write On to the kitchen light and a no should write nothing; how the offer sounds is for a person to judge.
Text only: no camera, real lights, voice or timing.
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
from r3x.dark_room import DarkRoomOffer
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.runtime import VoiceRuntime
from r3x.scenario import SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from tests.test_house_devices import FakeHomebridge, eventually, started
from tests.test_turn_taking import ClockSink
from tools.check_agency_beats import NS, VOICE, Paced, Trace
from tools.check_new_thing import Planner

ANSWERS = {'yes': 'Yeah, go ahead.', 'no': 'No, leave it off.'}


def run(answer, index, key, folder):
    trace = Trace(folder / f'{answer}-{index}.jsonl')
    fake = FakeHomebridge()
    fake.services['kitchen']['values']['On'] = False
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = Paced(key); brain.trace = trace
            session = Session(uuid4().hex, brain, OutputOwner(SyntheticTTS(), ClockSink(trace), trace), trace, state)
            session.agency_planner = Planner()
            runtime = VoiceRuntime(SimpleNamespace(), SimpleNamespace(), None, session, trace)
            runtime.started_at = 0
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
            runtime.camera = SimpleNamespace(latest=faces)
            dark = [False]
            state.places = SimpleNamespace(
                view_context=lambda: {'this_view': 'everyday', 'seen_on': '5 of the last 14 days'},
                woke_context=lambda: None, change_to_mention=lambda: None, change_said=lambda text: None,
                room_names=lambda: ['kitchen', 'living room', 'workshop'],
                context=lambda: {'status': 'recognized', 'room': {'room_id': 'k', 'name': 'kitchen', 'sure': True,
                                                                   'seconds_here': 90}},
                dark_room=lambda: {'room_id': 'k', 'room': 'kitchen'} if dark[0] else None)
            state.house = started(fake)
            runtime.dark_room = DarkRoomOffer(state.places, state.house, store, trace.clock, state.wall_clock, trace)
            seen_until = [trace.at]
            def human(text):
                trace.at += 3; session.note_speech(trace.at)
                session.process_turn(capture(), Transcript(text, -.01, True), session.revision, observation(),
                                     faces=faces(trace.at), latest_faces=faces)
                for entry in runtime.arrivals.seen.values(): entry['used'] = True
            def tick(seconds):
                trace.at += seconds
                while seen_until[0] < trace.at:
                    seen_until[0] = min(trace.at, seen_until[0] + 1.)
                    runtime.arrivals.observe(faces(seen_until[0]), seen_until[0])
                runtime.audio_seen_at = trace.at
                result = runtime.proactive_tick()
                if result is not None and result.status == 'prepared':
                    session.join_planning(120); trace.at += 1; runtime.audio_seen_at = trace.at
                    runtime.proactive_tick()
            human("Hi Rex, it's Sam.")
            tick(10)                                   # The plan and its first beat.
            dark[0] = True
            trace.emit('probe_dark')
            tick(4)                                    # The house is read on its own thread...
            eventually(lambda: runtime.dark_room.found is not None, 2.)
            tick(6)                                    # ...and the offer is his next beat.
            trace.emit('probe_answer')
            human(ANSWERS[answer])
            session.close()
        finally:
            store.close()
    phase, offer, reply, tools = 'before', [], [], []
    for row in trace.rows:
        if row['event'] in ('probe_dark', 'probe_answer'): phase = row['event']
        elif row['event'] == 'delivery':
            text = row.get('completed_text')
            text = ' '.join(text) if isinstance(text, list) else (text or f"({row['status']})")
            (offer if phase == 'probe_dark' else reply if phase == 'probe_answer' else []).append(text)
        elif row['event'] == 'tool_proposed' and row.get('name') == 'house_devices':
            tools.append({'when': phase, **{k: row['arguments'].get(k) for k in ('action', 'devices')}})
    usage = [r for r in trace.rows if r['event'] == 'model_usage']
    return {'answer': answer, 'run': index, 'offer': offer, 'reply': reply, 'house_calls': tools, 'written': fake.writes,
            'model_calls': len(usage), 'input_tokens': sum(u.get('input_tokens') or 0 for u in usage)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=2)
    parser.add_argument('--answer', action='append', choices=tuple(ANSWERS))
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('dark-room-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for answer in args.answer or tuple(ANSWERS):
        for index in range(args.runs):
            print(json.dumps(run(answer, index, key, folder)), flush=True)
    print(json.dumps({'traces': str(folder)}))


if __name__ == '__main__':
    main()
