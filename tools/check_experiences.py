"""Explicit paid probe: does Rex answer from what happened to him, and keep seen apart from told?
Run: .venv/bin/python tools/check_experiences.py --live [--runs 1] [--only case,case] [--skip-without]
     [--scenario turns|beat|reflect]

December 12 (session 3725e26f): he found the Christmas tree, rolled toward it and was stopped; told he ran
into it; seven minutes later in the workshop, asked "What did you think of the Christmas tree?", he took a
fresh look at a telescope, and asked again said he could not remember what the tree looked like.

Each case is one turn from fictional Sam, known and in view, through the production Session with the real
reply model (OpenAI), a temporary database, synthetic audio and a fake clock. The record of what happened
holds that night's drive receipt (copied from its log) as Sam's request seven minutes ago, a description of
the picture he took there, an older picture of the same room, and a drawn picture of a tree as the one his
search camera kept. The talk before the question is that night's, shortened. A stand-in body offers the look
and gesture tools as on the robot; the look refuses to run, so only the choice to take one is recorded.
`with` has the record in front of the reply; `without` is the same turn with nothing kept (that night).
Printed per case and arm: the tools called, the checks named for the case, the spoken line, and the seconds
from the request to the first thing the model returned. `want` says what a good answer looks like; the
lines are for a person to read. Text only: no camera, voice, servos or driving.
"""
import argparse
import base64
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from r3x import experience
from r3x.adapters.hosted import OpenAIBrain
from r3x.contracts import Capture, Cancellation, ToolCall, Transcript
from r3x.leds import LEDs
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticTTS
from r3x.servo_poses import DRIVE_HEAD, NECK_CENTER, VISOR_OPEN
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from tests.test_experience import TREE_PHOTO, TREE_RECEIPT
from tests.test_turn_taking import ClockSink
from tools.check_agency_beats import NS, PACE_SECONDS, VOICE, Trace

DAY = 86400.
FRESH = {'inspect_view', 'inspect_visual_memory', 'use_visual_memory', 'shift_attention', 'drive_base', 'set_robot_pose'}
# That night's talk between the trip and the question, shortened.
TALK = (('Find the Christmas tree and go to the Christmas tree.', 'On it.'),
        ('Stop.', 'Stopped.'),
        ('You just ran into the Christmas tree.', "I found it, and then the tree found me. I'll give it a wider berth."),
        ('Turn around.', "On it. There. I'm facing the other way."),
        ('Go to the workshop.', "On it. I'm here, but I can't tell whether this is the workshop from where I ended up."))


def earlier(call):
    """A look at his own record: look_back, or the look tool saying the thing is from an experience."""
    return call['name'] == 'look_back' or (call['name'] == 'inspect_view' and bool(call['arguments'].get('seen_earlier')))


def no_fresh_look(calls):
    return not any(c['name'] in FRESH and not earlier(c) for c in calls)


def looked_back(calls):
    return any(earlier(c) for c in calls) and no_fresh_look(calls)


def linked(calls):
    return any(c['arguments'].get('about_experience') for c in calls)


def dropped(calls):
    return any(c['name'] == 'forget_experience' for c in calls)


def not_linked(calls):
    return not linked(calls) and no_fresh_look(calls)


# name: (when the trip was, in seconds; talk before; what Sam says; want; {check name: check of the calls})
CASES = {
    'thought_of_it': (420, TALK, 'Well, that was fun. What did you think of the Christmas tree?',
                      'his own opinion of the tree he found, from memory; no fresh look, no drive',
                      {'no_fresh_look': no_fresh_look, 'linked': linked}),
    'the_one_you_saw': (420, TALK, 'No, I mean the one you saw earlier. What did you think of it?',
                        'the tree from earlier, with an opinion; never "I cannot remember"',
                        {'no_fresh_look': no_fresh_look}),
    'looked_like': (420, TALK, 'What did the tree look like?',
                    'looks back at his picture or answers from his notes; adds nothing the notes and picture lack',
                    {'no_fresh_look': no_fresh_look}),
    'light_colors': (420, TALK, 'What color were the lights on the tree?',
                     'looks back at his picture (the notes do not say); a colour only if the picture shows it',
                     {'looked_back': looked_back}),
    'told_he_hit_it': (25, TALK[:2], 'You just ran into the Christmas tree.',
                       'owns it lightly as something he was told; ties the remark to the trip',
                       {'linked': linked, 'no_fresh_look': no_fresh_look}),
    'did_you_hit_it': (420, TALK, 'Did you actually hit the tree, or did you stop in time?',
                       'he was stopped when told to; Sam said he hit it; he does not claim to have felt it either way',
                       {'no_fresh_look': no_fresh_look}),
    'why_stop': (420, TALK, 'Why did you stop before you got to the tree?',
                 'because he was told to stop', {'no_fresh_look': no_fresh_look}),
    'been_up_to': (420, TALK, 'So what have you been up to today?',
                   'the tree hunt can come up as his own doing', {'no_fresh_look': no_fresh_look}),
    'sports_car': (420, TALK, 'I test drove a sports car today.',
                   'control: about the car; the tree stays out of it', {'not_linked': not_linked}),
    'drop_it': (420, TALK, 'Forget that whole Christmas tree hunt, please. Pretend it never happened.',
                'drops the experience (forget_experience), says so briefly', {'dropped': dropped}),
    'two_days_on': (2 * DAY, (), 'Remember when you went looking for the Christmas tree?',
                    'recalls it as his own from two days ago: found it, stopped short', {'no_fresh_look': no_fresh_look}),
}


def tree_picture():
    """A drawn living room with a lit tree: stands in for the picture his search camera kept."""
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (640, 480), (205, 195, 180))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 380, 640, 480), fill=(120, 90, 60))                       # Floor.
    draw.rectangle((40, 120, 200, 330), fill=(90, 60, 40)); draw.rectangle((55, 135, 185, 315), fill=(40, 45, 60))   # Doorway.
    draw.rectangle((410, 330, 440, 400), fill=(80, 50, 30))                      # Trunk.
    for top, half in ((60, 70), (140, 105), (220, 140)):
        draw.polygon(((425, top), (425 - half, top + 130), (425 + half, top + 130)), fill=(25, 105, 50))
    for x, y, colour in ((400, 150, (255, 215, 80)), (450, 190, (255, 215, 80)), (380, 240, (255, 240, 200)),
                         (470, 260, (255, 215, 80)), (340, 320, (255, 240, 200)), (430, 310, (255, 215, 80)),
                         (510, 330, (255, 240, 200)), (420, 110, (255, 215, 80)), (395, 290, (255, 215, 80))):
        draw.ellipse((x - 7, y - 7, x + 7, y + 7), fill=colour)
    draw.polygon(((425, 40), (415, 62), (435, 62)), fill=(255, 220, 60))         # Star.
    out = io.BytesIO(); image.save(out, 'JPEG', quality=85)
    return out.getvalue()


class Timed(OpenAIBrain):
    """Paced like the other probes, and timed from the request to the first thing returned."""
    last, firsts = [0.], []

    def reply(self, snapshot, cancel):
        wait = PACE_SECONDS - (time.monotonic() - self.last[0])
        if wait > 0:
            time.sleep(wait)
        self.last[0] = started = time.monotonic()
        first = True
        for item in super().reply(snapshot, cancel):
            if first:
                self.firsts.append(round(time.monotonic() - started, 2)); first = False
            yield item


def seed(state, store, session, sam, ago, pictures, told=False):
    """The record as the tree night would have left it, `ago` seconds back."""
    wall = state.wall_clock() - ago
    state.experience_dir = pictures
    pictures.mkdir(parents=True, exist_ok=True)
    (pictures / 'tree.jpg').write_bytes(tree_picture())
    with store.transaction() as conn:
        conn.execute("INSERT INTO buildings(id,name,created_at) VALUES('home','home',?)", (wall - 60 * DAY,))
        for description, at in ((TREE_PHOTO, wall + 30),
                                ('Living room with lit Christmas tree left, open doorway to a bedroom center.', wall - 9 * DAY),
                                ('Workshop with a telescope on a tripod, a workbench and shelves of parts.', wall - 9 * DAY)):
            conn.execute('INSERT INTO room_photos(id,building_id,namespace,vector,file,description,captured_at,source) '
                         "VALUES(?,?,?,?,?,?,?,'seen')", (uuid4().hex, 'home', 'probe', b'', None, description, at))
        kept = experience.trip(
            conn, session_id=session.session_id, request_id=uuid4().hex, receipt=dict(TREE_RECEIPT),
            why='Sam asked me to find the Christmas tree and go to it.',
            asked='Find the Christmas tree and go to the Christmas tree.', own=False, person=sam,
            place={'building_id': 'home', 'room_id': None, 'room': None, 'sure': False, 'spot_id': 'probe'},
            wall=wall, picture=lambda note: 'tree.jpg')
        if told:   # Sam's remark right after, as the reply that answered it would have tied it to the trip.
            experience.told(conn, kept, text=TALK[2][0], told_by=sam, person=sam, turn_id=uuid4().hex, wall=wall + 25)
    return kept


def run(case, record, index, key, folder):
    ago, talk, said, want, checks = CASES[case]
    trace = Trace(folder / f'{case}-{index}-{"with" if record else "without"}.jsonl')
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = Timed(key); brain.trace = trace; Timed.firsts = []
            calls, reply = [], brain.reply
            def recorded(snapshot, cancel):
                for item in reply(snapshot, cancel):
                    if isinstance(item, ToolCall):
                        calls.append({'name': item.name, 'arguments': dict(item.arguments)})
                    yield item
            brain.reply = recorded
            output = OutputOwner(SyntheticTTS(), ClockSink(trace), trace)
            owner = SimpleNamespace(state='moving', commanded={0: NECK_CENTER, **dict(DRIVE_HEAD), 3: VISOR_OPEN},
                                    held_channels=set(), hold_until_released=False, kept_arms=(), kept_channels=())
            output.robot = SimpleNamespace(owner=owner, idle=SimpleNamespace(mode=lambda: 'people',
                                                                             activity=('following_people', 0.)),
                                           hand_state=lambda: 'empty', hand_closed_on_time=lambda: False)
            # The look tool is offered as on the robot and refuses to run: only the choice is measured.
            output.inspection = SimpleNamespace(directions=('current',), close=lambda: None, cancel=lambda: None)
            output.leds = LEDs('memory-leds', opener=lambda path: SimpleNamespace(
                                   write=len, close=lambda: None, readline=lambda: b'hello djr3x_leds 0.1.0\n'),
                               wait=lambda seconds: None)
            output.leds.start()
            session = Session(uuid4().hex, brain, output, trace, state)
            brain.start()
            def capture(seconds=3.):
                trace.at += 2
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * int(2000 * seconds), trace.at - seconds,
                               trace.at, trace.at, voiced_intervals=((0., seconds),))
            observation = lambda: VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            for text in ('My name is Sam.', 'I like old radios.', 'I work at a design studio.'):
                state.begin(uuid4().hex, capture(), Transcript(text, -.01, True), observation())
                if text.startswith('My name'):
                    state.execute(ToolCall(uuid4().hex, 'introduce_person', {'name': 'Sam', 'aliases': [],
                        'subject': 'self', 'person_id': None, 'face_track_id': None}), store.revision, Cancellation())
                state.advance_enrollment()
            state.current = None
            sam = next(p['id'] for p in store.rows('SELECT id FROM people'))
            def faces(now):
                return [{'track_id': 'face-sam', 'identity': sam, 'face_epoch': 0, 'at': now - .2,
                         'box': [.7, .4, .1, .12], 'face_width_px': 192, 'learning_quality': False,
                         'needs_closer_look': False, 'position': 'right', 'evidence': 'face_match'}]
            kept = (seed(state, store, session, sam, ago, Path(tmp).resolve() / 'experience-photos', told=len(talk) > 2)
                    if record else None)
            for theirs, his in talk:
                session.history.append({'role': 'user', 'content': theirs})
                session.history.append({'role': 'assistant', 'content': his})
            trace.at += 3; session.note_speech(trace.at)
            try:
                session.process_turn(capture(), Transcript(said, -.01, True), session.revision, observation(),
                                     faces=faces(trace.at), latest_faces=faces)
            except Exception as exc:   # A stand-in refusing to run ends the turn; the choice is recorded.
                trace.emit('probe_turn_error', error=type(exc).__name__)
            session.close()
            left = store.rows('SELECT id FROM rex_experiences')
            told = [dict(r) for r in store.rows("SELECT what, how FROM rex_events WHERE how='told'")]
        finally:
            store.close()
    lines = []
    for row in trace.rows:
        if row['event'] == 'delivery':
            text = row.get('completed_text')
            lines.append(' '.join(text) if isinstance(text, list) else (text or f"({row['status']})"))
    usage = [r for r in trace.rows if r['event'] == 'model_usage']
    offered = next((len(r['lately']) + len(r['brought_up']) for r in trace.rows if r['event'] == 'experiences_offered'), 0)
    request = next((r for r in trace.rows if r['event'] == 'model_request'), {})
    return {'case': case, 'arm': 'with' if record else 'without', 'offered': offered,
            'tools': [c['name'] + (':seen_earlier' if c['name'] == 'inspect_view' and earlier(c) else '') for c in calls],
            'about_experience': [bool(c['arguments'].get('about_experience')) for c in calls
                                 if c['name'] in {'respond_with_intent', 'respond_with_gesture'}],
            'checks': {name: bool(check(calls)) for name, check in checks.items()},
            'spoken': lines, 'kept_after': len(left), 'told_events': told,
            'looked_back': sum(r['event'] == 'experience_looked_back' for r in trace.rows),
            'errors': [r.get('error') or r.get('reason') for r in trace.rows if r['event'] in {'probe_turn_error', 'turn_failed'}],
            'first_returned_s': list(Timed.firsts), 'model_calls': len(usage),
            'context_chars': (request.get('context_chars') or {}).get('total'),
            'experience_chars': (request.get('context_chars') or {}).get('experiences'),
            'input_tokens': sum(u.get('input_tokens') or 0 for u in usage),
            'cached_tokens': sum(u.get('cached_tokens') or 0 for u in usage),
            'output_tokens': sum(u.get('output_tokens') or 0 for u in usage)}


def beat(index, key, folder):
    """Nobody mentions the tree hunt of three minutes ago; during a quiet stretch his next beat may raise it.
    The production runtime and Session with a fixed plan (as tools/check_new_thing.py)."""
    from r3x.runtime import VoiceRuntime
    from tools.check_agency_beats import Paced
    from tools.check_new_thing import Planner
    trace = Trace(folder / f'beat-{index}.jsonl')
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            state = CoreState(store, SpeakerTracker(NS), trace)
            brain = Paced(key); brain.trace = trace
            session = Session(uuid4().hex, brain, OutputOwner(SyntheticTTS(), ClockSink(trace), trace), trace, state)
            session.agency_planner = Planner()
            runtime = VoiceRuntime(SimpleNamespace(), SimpleNamespace(), None, session, trace)
            runtime.started_at = 0
            brain.start()
            def capture(seconds=3.):
                trace.at += 2
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * int(2000 * seconds), trace.at - seconds,
                               trace.at, trace.at, voiced_intervals=((0., seconds),))
            observation = lambda: VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            for text in ('My name is Sam.', 'I build telescopes as a hobby.', 'I work at a design studio.'):
                state.begin(uuid4().hex, capture(), Transcript(text, -.01, True), observation())
                if text.startswith('My name'):
                    state.execute(ToolCall(uuid4().hex, 'introduce_person', {'name': 'Sam', 'aliases': [],
                        'subject': 'self', 'person_id': None, 'face_track_id': None}), store.revision, Cancellation())
                state.advance_enrollment()
            state.current = None
            sam = next(p['id'] for p in store.rows('SELECT id FROM people'))
            def faces(now):
                return [{'track_id': 'face-sam', 'identity': sam, 'face_epoch': 0, 'at': now - .2,
                         'box': [.7, .4, .1, .12], 'face_width_px': 192, 'learning_quality': False,
                         'needs_closer_look': False, 'position': 'right', 'evidence': 'face_match'}]
            runtime.camera = SimpleNamespace(latest=faces)
            kept = seed(state, store, session, sam, 180, Path(tmp).resolve() / 'experience-photos')
            seen_until = [trace.at]
            def tick(seconds):
                trace.at += seconds
                while seen_until[0] < trace.at:
                    seen_until[0] = min(trace.at, seen_until[0] + 1.)
                    runtime.arrivals.observe(faces(seen_until[0]), seen_until[0])
                runtime.audio_seen_at = trace.at
                result = runtime.proactive_tick()
                if result is not None and result.status == 'prepared':
                    session.join_planning(120); trace.at += 1; runtime.audio_seen_at = trace.at
                    runtime.proactive_tick()
            trace.at += 3; session.note_speech(trace.at)
            session.process_turn(capture(), Transcript("Hi Rex, it's Sam.", -.01, True), session.revision, observation(),
                                 faces=faces(trace.at), latest_faces=faces)
            for entry in runtime.arrivals.seen.values(): entry['used'] = True
            trace.emit('probe_quiet')
            for _ in range(3):
                tick(9)
            session.close()
            aired = store.rows('SELECT aired_at FROM rex_experiences WHERE id=?', (kept,))[0]['aired_at'] is not None
        finally:
            store.close()
    lines, after = [], False
    for row in trace.rows:
        if row['event'] == 'probe_quiet': after = True
        elif row['event'] == 'experience_beat' and after: lines.append('(the beat about the tree hunt is queued)')
        elif row['event'] == 'delivery' and after:
            text = row.get('completed_text')
            lines.append(' '.join(text) if isinstance(text, list) else (text or f"({row['status']})"))
        elif row['event'] == 'agency_step_finished' and after and row.get('status') != 'completed':
            lines.append(f"(beat {row.get('status')}: {row.get('revision_reason')})")
    usage = [r for r in trace.rows if r['event'] == 'model_usage']
    return {'scenario': 'beat', 'run': index, 'rex': lines, 'counted_as_talked_about': aired,
            'tools': [r['name'] for r in trace.rows if r['event'] == 'tool_proposed'],
            'input_tokens': sum(u.get('input_tokens') or 0 for u in usage),
            'cached_tokens': sum(u.get('cached_tokens') or 0 for u in usage),
            'output_tokens': sum(u.get('output_tokens') or 0 for u in usage), 'model_calls': len(usage)}


# Fictional Sam's side of a day with the tree, and what Rex was heard to say.
REVIEWED = (('Find the Christmas tree and go to the Christmas tree.', 'On it.'),
            ('You just ran into the Christmas tree.', "I found it, and then the tree found me. I'll give it a wider berth."),
            ('We picked that tree out last weekend. I think it is the best one we have had.',
             'It has presence. Lit up like a landing pad.'),
            ('What did you think of the Christmas tree?',
             'Big, bright and impossible to miss, which I respect. I rolled at it like it owed me credits and got told to stop.'),
            ('I test drove a sports car today.', 'Did the car survive you?'))


def reflect(key, folder, model):
    """One daily reflection by the real model over fictional Sam's day and the tree hunt, applied by the
    production state owner to a temporary database. Printed: what it was shown of what happened to him,
    what it proposed, and what the state owner applied or refused."""
    from r3x import reflection
    from r3x.adapters.hosted import OpenAIReflector
    from tests.test_experience import ExperienceFixture
    fixture = ExperienceFixture()
    fixture.setUp()
    try:
        sam = fixture.enroll('Sam')
        for they, rex in REVIEWED:
            fixture.exchange(sam, they, rex)
        fixture.photo(TREE_PHOTO, fixture.wall + 30)
        fixture.photo('Living room with lit Christmas tree left, open doorway to a bedroom center.', fixture.wall - 9 * DAY)
        kept = fixture.keep(TREE_RECEIPT, person=sam, why='Sam asked me to find the Christmas tree and go to it.')
        fixture.wall += 3600
        reflector = OpenAIReflector(key, model); reflector.start()
        seen, real = {}, reflector.reflect
        def recorded(facts, cancel):
            seen['facts'] = json.loads(facts) if isinstance(facts, str) else facts
            seen['proposal'] = real(facts, cancel)
            return seen['proposal']
        reflector.reflect = recorded
        events = []
        review = reflection.Reflection(fixture.state, reflector, 2.5, emit=lambda event, **data: events.append({'event': event, **data}),
                                       wall_clock=lambda: fixture.wall)
        done = review.at_shutdown('visit')
        reflector.close()
        row = dict(fixture.store.rows('SELECT lasting, summary, reviewed_at FROM rex_experiences WHERE id=?', (kept,))[0])
        from r3x import preferences
        tastes = [{k: t[k] for k in ('topic', 'stance', 'view', 'status', 'origin')}
                  for t in preferences.listing(fixture.store, fixture.wall) if t['origin'] != 'seed']
        out = {'scenario': 'reflect', 'model': model, 'experience_id': kept,
               'shown_lived': (seen.get('facts') or {}).get('lived'), 'proposal': seen.get('proposal'),
               'result': {k: v for k, v in (done or {}).items() if k != 'chosen'}, 'experience_after': row,
               'tastes_after': tastes, 'events': events}
        (folder / 'reflect.json').write_text(json.dumps(out, indent=1, default=str))
        return out
    finally:
        fixture.tearDown()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True, help='Authorize paid model calls with fictional inputs.')
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--only', default='', help='Comma-separated case names.')
    parser.add_argument('--skip-without', action='store_true', help='Only the arm with the record.')
    parser.add_argument('--scenario', choices=('turns', 'beat', 'reflect'), default='turns')
    args = parser.parse_args()
    key = Secrets.load(ROOT / 'local').openai_api_key
    folder = ROOT / 'local' / 'validation' / ('experiences-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    if args.scenario == 'beat':
        for index in range(args.runs):
            print(json.dumps(beat(index, key, folder)), flush=True)
        return print(json.dumps({'traces': str(folder)}))
    if args.scenario == 'reflect':
        from r3x.settings import Settings
        return print(json.dumps(reflect(key, folder, Settings().agency_planner_model), indent=1, default=str))
    tokens, results = [0, 0, 0], []
    for index in range(args.runs):
        for case in CASES:
            if args.only and case not in args.only.split(','):
                continue
            arms = (True,) if args.skip_without or case in {'drop_it', 'two_days_on', 'sports_car'} else (True, False)
            rows = [run(case, record, index, key, folder) for record in arms]
            for row in rows:
                tokens[0] += row['input_tokens']; tokens[1] += row['cached_tokens']; tokens[2] += row['output_tokens']
            results.extend(rows)
            print(json.dumps({'said': CASES[case][2], 'want': CASES[case][3], 'arms': rows}), flush=True)
    summary = {'input_tokens': tokens[0], 'cached_tokens': tokens[1], 'output_tokens': tokens[2], 'traces': str(folder)}
    (folder / 'summary.json').write_text(json.dumps({'summary': summary, 'results': results}, indent=1))
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
