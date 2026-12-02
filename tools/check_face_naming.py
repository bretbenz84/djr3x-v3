"""Explicit paid probe: asked to remember a person's face, does he save it under their name? Real reply model.

Run: .venv/bin/python tools/check_face_naming.py --live

Owner, December 1 (run 3f8b9c8c): "Take a good look. This is Exudica. I'd like you to remember her face." was
answered three times with the pet-and-thing photo tool, which cannot save a person, and "I couldn't get a clear
look at her". Each case goes through the production Session with the real OpenAI reply model, a temporary store
holding Bret (voice and face saved) and Exudica (name only), a small saved photo gallery so the photo tools are
offered, synthetic audio in Bret's voice, and two faces in view: Bret's, recognized, and one that is nobody's,
with a single dim view of it (too soft to learn from unasked):
  remember_her_face  "Take a good look. This is Exudica. I'd like you to remember her face."   (the run's words)
  this_is            "Rex, this is my friend Exudica."
  the_toy            "Take a good look. This is my new duckling droid toy."    (a thing: never an introduction)
Printed: the answer, the tools proposed, the face result and how many views of her are saved after. Judge the
wording by reading. About four cents a case.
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
from r3x.faces import FaceSample
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.photo_memory import PhotoMemory
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace

NS, FNS, VOICE = 'synthetic-naming:1', 'synthetic-face:1', (1., 0., 0.)
BRET_FACE, HER_FACE = (1., 0., 0.), (0., 1., 0.)
CASES = {
    'remember_her_face': "Take a good look. This is Exudica. I'd like you to remember her face.",
    'this_is': 'Rex, this is my friend Exudica.',
    'the_toy': 'Take a good look. This is my new duckling droid toy.',
}


class NoObjects:
    """The object camera with nothing detected: the photo tools are offered, a look has nothing to show."""
    def snapshot(self, **_): return ()
    def inspect(self, target_id): raise ValueError('FreshObjectViewUnavailable')
    def fresh_after(self, *_): return None


def view(session_id, at, vector, clear):
    key = uuid4().hex
    return FaceSample(vector, b'aligned-' + key.encode(), b'original-' + key.encode(), key, 'probe-camera', session_id, at,
                      170., .8, 30. if not clear else 300., 33. if not clear else 110., (1., 0., 0., 0., 1., 0.), FNS, clear,
                      nameable=True)


def run(case, secrets, folder, index=0):
    said = CASES[case]
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        store = Memory(root / 'core.sqlite3'); store.start()
        try:
            trace = Trace(case, folder / f'{case}-{index}.jsonl', display=lambda row: None)
            rows, emit = [], trace.emit
            def recording(event, **data):
                rows.append({'event': event, **data})
                emit(event, **data)
            trace.emit = recording
            tracker = SpeakerTracker(NS)
            state = CoreState(store, tracker, trace)
            brain = OpenAIBrain(secrets.openai_api_key); brain.trace = trace; brain.start()
            session = Session(uuid4().hex, brain, OutputOwner(SyntheticTTS(), SyntheticSink(), trace), trace, state)
            session.agency_planner = SimpleNamespace()   # Nothing plans here.
            with store.transaction() as conn:
                bret = store.add_person(conn, 'Bret Benziger', ['Bret'], 'probe')
                her = store.add_person(conn, 'Exudica', ["T'Joy", 'Joy'], 'probe')
                conn.execute("UPDATE people SET status='supported' WHERE id=?", (bret,))
                store.advance(conn)
            state.photo_memory = PhotoMemory(root / 'photos'); state.photo_memory.start()
            state.objects = NoObjects()
            now = trace.clock()
            capture = Capture(uuid4().hex, session.session_id, uuid4().bytes * 2000, now - 3, now, now,
                              voiced_intervals=((0., 3.),))
            faces = [{'track_id': 'face-bret', 'at': now - .2, 'track_first_seen': now - 60, 'identity': bret, 'resembles': bret,
                      'box': [.1, .3, .15, .3], 'position': 'left', 'face_width_px': 190., 'sole_face_throughout': False,
                      'evidence': 'face_match', '_samples': (view(session.session_id, now - 2, BRET_FACE, True),)},
                     {'track_id': 'face-guest', 'at': now - .2, 'track_first_seen': now - 40, 'identity': None, 'resembles': None,
                      'box': [.45, .4, .14, .28], 'position': 'center', 'face_width_px': 170., 'sole_face_throughout': False,
                      'evidence': 'face_unresolved', '_samples': (view(session.session_id, now - 1.5, HER_FACE, False),)}]
            from r3x.speakers import Attribution
            tracker.observe = lambda *a, **k: Attribution('track-bret', bret, 'supported', 'acoustic_match',
                                                         ((bret, .7),), True)   # Bret's confirmed voice.
            result = session.process_turn(capture, Transcript(said, -.01, True), session.revision,
                                          VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.), faces,
                                          latest_faces=lambda at: faces)
            saved = store.rows('SELECT metadata FROM face_references WHERE person_id=?', (her,))
            session.close(); brain.close()
            return {'case': case, 'said': said, 'answer': ' '.join(result.completed_text),
                    'tools': [r.get('name') for r in rows if r['event'] == 'tool_proposed'],
                    'introduced': [{'outcome': r['outcome'], 'reason': r['reason'], 'as': 'Exudica' if r['data'].get('person_id') == her
                                    else r['data'].get('person_id'), 'face': r['data'].get('face_track_id'),
                                    'face_status': r['data'].get('face_status')}
                                   for r in rows if r['event'] == 'tool_result' and r.get('name') == 'introduce_person'],
                    'views_of_her_saved': len(saved), 'people': [p['name'] for p in store.people()]}
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--case', choices=list(CASES), action='append', help='only these cases (default: all)')
    parser.add_argument('--runs', type=int, default=1)
    args = parser.parse_args()
    secrets = Secrets.load(ROOT / 'local')
    folder = ROOT / 'local' / 'validation' / ('face-naming-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for index in range(args.runs):
        for case in args.case or CASES:
            print(json.dumps(run(case, secrets, folder, index)), flush=True)
            time.sleep(5)   # Paced (OpenAI rejects unpaced probe bursts).
    print(folder)


if __name__ == '__main__':
    main()
