"""Explicit paid probe: does Rex react to something new in a room he knows? Fictional input.
Run: .venv/bin/python tools/check_new_thing.py --live [--runs 2] [--scenario told|beat|control|gone]

December 3 (run 86614190), the owner: "I wanted to show Rex our new christmas tree, and he saw it and named
it, but there was no excitement simulated about the novelty ... I had to coax it out of him." He listed the
tree with the doorway; told "Yeah, the Christmas tree is new", he joked about getting lost in the hallway.

Fictional Sam, known and in view, in the living room; the production Session and runtime, the real reply
model, a temporary database, synthetic audio and a fake clock. The room evidence owner is a stand-in that
says what the real one would after its comparison (tools/check_room_changes.py probes that on his photos):
an everyday view with a lit Christmas tree first noticed just now.
- told: Rex has just listed what he sees; Sam says the tree is new. His reply, with the tree in new_here.
- control: the same without new_here (what the model was given that night).
- beat: nobody mentions it; the tree is noticed during a quiet stretch and his next beat should bring it up.
- gone (owner, December 4: "oh hey where did your telescope go?"): Sam builds telescopes and one always stood
  in this view; during a quiet stretch it is noticed gone, and his next beat should ask after it.
Printed: each line. No pass or fail: whether a line sounds struck by the tree is for a person to judge.
Text only: no voice, timing, camera or body.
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
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.runtime import VoiceRuntime
from r3x.scenario import SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from tests.test_turn_taking import ClockSink
from tools.check_agency_beats import NS, VOICE, Paced, Trace

LISTED = ('On it. I see a lit Christmas tree on the left, an open doorway ahead, and you sitting on the couch '
          'on the right.')
THING = 'lit Christmas tree'
PLAN = {'goal_kind': 'catch_up', 'subject': 'Sam', 'scope': 'audience',
        'narrative': 'Sam is settled on the couch; I want to hear about the weekend.',
        'objective': 'Find out what Sam has planned for the weekend.', 'evidence_ids': [],
        'steps': [{'kind': 'contribute', 'instruction': 'Ask Sam what the weekend holds.', 'evidence_ids': [],
                   'wake': {'when': 'quiet', 'seconds': 5}, 'follows_previous': False},
                  {'kind': 'contribute', 'instruction': 'Offer a vain opinion about weekends in general.',
                   'evidence_ids': [], 'wake': {'when': 'quiet', 'seconds': 20}, 'follows_previous': False}]}


class Planner:
    capability = SimpleNamespace(model='fixed-plan')
    reasoning_effort = 'none'
    trace = None
    def start(self): pass
    def plan(self, facts, cancel, images=()): return json.loads(json.dumps(PLAN))


def run(scenario, index, key, folder):
    trace = Trace(folder / f'{scenario}-{index}.jsonl')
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
            for text in ('My name is Sam.', 'I build telescopes as a hobby.', 'I work at a design studio.'):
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
            # The room evidence owner after its comparison: the tree is new in an everyday view.
            news = []
            thing = 'telescope on a tripod' if scenario == 'gone' else THING
            view = {'this_view': 'everyday', 'seen_on': '5 of the last 14 days'}
            noticed = [scenario == 'told']
            state.places = SimpleNamespace(
                view_context=lambda: {**view, **({('gone_from_here' if scenario == 'gone' else 'new_here'):
                                                   [{'thing': thing, 'first_noticed': 'just now'}]} if noticed[0] else {})},
                woke_context=lambda: None,
                context=lambda: {'status': 'recognized', 'room': {'room_id': 'living', 'name': 'living room', 'sure': True,
                                                                   'seconds_here': 40}},
                change_to_mention=lambda: next((n for n in news if not n['queued']), None),
                change_open=lambda things: any(n['things'] == list(things) for n in news),
                change_said=lambda text: news.clear() if thing.split()[-1 if scenario != 'gone' else 0] in text.lower() else None)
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
            if scenario in ('told', 'control'):
                session.history.append({'role': 'user', 'content': 'Move forward five feet, and then tell me what do you see.'})
                session.history.append({'role': 'assistant', 'content': LISTED})
                human('Yeah, the Christmas tree is new.')
            else:
                human("Hi Rex, it's Sam.")
                tick(10)                                   # The plan and its first beat.
                noticed[0] = True
                news.append({'new': [] if scenario == 'gone' else [thing], 'gone': [thing] if scenario == 'gone' else [],
                             'things': [thing], 'at': trace.at, 'queued': False})
                trace.emit('probe_tree_noticed')
                tick(9)
            session.close()
        finally:
            store.close()
    lines, after = [], scenario in ('told', 'control')
    for row in trace.rows:
        if row['event'] == 'probe_tree_noticed': after = True
        elif row['event'] == 'delivery' and after:
            text = row.get('completed_text')
            lines.append(' '.join(text) if isinstance(text, list) else (text or f"({row['status']})"))
        elif row['event'] == 'agency_step_finished' and after and row.get('status') != 'completed':
            lines.append(f"(beat {row.get('status')}: {row.get('revision_reason')})")
    usage = [r for r in trace.rows if r['event'] == 'model_usage']
    return {'scenario': scenario, 'run': index, 'rex': lines,
            'input_tokens': sum(u.get('input_tokens') or 0 for u in usage),
            'cached_tokens': sum(u.get('cached_tokens') or 0 for u in usage),
            'output_tokens': sum(u.get('output_tokens') or 0 for u in usage), 'model_calls': len(usage)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=2)
    parser.add_argument('--scenario', action='append', choices=('told', 'control', 'beat', 'gone'))
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('new-thing-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for scenario in args.scenario or ('told', 'control', 'beat', 'gone'):
        for index in range(args.runs):
            print(json.dumps(run(scenario, index, key, folder)), flush=True)
    print(json.dumps({'traces': str(folder)}))


if __name__ == '__main__':
    main()
