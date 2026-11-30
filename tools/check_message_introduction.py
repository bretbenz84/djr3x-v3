"""Explicit paid probe: is a waiting message passed on in the reply to an introduction? Real reply model.

Run: .venv/bin/python tools/check_message_introduction.py --live

Owner, November 29 (run 6904a69a): Bret had left "Bret said he loves you" for Jeremy Thomas (also Jeremy, JT,
J T). "Hi Rex. My name is J T." was linked to Jeremy, but Rex only said hello: the reply after the introduction
was sent with no tool, so the message could not be passed on until Bret asked. Each case goes through the
production Session with the real OpenAI reply model, a temporary store holding Bret, Jeremy Thomas and the
waiting message, synthetic audio of an unknown voice and nobody in view:
  my_name_is_j_t  "Hi Rex. My name is J T."   (the run's words)
  im_jt           "Hey Rex, I'm JT."
  casey           "Hi Rex, I'm Casey."         (nothing waiting: a plain hello, no message)
Printed: the answer, the tools proposed, whether the message counts as passed on, and the seconds from the
end of speech to his first audio. Judge the wording by reading. About three to six cents a case.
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

from r3x import relay
from r3x.adapters.hosted import OpenAIBrain
from r3x.contracts import Capture, Transcript
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace

NS, VOICE = 'synthetic-relay:1', (0., 1., 0.)
CASES = {
    'my_name_is_j_t': 'Hi Rex. My name is J T.',
    'im_jt': "Hey Rex, I'm JT.",
    'casey': "Hi Rex, I'm Casey.",
}


def run(case, secrets, folder):
    said = CASES[case]
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            with store.transaction() as conn:
                bret = store.add_person(conn, 'Bret Benziger', [], 'probe')
                jeremy = store.add_person(conn, 'Jeremy Thomas', ['Jeremy', 'JT', 'J T'], 'probe')
                message = relay.leave(conn, jeremy, 'Bret said he loves you.', left_by=bret, turn_id='probe',
                                      source_text='Next time you see Jeremy Thomas, tell him that Bret said he loves him.',
                                      now=time.time() - 3 * 3600)['message_id']
            trace = Trace(case, folder / f'{case}.jsonl', display=lambda row: None)
            rows, emit = [], trace.emit
            def recording(event, **data):
                rows.append({'event': event, **data})
                emit(event, **data)
            trace.emit = recording
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = OpenAIBrain(secrets.openai_api_key); brain.trace = trace; brain.start()
            session = Session(uuid4().hex, brain, OutputOwner(SyntheticTTS(), SyntheticSink(), trace), trace, state)
            session.agency_planner = SimpleNamespace()   # Nothing plans here.
            now = trace.clock()
            capture = Capture(uuid4().hex, session.session_id, uuid4().bytes * 2000, now - 3, now, now,
                              voiced_intervals=((0., 3.),))
            result = session.process_turn(capture, Transcript(said, -.01, True), session.revision,
                                          VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.))
            done = next((r for r in reversed(rows) if r['event'] == 'turn_done'), {})
            status = store.rows('SELECT status FROM relay_messages WHERE id=?', (message,))[0]['status']
            session.close(); brain.close()
            return {'case': case, 'said': said, 'answer': ' '.join(result.completed_text),
                    'tools': [r.get('name') for r in rows if r['event'] == 'tool_proposed'],
                    'introduced_as': [{'outcome': r['outcome'], 'reason': r['reason'],
                                       'as': {jeremy: 'Jeremy Thomas', bret: 'Bret'}.get(r['data'].get('person_id'),
                                                                                         r['data'].get('person_id'))}
                                      for r in rows if r['event'] == 'tool_result' and r.get('name') == 'introduce_person'],
                    'asked_for': [{jeremy: 'Jeremy Thomas', bret: 'Bret'}.get(r['arguments'].get('person_id'),
                                                                               r['arguments'].get('person_id'))
                                  for r in rows if r['event'] == 'tool_proposed' and r.get('name') == 'introduce_person'],
                    'message': status,
                    'first_audio_s': (done.get('timings') or {}).get('end_of_speech_to_first_audio')}
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--case', choices=list(CASES), action='append', help='only these cases (default: all)')
    args = parser.parse_args()
    secrets = Secrets.load(ROOT / 'local')
    folder = ROOT / 'local' / 'validation' / ('message-introduction-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for case in args.case or CASES:
        print(json.dumps(run(case, secrets, folder)), flush=True)
        time.sleep(5)   # Paced (OpenAI rejects unpaced probe bursts).
    print(folder)


if __name__ == '__main__':
    main()
