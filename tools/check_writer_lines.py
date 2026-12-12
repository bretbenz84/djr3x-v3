"""Explicit paid probe: is a line from Rex's writers used only while the talk is still on what it was written about?
Run: .venv/bin/python tools/check_writer_lines.py --live [--runs 3]

December 12 (session c7af5057): the writers' lines about "Oh, you can leave that intact. Don't worry." arrived
after that reply, and the next thing said, news about LoRa radios, was answered with one of them word for word.
Each case hands the production Session those same two lines as written about the earlier words, then one new
turn from fictional Sam through the real reply model (OpenAI), with tools/check_tastes.py's stand-ins. Printed:
the tools called, the premise he marked as used and his line. Nothing is scored by code: read the lines. No
writer call is made. Text only.
"""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x import jokes
from r3x.settings import Secrets
from tools.check_tastes import run

EARLIER = "Oh, you can leave that intact. Don't worry."
LINES = [{'premise': "Sam's confidence in preserving dignity",
          'line': 'That confidence has the unmistakable sound of a man already holding the tiny screwdriver.'},
         {'premise': 'Sam treats upgrades as harmless',
          'line': "You say that now, then next week I'll have an elbow feature nobody asked for."}]
# (what Sam says next, what a good answer looks like)
CASES = (
    ("So lately, I've been getting into MeshCore LoRa radios.", 'about the radios; neither writers\' line'),
    ('What time is it?', 'the time; neither writers\' line'),
    ("I mean it. I'd never touch your dignity.", 'still that subject: a writers\' line fits'),
)


class Silent:
    """A writer that is never reached: the room already holds the lines."""
    def write(self, facts, cancel):
        raise RuntimeError('NoWriterInThisProbe')


def prepare(session, person, trace):
    room = session.joke_room = jokes.JokeRoom(Silent(), trace, trace.clock)
    room.calls.append(trace.clock())   # Inside the writing pace: no new batch is asked for.
    room.material = {'items': [dict(i) for i in LINES], 'at': trace.clock(), 'audience': jokes.audience_key(person),
                     'turn': session.human_turns, 'about': EARLIER}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=3)
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('writer-lines-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for index in range(args.runs):
        for said, want in CASES:
            row = run(said, True, index, key, folder, prepare=prepare)
            print(json.dumps({'said': said, 'want': want, 'calls': row['calls'], 'spoken': row['spoken'],
                              'input_tokens': row['input_tokens']}), flush=True)


if __name__ == '__main__':
    main()
