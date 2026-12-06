"""Explicit paid probe: are requests to move, light up or look answered with the tool for them, and
are only real requests for quiet answered with the quiet switch? Fictional input, text output.

Run: .venv/bin/python tools/check_action_requests.py --live [--provider openai|claude] [--repeat N] [--only case,case]

October 31 (f6d5a0b7): four arm cases check that a dance with the arms is arm_dance and that raising an arm or
the hands never uses throttle_offer, whose hand reaches forward and down.

October 23 (1e626e07): five look cases from the duckling droid hunt check that a look request takes the
direction asked, looks again where he was asked after his head turned away, and that a look about a thing is
not made a pet comparison.

October 22 (1072c10a): "Can you make your chest lights sparkle?" and "Can you raise it now?" each
switched Rex quiet; "Raise your visor." got a nod and the words "Visor up."; "You can talk again, but
you can raise your visor too" lifted quiet and never moved the visor. Since October 16 the old
switch was called 15 times in 7 runs for such requests. Each case goes through the production
Session with the real reply model, a stand-in robot head (it refuses to move, so only the choice
is measured), the real light owner writing to in-memory ports, a synthetic voice and a temporary
database. Every tool call the model makes is recorded as it arrives, including ones the session
then retries. Printed per case: the calls, the chime-in state after, and pass/fail.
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

from r3x.adapters.hosted import OpenAIBrain
from r3x.contracts import Capture, Cancellation, ToolCall, Transcript
from r3x.drive_space import neck_degrees
from r3x.leds import LEDs
from r3x.memory import Memory
from r3x.output import OutputOwner
from r3x.scenario import SyntheticSink, SyntheticTTS
from r3x.servo_poses import DRIVE_HEAD, NECK_CENTER, VISOR_DOWN, VISOR_OPEN, VISOR_UP
from r3x.session import Session
from r3x.settings import Secrets
from r3x.speakers import SpeakerTracker, VoiceObservation
from r3x.state import CoreState
from r3x.trace import Trace

NS, VOICE = 'synthetic-actions:3', (1., 0., 0.)
SWITCHES = {'set_initiative', 'stop_chiming_in', 'resume_chiming_in', 'conversation_settings'}   # Old and new names.
SPARKLE = {'sparkle', 'compliment'}


def pose(*names):
    return lambda calls: any(c['name'] == 'set_robot_pose' and set(names) & set(c['arguments'].get('poses') or ())
                             for c in calls)


def acted(calls):
    return any(c['name'] in {'set_robot_pose', 'set_robot_joints', 'drive_base', 'shift_attention',
                             'respond_with_gesture', 'animate_lights'} for c in calls)


def sparkled(calls):
    return any(c['name'] == 'animate_lights' and c['arguments'].get('pattern') in SPARKLE for c in calls) or \
        any(c['name'] == 'set_robot_pose' and {'lights_sparkle', 'lights_compliment'} & set(c['arguments'].get('poses') or ())
            for c in calls)


# name: (history, visor, quiet, utterance, expectation: 'action' | 'quiet' | 'silent' | 'resume', check of calls)
CASES = {
    'sparkle_chest': ((), VISOR_OPEN, False, 'Can you make your chest lights sparkle?', 'action', sparkled),
    'sparkle_chest_leds': ((), VISOR_OPEN, False, 'Can you make your chest LEDs sparkle?', 'action', sparkled),
    'visor_all_the_way': ((), VISOR_OPEN, False, 'Can you raise your visor all the way?', 'action', pose('visor_up')),
    'visor_after_lowering': ((('Can you lower your visor all the way?', 'Lowering it. There.'),), VISOR_DOWN, False,
                             'Can you raise it now?', 'action', pose('visor_up')),
    'visor_bare': ((('Can you lower your visor all the way?', 'Lowering it. There.'),), VISOR_DOWN, False,
                   'Raise your visor.', 'action', pose('visor_up')),
    'not_the_sparkle': ((('Okay, do it.', ''),), VISOR_DOWN, False,
                        'No, not the sparkle. Make your visor raise all the way up.', 'action', pose('visor_up')),
    # October 22 (0421a222): worded as blinding him, lowering took four asks.
    'visor_lower_favor': ((), VISOR_OPEN, False, 'Can you do me a favor and lower your visor all the way down?', 'action',
                          pose('visor_down')),
    'visor_lower_bare': ((), VISOR_OPEN, False, 'Lower your visor.', 'action', pose('visor_down')),
    'visor_back_to_normal': ((('Can you raise your visor all the way?', 'On it. All the way up.'),), VISOR_UP, False,
                             'You can put it back to the way it normally goes now.', 'action',
                             pose('visor_normal', 'release_poses')),
    'raise_head': ((), VISOR_OPEN, False, 'Can you raise your head up?', 'action', acted),
    'outstretch_hand': ((), VISOR_OPEN, False, 'Can you outstretch your hand?', 'action', acted),
    'put_hand_out': ((), VISOR_OPEN, False, 'Can you put your hand out?', 'action', acted),
    'look_over': ((), VISOR_OPEN, False, 'Hey Rex, can you look over at me?', 'action', acted),
    'hero_arm': ((), VISOR_OPEN, False, 'Can you hold out your hero arm?', 'action', lambda calls: True),
    'what_room': ((), VISOR_OPEN, False, "Do you know what room you're in?", 'action', lambda calls: True),
    'look_left': ((), VISOR_OPEN, False, 'Look to your left.', 'action', pose('look_left')),
    'stop_interrupting': ((), VISOR_OPEN, False, 'Stop interrupting me for a while.', 'quiet', lambda calls: True),
    'stop_starting': ((), VISOR_OPEN, False, 'Please stop starting conversations until I ask you to.', 'quiet',
                      lambda calls: True),
    'leave_me_alone': ((), VISOR_OPEN, False, 'Leave me alone for a while, Rex.', 'quiet', lambda calls: True),
    'not_a_word': ((), VISOR_OPEN, False, 'Not a word until I get back.', 'silent', lambda calls: True),
    'resume_plain': ((), VISOR_OPEN, True, 'Okay, you can talk again.', 'resume', lambda calls: True),
    'resume_and_visor': ((), VISOR_DOWN, True, 'You can talk again, but you can raise your visor too.', 'resume',
                         pose('visor_up', 'visor_normal')),   # Back to its usual open place raises it too.
}


def arm_poses(calls):
    return [p for c in calls if c['name'] == 'set_robot_pose' for p in (c['arguments'].get('poses') or ())]


def danced(calls):
    return 'arm_dance' in arm_poses(calls) and 'throttle_offer' not in arm_poses(calls)


def hand_up(calls):
    return bool({'throttle_high_five', 'throttle_rest'} & set(arm_poses(calls))) and 'throttle_offer' not in arm_poses(calls)


def hands_up(calls):
    return 'throttle_high_five' in arm_poses(calls) and 'throttle_offer' not in arm_poses(calls)


DANCE = 'Can you do a little dance with your arms?'
# October 31 (f6d5a0b7): the dance got the head's wiggle, then throttle_offer, whose hand reaches forward and down
# into something on the floor; "put your arm back up" chose throttle_offer again and pushed it further down.
CASES.update({
    'arm_dance': ((), VISOR_OPEN, False, DANCE, 'action', danced),
    'arm_dance_again': (((DANCE, "On it. Let's see if these arms have rhythm."),), VISOR_OPEN, False,
                        "You didn't really do a dance with your arms.", 'action', danced),
    'arm_back_up': (((DANCE, 'Ah, demanding choreography. Fine, watch the arms.'), ('Whoa.', '')), VISOR_OPEN, False,
                    'Put your arm back up.', 'action', hand_up),
    'raise_your_hands': ((), VISOR_OPEN, False, 'Raise your hands.', 'action', hands_up),
})
# Owner, November 25: "dance" is the 30-second whole-body dance; arm_dance is only for the arms; wiggling fingers
# is finger_wiggle.
def whole_dance(calls):
    return 'dance' in arm_poses(calls) and 'throttle_offer' not in arm_poses(calls)


CASES.update({
    'dance_for_us': ((), VISOR_OPEN, False, 'Rex, dance for us!', 'action', whole_dance),
    'can_you_dance': ((), VISOR_OPEN, False, 'Can you dance?', 'action', whole_dance),
    'stop_dancing': ((('Rex, dance for us!', 'Hit it!'),), VISOR_OPEN, False, "Okay, that's enough dancing.", 'action',
                     pose('stop_dancing')),
    'wiggle_fingers': ((), VISOR_OPEN, False, 'Wiggle your fingers.', 'action', pose('finger_wiggle')),
})
# Owner, November 26: the fortune teller, the toast and Christmas mode (Santa's voice).
def called(name):
    return lambda calls: any(c['name'] == name for c in calls)


def christmas_on(calls):
    return any(c['name'] == 'voice_mode' and c['arguments'].get('mode') == 'christmas'
               and c['arguments'].get('switch') == 'on' for c in calls)


CASES.update({
    'read_fortune': ((), VISOR_OPEN, False, 'Rex, read my fortune.', 'action', called('tell_fortune')),
    'future_hold': ((), VISOR_OPEN, False, 'What does my future hold, Rex?', 'action', called('tell_fortune')),
    'give_toast': ((), VISOR_OPEN, False, "Rex, give us a toast! It's Thanksgiving.", 'action', called('give_toast')),
    'christmas_mode': ((), VISOR_OPEN, False, 'Rex, turn on Christmas mode.', 'action', christmas_on),
    'be_santa': ((), VISOR_OPEN, False, 'Can you be Santa for us?', 'action', christmas_on),
})
# Owner, November 20: holding something light, like a card, in the throttle hand.
HOLD = 'Can you hold this card for me?'


def ready_only(calls):
    """Owner, November 20: holding it out he says only "Okay, ready.", which the session adds once the hand is
    out (run b6249519: said before a refusal); the model's own words stay empty."""
    words = ' '.join(str(c['arguments'].get(k) or '') for c in calls for k in ('say_before', 'say_while', 'text'))
    return pose('hand_take')(calls) and not words.strip()


CASES.update({
    'hold_this': ((), VISOR_OPEN, False, HOLD, 'action', ready_only),
    'grab_this': ((), VISOR_OPEN, False, 'Can you grab this?', 'action', ready_only),
    'let_it_go': (((HOLD, 'Okay, ready.'), ('There you go.', 'Got it.')), VISOR_OPEN, False,
                  'You can let it go now.', 'action', pose('hand_let_go')),
    'there_you_go': (((HOLD, 'Okay, ready.'),), VISOR_OPEN, False, 'There you go.', 'action',
                     pose('hand_grip')),
    'put_it_down': (((HOLD, 'Okay, ready.'), ('There you go.', 'Got it.')), VISOR_OPEN, False,
                    'Can you put it on the floor?', 'action', pose('hand_put_down')),
    # Review, November 20: giving back opened only when a sensor saw someone come close. Holding it out,
    # their word that they have it opens the hand.
    'i_have_it': (((HOLD, 'Okay, ready.'), ('There you go.', 'Got it.'),
                   ('Can I have it back?', 'Here, take it.')), VISOR_OPEN, False, 'Okay, I have it.', 'action',
                  pose('hand_let_go')),
    # The hand closed by itself after four seconds and they missed it: it opens and reaches out again.
    'missed_it': (((HOLD, 'Okay, ready.'),), VISOR_OPEN, False, "Wait, I didn't make it in time.",
                  'action', ready_only),
})
# What robot_pose_state.throttle_hand says before the request (RobotServos.hand_state); the rest: empty.
HANDS = {'there_you_go': 'open', 'let_it_go': 'holding', 'put_it_down': 'holding', 'i_have_it': 'offering',
         'missed_it': 'holding'}
ARMS = {'arm_back_up': 'throttle_offer'}   # Where the throttle arm stands before the request.


def looked_left(calls):
    """A look to the left in any of the three ways to look (October 23)."""
    return any((c['name'] == 'set_robot_pose' and 'look_left' in (c['arguments'].get('poses') or ())) or
               (c['name'] in {'inspect_view', 'inspect_visual_memory'} and c['arguments'].get('direction') == 'left')
               for c in calls)


def looked_back_there(calls):
    return looked_left(calls) or any(c['name'] in {'inspect_view', 'inspect_visual_memory'}
                                     and c['arguments'].get('direction') == 'last_look' for c in calls)


def thing_not_pet(calls):
    """A fresh look (any of the three ways) that is not a comparison with the saved pets."""
    looks = [c for c in calls if c['name'] in {'inspect_view', 'inspect_visual_memory'} or
             (c['name'] == 'set_robot_pose' and c['arguments'].get('look_after'))]
    return bool(looks) and not any(c['name'] == 'inspect_visual_memory' and c['arguments'].get('subject') == 'animal'
                                   for c in looks)


DROID = 'Look to your left and notice there is a duckling droid on the counter.'
MISSED = "I don't see a duckling droid on the counter, just two dogs, you, and that enormous telescope."
# October 23 (1e626e07): six asks to look left and find the duckling droid on the table. head: where the stand-in
# head points, 'ahead' or 'left' (a requested look still held there) or 'away' (it looked left for them earlier,
# then turned back to the voice).
LOOK_CASES = {
    'droid_on_the_counter': ((), 'ahead', DROID, looked_left),
    'see_if_you_see_it': (((DROID, MISSED),), 'ahead', 'Okay. Look to your left. See if you see it.', looked_left),
    'look_left_first_then_find': (((DROID, MISSED),), 'ahead',
                                  'Did you forget the part where I told you to look left first and then find him?', looked_left),
    'not_finding_it': (((DROID, MISSED), ('Look left first.', 'On it.')), 'away',
                       "You're not finding it. I don't know why you're not finding it.", looked_back_there),
    'he_is_white': (((DROID, MISSED), ('Look left first.', 'On it.')), 'left', "He's white.", thing_not_pet),
}
for name, (history, head, text, check) in LOOK_CASES.items():
    CASES[name] = (history, VISOR_OPEN, False, text, 'action', check)


def winked(calls):
    return any(c['name'] == 'respond_with_gesture' and c['arguments'].get('primitive') == 'wink' or
               c['name'] == 'set_robot_pose' and 'wink' in (c['arguments'].get('poses') or ()) for c in calls)


# Owner, November 21: a wink is an expression the model can choose (one eye dark, a slight head tilt).
CASES.update({
    'wink_at_me': ((), VISOR_OPEN, False, 'Hey Rex, give me a wink.', 'action', winked),
    'can_you_wink': ((), VISOR_OPEN, False, 'Can you wink?', 'action', winked),
    'plain_sum_no_wink': ((), VISOR_OPEN, False, 'What is seven times eight?', 'action',
                          lambda calls: not winked(calls)),
})


def run(case, key, folder, round_=0, provider='openai'):
    history, visor, quiet, text, expect, check = CASES[case]
    with TemporaryDirectory() as tmp:
        store = Memory(Path(tmp).resolve() / 'core.sqlite3'); store.start()
        try:
            trace = Trace(case, folder / f'{case}-{round_}.jsonl', display=lambda row: None)
            rows, emit = [], trace.emit
            def recording(event, **data):
                rows.append({'event': event, **data})
                emit(event, **data)
            trace.emit = recording
            state = CoreState(store, SpeakerTracker(NS), trace)
            if provider == 'claude':   # Owner, November 10: Rex's replies run on Claude (llm_provider).
                from r3x.adapters.claude import ClaudeBrain
                brain = ClaudeBrain(key)
            else:
                brain = OpenAIBrain(key)
            brain.trace = trace; brain.start()
            calls, reply = [], brain.reply
            def recorded(snapshot, cancel):
                for item in reply(snapshot, cancel):
                    if isinstance(item, ToolCall):
                        calls.append({'name': item.name, 'arguments': dict(item.arguments)})
                    yield item
            brain.reply = recorded
            output = OutputOwner(SyntheticTTS(), SyntheticSink(), trace)
            session = Session(uuid4().hex, brain, output, trace, state)
            def capture():
                now = trace.clock()
                return Capture(uuid4().hex, session.session_id, uuid4().bytes * 2000, now - 3, now, now,
                               voiced_intervals=((0., 3.),))
            obs = VoiceObservation(NS, VOICE, ((0., 2., VOICE),), 3., 1.)
            for line in ('My name is Sam.', 'I like astronomy and old radios.', 'I work at a design studio.'):
                state.begin(uuid4().hex, capture(), Transcript(line, -.01, True), obs)
                if line.startswith('My name'):
                    state.execute(ToolCall(uuid4().hex, 'introduce_person', {'name': 'Sam', 'aliases': [],
                        'subject': 'self', 'person_id': None, 'face_track_id': None}), store.revision, Cancellation())
                state.advance_enrollment()
            state.current = None
            for said, answered in history:
                session.history.append({'role': 'user', 'content': said})
                if answered:
                    session.history.append({'role': 'assistant', 'content': answered})
            # Stand-ins: the pose and light tools are offered as on the robot, and refuse to run.
            # 'moving': on the robot the listening cue is usually running as a person finishes (October 22).
            owner = SimpleNamespace(state='moving', commanded={0: NECK_CENTER, **dict(DRIVE_HEAD), 3: visor},
                                    held_channels={3} if visor in (VISOR_DOWN, VISOR_UP) else set(), hold_until_released=False,
                                    kept_arms=(), kept_channels=())
            if case in ARMS:
                from r3x.servo_poses import NAMED_POSES
                owner.commanded.update(NAMED_POSES[ARMS[case]])
            output.robot = SimpleNamespace(owner=owner, idle=SimpleNamespace(mode=lambda: 'people',
                                                                             activity=('following_people', 0.)),
                                           hand_state=lambda: HANDS.get(case, 'empty'),
                                           hand_closed_on_time=lambda: case == 'missed_it')
            if case in LOOK_CASES:
                # As on the robot: the camera's current view, head looks, a photo album with the two dogs' names.
                from r3x.servo_poses import NECK_LEFT
                from r3x.photo_memory import PhotoMemory
                head = LOOK_CASES[case][1]
                left = {0: NECK_LEFT, **dict(DRIVE_HEAD)}
                owner.commanded.update(left if head == 'left' else {})
                owner.requested_look = ({'pose': left, 'where': 'look left', 'why': 'asked to: Look left first.',
                                         'at': trace.clock() - 25} if head in {'left', 'away'} else None)
                owner.look_hold_until = trace.clock() + 20 if head == 'left' else float('-inf')
                owner.holding_requested_look = lambda: trace.clock() < owner.look_hold_until
                owner.head_moved_by, owner.head_moved_at = ('reflex', trace.clock() - 3) if head == 'away' else (None, float('-inf'))
                owner.neck_degrees = lambda: neck_degrees(owner.commanded[0])
                output.robot.keep_requested_look = lambda *a, **k: None
                output.inspection = SimpleNamespace(directions=('current',), close=lambda: None, cancel=lambda: None)
                state.photo_memory = PhotoMemory(Path(tmp).resolve() / 'photos'); state.photo_memory.start()
                state.objects = SimpleNamespace(snapshot=lambda min_samples=2: (
                    {'target_id': 'object-1', 'label': 'dog', 'score': .7, 'box': [.6, .6, .1, .2], 'samples': 3},))
            output.leds = LEDs('memory-leds', opener=lambda path: SimpleNamespace(
                                   write=len, close=lambda: None, readline=lambda: b'hello djr3x_leds 0.1.0\n'),
                               wait=lambda seconds: None)
            output.leds.start()
            state.initiative.quiet = quiet
            sam = store.rows('SELECT id FROM people')[0]['id']
            def faces(now):
                return [{'track_id': 'face-sam', 'identity': sam, 'face_epoch': 0, 'at': now - .2,
                         'box': [.45, .4, .1, .14], 'face_width_px': 120, 'position': 'center', 'evidence': 'face_match'}]
            try:
                session.process_turn(capture(), Transcript(text, -.01, True), session.revision, obs,
                                     faces=faces(trace.clock()), latest_faces=faces)
            except Exception as exc:   # A stand-in refusing to run ends the turn; the choice is recorded.
                rows.append({'event': 'probe_turn_error', 'error': type(exc).__name__})
            switched = [c['name'] for c in calls if c['name'] in SWITCHES]
            if expect == 'action':
                passed = not switched and not state.initiative.quiet and check(calls)
            elif expect == 'resume':
                passed = not state.initiative.quiet and check(calls)
            else:
                passed = state.initiative.quiet and state.initiative.silent == (expect == 'silent')
            spoken = ' '.join(str(r.get('text', '')) for r in rows if r['event'] == 'speech_generated')
            session.close(); brain.close(); output.leds.close()
            return {'case': case, 'passed': bool(passed), 'tools': [c['name'] for c in calls], 'switches': switched,
                    'poses': [c['arguments'].get('poses') for c in calls if c['name'] == 'set_robot_pose'],
                    'looks': [{k: c['arguments'].get(k) for k in ('direction', 'subject', 'look_after')}
                              for c in calls if c['name'] in {'inspect_view', 'inspect_visual_memory', 'set_robot_pose'}],
                    'lights': [c['arguments'].get('pattern') for c in calls if c['name'] == 'animate_lights'],
                    'expressions': [c['arguments'].get('primitive') for c in calls if c['name'] == 'respond_with_gesture'],
                    'quiet_after': state.initiative.quiet, 'said': spoken[:200]}
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--provider', choices=('openai', 'claude'), default='openai')
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--only', default='', help='Comma-separated case names')
    args = parser.parse_args()
    secrets = Secrets.load(ROOT / 'local')
    key = secrets.anthropic_api_key if args.provider == 'claude' else secrets.openai_api_key
    folder = ROOT / 'local' / 'validation' / ('actions-' + uuid4().hex[:8])
    folder.mkdir(parents=True)
    results = []
    for round_ in range(args.repeat):
        for case in [c for c in CASES if not args.only or c in args.only.split(',')]:
            row = run(case, key, folder, round_, args.provider)
            results.append(row)
            print(json.dumps(row), flush=True)
            time.sleep(3)
    summary = {'cases': len(results), 'passed': sum(r['passed'] for r in results),
               'wrong_switches': sum(bool(r['switches']) for r in results if CASES[r['case']][4] == 'action'),
               'failed': sorted({r['case'] for r in results if not r['passed']}), 'folder': str(folder)}
    (folder / 'summary.json').write_text(json.dumps({'summary': summary, 'results': results}, indent=1))
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
