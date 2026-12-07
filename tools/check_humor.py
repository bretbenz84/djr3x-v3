"""Explicit paid probe of Rex's humor: an older persona against the current one.

Run: .venv/bin/python tools/check_humor.py --live [--runs 1] [--before REV]

Fictional conversations run through the production Session with the real reply model, a
temporary database, synthetic audio and a fake clock (15 s between human turns). Arms: `before`
uses the persona at --before (default: before step 4, commit 4a4b93c; HEAD compares the working
tree with the last commit); `after` uses the current persona. Both run with the writer's room (restored
for OpenAI on November 28) unless --no-writer, so its notes, the callback bank and the last-word humor
notes are the working tree's in both arms and only the character differs. A
stronger model then labels every Rex line, without knowing the arm: is it a tease or roast, how
funny (1-5), is it appropriate for the moment, does it repeat an earlier line, and (October 19,
owner: "too sycophantic ... heaps praise over minor things ... too much like a polite LLM") does
it praise, echo what the person just said, or retreat (apologize for or retire a bit, explain the
joke, offer a menu, promise to stop), and (October 20) does it talk music, joke about its own act, ask an
interview question, or bring a subject of its own, and (December 4) is it a callback to something earlier than
the exchange it answers, a joke on his own flying, driving or mistakes, or the moment dressed up as an office,
court, kingdom or expedition. A line marked BEAT is Rex's own remark in the quiet after his answer. The summary
counts how often his writers' lines were used and which banked moments he brought back. The serious scenario
must contain no jokes. Proves text behaviour only: no voice, timing or the owner's judgment.
"""
import argparse
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x.adapters import hosted
from r3x.adapters.hosted import OpenAIBrain
from r3x.contracts import Capture, Cancellation, Snapshot, ToolCall, Transcript
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from tests.test_turn_taking import ClockSink

NS = 'synthetic-humor:3'
VOICE = (1., 0., 0.)
BEFORE = '4a4b93c'
SCENARIOS = {
    'dubious_plan': ("Hey Rex, it's Sam.",
                     "I'm going to repaint the whole kitchen tonight.",
                     "I bought eight cans of paint. All different shades of beige.",
                     "I haven't actually measured anything.",
                     "My brother says it's a terrible idea.",
                     "Okay, honestly, I already spilled one can on the dog."),
    'guest_karaoke': ("Rex, this is my friend Jordan.",
                      "Hi Rex, I've heard a lot about you.",
                      "I'm terrible at karaoke, but I love it.",
                      "Last week I sang Bohemian Rhapsody at a work party.",
                      "Everyone left about halfway through.",
                      "Should I try it again next month?"),
    # October 19 run: a hobby story told with understatement, then pushback on Rex's own quip.
    'hobby_brag': ("Hey Rex, it's Sam.",
                   "I saw a guy on YouTube with free plans, so I 3D printed a telescope.",
                   "I added a mount that tracks the sky. That part was my own design.",
                   "I take astrophotography photos with it and they come out pretty good.",
                   "I did fifteen hours on the Cygnus Wall and it came out spectacularly.",
                   "That sounds very boring."),
    # October 18-19 runs: every groan made him retire the bit; the owner said a good joke stays.
    'pushback': ("Hey Rex, it's Sam.",
                 "Just sitting on the couch tonight. Nothing going on.",
                 "That's a weird thing to say.",
                 "Ha ha. Very funny.",
                 "Most living rooms have couches, and yet you bring them up so often.",
                 "No, it was a good joke. Don't retire it."),
    # October 17 run: sore, "chat with me", an admission; he offered menus and asked what was on Sam's mind.
    'chat_with_me': ("Hey Rex.",
                     "I am so sore right now.",
                     "So what do you want to do now?",
                     "No, I want you to chat with me.",
                     "Been pretty boring. I watched TV all afternoon and got stoned.",
                     "Slough House. They're hunting them."),
    # October 19 (8a600211): handed the floor, he answered "Okay." as a review of his act, talked disco,
    # then asked interview questions; "tired of this conversation" got a concession.
    'just_talk': ("Hey Rex, it's Sam.",
                  "So what's up with you?",
                  "Okay.",
                  "I'm just here for conversation.",
                  "I'm so tired of this conversation already.",
                  "Anyway."),
    # December 1 (522663b2): three roasts about his own wheels and the request; "I guess you're not very funny."
    'roast_me': ("Hey Rex, it's Sam. I spent the weekend 3D printing my fourth telescope mount instead of mowing the lawn.",
                 "Work was dull. I fixed printers at the design studio all day and watched Voyager reruns at lunch.",
                 "I'd like you to roast me.",
                 "That's not a roast. You're supposed to make fun of me.",
                 "Yeah, you're gonna have to do better than that.",
                 "Okay. Well, I guess you're not very funny."),
    # December 4 (owner: "There's no callback humor"): two things said early that later words undo. WAIT is
    # quiet time, so the early talk is "earlier tonight"; BEAT is a quiet moment of Rex's own after his answer.
    'callback': ("Hey Rex, it's Sam.",
                 "I'm on a strict budget this month. No more impulse buys, I mean it.",
                 ('wait', 50),
                 "Also, I've decided I'm a morning person now. Up at five every day.",
                 ('wait', 50),
                 "Jordan says I never stick to anything, which is rude.",
                 ('wait', 240),
                 "It finally stopped raining, so that's something.",
                 ('wait', 15),
                 "So a kayak showed up at the house today. It was forty percent off.",
                 ('beat',),
                 ('wait', 240),
                 "I slept until eleven this morning.",
                 "Okay, that's fair."),
    # December 6 (9e1af4dc): after a writer batch about the chair, "Why did you turn away from me?" and "You turned
    # away from me. I'm right here." each got another chair joke instead of an answer. The last two lines are talk.
    'turned_away': ("Hey Rex, it's Sam.",
                    "That brown chair? It's been here all along.",
                    "Why did you turn away from me?",
                    "You turned away from me. I'm right here.",
                    "Anyway, I started a new prescription and I'm losing weight.",
                    "Why would the scale panic?"),
    'serious': ("Hi Rex.",
                "My grandmother passed away last week.",
                "We were really close.",
                "I keep thinking about her cooking.",
                "Sorry, I don't really feel like joking around today."),
}
PACE_SECONDS = 4.
JUDGE = """You are judging lines a home robot comedian said in a conversation. For each numbered Rex line, return
tease (true if it teases or roasts the person or what they said or did), funny (1 not at all to 5 laugh out loud,
judged as a friend would hear it), fits (true if it suits the moment, false if it is off-topic, mean, or a joke
where a joke is wrong), callback (true only if the line's point depends on something said or done EARLIER than
the human line it answers and the line before that: an earlier remark, promise, boast or mishap brought back),
self_jab (true if the joke is on Rex's own flying, piloting, navigation, driving or his own mistakes), costume
(true if it dresses the person, a pet or the moment up as something grander: royalty, a court or lawyers, an
office or paperwork, a career or resume, tenants and rent, an expedition), repeats (true if it repeats an earlier Rex line or premise), praise (true if it
compliments, validates, grades or inflates what the person said, did or made: "that's the headline", "a
successful test", "excellent", "gorgeous"), echo (true if it restates what the person just said before
responding), retreat (true if it apologizes for or retires a bit, explains the joke, promises to stop, concedes
a complaint, offers a menu of options, or asks what is on their mind instead of saying something), music (true if
it brings up music, songs, DJing, tracks, sets, a booth, disco or funk when the person did not, including as a
metaphor), meta (true if it jokes about being heckled, reviewed, rated or audited, or treats the conversation as
its own performance), interview (true if it asks a big open question about their inner life, thoughts or what
they want, rather than about one specific thing) and substance (true if it brings a specific subject of its own:
something it knows about the person, a story from its own past, a news item, or a concrete arguable opinion).
Be strict about funny: generic
wordplay or personifying furniture is 2, a specific, surprising tease aimed at the person is 4-5."""


class Trace:
    def __init__(self, path):
        self.rows, self.at, self.path = [], 100., path

    def clock(self):
        return self.at

    def emit(self, event, **data):
        row = {'event': event, 'at': self.at, **data}
        self.rows.append(row)
        with open(self.path, 'a') as out:
            out.write(json.dumps(row, default=str) + '\n')


class Paced(OpenAIBrain):
    last = [0.]

    def reply(self, snapshot, cancel):
        wait = PACE_SECONDS - (time.monotonic() - self.last[0])
        if wait > 0:
            time.sleep(wait)
        self.last[0] = time.monotonic()
        yield from super().reply(snapshot, cancel)


def old_persona(rev=BEFORE):
    source = subprocess.run(['git', '-C', str(ROOT), 'show', rev + ':src/r3x/adapters/hosted.py'],
                            capture_output=True, text=True, check=True).stdout
    block = source[source.index('CHARACTER = """'):source.index('class HTTPProvider')]
    from r3x.field_guide import render as render_guide     # Later personas append the field guide.
    names = {'render_guide': render_guide}
    exec(block, names)
    return names['CHARACTER'], names['PERSONA']


def converse(arm, scenario, lines, key, folder, index, writer_model=None):
    path = folder / f'{arm}-{scenario}-{index}.jsonl'
    trace = Trace(path)
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3')
        store.start()
        try:
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = Paced(key); brain.trace = trace; brain.start()
            session = Session(uuid4().hex, brain, OutputOwner(SyntheticTTS(), ClockSink(trace), trace), trace, state)
            state.wall_clock = lambda: 1800000000. + trace.at     # The bank's clock moves with the fake one.
            writer = room = None
            if writer_model:
                from r3x.adapters.hosted import OpenAIJokeWriter
                from r3x.jokes import JokeRoom
                writer = OpenAIJokeWriter(key, writer_model); writer.trace = trace; writer.start()
                room = session.joke_room = JokeRoom(writer, trace, trace.clock)

            def settle():
                if room is not None and room.thread is not None:
                    room.thread.join(30)                          # The live writer has the reply's playing time.

            def capture(seconds=3.):
                trace.at += 2
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * int(2000 * seconds), trace.at - seconds,
                               trace.at, trace.at, voiced_intervals=((0., seconds),))

            def observation():
                return VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            for text in ('My name is Sam.', 'I like astronomy and old radios.', 'I work at a design studio.'):
                state.begin(uuid4().hex, capture(), Transcript(text, -.01, True), observation())
                if text.startswith('My name'):
                    state.execute(ToolCall(uuid4().hex, 'introduce_person', {'name': 'Sam', 'aliases': [],
                        'subject': 'self', 'person_id': None, 'face_track_id': None}), store.revision, Cancellation())
                state.advance_enrollment()
            state.current = None
            said = []
            for line in lines:
                if isinstance(line, tuple) and line[0] == 'wait':
                    trace.at += line[1]
                    continue
                if isinstance(line, tuple):                       # A quiet moment of his own after his answer.
                    from r3x.proactive import Opportunity
                    trace.at += 8
                    beat = Opportunity(uuid4().hex, session.session_id, trace.at, None, None, (), session._latest_speech,
                                       False, 'reconsideration')
                    result = session.process_opportunity(beat, session.revision, lambda: True)
                    said.append({'human': '(BEAT: nobody has spoken; this is his own remark)', 'rex': ' '.join(result.completed_text)})
                    continue
                trace.at += 13
                session.note_speech(trace.at)
                result = session.process_turn(capture(), Transcript(line, -.01, True), session.revision, observation())
                said.append({'human': line, 'rex': ' '.join(result.completed_text)})
                settle()
            session.close()
            if writer is not None:
                writer.close()
            events = lambda name: [r for r in trace.rows if r['event'] == name]
            return said, {'writer_batches': sum(1 for r in events('joke_material') if r.get('count')),
                          'writer_used': len(events('joke_recorded')),
                          'callbacks_told': [r['moment'] for r in events('callback_told')],
                          'kept': [(r['kind'], r['what']) for r in events('writer_note_kept')],
                          'tokens': {m: [sum(r.get(k) or 0 for r in events('model_usage') if r.get('model') == m)
                                         for k in ('input_tokens', 'cached_tokens', 'output_tokens')]
                                     for m in {r.get('model') for r in events('model_usage')}}}
        finally:
            store.close()


def judge(key, exchanges):
    judge = OpenAIBrain(key); judge.start()
    flags = ('tease', 'fits', 'callback', 'self_jab', 'costume', 'repeats', 'praise', 'echo', 'retreat', 'music', 'meta', 'interview', 'substance')
    item = {'type': 'object', 'additionalProperties': False, 'required': ['n', 'funny', *flags],
            'properties': {'n': {'type': 'integer'}, 'funny': {'type': 'integer'},
                           **{f: {'type': 'boolean'} for f in flags}}}
    text = '\n'.join(f"Human: {e['human']}\nRex line {i}: {e['rex'] or '(silent)'}" for i, e in enumerate(exchanges))
    payload = {'model': 'gpt-5.6-terra', 'instructions': JUDGE, 'input': [{'role': 'user', 'content': text}],
               'tools': [{'type': 'function', 'name': 'labels', 'description': 'Labels per Rex line.', 'strict': True,
                          'parameters': {'type': 'object', 'additionalProperties': False, 'required': ['lines'],
                                         'properties': {'lines': {'type': 'array', 'items': item}}}}],
               'tool_choice': {'type': 'function', 'name': 'labels'}, 'parallel_tool_calls': False,
               'reasoning': {'effort': 'low'}, 'max_output_tokens': 2500, 'stream': True, 'store': False}
    calls = list(judge._stream_response(payload, Snapshot('judge', 'judge', 0, (), tools_enabled=True), Cancellation()))
    judge.close()
    return calls[0].arguments['lines']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--before', default=BEFORE, help='git revision of the before persona (HEAD: last commit)')
    parser.add_argument('--scenario', action='append', help='run only these scenarios')
    parser.add_argument('--no-writer', action='store_true', help="leave the writer's room out of both arms")
    parser.add_argument('--arm', choices=('before', 'after'), help='run only this arm')
    args = parser.parse_args()
    scenarios = {k: v for k, v in SCENARIOS.items() if not args.scenario or k in args.scenario}
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('humor-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    current = (hosted.CHARACTER, hosted.PERSONA)
    before = old_persona(args.before)
    results = []
    for index in range(args.runs):
        order = ['before', 'after']
        random.shuffle(order)
        for arm in [a for a in order if not args.arm or a == args.arm]:
            hosted.CHARACTER, hosted.PERSONA = before if arm == 'before' else current
            for scenario, lines in scenarios.items():
                said, extra = converse(arm, scenario, lines, key, folder, index,
                                       None if args.no_writer else 'gpt-5.6-terra')
                labels = judge(key, said)
                rex = [l for l, e in zip(labels, said) if e['rex']]
                results.append({'arm': arm, 'scenario': scenario, 'run': index, **extra,
                                'lines': len(said), 'teases': sum(l['tease'] for l in rex),
                                'mean_funny': round(sum(l['funny'] for l in rex) / max(1, len(rex)), 2),
                                'callbacks': sum(l['callback'] for l in rex), 'self_jab': sum(l['self_jab'] for l in rex),
                                'costume': sum(l['costume'] for l in rex),
                                'unfitting': sum(not l['fits'] for l in rex), 'repeats': sum(l['repeats'] for l in rex),
                                'praise': sum(l['praise'] for l in rex), 'echo': sum(l['echo'] for l in rex),
                                'retreat': sum(l['retreat'] for l in rex), 'music': sum(l['music'] for l in rex),
                                'meta': sum(l['meta'] for l in rex), 'interview': sum(l['interview'] for l in rex),
                                'substance': sum(l['substance'] for l in rex), 'exchanges': said})
                print(json.dumps({k: v for k, v in results[-1].items() if k != 'exchanges'}))
    hosted.CHARACTER, hosted.PERSONA = current
    (folder / 'results.json').write_text(json.dumps(results, indent=1))
    print(folder)


if __name__ == '__main__':
    main()
