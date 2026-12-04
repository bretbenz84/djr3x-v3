"""Explicit paid probe: does the picture model name what is new in a view Rex has photographed before?
Run: .venv/bin/python tools/check_room_changes.py --live [--day YYYY-MM-DD] [--limit N] [--detail low|high] [--reverse]

December 3 (run 86614190): a Christmas tree put up that day stood where his November 24 photo of the same
doorway shows cube shelving. He listed it flatly and nothing told him it was new.

Rex's own saved room photos (local/room-photos, read only) through the production picture-model call
(OpenAIVisualLocator.changes) and the production choice of earlier photos (places.earlier_views): each photo taken on --day (default: the newest day with photos) stands in for the frame in
front of him and is compared with his earlier photos of the same view. Printed per photo: its description,
the earlier photos used and what was named new and gone. --reverse (owner, December 4: "where did your
telescope go?") swaps them: the nearest earlier photo stands in for now and the --day photo for how it was, so
the tree of December 3 should come back as gone. Production counts a gone thing only with photos from two
earlier days; here there is one, so this shows the model's answer alone. There is no pass or fail: the photos are his home on one
evening, and a person has to say which answers are right. No camera, wheels, speech or conversation model.
About a tenth of a cent per photo.
"""
import argparse
import base64
from datetime import datetime
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from r3x.adapters.hosted import OpenAIVisualLocator
from r3x.contracts import Cancellation
from r3x.places import CHANGE_OLD_S, NAMESPACE, day_of, earlier_views
from r3x.scene import SceneImage
from r3x.settings import Secrets


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Makes paid hosted calls.')
    parser.add_argument('--day', default=None)
    parser.add_argument('--limit', type=int, default=12)
    parser.add_argument('--detail', choices=('low', 'high'), default='low')
    parser.add_argument('--reverse', action='store_true')
    args = parser.parse_args()
    import sqlite3
    conn = sqlite3.connect(f"file:{ROOT / 'local' / 'core.sqlite3'}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    from array import array
    photos = []
    for r in conn.execute('SELECT id,building_id,vector,file,description,captured_at FROM room_photos WHERE namespace=? '
                          'AND file IS NOT NULL ORDER BY captured_at', (NAMESPACE,)):
        vector = array('f'); vector.frombytes(r['vector'])
        if len(vector) == 512 and (ROOT / 'local' / 'room-photos' / r['file']).is_file():
            photos.append({**dict(r), 'vector': vector})
    day = args.day or day_of(photos[-1]['captured_at'])
    finder = OpenAIVisualLocator(Secrets.load(ROOT / 'local').openai_api_key)
    finder.start()
    image = lambda p: SceneImage('room-photo:' + p['id'], 0., 'data:image/jpeg;base64,' + base64.b64encode(
        (ROOT / 'local' / 'room-photos' / p['file']).read_bytes()).decode(), args.detail)
    tokens = calls = 0
    try:
        for now in [p for p in photos if day_of(p['captured_at']) == day][:args.limit]:
            earlier = earlier_views(now['vector'], [p for p in photos if p['building_id'] == now['building_id']],
                                    now['captured_at'] - CHANGE_OLD_S)   # As production chooses them.
            if args.reverse and earlier:
                nearest = max(earlier, key=lambda r: r[0])
                now, earlier = nearest[1], [(nearest[0], now)]
            row = {'photo': now['id'][:8], 'at': datetime.fromtimestamp(now['captured_at']).strftime('%m-%d %H:%M'),
                   'shows': now['description'],
                   'earlier': [{'photo': p['id'][:8], 'similarity': round(s, 3), 'shows': p['description'],
                                'day': day_of(p['captured_at'])} for s, p in earlier]}
            if earlier:
                began = time.monotonic()
                usage = {}
                finder.trace = type('T', (), {'emit': lambda self, event, **f: usage.update(f.get('usage') or {})})()
                answer = finder.changes(image(now), [image(p) for _, p in earlier], Cancellation())
                row['new'], row['gone'] = ([i['thing'] for i in answer[kind]] for kind in ('new', 'gone'))
                row['seconds'] = round(time.monotonic() - began, 1)
                row['tokens'] = usage.get('total_tokens')
                tokens += usage.get('total_tokens') or 0; calls += 1
                time.sleep(3)   # Paced: unpaced probes get rejected.
            else:
                row['new'] = None   # No earlier photo of this view: production would not ask.
            print(json.dumps(row), flush=True)
    finally:
        finder.close()
    print(json.dumps({'day': day, 'hosted_calls': calls, 'total_tokens': tokens, 'model': finder.capability.model,
                      'detail': args.detail}))


if __name__ == '__main__':
    main()
