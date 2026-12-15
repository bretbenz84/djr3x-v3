"""Explicit paid probe of requested jokes using fictional dialogue and simulated delivery.
Run .venv/bin/python tools/check_writer_lines.py --live
"""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x.settings import Secrets, Settings
from tools.check_humor import converse


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid text calls.')
    parser.parse_args()
    folder = ROOT / 'local' / 'validation' / ('writer-lines-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    lines = ['My parrot just learned how to imitate my doorbell. I keep getting up to answer it.',
             'Got any jokes about that?']
    said, stats = converse('current', 'request', lines, Secrets.load(ROOT / 'local').openai_api_key,
                           folder, 0, Settings.agency_planner_model, 'fast')
    print(json.dumps({'conversation':said, **stats}, ensure_ascii=False))
    if stats['requested_jokes'] != 1 or stats['writer_used'] != 1:
        raise SystemExit('Expected one requested joke and one delivery. Inspect the trace.')


if __name__ == '__main__':
    main()
