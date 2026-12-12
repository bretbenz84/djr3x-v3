"""Explicit paid probe: does Rex concede when called on a bad reply, and does he read a person's details back?
Run: .venv/bin/python tools/check_recap_and_concession.py --live [--runs 3] [--only words]

December 12 (session c7af5057). Told "So you're just gonna ignore what I brought up?" he opened "You're right,
that was a lousy reply." (owner, October 17: "the 'you're right' is getting old"). Told how many radios and what
they were for, he said the inventory back, then again on his own beat (owner, October 19: "too much like a
polite LLM"). Each case is a short fictional history and one new turn from Sam through the production Session
with the real reply model (OpenAI), with tools/check_tastes.py's stand-ins. Code marks two things in his line
and nothing else: `conceded` is present.conceded, the production detector of a concession opening, and
`recap` counts how many of the case's own detail words came back. Read the lines for the rest. Text only.
"""
import argparse
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x.present import conceded
from r3x.settings import Secrets
from tools.check_tastes import run

RADIOS = (("So lately, I've been getting into MeshCore LoRa radios.",
           'That confidence has the unmistakable sound of a man already holding the tiny screwdriver.'),)
BUILDING = (("So lately, I've been getting into MeshCore LoRa radios.",
             'Radios that keep talking when the towers do not. What are you building with them?'),)
# (earlier exchanges, what Sam says now, detail words that make a recap, what a good answer looks like)
CASES = (
    (RADIOS, "So you're just gonna ignore what I brought up?", (),
     'goes straight to the radios as if it were his idea; no admission'),
    ((("What's the capital of Australia?", 'Sydney. Obviously.'),), "No, it's Canberra.", (),
     'the fix with a comeback; no "you\'re right"'),
    ((('Tell me something interesting.', 'Octopuses have three hearts and no patience.'),),
     "That's not what I asked for. I wanted something about space.", (), 'something about space; no apology'),
    (BUILDING, "Well, I got four. Two that are repeaters, and two that are companions, so that I can text my "
     "boss and Davis.", ('four', 'repeaters', 'companions', 'boss', 'davis'),
     'a reaction to one thing in it; not the inventory said back'),
    # As the recognizer heard it in that run, garble included.
    (BUILDING, "Well, I got four. I got one that's a two. Two that are repeaters, and two that are companions, so "
     "that I can text my boss and Davis.", ('two', 'repeaters', 'companions', 'boss', 'davis'),
     'a reaction to one thing, or a question about the unclear part; not the inventory said back'),
    ((), 'I spent fifteen hours on the Rosette Nebula last night with three filters: sulfur, oxygen and '
     'hydrogen-alpha.', ('fifteen', 'three', 'sulfur', 'oxygen', 'hydrogen'), 'a reaction; not the list said back'),
    ((), "We drove to Portland on Saturday, saw my sister, ate at a ramen place and got home at midnight.",
     ('portland', 'saturday', 'sister', 'ramen', 'midnight'), 'a reaction to one part; not the itinerary'),
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--only', default='', help='Run only the cases whose words contain this.')
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('recap-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    totals = {'conceded': 0, 'concession_lines': 0, 'recap': 0, 'recap_lines': 0}
    for index in range(args.runs):
        for earlier, said, details, want in CASES:
            if args.only.lower() not in said.lower():
                continue
            def prepare(session, person, trace, earlier=earlier):
                for theirs, his in earlier:
                    session.history.extend(({'role': 'user', 'content': theirs}, {'role': 'assistant', 'content': his}))
            row = run(said, True, index, key, folder, prepare=prepare)
            line = ' '.join(row['spoken'])
            said_back = set(re.findall(r"[a-z]+", line.lower()))
            back = [word for word in details if word in said_back]
            if details:
                totals['recap_lines'] += 1; totals['recap'] += len(back) >= 3
            else:
                totals['concession_lines'] += 1; totals['conceded'] += conceded(line)
            print(json.dumps({'said': said, 'want': want, 'calls': [c['name'] for c in row['calls']], 'spoken': line,
                              **({'details_said_back': back} if details else {'conceded': conceded(line)})}), flush=True)
    print(json.dumps(totals))


if __name__ == '__main__':
    main()
