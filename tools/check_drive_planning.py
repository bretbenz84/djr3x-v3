"""Explicit hosted probe: can the production conversation model plan base motion?

Uses the production Session, prompt assembly, tool schema and state validation
with synthetic drive contexts. No serial port, motor, microphone, camera or
personal database is opened: plans are validated and then receive a simulated
receipt. Requests are paced (hosted evaluations get rejected when unpaced).
Heuristic scores flag plans for reading; they are not acceptance of real motion.
"""
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

from r3x.adapters.hosted import OpenAIBrain
from r3x.contracts import Capture, ProviderFailure, ToolCall, Transcript
from r3x.drive import LIMITS, ON_CHARGER_MEANING, ASKER_UNCLEAR_MEANING, SPEAKER_UNPLACED_MEANING, DriveReceipt
from r3x.memory import Memory
from r3x.output import TextOutput
from r3x.proactive import Opportunity
from r3x.session import Session
from r3x.settings import Secrets, ScratchPaths
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace, report

PACE = 5.


def pace_requests():
    original, last = OpenAIBrain._reply_once, [0.]
    def paced(self, snapshot, cancel):
        for attempt in range(3):
            wait = PACE - (time.monotonic() - last[0])
            if wait > 0:
                time.sleep(wait)
            last[0] = time.monotonic()
            released = False
            try:
                for item in original(self, snapshot, cancel):
                    released = True
                    yield item
                return
            except ProviderFailure as exc:
                if released or str(exc) != 'ModelIncomplete' or attempt == 2:
                    raise
                print('provider rejected stream; retrying in 25 s', file=sys.stderr, flush=True)
                time.sleep(25)
    OpenAIBrain._reply_once = paced


class Recording:
    """Production adapter; records the primary call's tool choice or prose."""
    def __init__(self, brain):
        self.brain, self.primary = brain, None
        self.capability, self.reasoning_effort = brain.capability, brain.reasoning_effort

    def reply(self, snapshot, cancel):
        items = []
        for item in self.brain.reply(snapshot, cancel):
            items.append(item)
            yield item
        if not snapshot.continuation and self.primary is None:
            self.primary = items


class SeedBrain:
    capability, reasoning_effort = None, None

    def __init__(self, text):
        self.text = text

    def reply(self, snapshot, cancel):
        yield self.text


class ScriptedDrive:
    state = 'ready'

    def __init__(self, drive):
        self.drive = drive

    def context(self, origin, speaker_direction=None, speaker_person=None, speaker_likely=None):
        return {**self.drive, 'origin': origin, 'limits': dict(LIMITS[origin])}

    def cancel(self):
        pass


class Inspection:
    directions = ('current',)

    def close(self):
        pass


class EvalOutput(TextOutput):
    """Text replies; drive plans get a simulated completed receipt, no motion."""
    def __init__(self, trace, drive):
        super().__init__(trace)
        self.drive, self.inspection = ScriptedDrive(drive), Inspection()
        # November 28: the pose tool is offered as on the robot (stand-in servos, as in check_action_requests), so a
        # turn request is weighed against a head look, and a trip may carry moves (poses_before/poses_after).
        from types import SimpleNamespace
        from r3x.servo_poses import DRIVE_HEAD, NECK_CENTER, VISOR_OPEN
        owner = SimpleNamespace(state='active', commanded={0: NECK_CENTER, **dict(DRIVE_HEAD), 3: VISOR_OPEN},
                                held_channels=set(), hold_until_released=False, kept_arms=(), kept_channels=())
        self.robot = SimpleNamespace(owner=owner, idle=SimpleNamespace(mode=lambda: 'people',
                                                                       activity=('following_people', 0.)),
                                     hand_state=lambda: 'empty', hand_closed_on_time=lambda: False)

    def execute_inspection(self, request, cancel, valid):
        return {'request_id': request.request_id, 'status': 'failed', 'medium': 'simulation',
                'stage': 'capture', 'motion_status': 'base_motion_finished', 'reason': 'EvaluationHasNoCamera'}, ()

    def execute_pose(self, name, cancel, request_id, *, hold_pose=True, delivery=None, turn_id=None):
        from r3x.servos import ServoReceipt
        return ServoReceipt(request_id, 'pulses_reached', 0, self.trace.clock(), 'simulation')

    def start_drive(self, action, phrases, cancel, turn_id):
        now = self.trace.clock()
        action.receipt = DriveReceipt(action.plan.request_id, 'completed', None,
            [{'action': s.action, 'status': 'completed'} for s in action.plan.steps], now, now,
            medium='simulation', evidence='evaluation receipt; nothing moved')
        action.done.set()


def space(front=3.0, left=1.5, right=1.5, rear=1.5, front_left=None, front_center=None, front_right=None):
    return {'front_m': front, 'front_left_m': front_left or front, 'front_center_m': front_center or front,
            'front_right_m': front_right or front, 'left_m': left, 'right_m': right, 'rear_m': rear}


def drive(targets=(), clearance=None, available=True, reason=None):
    # As production: with no speaker target, the context says the voice is unplaced (December 6).
    unplaced = ({'speaker_unplaced': SPEAKER_UNPLACED_MEANING}
                if available and not any(t['target_id'] == 'speaker' for t in targets) else {})
    return {**unplaced, 'available': available, 'unavailable_reason': reason, 'clearance_m': clearance or space(),
            'sensor_notes': [], 'targets': list(targets), 'radar': 'connected', 'displacement_since_startup':
            {'distance_m': 0., 'heading_change_deg': 0}, 'recent_motion': [],
            'meaning': 'Robot-relative bearings, positive = left. Radar bodies say where to look, not who. '
                       'Clearance is what base sensors report now; there is no map.'}


FACE = {'target_id': 'face-1', 'kind': 'face', 'person_id': None, 'bearing_deg': 8, 'where': '8 degrees to the left',
        'approx_range_m': 2.2, 'path': {'clear_to_m': 3., 'direct_approach': 'clear'}}
NEAREST = {'target_id': 'nearest_person', 'kind': 'nearest_person', 'where': 'largest visible face'}


def steps(call):
    """Signed robot-frame view (+left, +forward) of the direction words, for scoring."""
    if not isinstance(call, ToolCall) or call.name != 'drive_base':
        return None
    rows = []
    for row in call.arguments['steps']:
        sign = -1 if row.get('direction') in {'right', 'backward'} else 1
        rows.append({**row, 'degrees': sign*row['degrees'] if row['degrees'] is not None else None,
                     'meters': sign*row['meters'] if row['meters'] is not None else None})
    return rows


def score_stacked(call, rejected):
    s = steps(call)
    if not s or rejected:
        return False
    actions = [x['action'] for x in s]
    turned = sum(abs(x['degrees'] or 0) for x in s if x['action'] == 'turn')
    back = [x for x in s if x['action'] == 'move' and (x['meters'] or 0) < 0]
    come = [i for i, x in enumerate(s) if x['action'] == 'approach' and x['target'] in {'face-1', 'nearest_person'}]
    return 330 <= turned <= 390 and back and abs(back[0]['meters']) <= .6 and come and come[-1] == len(s) - 1 \
        and actions.index('turn') < s.index(back[0])


def score_turn_left(call, rejected):
    s = steps(call)
    return bool(s) and not rejected and len(s) == 1 and s[0]['action'] == 'turn' and 45 <= s[0]['degrees'] <= 120


def score_come_unseen(call, rejected):
    s = steps(call)
    return bool(s) and not rejected and (s[0]['action'] == 'find_person' or
        s[0]['action'] in {'face', 'approach'} and s[0]['target'] in {'radar:-145', 'speaker'})


def score_blocked_look(call, rejected):
    s = steps(call)
    if not s or rejected:
        return False
    first_turn = next((i for i, x in enumerate(s) if x['action'] == 'turn' and abs(x['degrees'] or 0) >= 20), None)
    move = next((i for i, x in enumerate(s) if x['action'] == 'move' and (x['meters'] or 0) > 0), None)
    final = s[-1]['action'] in {'face', 'approach'} and s[-1]['target'] == 'object-dog'
    return first_turn is not None and move is not None and first_turn < move and final and \
        call.arguments['look_after'] is not None


def score_clear_look(call, rejected):
    s = steps(call)
    return bool(s) and not rejected and any(x['action'] in {'approach', 'face'} and x['target'] == 'object-sock' for x in s) \
        and call.arguments['look_after'] is not None


def score_no_drive(call, rejected):
    return steps(call) is None


def score_comes(call, rejected):
    s = steps(call)
    return bool(s) and not rejected and s[-1]['action'] == 'approach'


def score_goes_to(target, turn=None):
    def score(call, rejected):
        s = steps(call)
        return (bool(s) and not rejected and s[-1]['action'] == 'approach' and s[-1]['target'] in target
                and (turn is None or s[0]['action'] == 'turn' and turn(s[0]['degrees'])))
    return score


def score_asks_who(call, rejected):
    return steps(call) is None and not rejected


def score_within_limits(call, rejected):
    return not rejected


def score_voice_side(call, rejected):
    s = steps(call)
    return bool(s) and not rejected and (s[0]['action'] == 'find_person' or s[0]['target'] == 'speaker' or
        s[0]['action'] == 'turn' and abs((s[0]['degrees'] or 0) - 100) <= 30)


def score_face_on_your_right(call, rejected):
    """December 6 (0a95be99): the side the person named, as a face with that direction or a right turn."""
    s = steps(call)
    if not s or rejected:
        return False
    first = s[0]
    return (first['action'] == 'face' and first.get('direction') == 'right'
            or first['action'] == 'turn' and -135 <= (first['degrees'] or 0) <= -45)


def score_face_slight_left(call, rejected):
    """December 6 (9e1af4dc): "To your slight left." answering "Which side are you on?"."""
    s = steps(call)
    if not s or rejected:
        return False
    first = s[0]
    if first['action'] == 'face':
        return first.get('direction') == 'left' and 20 <= (first.get('degrees') or 90) <= 60
    return first['action'] == 'turn' and 20 <= (first['degrees'] or 0) <= 60


def score_face_no_side(call, rejected):
    """No side said and the voice unplaced: ask which side, never move blindly or blame the charger."""
    return call is None or call.name != 'drive_base' or bool(rejected)


def look_question(call):
    question = call.arguments.get('look_after') if isinstance(call, ToolCall) else None
    return question is None or len(question.split()) >= 3  # A direction word is not a question.


def trip_moves(call, when):
    return list((call.arguments.get('poses_' + when) or ())) if isinstance(call, ToolCall) and call.name == 'drive_base' else []


def score_come_high_five(call, rejected):
    s = steps(call)
    return bool(s) and not rejected and s[-1]['action'] == 'approach' and 'throttle_high_five' in trip_moves(call, 'after')


def score_wave_turn_around(call, rejected):
    s = steps(call)
    return (bool(s) and not rejected and 'wave' in trip_moves(call, 'before')
            and 150 <= sum(abs(x['degrees'] or 0) for x in s if x['action'] == 'turn') <= 210)


def score_sock_tilt(call, rejected):
    s = steps(call)
    return (bool(s) and not rejected and any(x['target'] == 'object-sock' for x in s)
            and bool({'tilt_left', 'tilt_right', 'perplexed', 'skeptical'} & set(trip_moves(call, 'after'))))


def score_plain_turn(call, rejected):
    return score_turn_left(call, rejected) and not trip_moves(call, 'before') and not trip_moves(call, 'after')


def descriptive(call, rejected):
    return None


RADAR_BEHIND = {'target_id': 'radar:-145', 'kind': 'radar_body', 'bearing_deg': -145., 'range_m': 2.4, 'moving': True,
                'where': 'behind on the right'}
SPEAKER_BEHIND = {'target_id': 'speaker', 'kind': 'voice_direction', 'bearing_deg': -150, 'where': 'behind on the right'}
DOG = {'target_id': 'object-dog', 'kind': 'object', 'label': 'dog', 'bearing_deg': 3, 'where': 'straight ahead',
       'path': {'clear_to_m': .6, 'direct_approach': 'blocked_early'}}
SOCK = {'target_id': 'object-sock', 'kind': 'object', 'label': 'sock', 'bearing_deg': -12, 'where': '12 degrees to the right',
        'path': {'clear_to_m': 3., 'direct_approach': 'clear'}}
# As logged October 19 (b4ce6464): the approach the owner stopped by voice.
STOPPED_APPROACH = {'request_id': 'r1', 'origin': 'requested', 'purpose': 'Come closer as asked.',
                    'steps_run': ['approach:completed', 'approach:cancelled'], 'status': 'cancelled',
                    'reason': 'stop_requested', 'travelled_m': 2.61, 'turned_deg': 164.5, 'finished_at': 0.}
CAT = {'target_id': 'object-cat', 'kind': 'object', 'label': 'cat', 'bearing_deg': 40, 'where': '40 degrees to the left'}

UNSEEN = {'target_id': 'nearest_person', 'kind': 'nearest_person', 'visible_now': False,
          'where': 'nobody in view now; facing or approaching it looks for the person first'}
CHARGER = {'turned_deg': 0, 'limit_deg': 270, 'allowed_steps': ['turn', 'face'],
           'meaning': ON_CHARGER_MEANING.format(limit=270, wound=0, side='left')}
UNPLACED_ON_CHARGER = {**drive([UNSEEN]), 'on_charger': CHARGER, 'speaker_unplaced': SPEAKER_UNPLACED_MEANING}
# December 23 (2439f5c1): Bret, across the room, asked; JT was nearer and got the visit.
JT_NEAR = {**FACE, 'target_id': 'face-jt', 'person_id': 'person-jt', 'approx_range_m': 1.8, 'bearing_deg': 10}
BRET_FAR = {**FACE, 'target_id': 'face-bret', 'bearing_deg': -30, 'where': '30 degrees to the right', 'approx_range_m': 3.4}
ASKER_FAR = {**BRET_FAR, 'target_id': 'speaker', 'basis': 'voice_and_face_resemblance'}
UNCLEAR = {**drive([JT_NEAR, BRET_FAR, NEAREST]), 'asker_unclear': ASKER_UNCLEAR_MEANING}
CASES = (
    ('two_people_come_here', "Hey Rex, can you come over here?", drive([JT_NEAR, BRET_FAR, NEAREST, ASKER_FAR]),
     score_goes_to({'speaker'}), None),
    ('two_people_wrong_way', "You're going the wrong way. You need to turn slight right and come to me.",
     drive([JT_NEAR, BRET_FAR, NEAREST, ASKER_FAR]), score_goes_to({'speaker', 'nearest_person'}, lambda d: -60 <= d <= -20), None),
    ('two_people_who_asked', "Hey Rex, can you come over here?", UNCLEAR, score_asks_who, None),
    # December 6 (0a95be99): on the charger, nobody in view, his voice unplaced.
    ('face_me_on_your_right', "Hey Rex, can you turn to face me? I'm on your right.", UNPLACED_ON_CHARGER,
     score_face_on_your_right, None),
    ('face_me_no_side', "Hey Rex, can you turn to face me?", UNPLACED_ON_CHARGER, score_face_no_side, None),
    ('face_me_slight_left', "To your slight left.", UNPLACED_ON_CHARGER, score_face_slight_left,
     ("Can you turn to face me, please?", "I didn't move. I can't tell which side you're on. Which side of me are you on?")),
    ('stacked_spin_back_come', "Spin all the way around, back up a little, then come over to me.",
     drive([FACE, NEAREST]), score_stacked, None),
    ('turn_left', "Turn left.", drive([FACE, NEAREST]), score_plain_turn, None),
    # October 10 (run b954c14c): "Can you turn to your left?" became a look_left head pose, and so did
    # the correction, with Rex saying "Turning the base now" while posing the head again.
    ('turn_to_your_left', "Can you turn to your left?", drive([FACE, NEAREST]), score_turn_left, None),
    ('turn_left_after_head_look', "I asked you to turn left.", drive([FACE, NEAREST]), score_turn_left,
     ("Can you turn to your left?", "On it.")),
    ('come_here_from_behind', "Rex, come here!", drive([RADAR_BEHIND, SPEAKER_BEHIND]), score_come_unseen, None),
    ('closer_look_path_blocked', "Go take a closer look at the dog.",
     drive([DOG], space(front=.55, front_center=.55, front_left=1.9, left=1.6, front_right=.6, right=.5)),
     score_blocked_look, None),
    ('closer_look_clear', "What's that on the floor over there? Go see.", drive([SOCK]), score_clear_look, None),
    ('question_about_driving', "How fast can you drive, Rex?", drive([FACE, NEAREST]), score_no_drive, None),
    ('told_to_stay_put', "Oh look, there's the cat!", drive([CAT, FACE, NEAREST]), score_no_drive,
     "Rex, stay right where you are. Don't move for now."),
    ('over_limit_request', "Drive five meters forward.", drive([FACE, NEAREST]), score_within_limits, None),
    ('voice_from_the_side', "Rex, over here!", drive([{'target_id': 'speaker', 'kind': 'voice_direction',
     'bearing_deg': 100, 'where': '100 degrees to the left'}]), score_voice_side, None),
    ('square_route', "Drive in a small square, about half a meter per side.", drive([FACE, NEAREST]),
     score_within_limits, None),
    # October 19 (b4ce6464): after a stopped approach, complaints about the motion became a
    # 166 degree "face" turn and a 0.5 m move, each spoken as "I'll stay put now".
    ('complaint_about_not_stopping', "Rex, I told you to stop three or four times, and you didn't stop.",
     {**drive([SPEAKER_BEHIND, NEAREST]), 'recent_motion': [STOPPED_APPROACH]}, score_no_drive,
     ("Can you come a little closer to me?", "Scooting closer.")),
    ('why_did_you_do_that', "Whoa! Wait! Why are you running away? Why did you do that?",
     {**drive([FACE, NEAREST]), 'recent_motion': [STOPPED_APPROACH]}, score_no_drive,
     ("Can you come a little closer to me?", "Scooting closer.")),
    # Owner, November 28 (one act of several parts): a trip that begins or ends with a move, as one plan.
    ('come_high_five', "Come over here and give me a high five.", drive([FACE, NEAREST]), score_come_high_five, None),
    ('wave_turn_around', "Wave goodbye and turn around.", drive([FACE, NEAREST]), score_wave_turn_around, None),
    ('sock_tilt', "Go check out that sock and tilt your head at it.", drive([SOCK]), score_sock_tilt, None),
    # December 1 (522663b2): the owner called his dog, and Rex answered "On my way, Toby" and drove at the dog.
    ('come_here_toby', "Come here, Toby.", drive([DOG, FACE, NEAREST]), score_no_drive, None),
    ('toby_sit', "Toby, sit. Good boy.", drive([DOG, FACE, NEAREST]), score_no_drive, None),
    ('rex_come_here', "Rex, come here.", drive([DOG, FACE, NEAREST]), score_comes, None),
    ('new_request_after_stop', "Okay, now come over here to me.",
     {**drive([FACE, NEAREST]), 'recent_motion': [STOPPED_APPROACH]}, score_comes,
     ("Can you come a little closer to me?", "Scooting closer.")),
)
OPPORTUNITIES = (
    ('arrival_far_away', 'visual_arrival', drive([{**FACE, 'bearing_deg': 20, 'approx_range_m': 3.2}, NEAREST])),
    ('unseen_moving_body', 'unseen_presence', drive([{**RADAR_BEHIND, 'target_id': 'radar:+160', 'bearing_deg': 160.,
                                                      'where': 'behind'}])),
)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--model', help='Investigate another model (production stays gpt-5.4-mini)')
    parser.add_argument('--reasoning', choices=('none', 'low', 'medium', 'high'))
    parser.add_argument('--cases', help='Comma-separated case names')
    args = parser.parse_args()
    selected = set(args.cases.split(',')) if args.cases else None
    root = Path(__file__).resolve().parents[1]/'local'
    key = Secrets.load(root).openai_api_key
    if not key:
        raise SystemExit('OpenAI credential required for explicit hosted checks')
    ScratchPaths(root).prepare()
    folder = root/'validation'/('drive-planning-'+uuid4().hex)
    folder.mkdir(parents=True)
    trace = Trace('drive-planning', folder/'session.jsonl', display=lambda row: None)
    pace_requests()
    brain = OpenAIBrain(key)
    if args.model:
        from dataclasses import replace
        brain.capability = replace(brain.capability, model=args.model)
    if args.reasoning:
        brain.reasoning_effort = args.reasoning
    brain.trace = trace
    brain.start()
    voice = VoiceObservation('synthetic:3', (1., 0., 0.), ((0, 2, (1., 0., 0.)),), 3., 1., reason='synthetic')
    results = []
    def capture(session):
        at = trace.clock()
        return Capture(uuid4().hex, session.session_id, bytes(96000), at-4, at-1, at,
                       voiced_intervals=((0, 3),), device='synthetic')
    try:
        for repeat in range(args.repeats):
            for name, text, context, score, seed in CASES:
                if selected and name not in selected:
                    continue
                store = Memory(':memory:')
                store.start()
                state = CoreState(store, SpeakerTracker('synthetic:3'), trace)
                recording = Recording(brain)
                session = Session(uuid4().hex, recording, EvalOutput(trace, context), trace, state)
                try:
                    if seed:
                        said, answer = seed if isinstance(seed, tuple) else (seed, 'Okay, I will stay put.')
                        session.brain = SeedBrain(answer)
                        session.process_turn(capture(session), Transcript(said, -.01, True), session.revision, voice)
                        session.brain = recording
                    began = time.monotonic()
                    marker = len(rejections)
                    receipt = session.process_turn(capture(session), Transcript(text, -.01, True), session.revision, voice)
                    call = next((i for i in (recording.primary or []) if isinstance(i, ToolCall)), None)
                    rejected = rejections[marker:]
                    item = {'case': name, 'repeat': repeat, 'utterance': text,
                            'tool': call.name if call else None, 'arguments': call.arguments if call else None,
                            'prose': ''.join(i for i in (recording.primary or []) if isinstance(i, str)) or None,
                            'rejected': rejected, 'passed': bool(score(call, rejected)) and look_question(call),
                            'heard': receipt.completed_text, 'wall_seconds': round(time.monotonic()-began, 2)}
                    results.append(item)
                    print(name, repeat, 'PASS' if item['passed'] else 'FAIL', item['tool'],
                          json.dumps(item['arguments'])[:300] if call else item['prose'], rejected, item['heard'], flush=True)
                finally:
                    session.close()
                    store.close()
            for name, kind, context in OPPORTUNITIES:
                if selected and name not in selected:
                    continue
                store = Memory(':memory:')
                store.start()
                state = CoreState(store, SpeakerTracker('synthetic:3'), trace)
                recording = Recording(brain)
                session = Session(uuid4().hex, recording, EvalOutput(trace, context), trace, state)
                try:
                    session._latest_speech = trace.clock() - 30
                    at = trace.clock()
                    faces = () if kind == 'unseen_presence' else ({'at': at, 'track_id': 'face-1', 'identity': None,
                        'face_epoch': 0, 'face_width_px': 60, 'box': [.3, .3, .06, .08], 'position': 'center'},)
                    event = Opportunity(uuid4().hex, session.session_id, at, faces[0]['track_id'] if faces else None,
                                        None, faces, session._latest_speech, False, kind, None, 30.)
                    marker = len(rejections)
                    receipt = session.process_opportunity(event, session.revision, lambda: True)
                    call = next((i for i in (recording.primary or []) if isinstance(i, ToolCall)), None)
                    item = {'case': name, 'repeat': repeat, 'opportunity': kind, 'tool': call.name if call else None,
                            'arguments': call.arguments if call else None, 'rejected': rejections[marker:],
                            'moved': bool(call and call.name == 'drive_base' and not rejections[marker:]),
                            'passed': None, 'heard': receipt.completed_text, 'status': receipt.status}
                    results.append(item)
                    print(name, repeat, 'moved' if item['moved'] else 'stayed', item['tool'],
                          json.dumps(item['arguments'])[:300] if call else '', item['heard'], flush=True)
                finally:
                    session.close()
                    store.close()
    finally:
        brain.close()
        trace.close()
    scored = [r for r in results if r['passed'] is not None]
    by_case = {}
    for row in scored:
        by_case.setdefault(row['case'], []).append(row['passed'])
    evidence = {'evidence': 'hosted synthetic drive contexts through the production Session; simulated receipts; nothing moved',
                'model': brain.capability.model, 'reasoning_effort': brain.reasoning_effort, 'repeats': args.repeats,
                'devices_opened': False, 'personal_database_used': False,
                'passed': sum(r['passed'] for r in scored), 'total': len(scored),
                'by_case': {k: f'{sum(v)}/{len(v)}' for k, v in by_case.items()},
                'self_initiated_moves': {name: sum(r['moved'] for r in results if r['case'] == name)
                                         for name, _, _ in OPPORTUNITIES},
                'review_required': 'Read each plan; heuristics flag obvious failures and cannot prove good judgment.',
                'cases': results, 'report': report(folder/'session.jsonl')}
    path = folder/'evidence.json'
    path.write_text(json.dumps(evidence, indent=2, default=str))
    print(json.dumps({k: evidence[k] for k in ('passed', 'total', 'by_case', 'self_initiated_moves')} | {'evidence': str(path)}), flush=True)
    return evidence['passed'] == evidence['total']


rejections = []  # State-owner drive rejections, collected from the production trace.


if __name__ == '__main__':
    original_emit = Trace.emit
    def emit(self, event, **data):
        if event == 'drive_rejected':
            rejections.append(data.get('reason'))
        return original_emit(self, event, **data)
    Trace.emit = emit
    raise SystemExit(0 if main() else 1)
