"""Explicit paid probe: whole simulated visits, for how Rex behaves when a person is quiet, busy or playful.

Run: .venv/bin/python -m tools.check_visit --live [--case quiet] [--runs 1] [--minutes 5] [--label before]

Fictional people only. The production scheduler, Session, state owner, planner and reply models run against
a temporary database, an accelerated clock, synthetic playback that takes as long as the words would, and
simulated servo and wheel transports. A small model plays the person (it answers, smiles or says nothing); a
stronger one then reads the finished transcript without knowing which version made it and scores it.

Proves: what he starts, when, and in what words. Does not prove: voice, motion as seen, hearing, or whether
the owner likes it.
"""
import argparse
from contextlib import suppress
import json
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from uuid import uuid4

from r3x.adapters.hosted import OpenAIAgencyPlanner, OpenAIBrain
from r3x.contracts import Capture, Playback, ProviderFailure, Transcript
from r3x.drive import DriveBase
from r3x.inspection import CurrentView
from r3x.memory import CLAIM_INSERT, Memory
from r3x.output import OutputOwner
from r3x.physical_attention import PhysicalAttention, PhysicalGesture
from r3x.robot_servos import RobotServos
from r3x.scenario import SyntheticTTS
from r3x.session import Session
from r3x.settings import Secrets, Settings
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace
from tests.test_drive import FakeBase, World
from tests.test_servos import PulsePort
from tools.check_agency import Hosted, ProbeClock, SyntheticRuntime, SyntheticScene, painted_wall

SPEECH_CHARS_PER_SECOND = 14.
FACTS = (('dog_name', 'Biscuit, a beagle who steals socks'), ('training_for', 'a half marathon in the spring'),
         ('project', 'restoring a 1970s pinball machine in the garage'), ('work', 'runs a small bike repair shop'),
         ('dislikes', 'cilantro, and people who say "synergy"'))
CASES = {
    'quiet': {'opening': ('Hey Rex.', "Just winding down. Long day at the shop."), 'person': None},
    'busy': {'opening': ('Hi Rex.', "I'm rewiring the pinball machine's flippers tonight."),
             'person': 'You are Sam, at a workbench soldering, friendly but concentrating. You answer about half of '
                       "what Rex says, in a few words, and let the rest go by. You smile (smile=true) only when a line is actually "
                       'funny to you. You never ask Rex what he can do.'},
    'playful': {'opening': ('Rex! Evening.', "I've got nothing to do for ten minutes. Entertain me."),
                'person': 'You are Sam, relaxed on the couch, in a playful mood. You tease back, take up games and questions, '
                          'and give real answers about your life in one or two sentences. If Rex is dull, generic or '
                          'repeats himself you say so or go quiet.'},
}
PERSON = """You play a person at home with Rex, a droid. {person}
Facts about you: {facts}.
Reply only through the tool. say is your exact spoken words, or null to say nothing. Real people often say nothing. Never narrate."""
JUDGE = """Below is a transcript of one evening at home between a person and Rex, a robot who lives with them and has a
head, arms and a voice. Times are minutes:seconds. Bracketed rows are silent things he did. Judge only what is there.
Score 1 (bad) to 10 (excellent):
- alive: he seems to have his own feelings, wants and reactions, not a script or a chatbot.
- company: a good person to share a room with. Right amount of talk for how the person is behaving.
- funny: lines that would actually get a smile.
- varied: different kinds of contribution, no repeated moves, subjects or sentence shapes.
- personal: uses who this person is and what just happened.
nagging: true if he pesters, talks too much, or demands attention. dead: true if he leaves long stretches with nothing.
best and worst: quote one line each. notes: at most three sentences on what most stops him feeling like a real companion."""


def schema(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


class Asker:
    """One structured answer from a hosted model, for the pretend person and the judge."""
    def __init__(self, key):
        import httpx
        self.client, self.key, self.usage = httpx.Client(timeout=90), key, []

    def ask(self, model, instructions, content, properties, effort='low'):
        for attempt in range(4):
            response = self.client.post('https://api.openai.com/v1/responses', headers={'Authorization': f'Bearer {self.key}'},
                json={'model': model, 'instructions': instructions, 'input': content, 'store': False,
                      'reasoning': {'effort': effort}, 'max_output_tokens': 3000, 'parallel_tool_calls': False,
                      'tools': [{'type': 'function', 'name': 'answer', 'description': 'Your answer.',
                                 'parameters': schema(properties), 'strict': True}],
                      'tool_choice': {'type': 'function', 'name': 'answer'}})
            if response.status_code == 200:
                body = response.json()
                self.usage.append({'model': model, **{k: body['usage'].get(k) for k in ('input_tokens', 'output_tokens')}})
                return json.loads(next(o['arguments'] for o in body['output'] if o['type'] == 'function_call'))
            time.sleep(3 * (attempt + 1))
        raise ProviderFailure(f'AskFailed{response.status_code}')


class SpokenTTS(SyntheticTTS):
    """Remembers how long the words would take, so playback occupies the simulated clock."""
    seconds = 0.

    def synthesize(self, text, cancel, mode=None):
        from r3x.output import plain_text
        self.seconds += max(.4, len(plain_text(text)) / SPEECH_CHARS_PER_SECOND)
        yield from super().synthesize(text, cancel, mode)


class SpokenSink:
    def __init__(self, tts, clock):
        self.tts, self.clock = tts, clock

    def play(self, chunks, cancel, on_start, visualize=True):
        began, frames = None, 0
        for chunk in chunks:
            cancel.check()
            if began is None:
                began = self.clock()
                on_start(began)
            frames += len(chunk) // 2
        seconds, self.tts.seconds = self.tts.seconds, 0.
        self.clock.offset += seconds
        return Playback(frames, began or self.clock(), self.clock(), 0)

    def cancel(self):
        pass


# Standard dollars per million tokens: fresh input, cached, cache write, output (developers.openai.com, December 23).
PRICES = {'gpt-6-luna': (.1, .01, .125, .5), 'gpt-5.6-terra': (2., .2, 2.5, 12.), 'gpt-6.2-sol': (2., .1, 2.5, 10.),
          'gpt-6.1-terra': (1., .05, 1.25, 5.), 'gpt-6.3-astra': (8., .4, 10., 40.)}


def price(row):
    fresh, cached, write, out = PRICES[row['model']]
    a, b, c = (row.get(k) or 0 for k in ('input_tokens', 'cached_tokens', 'cache_write_tokens'))
    return ((a - b - c) * fresh + b * cached + c * write + (row.get('output_tokens') or 0) * out) / 1e6 * (
        2 if row.get('served_tier') == 'fast' else 1)


def stamp(seconds):
    return f'{int(seconds) // 60}:{int(seconds) % 60:02d}'


def seed(store):
    """One fictional friend with saved facts and a moment worth calling back to."""
    from r3x import jokes
    with store.transaction() as conn:
        friend = store.add_person(conn, 'Sam', [], None, status='supported')
        conn.execute('INSERT INTO turns VALUES(?,?,?,?,?,?)', ('fixture-turn', 'fixture', 'fixture', 'About me.', '{}', 0.))
        for i, (predicate, value) in enumerate(FACTS):
            conn.execute(CLAIM_INSERT, (f'fixture-claim-{i}', friend, predicate, value, friend, None, 'fixture-turn',
                                        'self_report', 'accepted', None, 1, None, None))
        jokes.bank(conn, 'earlier-visit', friend, 'person:' + friend,
                   'Sam bet Rex that Biscuit could not eat a whole sock and lost', time.time() - 3 * 86400)
    return friend


def run_case(name, folder, key, minutes, models, label, asker):
    case = CASES[name]
    session_id = uuid4().hex
    path = folder / f'{label}-{name}-{session_id[:6]}.jsonl'
    clock, rows, lines = ProbeClock(), [], []
    trace = Trace(session_id, path, clock=clock, display=rows.append)
    settings = Settings()
    planner_model = models.get('planner') or settings.agency_planner_model
    brain = Hosted(key, models.get('tier') or settings.reply_service_tier, lull_model=planner_model, laughter_enabled=True)
    from dataclasses import replace
    brain.capability = replace(brain.capability, model=models.get('reply') or settings.openai_reply_model)
    planner = OpenAIAgencyPlanner(key, planner_model)
    brain.trace = planner.trace = trace
    port = PulsePort()
    robot = RobotServos('simulated-maestro', open_port=lambda: port, clock=clock, wait=clock.wait)
    robot.owner.wait, robot.trace = clock.wait, trace
    base = FakeBase(clock)
    world = World(base)
    drive = DriveBase('simulated-esp32', open_port=lambda: base, clock=clock, wait=clock.wait, reflex=False)
    drive.faces, drive.objects, base.front, drive.trace = world.faces, world.detections, world.front_obstacle, trace
    attention, gesture = PhysicalAttention(robot), PhysicalGesture(robot)
    session, error = None, None
    try:
        robot.start(); drive.start(); attention.start(); gesture.start()
        from r3x.servo_poses import VISOR_OPEN
        robot.owner.commanded[3] = VISOR_OPEN   # Awake: the fake board starts folded, eyes shut.
        with TemporaryDirectory() as tmp:
            store = Memory(Path(tmp).resolve() / 'memory.sqlite3')
            store.start()
            try:
                friend = seed(store)
                world.people = [('sam', friend, 1.3, 0.)]
                state = CoreState(store, SpeakerTracker('synthetic-visit:3'), trace)
                woke = clock()
                evening = time.mktime((*time.localtime()[:3], 20, 40, 0, 0, 0, -1))
                state.wall_clock = lambda: evening + clock() - woke
                scene = SyntheticScene(clock, painted_wall)
                view = CurrentView(scene, clock=clock)
                view.start()
                tts = SpokenTTS()
                output = OutputOwner(tts, SpokenSink(tts, clock), trace, robot=robot, drive=drive, gestures=gesture,
                                     attention=attention, inspection=view)
                session = Session(session_id, brain, output, trace, state)
                session.agency_planner, state.scene_observer = planner, scene
                from r3x.laughter import LaughExchange
                state.laughter = LaughExchange(SimpleNamespace(results=[], skipped=0, failure=None), trace)
                session.ranked_laugh = lambda rank: None
                session.tastes_enabled = True
                runtime = SyntheticRuntime(None, None, None, session, trace, scene_observer=scene)
                runtime.lull_seconds = settings.proactive_lull_seconds   # As app.py does; the class default is 8.
                smile = {'until': 0., 'id': None, 'since': 0.}

                def faces(now):
                    smiling = now < smile['until']
                    return [{**f, 'face_width_px': f['box'][2] * 1920, 'learning_quality': False, 'needs_closer_look': False,
                             'position': 'center', **({'expression': 'smile', 'expression_moment': smile['id'],
                                                       'expression_since': smile['since'], 'expression_unprompted': False} if smiling else {})}
                            for f in world.faces(now)]
                runtime.camera = SimpleNamespace(latest=faces)
                brain.start(); planner.start()
                begin = clock()

                def heard(text, own):
                    lines.append({'at': clock() - begin, 'who': 'Rex', 'text': text, 'own': own})

                def human(words):
                    clock.wait(max(.6, len(words) / SPEECH_CHARS_PER_SECOND))
                    now = clock()
                    lines.append({'at': now - begin, 'who': 'Sam', 'text': words})
                    session.note_speech(now)
                    clock.wait(.7)
                    before = clock()
                    result = session.process_turn(
                        Capture(uuid4().hex, session_id, bytes(96000), now - 3, now, now), Transcript(words, -.01, True),
                        session.revision, VoiceObservation('synthetic-visit:3', (1., 0., 0.), ((0., 2., (1., 0., 0.)),), 3., 1.),
                        faces=faces(now), latest_faces=faces)
                    if result.completed_text:
                        heard(' '.join(result.completed_text), False)
                        lines[-1]['wait'] = (result.first_audio_at or clock()) - now
                    elif result.status not in ('completed', 'suppressed'):
                        lines.append({'at': before - begin, 'who': 'note', 'text': f'reply failed: {result.error}'})

                def tick_faces():
                    for age in (1.5, 1., .5, 0.):
                        runtime.arrivals.observe(faces(clock() - age), clock() - age)

                def respond():
                    """The pretend person decides what to do about Rex's last line."""
                    if not case['person']:
                        return
                    transcript = '\n'.join(f"{r['who']}: {r['text']}" for r in lines[-14:] if r['who'] in ('Rex', 'Sam'))
                    answer = asker.ask('gpt-6-luna', PERSON.format(person=case['person'], facts='; '.join(v for _, v in FACTS)),
                                       transcript, {'say': {'type': ['string', 'null']}, 'smile': {'type': 'boolean'}})
                    if answer['smile']:
                        smile.update(until=clock() + 3., id=uuid4().hex, since=clock())
                        state.present.saw_faces(faces(clock()), clock())
                        lines.append({'at': clock() - begin, 'who': 'act', 'text': 'Sam smiles'})
                    if answer['say']:
                        clock.wait(1.2)
                        human(answer['say'])
                        return True

                tick_faces()
                for entry in runtime.arrivals.seen.values():
                    entry['used'] = True   # The hello is said below.
                for words in case['opening']:
                    human(words)
                    clock.wait(2.)
                real = time.monotonic()
                shown = 0
                while clock() - begin < minutes * 60 and time.monotonic() - real < 1500:
                    if session.planning_active():
                        time.sleep(.2)   # A background call takes real time: so does the visit meanwhile.
                    else:
                        clock.wait(.5)
                    tick_faces()
                    count = len(rows)
                    result = runtime.proactive_tick()
                    for row in rows[count:]:
                        if row['event'] == 'action_finished' and row.get('kind') not in ('respond_with_gesture', 'respond_with_intent'):
                            lines.append({'at': row['at'] - begin, 'who': 'act', 'text': f"Rex: {row['kind']} ({(row.get('purpose') or '')[:80]})"})
                        elif row['event'] == 'director_cue':
                            lines.append({'at': row['at'] - begin, 'who': 'act', 'text': 'Rex: ' + row['cue']})
                        elif row['event'] == 'turn_failed':
                            lines.append({'at': row['at'] - begin, 'who': 'note', 'text': 'failed: ' + str(row.get('error') or row.get('reason'))})
                    if result is not None and result.completed_text and result.status != 'prepared':
                        heard(' '.join(result.completed_text), True)
                        for _ in range(4):
                            if not respond():
                                break
                session.close(); session = None
                view.close()
            finally:
                store.close()
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        if session:
            session.close()
        for part in (gesture, attention, drive, robot, brain, planner):
            with suppress(Exception):
                part.close()
        trace.close()
    lines.sort(key=lambda r: r['at'])
    transcript = '\n'.join(f"{stamp(r['at'])} " + (f"[{r['text']}]" if r['who'] == 'act' else f"{r['who']}: {r['text']}")
                           for r in lines if r['who'] != 'note')
    verdict = asker.ask('gpt-6.2-sol', JUDGE, transcript, {
        **{k: {'type': 'integer', 'minimum': 1, 'maximum': 10} for k in ('alive', 'company', 'funny', 'varied', 'personal')},
        'nagging': {'type': 'boolean'}, 'dead': {'type': 'boolean'}, 'best': {'type': 'string'}, 'worst': {'type': 'string'},
        'notes': {'type': 'string'}}, effort='medium')
    own = [r['at'] for r in lines if r.get('own')]
    seen = sorted(r['at'] for r in lines if r['who'] != 'note')
    usage = [r for r in rows if r['event'] == 'model_usage']
    result = {'case': name, 'label': label, 'transcript': transcript, 'verdict': verdict,
              'own_lines': len(own), 'own_lines_per_10_min': round(len(own) / minutes * 10, 1),
              'first_own_line_after': round(own[0] - max([r['at'] for r in lines if r['who'] == 'Sam' and r['at'] < own[0]], default=0), 1) if own else None,
              'longest_nothing': round(max((b - a for a, b in zip(seen, [*seen[1:], minutes * 60])), default=0), 1),
              'reply_wait_median': round(statistics.median(w), 2) if (w := [r['wait'] for r in lines if 'wait' in r]) else None,
              'plans': sum(r['event'] == 'agency_plan_saved' and r.get('origin') == 'planner' for r in rows),
              'planning_seconds': [round(r['planning_seconds'], 1) for r in rows if r['event'] == 'agency_planning_finished'],
              'failures': [r['text'] for r in lines if r['who'] == 'note'],
              'cost_usd': round(sum(price(r) for r in usage), 3),
              'tokens': [{k: r.get(k) for k in ('model', 'input_tokens', 'cached_tokens', 'cache_write_tokens', 'output_tokens', 'served_tier')} for r in usage],
              'trace': str(path)}
    path.with_suffix('.json').write_text(json.dumps(result, indent=1))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--case', choices=CASES, action='append')
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--minutes', type=float, default=5.)
    parser.add_argument('--label', default='now')
    parser.add_argument('--reply-model')
    parser.add_argument('--planner-model')
    parser.add_argument('--reply-tier', choices=('default', 'fast'))
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1],
                        help='The project whose local/ holds the key and receives results (for a frozen copy of the code).')
    args = parser.parse_args()
    if not args.live:
        parser.error('--live is required; this probe makes paid model calls')
    root = args.project.resolve() / 'local'
    folder = root / 'validation' / 'visits'
    folder.mkdir(parents=True, exist_ok=True)
    key = Secrets.load(root).openai_api_key
    asker = Asker(key)
    for _ in range(args.runs):
        for name in args.case or CASES:
            r = run_case(name, folder, key, args.minutes, {'reply': args.reply_model, 'planner': args.planner_model, 'tier': args.reply_tier}, args.label, asker)
            print(f"\n=== {args.label} / {name}\n{r['transcript']}\n")
            print(json.dumps({k: r[k] for k in r if k not in ('transcript', 'tokens', 'trace', 'case', 'label')}, indent=1), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
