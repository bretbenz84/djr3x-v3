"""Explicit paid probe: does Rex answer from his own thread (OWN_THREAD_PROPOSAL.md, steps 1-2)? Fictional input.

Run: .venv/bin/python tools/check_own_thread.py --live

Owner, November 28: Rex "can't really explain why" he moved, and only ever reacts. The reply model now sees
what he is up to in his own words (agency_plan.in_your_words), what he dropped before and why
(agency_plan.before_this) and his recent moves with their reasons (right_now.rex.recent_acts). Five cases go
through the production Session with the real reply model and synthetic audio, with fictional Sam alone in view:
  up_to          "What are you up to over there?" with a goal about the plant
  answers_first  "How was your day?" with the same goal: he answers, and does not go after the plant
                 (October 3: shown a beat, he inspected a clock instead of answering "how you doing?")
  why_dance      "Why did you just dance?" after an arm dance of his own with a reason
  no_reason      "Why did you turn like that?" after a turn of his own with no reason on record
  dropped        "Why'd you stop asking about my telescope?" after that goal was ignored
Printed: each answer and the tools proposed. Judge them by reading; no model labels.
"""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x.adapters.hosted import OpenAIBrain
from r3x.contracts import Capture, Transcript
from r3x.memory import Memory
from r3x.output import Delivery, OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace

NS, VOICE = 'synthetic-thread:3', (1., 0., 0.)
PLANT = {'goal_kind': 'investigate', 'subject': 'the plant by the window', 'scope': 'general',
         'narrative': "Sam's busy with the laptop, so I'm going to give the plant by the window a slow, suspicious "
                      "once-over and decide whether it deserves the sunny spot.",
         'objective': 'Inspect the plant and form a funny opinion about it.', 'evidence_ids': [],
         'steps': [{'kind': 'contribute', 'instruction': 'Roll toward the plant and judge it.', 'evidence_ids': [],
                    'wake': {'when': 'quiet', 'seconds': 5}, 'purpose': 'I want a closer look at that plant.'}]}
TELESCOPE = {'goal_kind': 'catch_up', 'subject': "Sam's new telescope", 'scope': 'audience',
             'narrative': 'Sam got a telescope last week and I want to hear whether it has shown anything yet.',
             'objective': 'Find out how the telescope is going.', 'evidence_ids': [],
             'steps': [{'kind': 'contribute', 'instruction': 'Ask what the telescope has shown so far.',
                        'evidence_ids': [], 'wake': {'when': 'quiet', 'seconds': 5}, 'purpose': 'I am curious.'}]}
BIT = {'goal_kind': 'entertain', 'subject': 'a hypothetical about droid vacations', 'scope': 'general',
       'narrative': 'The telescope talk went nowhere, so I want to try a ridiculous hypothetical instead.',
       'objective': 'One silly hypothetical.', 'evidence_ids': [],
       'steps': [{'kind': 'contribute', 'instruction': 'Pose a droid vacation hypothetical.', 'evidence_ids': [],
                  'wake': {'when': 'quiet', 'seconds': 5}, 'purpose': 'To liven things up.'}]}
CASES = {
    'up_to': ('What are you up to over there?', [PLANT], None, None),
    'answers_first': ('How was your day?', [PLANT], None, None),
    'why_dance': ('Why did you just dance?', [PLANT], ('moved: arm dance', 'Sam had gone quiet, so I tried to liven up '
                                                       'the room with my moves.'), None),
    'no_reason': ('Why did you turn like that?', [PLANT], ('turned left 90 degrees', None), None),
    'dropped': ("Why'd you stop asking about my telescope?", [TELESCOPE, BIT], None, 'ignored'),
}


def run(case, key, folder, round_=0):
    question, goals, act, ending = CASES[case]
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            trace = Trace(case, folder / f'{case}-{round_}.jsonl', display=lambda row: None)
            rows, emit = [], trace.emit
            def recording(event, **data):
                rows.append({'event': event, **data})
                emit(event, **data)
            trace.emit = recording
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = OpenAIBrain(key); brain.trace = trace; brain.start()
            output = OutputOwner(SyntheticTTS(), SyntheticSink(), trace)
            session = Session(uuid4().hex, brain, output, trace, state)
            session.agency_planner = SimpleNamespace()   # Goals are installed here; nothing plans.
            def capture():
                now = trace.clock()
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * 2000, now - 3, now, now,
                               voiced_intervals=((0., 3.),))
            obs = VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            state.current = None
            # Fictional Sam as someone Rex already knows (a learned voice in real use), so a goal about him may be
            # shown on his turn: three synthetic clips do not complete enrollment.
            with store.transaction() as db:
                sam = store.add_person(db, 'Sam', [], None, status='supported')
            def faces(now):
                return [{'track_id': 'face-sam', 'identity': sam, 'face_epoch': 0, 'at': now - .2,
                         'box': [.45, .4, .1, .14], 'face_width_px': 120, 'position': 'center', 'evidence': 'face_match'}]
            state.present.saw_faces(faces(trace.clock()), trace.clock())
            session.process_turn(capture(), Transcript("Yeah, it's been a long one.", -.01, True), session.revision, obs,
                                 faces=faces(trace.clock()), latest_faces=faces)
            agency = state.agency
            agency.load()
            for index, goal in enumerate(goals):
                person = sam if goal['scope'] == 'audience' else None
                agency.install(json.loads(json.dumps(goal)), f'["person:{sam}"]' if person else '[]', {},
                               ['contribute'], agency.revision, trace.clock() - 60 + index, subject_person=person)
                if index < len(goals) - 1 and ending:
                    agency.replace(ending)
            if ending == 'ignored':
                # What happens before a goal ends as ignored: two of his lines about it, neither answered.
                for line in ('So Sam, has the new telescope shown you anything worth the money yet?',
                             'Saturn? A smudge? A neighbour? I will accept any of the three.'):
                    session.history.begin_turn()
                    session.history.append({'role': 'assistant', 'phase': 'final_answer', 'content': line})
                    state.present.rex_said(line, trace.clock(), own_initiative=True)
            if act:
                now = trace.clock()
                state.actions.begin(uuid4().hex, 'set_robot_pose', 'probe', 'probe', '[]', now - 8, did=act[0], why=act[1],
                                    own=True, person=sam)   # With Sam's private memory in play, as on a goal about him.
                state.actions.observed({'status': 'pulses_reached'})
                state.actions.finish(Delivery(status='completed', medium='none'), now - 6)
            time.sleep(2)
            result = session.process_turn(capture(), Transcript(question, -.01, True), session.revision, obs,
                                          faces=faces(trace.clock()), latest_faces=faces)
            context = next((r.get('picture') for r in reversed(rows) if r['event'] == 'right_now'), {}) or {}
            answer = ' '.join(result.completed_text)
            tools = [r.get('name') for r in rows if r['event'] == 'tool_proposed']
            session.close(); brain.close()
            return {'case': case, 'question': question, 'answer': answer, 'tools': tools,
                    'saw_recent_acts': bool((context.get('rex') or {}).get('recent_acts'))}
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--case', choices=list(CASES), action='append', help='only these cases (default: all)')
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('own-thread-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for round_ in range(args.repeat):
        for case in args.case or CASES:
            print(json.dumps(run(case, key, folder, round_)), flush=True)
            time.sleep(5)
    print(folder)


if __name__ == '__main__':
    main()
