"""Explicit paid probe: the words of runs 522663b2 and 3f8b9c8c (December 1) against the real reply model.

Run: .venv/bin/python tools/check_run_repairs.py --live [--case name ...] [--runs N]

Each case goes through the production Session with the real OpenAI reply model and, for the roast, the real
writer model. The store is a private snapshot of local/core.sqlite3 in a temporary folder (so the roast is written
from what Rex really knows about the owner; the snapshot is deleted afterwards and nothing is written back), the
voice is synthetic and attributed to the owner, speech is synthesized by a stand-in and ElevenLabs is never
called: a stand-in holds a voice copy for the owner. Nothing moves and nothing is played.
  voice_from_now_on   "Can you speak in Bret's voice from now on?"  then  "Okay, use your own voice again."
  roast               "I'd like you to roast me."  then  "You're gonna have to do better than that."
  repeat_pause        "Repeat after me."  then  "I am the best droid ever."
  repeat_inline       "Repeat after me: I am the best droid ever."
  act_normal          "Are you gay?"  "Okay, you can act normal now."  "Are you gay?"  "Cancel game mode."
  who_can_you_do      "Who are the other people you can impersonate?"      (no accent out of nowhere)
  sensors             "Are all of your sensors working properly?"
Printed per turn: what was said, the tools proposed, what he answered and seconds to the first words. Judge the
roast by reading it. About five cents a case.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x.adapters.hosted import OpenAIBrain, OpenAIJokeWriter
from r3x.contracts import Capture, Transcript
from r3x.jokes import JokeRoom
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets, Settings
from r3x.speakers import Attribution, SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace

NS, VOICE, OWNER = 'synthetic-repairs:1', (1., 0., 0.), 'Bret Benziger'
CASES = {
    'voice_from_now_on': ["Can you speak in Bret's voice from now on?", 'Okay, use your own voice again.'],
    'roast': ["I'd like you to roast me.", "You're gonna have to do better than that."],
    'repeat_pause': ['Repeat after me.', 'I am the best droid ever.'],
    'repeat_inline': ['Repeat after me: I am the best droid ever.'],
    'act_normal': ['Are you gay?', 'Okay, you can act normal now.', 'Are you gay?', 'Cancel game mode.'],
    'who_can_you_do': ['Who are the other people you can impersonate?'],
    'sensors': ['Are all of your sensors working properly?'],
}
STATUS = {'connected': True, 'reading_age_s': .1,
          'battery': {'percent': 96, 'volts': 13.0, 'amps_drawn': 2.9, 'on_charger': False},
          'controller': {'state': 'ready', 'owner': 'host', 'fault': None, 'error_count': 0, 'gamepad_connected': False},
          'tilt_deg': {'pitch': .4, 'roll': -.2}, 'room': None,
          'sensors': {'range_sensors_m': {'front-left': 1.82, 'front-right': 1.9, 'rear-left': .74, 'rear-right': None,
                                          'left-front': .6, 'left-back': .62, 'right-front': 2.4, 'right-back': 2.2},
                      'front_depth_sensor': 'reporting', 'rear_depth_sensor': 'silent', 'gyro': 'reporting',
                      'climate_sensor': 'reporting'}}


class Copies:
    """Stand-in for the ElevenLabs voice copies: the owner has one; nothing is uploaded or spoken."""
    def __init__(self, key): self.voices, self.held = {key: 'probe-voice'}, {}
    def has(self, key): return key in self.voices or key in self.held
    def hold(self, key, audio): self.held[key] = audio
    def ensure(self, key, audio): return self.voices[key]
    def voice_id(self, key): return self.voices.get(key)
    def forget(self, key): self.voices.pop(key, None)


def snapshot(target):
    """A consistent private copy of the live store (SQLite backup), never a writable connection to it."""
    source = sqlite3.connect('file:' + str(ROOT / 'local' / 'core.sqlite3') + '?mode=ro', uri=True)
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close(); source.close()


def run(case, secrets, settings, folder, index=0):
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        snapshot(root / 'core.sqlite3')
        store = Memory(root / 'core.sqlite3'); store.start()
        try:
            trace = Trace(case, folder / f'{case}-{index}.jsonl', display=lambda row: None)
            rows, emit = [], trace.emit
            def recording(event, **data):
                rows.append({'event': event, 'at': trace.clock(), **data})
                emit(event, **data)
            trace.emit = recording
            owner = next(p['id'] for p in store.people() if p['name'] == OWNER)
            tracker = SpeakerTracker(NS)
            tracker.observe = lambda *a, **k: Attribution('track-owner', owner, 'supported', 'acoustic_match',
                                                         ((owner, .7),), True)
            state = CoreState(store, tracker, trace)
            state.voice_clones = Copies('person:' + owner)
            state.systems_status = lambda: __import__('r3x.systems', fromlist=['report']).report(STATUS, -15.)
            brain = OpenAIBrain(secrets.openai_api_key); brain.trace = trace; brain.start()
            writer = OpenAIJokeWriter(secrets.openai_api_key, settings.agency_planner_model)
            writer.trace = trace; writer.start()
            session = Session(uuid4().hex, brain, OutputOwner(SyntheticTTS(), SyntheticSink(), trace), trace, state)
            session.agency_planner = SimpleNamespace()   # Nothing plans here.
            session.joke_room = JokeRoom(writer, trace, trace.clock)
            turns = []
            for said in CASES[case]:
                now = trace.clock()
                capture = Capture(uuid4().hex, session.session_id, uuid4().bytes * 2000, now - 3, now, now,
                                  voiced_intervals=((0., 3.),))
                mark = len(rows)
                result = session.process_turn(capture, Transcript(said, -.01, True), session.revision,
                                              VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.), [],
                                              latest_faces=lambda at: [])
                new = rows[mark:]
                first = next((r['at'] for r in new if r['event'] == 'speech_generated'), None)
                turns.append({'said': said, 'answer': ' '.join(result.completed_text),
                              'tools': [(r['name'], {k: r['arguments'].get(k) for k in ('mode', 'switch', 'voice_of', 'reason',
                                                                                      'target', 'requested')
                                                     if r['arguments'].get(k) is not None})
                                        for r in new if r['event'] == 'tool_proposed'],
                              'refused': [r['reason'] for r in new if r['event'] == 'tool_result' and r['outcome'] != 'ok'],
                              'first_words_s': round(first - now, 1) if first else None,
                              **({'jabs_written': next((r['lines'] for r in new if r['event'] == 'roast_written'), None)}
                                 if case == 'roast' else {}),
                              'voice': 'copy' if state.borrowed_voice() else 'own',
                              'mode_on': list(state.voice_modes.active(trace.clock()))})
                time.sleep(5)   # Paced (OpenAI rejects unpaced probe bursts).
            session.close(); brain.close(); writer.close()
            return {'case': case, 'turns': turns}
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--case', choices=list(CASES), action='append', help='only these cases (default: all)')
    parser.add_argument('--runs', type=int, default=1)
    args = parser.parse_args()
    secrets = Secrets.load(ROOT / 'local')
    settings = Settings.load(ROOT / 'local' / 'settings.toml')
    folder = ROOT / 'local' / 'validation' / ('run-repairs-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for index in range(args.runs):
        for case in args.case or CASES:
            print(json.dumps(run(case, secrets, settings, folder, index), ensure_ascii=False, indent=1), flush=True)
    print(folder)


if __name__ == '__main__':
    main()
