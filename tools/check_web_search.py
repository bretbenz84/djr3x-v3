"""Explicit paid probe: does Rex search the web when asked, and only then? Real reply model, real searches.

Run: .venv/bin/python tools/check_web_search.py --live

Owner, November 28 (run 9a1c31ab): told of a 5.0 quake in Los Angeles and asked to "search the web", Rex
re-read the morning's fetched stories five times and said he had searched. Each case goes through the
production Session with the real OpenAI reply model, the real hosted search (web_search.WebSearch) and a
fixed list of fetched stories that has no Los Angeles quake in it; synthetic audio, nobody in view:
  search_the_web  "Search the web." after he said the headlines had no L.A. quake (the run's exchange)
  quake_told      "There was a 5.0 earthquake in LA today."
  star_wars       "Search the web for the fiftieth anniversary of Star Wars."
  fact            "Who won the World Series this year?"
  news_plain      "So, did you read any news today?"   (the fetched list, not a paid search)
  small_talk      "How was your day?"                   (no search)
Printed: each answer, the tools proposed, the search's own seconds and what it found, and the seconds
from the end of speech to his first audio. Judge the answers by reading; no model labels. About
two to five cents a case.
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
from r3x.adapters.claude import web_search
from r3x.contracts import Capture, Transcript
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets, Settings
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace
from r3x.web_search import WebSearch

NS, VOICE = 'synthetic-search:1', (1., 0., 0.)
STORIES = [
    {'kind': 'story', 'source': 'Associated Press (found by web search)', 'url': 'https://apnews.com/parade',
     'text': json.dumps({'headline': "Macy's 100th parade marches after historic weather delay",
                         'summary': 'New York held the parade Saturday after severe weather postponed it.',
                         'topic': 'parade', 'event_date': '2026-11-28'})},
    {'kind': 'story', 'source': 'Reuters (found by web search)', 'url': 'https://reuters.com/kamchatka',
     'text': json.dumps({'headline': 'Strong quake strikes off Kamchatka', 'summary': 'A magnitude 6.1 earthquake struck '
                         "off Russia's Kamchatka Peninsula; no tsunami warning was issued.", 'topic': 'earthquake',
                         'event_date': '2026-11-27'})},
    {'kind': 'news', 'source': 'BBC News', 'url': 'https://bbc.co.uk/taipei',
     'text': "Taipei's incumbent mayor wins re-election"},
]
EARLIER = [('What about the earthquake in L.A.?',
            "I don't have a report about an earthquake in Los Angeles in the headlines I checked. The quake listed "
            "there was near Russia's Kamchatka Peninsula, not L.A.")]
CASES = {
    'search_the_web': ('Search the web.', EARLIER),
    'quake_told': ('There was a 5.0 earthquake in LA today.', EARLIER),
    'star_wars': ('Search the web for the fiftieth anniversary of Star Wars.', []),
    'fact': ('Who won the World Series this year?', []),
    'news_plain': ('So, did you read any news today?', []),
    'small_talk': ('How was your day?', []),
}


def run(case, secrets, folder):
    question, earlier = CASES[case]
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            trace = Trace(case, folder / f'{case}.jsonl', display=lambda row: None)
            rows, emit = [], trace.emit
            def recording(event, **data):
                rows.append({'event': event, **data})
                emit(event, **data)
            trace.emit = recording
            state = CoreState(store, SpeakerTracker(NS), trace)
            state.observations = SimpleNamespace(listing=lambda topics=(): [dict(s) for s in STORIES])
            search = WebSearch(web_search(Settings(), secrets), Settings()); search.trace = trace; search.start()
            state.web_search = search
            brain = OpenAIBrain(secrets.openai_api_key); brain.trace = trace; brain.start()
            output = OutputOwner(SyntheticTTS(), SyntheticSink(), trace)
            session = Session(uuid4().hex, brain, output, trace, state)
            session.agency_planner = SimpleNamespace()   # Nothing plans here.
            def capture():
                now = trace.clock()
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * 2000, now - 3, now, now,
                               voiced_intervals=((0., 3.),))
            obs = VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            for said, answered in earlier:
                session.history.begin_turn()
                session.history.append({'role': 'user', 'content': said})
                session.history.append({'role': 'assistant', 'phase': 'final_answer', 'content': answered})
            result = session.process_turn(capture(), Transcript(question, -.01, True), session.revision, obs)
            searched = [r for r in rows if r['event'] == 'web_search']
            done = next((r for r in reversed(rows) if r['event'] == 'turn_done'), {})
            session.close(); brain.close(); search.close()
            return {'case': case, 'question': question, 'answer': ' '.join(result.completed_text),
                    'tools': [r.get('name') for r in rows if r['event'] == 'tool_proposed'],
                    'search': [{k: s.get(k) for k in ('query', 'found', 'sources', 'seconds', 'searches', 'usage')}
                               for s in searched],
                    'first_audio_s': (done.get('timings') or {}).get('end_of_speech_to_first_audio'),
                    'total_s': (done.get('timings') or {}).get('total')}
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--case', choices=list(CASES), action='append', help='only these cases (default: all)')
    args = parser.parse_args()
    secrets = Secrets.load(ROOT / 'local')
    folder = ROOT / 'local' / 'validation' / ('web-search-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    for case in args.case or CASES:
        print(json.dumps(run(case, secrets, folder)), flush=True)
        time.sleep(5)   # Paced (OpenAI rejects unpaced probe bursts).
    print(folder)


if __name__ == '__main__':
    main()
