"""One sequential conversational owner shared by live input and scenarios."""
from queue import Full, Queue
import json
import re
import threading
import time
from uuid import uuid4

from . import acquaintance, twenty
from .contracts import ASR, Brain, Cancellation, Cancelled, Capture, ProviderFailure, Snapshot, Transcript, ToolCall, ToolText
from .field_guide import GUIDE
from .addressee import CONVERSATIONAL, guarded
RECENT_LOOK_SECONDS = 120.   # An own camera look (inspect beat) waits this long after the last look.
# The one beat that follows his visor closing (owner, October 22). The step that runs it checks the
# visor is still shut.
DARK_BEAT = ('Your visor just shut over your eyes and you see nothing. Say one short, light line about your own '
             'sudden dark ("Oh wow, it\'s dark in here."), about you, never about blind people or blindness.')
# Owner, December 3 (run 86614190): a Christmas tree put up that day, seen and named, got no reaction until he
# was coaxed. When the room evidence owner finds a big thing his earlier photos of the view do not show
# (places.change_to_mention), bringing it up is his next beat; said first by anyone, the beat is let go.
NEW_THING_BEAT = ('You just noticed something in front of you that was not in this room the last times you saw it: '
                  '{things}. In a home you know, that is an event. Bring it up now, unprompted: let it stop you, say '
                  'what strikes you about it and be openly curious how it got here; a tease can follow, never lead. '
                  'One or two short sentences. Skip it only if the conversation has already reacted to it.')
# Owner, December 4: "oh hey where did your telescope go?", and of the tree in January "guess the tree got too
# dry and Christmas is over". A big thing every earlier photo of the view shows and this look does not.
GONE_THING_BEAT = ('The usual view is missing something your earlier photos showed: {things}. '
                   'That absence matters even if the object itself is familiar. Give it priority over incidental clutter. '
                   'Notice the gap out loud now, unprompted: ask where it went, or say your own guess at what became '
                   'of it when the date or what you know of these people explains it. Curious and a little put out, '
                   'never alarmed. One or two short sentences. Skip it only if the conversation has already covered it.')


# Owner, December 4: "Could he notice that a room is dark and offer to turn the light on in that room?" An offer
# only (dark_room.py); the lights themselves change on the person's answer, through house_devices on their turn.
DARK_ROOM_BEAT = ('It is dark in the {room}, where you are, and {lights}, which you can switch, {reads} off. Offer '
                  'now, unprompted, to turn {it} on: one short question of your own, naming the light. Your own eyes '
                  'are a fair reason: you see badly in the dark. You cannot switch anything on this turn and must '
                  'not say you did; if they say yes, their answer is them asking and you switch it then.')


def dark_room_beat(offer):
    lights = offer['lights']
    return DARK_ROOM_BEAT.format(room=offer['room'], lights=' and '.join(lights), reads='read' if len(lights) > 1 else 'reads',
                                 it='them' if len(lights) > 1 else 'it')


# Owner, December 12 (docs/OWN_THREAD_PROPOSAL.md, step 4 widened, stage 5): something happened to him this
# visit and nobody, he included, said a word about it. One beat of his own may raise it, once. The beat names
# only the entry: what happened reaches him through experiences, which keeps a private one with its audience.
LIVED_BEAT = ('Something happened to you a little while ago that nobody, you included, has said a word about: the '
              'experiences entry {experience_id}. If it is there and the moment still fits, say one thing of your own '
              'about it now, as something you went through and have a view on, keeping what you saw apart from what '
              'you were only told. If it is not shown, or people are busy with something else, stay silent.')


def lived_beat(row):
    """His next beat for an experience nobody has remarked on (state.experience_to_mention)."""
    return LIVED_BEAT.format(experience_id=row['id'])


def change_beat(news):
    """His next beat for what the room evidence owner just noticed (places.change_to_mention)."""
    return ' '.join(beat.format(things=', '.join(things)) for beat, things in
                    ((NEW_THING_BEAT, news['new']), (GONE_THING_BEAT, news['gone'])) if things)
from .speakers import VoiceObservation, VoicePreview, distinct_voice
from .history import TurnHistory
from .group_turns import GroupTurns
from .gaze import ReplyFocus
from .output import Delivery, OutputOwner, Phrases, put_phrase
from .servos import LOOK_HOLD_SECONDS

# Syntax-only emergency controls; the only way to cut off audible speech.
STOP_COMMANDS = frozenset({"stop","cancel","halt","whoa","freeze","shut up","stop talking","be quiet","quiet","hush",
                           "hold it","don't move","dont move","direct stop"})
# Strict fast path: the whole utterance is a stop phrase, optionally wrapped in a few
# exclamations or Rex's name and repeated ("Oh, stop!", "Stop, stop, stop!", "Whoa, Rex, stop").
# September 27: "Oh, stop!" missed the exact-match list while he drove toward an obstacle.
STOP_WRAPPERS = frozenset({"oh","hey","no","whoa","rex","okay","ok","please","now","wait",
                           # October 16 (3af18a12): "Rex, stop moving." was heard clearly mid-drive and
                           # missed the list, so it waited behind the drive like conversation.
                           "moving","driving","rolling","turning","going","there","right","it","that",
                           "immediately","robot"})


# Stop phrases that ask for silence rather than a halt. They also leave Rex quiet (no
# self-started talk or movement) until someone invites him to talk again; a plain "stop"
# only pauses his initiative for two minutes. Review October 3: with goals always running,
# "be quiet" bought two minutes before the next unprompted line.
QUIET_COMMANDS = frozenset({"shut up","stop talking","be quiet","quiet","hush"})
# Owner ruling, October 16 (3af18a12, about to hit the kitchen island): while he is driving, a
# warning that he is going to hit something stops him like "stop". Only while driving: in
# conversation it is ordinary speech. Syntax only, like the stop words.
COLLISION_WARNINGS = ("going to hit", "gonna hit", "about to hit")
STOPPED_LINE = "Stopped."   # Said when a spoken stop halts a drive (not for quiet phrases or shutdown).
# Owner, October 25: tell him when the credits have run out, with a saved line (it needs neither the
# reply model nor, once saved, the voice service). Said when someone speaks to him, at most this often.
CREDIT_LINES = {
    'OpenAICreditExhausted': "Bad news: my OpenAI credits have run out, so I can't think of a thing to say. "
                             "Top up the account and I'll be back.",
    'ClaudeCreditExhausted': "Bad news: my Claude credits have run out for the month, so I can't think of a thing "
                             "to say. Top up the account, or switch my replies back to OpenAI.",
    'ElevenLabsCreditExhausted': "Bad news: my ElevenLabs voice credits have run out. Top up the account "
                                 "and I'll be back in full voice.",
    # Owner, November 10: Claude's monthly credit is used first, then the prepaid OpenAI balance.
    'ClaudeCreditSwitchedToOpenAI': "Heads up: my Claude credits have run out for the month, so I've switched "
                                    "over to my OpenAI account.",
}
CREDIT_NOTICE_SECONDS = 600.
WAKE_HOLD_SECONDS = 10.    # After "Hey Rex" cuts him off, his own beats wait this long for them to speak.
# Shutdown waits at most this long for the conversation lock, then goes ahead without it.
SHUTDOWN_LOCK_SECONDS = .5
LULL_FRESH_TOPIC_SECONDS = 45.   # Nobody has spoken this long: Rex's next goal opens something new.
# Owner, October 24: "He needs to get closer if people are far." A person farther than this (the face's
# rough range) gets a goal that rolls over to them; the approach stops about 1.2 m (4 ft) off (October 20:
# about 3 ft was too close).
FAR_PERSON_M = 2.5
REPEAT_LINES = 6    # Rex's recent heard lines a planned beat must not repeat.
REPEAT_RUN = 5      # Words in a row that count as repeating one of them.
# October 16 (511ce677): after a look that took no picture he said the path was clear and
# described a telescope that was not there.
# Owner, December 12: he may look back at pictures of his own when asked (experience.py, look_back).
LOOKED_BACK = ('The attached pictures are your own, from earlier: memories of what you saw then, not what is in front '
               'of you now. Answer what they asked from what the pictures show and the notes in the result, in the '
               'past tense, as something you saw earlier, in a sentence or two. A picture shows only the moment it was '
               'taken: it cannot settle what happened after it, so what you did and what you were told stand as the '
               'notes have them. Do not describe the pictures as pictures or list what is in them.')
LOOK_BACK_FAILED = ('The picture could not be opened. Answer from the notes in the result, and say lightly that the '
                    'picture itself is not coming back to you; never describe what you cannot see.')
LOOK_FAILED = ('The look failed: no picture was taken. Say plainly that you could not look just now. Do not '
               'describe, guess or confirm anything about what is there, and do not say a path is clear or blocked.')
# November 19 (a5963bfa): an arm-park refusal is about Rex's own arm, never the room.
ARM_PARK_MEANING = ('Rex did not move: his own arm could not get into its driving position, so the wheels were '
                    'never started. Nothing in the room blocked him and no distance reading caused this; the '
                    'reason names the arm problem. Do not blame an obstacle or ask anyone to clear space or move him.')
# Run 471f4739 (November 20): a reach refused for room at the front right was explained as "on the charger and
# boxed in". The reading is whatever is within half a metre of his right hand: often the person handing him something.
REACH_BLOCKED_MEANING = ('The arm did not move: something is within half a metre in front of your right hand, usually '
                         'the person standing close to hand you something. Ask them to step back a little so your arm '
                         'has room; do not blame the charger, a wall or the room.')
REACH_BLOCKED_LINE = 'Step back a little so my arm has room.'
# Owner, November 20: holding the hand out he says this and nothing more; the fingers close three seconds after the arm is out (November 21).
# Said only once the hand is out (run b6249519: a streamed "Okay, ready." came before "My hand's full.").
HAND_READY_LINE = 'Okay, ready.'
# A picture for the owner's phone that did not go (no ntfy topic, no network): said plainly (November 26).
PHOTO_FAILED_LINE = "I couldn't get that picture to your phone."

# Review, November 20: every other refused hand step was spoken as "I couldn't complete that movement.", which
# told nobody what to do next. Each refusal has a line he says and its meaning for the model (the reason's start).
POSE_REFUSALS = {
    'ThrottleExtensionBlocked': (REACH_BLOCKED_LINE, REACH_BLOCKED_MEANING),
    'AlreadyHoldingSomething': ("My hand's full. Tell me to let go first.",
        'Nothing moved: your hand is closed as holding something, so it did not open to take another. If it is in '
        'fact empty, or they want it back, hand_let_go (give it back) or hand_put_down empties it; hand_take then '
        'reaches out again.'),
    'HandNotOut': ("My hand's not out. Ask me to hold it again.",
        'Nothing closed: your hand was not held out. Reach out again with hand_take; it closes by itself four '
        'seconds later.'),
    'NotHoldingAnything': ("I'm not holding anything.", 'Nothing moved: your hand holds nothing.'),
    # Run 6549d643 (owner, November 21): a kept poker arm and fingers that never arrived were each said as "I couldn't
    # complete that movement.", and the model called the arm "a mystery" and blamed the wiring.
    'ArmKeptClearOfObstacle:poker': ("Something's too close behind me on my left for that arm.",
        'Nothing moved: your poker arm stays folded while your rear-left and left-back sensors read something close. It '
        'comes out by itself once they have read clear for two seconds. Say so once; it is not a fault.'),
    # Owner, November 24: beside an obstacle the poker elbow and forearm come out a little instead of not at all.
    'PokerArmReadingUnavailable': ("I can't get a reading behind me on the left, so I'm keeping that arm close.",
        'Your rear-left or left-back range reading is unavailable. The poker arm is limited. You do not know whether '
        'anything is there. It can come out once you have two seconds of clear readings.'),
    'PokerArmWaitingForClearance': ("I'm waiting for a steady clear reading before I reach any farther.",
        'The latest readings behind you on the left are clear. The poker arm is still limited until cleared for release.'),
    'PokerArmLimitedByObstacle': ("Something's close behind me on my left, so that's as far as that arm goes.",
        'It moved only part of the way: while your rear-left and left-back sensors read something close the poker arm '
        'comes out just a little and its swing stays put. It goes the rest of the way by itself once they '
        'have read clear for two seconds. Say so once; it is not a fault.'),
    'ArmKeptClearOfObstacle:throttle': (REACH_BLOCKED_LINE, REACH_BLOCKED_MEANING),
    'ArmKeptClearOfObstacle': ("Something's too close for my arms to move.",   # Several arms kept at once.
        'Nothing moved: your arms stay in while something is close to them, and come out by themselves once it is '
        'clear. Your head can still move. Say so once; it is not a fault.'),
    'ServoArrivalTimeout': ('That move got stuck partway.',
        'The servo board did not report the joint reaching its target in time: something may block it, or the '
        "board's own limit stops it short. It is said already; do not apologise again or retry the same move "
        'unless they ask.'),
}


def takes_an_arm(step):
    """Whether a named move commands anything but the head and visor; unknown counts as an arm."""
    from .servo_poses import GAZE, GESTURES, HEAD, HEAD_EXPRESSIONS, pose_channels
    if step in GESTURES:
        return step not in HEAD_EXPRESSIONS   # wave, arm_dance, finger_wiggle, raise_glass: gestures list no channels.
    if step in GAZE:
        return False
    try:
        channels = set(pose_channels(step))
    except Exception:
        return True
    return not channels or not channels <= {*HEAD, 3}


def pose_refusal(reason):
    """(line, meaning) for a refusal with its own explanation, or None for any other."""
    return next((told for start, told in POSE_REFUSALS.items() if (reason or '').startswith(start)), None)
# October 23 (1e626e07): finding the duckling droid on the table took six asks. Two of the three look
# tools could not move the head, and the one that could looked only when its question was filled in.
# Every look now takes a direction; the head moves there first and the picture is taken after.
HEAD_LOOKS = {'left': 'look_left', 'right': 'look_right', 'up': 'look_up', 'down': 'look_down'}
LOOK_STEPS = frozenset(('look_left', 'look_right', 'look_up', 'look_down', 'look_center'))
# Owner ruling October 23: a look a person asked for holds until he has answered from it, and about
# LOOK_HOLD_SECONDS after, even when they speak (the voice reflex waits); then the head is free again
# (October 31). While he looks and answers it holds for up to LOOK_ANSWER_SECONDS.
LOOK_ANSWER_SECONDS = 60.
REQUESTED_LOOK_SECONDS = 600.   # "Look there again" (last_look) is offered this long after a requested look.
LOOK_ADDRESS = (' Describe the view without addressing anyone by name. A word in the question is never '
                'evidence of who is speaking or who is visible. Do not assume anyone pointed.')
LOOK_QUESTION = 'They asked: "{}". What do you see there that matters for what they asked?'
# Protect an answer from other voices this long. Join unanswered pieces within the same
# window unless the completed recordings point to different voices.
FRAGMENT_JOIN_SECONDS = 5.
# Back-to-back captures share an edge, but the stored times round apart: November 22 (93d1accd), "You do live
# with me." began 0.08 microseconds before "Well." ended and was never joined, then a motor "Yeah." began 0.25
# microseconds before it ended and was answered with silence in its place. A piece starting this little
# before the previous one ended still follows it.
CAPTURE_EDGE_SLACK = .01
# An unknown face is someone new for private memory once seen this long, at this detector confidence.
NEWCOMER_SECONDS = 1.
NEWCOMER_SCORE = .6


def company_evidence(context, utterance):
    """Two or more people around, and whether this utterance has Rex's name in it.

    October 17 (owner and Jeremy, a third person on the couch): "You got in a conversation
    that didn't involve you." With company, most words are between the people. Whether his
    name appears is spelling, not meaning: the model still judges who the words are for."""
    faces = (context.get('current_view') or {}).get('faces', context.get('faces', [])) or []
    picture = context.get('right_now') or {}
    people = max(len([f for f in faces if (f.get('face_width_px') or 48) >= 48]),
                 len(picture.get('people_here') or ()) + bool(picture.get('unrecognized_face_in_view')))
    # Losing sight of a group doesn't turn their next words into a private exchange.
    # Their earlier presence alone is no audience for a line of Rex's own.
    if utterance is not None:
        people = max(people, len((picture.get('audience_uncertain') or {}).get('recent_people', ())))
    if people < 2:
        return None
    named = None
    if utterance is not None:
        named = any(word in {'rex', "rex's", 'dj', 'r3x'} for word in re.findall(r"[a-z0-9']+", utterance.lower()))
    return {'people_around': people, **({'rex_named': named} if named is not None else {})}


def familiar_hello(context, familiar=None):
    """The greeting's own note, in concrete words, of the time apart and what is worn out. The note is
    written before the picture of the present, so the caller passes the familiar part.

    October 31 paid probe: with these only in the picture and the persona, 5 of 6 hellos still opened on
    the workshop telescope in view (local/validation/familiar-greetings-4b7fd35e)."""
    last = (context.get('visual_arrival') or {}).get('last_visit')
    familiar = familiar or (context.get('right_now') or {}).get('familiar') or {}
    worn = (familiar.get('talked_about') or {}).get('worn_out') or []
    woke = familiar.get('woke_up')
    note = ''
    if woke:   # Owner, October 31: "If I woke up in a new room I'd want to know why I switched places."
        slept_in = f" in the {woke['went_to_sleep_in']}" if woke.get('went_to_sleep_in') else ''
        now_in = f" (this looks like the {woke['now_in']})" if woke.get('now_in') else ''
        note += (f"You were switched off{slept_in} {woke['went_to_sleep']}. The view looks different now{now_in}. "
                 'Never assume someone moved you. If they disagree, accept it and drop the idea. ')
        if slept_in and now_in and woke['went_to_sleep_in'] != woke['now_in']:
            note += 'You can ask once whether you changed rooms. '
        else:
            note += 'An unfamiliar angle or lighting could explain it. Leave the room out of this hello. '
    if last:
        note += (f"You last saw them {last['last_here']} ({last['absence']}). "
                 'Use that for familiarity. Leave the gap unspoken on ordinary visits. ')
    if worn:
        note += 'Worn out lately, so not in this hello in any words: ' + ', '.join(worn[:8]) + '. '
    if (familiar.get('view') or {}).get('this_view') == 'everyday' and not woke:
        note += 'This is your everyday view: leave the room and the things always in it out of the hello. '
    return note


def context_sizes(context, top=12):
    """Characters each part of the request context would take, largest first, for the trace.
    October 17: the reply context was about a third of each call's tokens and nothing said
    which parts; the diet is judged by this."""
    sizes = {}
    for key, value in context.items():
        try:
            sizes[key] = len(json.dumps(value, ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            sizes[key] = -1
    return {'total': sum(v for v in sizes.values() if v > 0),
            **dict(sorted(((k, v) for k, v in sizes.items() if v >= 0), key=lambda kv: -kv[1])[:top])}


def is_quiet_command(text: str) -> bool:
    """A stop command made only of quiet phrases (syntax only, like is_stop_command)."""
    if not is_stop_command(text):
        return False
    words = text.lower().replace(",", " ").replace(".", " ").replace("!", " ").replace("?", " ").split()
    i = 0
    while i < len(words):
        pair = " ".join(words[i:i+2])
        if pair in STOP_COMMANDS:
            if pair not in QUIET_COMMANDS: return False
            i += 2
        elif words[i] in STOP_COMMANDS:
            if words[i] not in QUIET_COMMANDS: return False
            i += 1
        else:
            i += 1
    return True


def is_collision_warning(text: str) -> bool:
    """A warning that he is about to hit something ("You're gonna hit the island!")."""
    words = " ".join(re.sub(r"[^a-z' ]", " ", text.lower().replace("\u2019", "'")).split())
    return any(f" {phrase} " in f" {words} " for phrase in COLLISION_WARNINGS)


def moved_until_blocked(receipt, plan):
    """An estimated distance ran out of room on the last move. Never count a stop or fault."""
    if not receipt or receipt['status'] != 'partial' or len(receipt['steps']) != len(plan.steps):
        return False
    last = receipt['steps'][-1]
    return (last['action'] == 'move' and last['status'] == 'blocked'
            and last.get('reason') in {'blocked', 'path_blocked', 'shortened_by_clearance'}
            and (last.get('travelled_m') or 0.) > 0.)


def drive_fell_short(receipt):
    """In plain words, how a finished drive did less than was asked; None when it did what was asked.

    A turn that ended under four fifths of the angle asked, or a "come here" that never rolled. The receipt
    still says completed (nothing failed), so the line written before the move would claim all of it."""
    for step in receipt.get('steps') or ():
        if step.get('action') == 'go_to' and step.get('reason') == 'already_here':
            return "you did not roll for this room step. The map already places you there. Say you stayed put."
        asked, turned = step.get('requested_deg'), step.get('turned_deg')
        if step.get('action') == 'turn' and asked and turned is not None and abs(asked) >= 30 and abs(turned) < .8*abs(asked):
            return (f"asked to turn {abs(round(asked))} degrees, you turned about {abs(round(turned))} and stopped "
                    "because something was too close to keep turning.")
        if (step.get('action') == 'approach' and step.get('status') == 'completed'
                and str(step.get('target') or '').startswith(('nearest_person', 'speaker', 'face-'))
                and (step.get('travelled_m') or 0) < .1):
            return ("asked to come over, you turned toward them and did not roll forward at all: by your camera "
                    "they were already about as close as you stop from a person.")
    return None


def is_stop_command(text: str) -> bool:
    words = text.lower().replace(",", " ").replace(".", " ").replace("!", " ").replace("?", " ").split()
    phrases, i = 0, 0
    while i < len(words):
        pair = " ".join(words[i:i+2])
        if pair in STOP_COMMANDS:
            phrases, i = phrases + 1, i + 2
        elif words[i] in STOP_COMMANDS:
            phrases, i = phrases + 1, i + 1
        elif words[i] in STOP_WRAPPERS:
            i += 1
        else:
            return False
    return phrases > 0


def interrupt_command(transcript: Transcript) -> bool:
    """An explicit stop can interrupt even when the words are too uncertain to learn from."""
    if not is_stop_command(transcript.text):
        return False
    if transcript.trusted:
        return True
    # Use the original words. Never relax trust for other commands or a guessed "whoa".
    raw = transcript.heard_as or transcript.text
    return (not transcript.not_a_voice and is_stop_command(raw)
            and "stop" in re.findall(r"[a-z]+", raw.lower()))


def opens_with_stop(text: str) -> bool:
    """A stop said first, with more after it: "Stop! Why are you going?" (December 23, 2439f5c1: he rolled on
    to the wrong person). For moving wheels only. A lone "Whoa!" before other words is a remark."""
    first = re.split(r'[.!?]', text.strip(), maxsplit=1)[0]
    return is_stop_command(first) and not set(re.findall(r'[a-z]+', first.lower())) <= {'whoa', 'oh'}


def stop_heard_over(text: str, own: str) -> bool:
    """A stop phrase or collision warning in sound captured while Rex himself was speaking
    (syntax only, like is_stop_command). Owner, October 24: he talks while he rolls, and a stop
    must still be heard over his voice. The board cancels most of it, so his own line's words
    are set aside and the strict rule applies to what is left: his own "whoa" never stops him."""
    def words(value):
        return re.findall(r"[a-z']+", value.lower().replace("’", "'"))
    if not own and opens_with_stop(text):
        return True
    mine = set(words(own))
    rest = ' '.join(w for w in words(text) if w not in mine)
    return is_stop_command(rest) or (is_collision_warning(text) and not is_collision_warning(own))


class Session:
    def __init__(self, session_id: str, brain: Brain | None, output: OutputOwner, trace, state=None):
        self.session_id, self.brain, self.output, self.trace = session_id, brain, output, trace
        self.portrait = None
        self.agency_planner = None
        self.on_shutdown = None   # The runtime's exit, for a shut_down the conversation owner chose.
        self.sentry = None        # sentry_guard.SentryGuard, when sentry mode can run (camera present).
        self.canned = None        # (text, cancel) -> PCM of a saved line (StartupAudio.speech), when live.
        self.reviewed_laughs = None
        self.ranked_laugh = None
        self.saved_reaction = None   # text -> PCM of a reaction said before, or None (StartupAudio.reaction).
        self._credit_said = {}    # Out-of-credit reason -> when its saved line was last said.
        self.model_switch = None  # claude.ModelSwitch: says once when the run moved from Claude to OpenAI.
        self.on_sentry = None     # Starts the guard after a sentry_mode request was accepted.
        self.photo_push = None    # push.Push to the owner's phone, for send_photo (November 26); None: not offered.
        self.revision = 0
        self.history = TurnHistory()
        self._motion_openers = []   # Last three generic acknowledgments actually heard this visit.
        self._lock = threading.RLock()
        self._experiences_offered = None   # The experiences part of the latest request (experience.py).
        self._processing = threading.Lock()
        self._cancel: Cancellation | None = None
        self._delivery = None
        self._opportunity_guard = None
        self._proactive_delivery = None
        self._audience_bound_output = False
        self.closed = False
        self.output_worker = None
        self.room_sounds = None
        self.state = state
        if state is not None:
            state.agency.new_session()
            state.embodiment.clear()
            state.mood.clear()
            state.present.reset_solitude()
            state.attention.peripheral.reset(new_session=True)
            if isinstance(output, OutputOwner):
                output.embodiment = state.embodiment
            state.attention.scene.session_id = session_id
            state.conversation_intent.clear("new_session")
        self._latest_speech = float("-inf")
        self._resumed_speech = float("-inf")  # Latest sustained speech; only this yields.
        self._uncompared_speech = float("-inf")
        self._previews: list[VoicePreview] = []
        self._group_turns = GroupTurns()
        self._reply_voice: VoiceObservation | None = None
        self._kept_through = float("-inf")
        self._yielded = False
        self._owed_reply = False  # A trusted human turn was yielded before Rex spoke.
        self._capture_end = float("inf")
        self.proactive_hold_until = float("-inf")
        self.last_interaction_at = float("-inf")
        self._reply_focus = None
        self.reply_wait_since = None
        self.last_look_at = float("-inf")   # Latest camera look (inspection), his or asked for.
        self._look_kept_turn = None   # The turn that pointed the head where a person asked.
        self._look_kept_after = LOOK_HOLD_SECONDS   # How long that look holds once he has answered.
        self._fragment = None   # The words of a human turn he yielded on unanswered, to join to the next.
        self._unanswered_turn = None   # A human turn whose reply was dropped for a reason other than more speech.
        self._utterance = None  # This human turn's words, joined to such a fragment.
        self.last_spoken_reply = None
        self.last_hypothetical = None   # His latest heard "what if" after a long quiet (October 23).
        self.last_question = None   # His latest heard question from curiosity.still_unknown (October 24).
        self.last_trusted_speech_at = float("-inf")
        self.resolved_audio_at = float("-inf")
        self.motion_committed = False  # Wheels were handed a plan in the current turn.
        self.human_turns = 0  # Arrival retries expire on the next trusted human turn.
        self.joke_writer = None  # Only invoked for an explicit request.
        self.tastes_enabled = True   # His own opinions and his rapport with people reach replies (settings.rex_opinions_enabled).

        self.preparing_plan = False
        self.agency_scope = None
        self._memory_subject = None  # Person whose private memory the current output uses.
        self._question_track = None  # Face a pending proactive question is aimed at.
        # Goal planning runs beside conversation, never in front of it (October 2).
        self._planning_thread = None
        self._planning_cancel = Cancellation()
        self._last_cancel = None   # (reason, quiet) of the latest stop, read when a drive is cut off.
        self._woken = None         # The reply a wake word cut off, until its history is written.

    def planning_active(self) -> bool:
        return self._planning_thread is not None and self._planning_thread.is_alive()

    def join_planning(self, timeout=10.) -> None:
        thread = self._planning_thread
        if thread is not None:
            thread.join(timeout)

    def _repeats_recent_line(self, call, earlier_play=()):
        """The part of a beat's line that repeats one of Rex's recent heard lines, or None.

        Wording, not meaning: the line itself, or a shared run of REPEAT_RUN words with some
        substance (October 13: "earned one smug look at the screen" twice in three minutes).
        Rex's own output is compared; nothing here interprets what a person said."""
        args = call.arguments if isinstance(call.arguments, dict) else {}
        text = ' '.join(v for v in (args.get('say_before'), args.get('say_while'), args.get('text')) if isinstance(v, str) and v.strip())
        if not text:
            return None
        from .output import plain_text
        def words(value):
            return re.findall(r"[a-z0-9']+", plain_text(value).lower().replace('\u2019', "'"))
        # A reworded status question can survive the phrase check. Compare only
        # his own initiatives, never the listener's answer. An actual punchline
        # may reuse a setup's words, so this extra check is for questions only.
        if earlier_play and plain_text(text).rstrip().endswith('?'):
            from .familiarity import words as subjects
            proposed = subjects(plain_text(text))
            for pair in earlier_play:
                opened = pair.get('you_started')
                if opened and len(proposed.keys() & subjects(opened).keys()) >= 2:
                    return opened
        said = [words(m['content']) for m in self.history_messages()
                if m.get('role') == 'assistant' and isinstance(m.get('content'), str)][-REPEAT_LINES:]
        line = words(text)
        if line in said:
            return ' '.join(line)
        # October 22 (0421a222): "Mouth sparkle isn't a separate setting..." and, 15 s later as a beat,
        # "Mouth sparkle isn't on the controls...": the same point under the same opening words.
        if said and len(line) >= 3 and line[:3] == said[-1][:3] and sum(len(w) >= 4 for w in line[:3]) >= 1:
            return ' '.join(line[:3])
        runs = {tuple(w[i:i+REPEAT_RUN]) for w in said for i in range(len(w) - REPEAT_RUN + 1)}
        for i in range(len(line) - REPEAT_RUN + 1):
            run = tuple(line[i:i+REPEAT_RUN])
            if run in runs and sum(len(w) >= 4 for w in run) >= 2:
                return ' '.join(run)
        return None

    def _asks_over_open_question(self, call):
        """A beat's line asks a question while Rex's own last line, a question, is unanswered.
        Punctuation of Rex's own output, not a reading of anything a person said."""
        args = call.arguments if isinstance(call.arguments, dict) else {}
        text = ' '.join(v for v in (args.get('say_before'), args.get('say_while'), args.get('text')) if isinstance(v, str))
        if '?' not in text:
            return False
        from .output import plain_text
        for message in reversed(self.history_messages()):
            if message.get('role') == 'user':
                return False
            if message.get('role') == 'assistant' and isinstance(message.get('content'), str):
                return plain_text(message['content']).rstrip().endswith('?')
        return False

    def _requested_joke(self, call, context, request, cancel, turn_id):
        """One Sol call, outside the session lock. Only the output owner delivers its words."""
        from . import jokes
        from .contracts import Cancelled, ToolResult
        if not context.get('joke_available') or call.arguments.get('requested') is not True:
            raise ProviderFailure('JokeNotOffered')
        person = (context.get('personal_memory') or {}).get('person_id')
        mishap = self.state.actions.recent_setback(person, self.trace.clock())
        brief = jokes.joke_brief(request, self.history.turns, context.get('humor') or {},
                                 callbacks=context.get('callbacks'), setback=mishap)
        revision = self.state.store.revision
        cancel.check()
        self.trace.emit('model_request', turn_id=turn_id, primary_calls=0, purpose='requested_joke',
                        model=jokes.JOKE_MODEL)
        try:
            item = self.joke_writer.joke(brief, cancel)
            cancel.check()
            result = ToolResult(call.call_id, 'ok', 'JokeWritten', revision, item)
        except Cancelled:
            raise
        except Exception as exc:
            self.trace.emit('joke_failed', turn_id=turn_id, error_type=type(exc).__name__)
            result = ToolResult(call.call_id, 'rejected', 'JokeUnavailable', revision,
                                {'meaning': 'The requested joke was unavailable. Say so briefly in your own voice.'})
        self.trace.emit('tool_result', name=call.name, request_id=call.call_id, outcome=result.outcome,
                        reason=result.reason, revision=revision)
        return result

    def _joke_followup(self, heard, context, turn_id, calls, material):
        from . import jokes
        from .output import plain_text
        person = (context.get('personal_memory') or {}).get('person_id')
        named = next((c.arguments.get('used_material') for c in calls
                      if c.name in {'respond_with_intent', 'respond_with_gesture'}
                      and plain_text(c.arguments.get('text') or '').split() == heard.split()), None)
        for item in material:
            if heard == item['line'] or jokes.overlaps(heard, item['line']):
                self.state.bit_told(self.session_id, person, item['premise'], heard)
                if any(call.name == 'tell_joke' for call in calls):
                    self.state.actions.recent_setback(person, self.trace.clock(), retire=True)
                self.trace.emit('joke_recorded', turn_id=turn_id, premise=item['premise'], reaction='told')
                break
        moment = jokes.callback_named(context.get('callbacks'), heard, named if isinstance(named, str) else None)
        if moment and self.state.callback_told(self.session_id, person, moment):
            self.trace.emit('callback_told', turn_id=turn_id, moment=moment)

    def _roast(self, call, context, cancel, turn_id, material):
        """The jabs for a roast someone asked for, written now by the writer's room from what Rex knows about
        that person (owner, December 2). What he knows is used only for the person he is privately talking
        with or someone recognized here: a roast is said to their face, never a way to read out an absent
        person's record. A failure is a refusal the reply model simply roasts through on its own."""
        from . import conversation_memory, jokes
        from .contracts import Cancelled, ToolResult
        memory = context.get('personal_memory') or {}
        target = call.arguments.get('person_id') or memory.get('person_id')
        store, revision = self.state.store, self.state.store.revision
        person = store.person(target) if target else None
        if target and (person is None or person['status'] == 'retracted'):
            target = person = None
        here = {p.get('person_id') for p in (context.get('right_now') or {}).get('people_here', ())}
        rows = []
        if person and target == memory.get('person_id'):
            rows = memory.get('interests_and_facts', [])
        elif person and target in here:
            now = self.state.wall_clock()
            rows = [conversation_memory.public_fact(conversation_memory.told(row, now))
                    for row in store.claims(target, include_candidates=True, told=True)]
        known = [f"{r.get('predicate')}: {r.get('value')} (told {r.get('told')}"
                 + (f"; {r['planned_time']})" if r.get('planned_time') else ')') for r in rows]
        due = [{k: e[k] for k in ('about', 'famous_for', 'angles', 'off_limits')}
               for e in (context.get('callouts') or {}).get('here', ()) if e.get('riff_now')]
        brief = jokes.roast_brief(person['name'] if person else None, self.history_messages(), context.get('right_now'),
                                  {**(context.get('humor') or {}), **({'callouts': due} if due else {})}, known)
        self.trace.emit('model_request', turn_id=turn_id, primary_calls=0, purpose='roast', facts=len(known),
                        model=getattr(getattr(self.joke_writer, 'capability', None), 'model', None))
        try:
            items = self.joke_writer.roast(brief, cancel)
            material.extend(items)
        except Cancelled:
            raise
        except Exception as exc:
            self.trace.emit('roast_failed', turn_id=turn_id, error_type=type(exc).__name__)
            items = []
        if not items:
            result = ToolResult(call.call_id, 'rejected', 'RoastWritersCameUpEmpty', revision,
                                {'meaning': 'Your writers have nothing this time. Roast them yourself now, from what '
                                            'you know about them, and say nothing about writers or a failure.'})
        else:
            result = ToolResult(call.call_id, 'ok', 'executed', revision, {
                'about': person['name'] if person else 'the person asking',
                'jabs': [i['line'] for i in items],
                'meaning': 'Jabs your writers just wrote about them. Say the two or three that hit hardest now, one '
                           'after another, as written or tightened, and stop: your lead-in was already said. No '
                           'warm-up, no apology or softening after, nothing about the roast, the asking or yourself, '
                           'and no question. Keep the rest for when they ask for more.'})
        self.trace.emit('tool_result', name=call.name, request_id=result.request_id, outcome=result.outcome,
                        reason=result.reason, revision=result.revision, data=result.data)
        return result

    def _tastes(self, context, person, transcript, turn_id, views=True):
        """Offer the reply his own views on what is being talked about (at most three, looked up locally) and
        his rapport with the private audience. Reads only: no model call, nothing saved, and a failure here
        never reaches the reply."""
        from . import preferences, rapport
        try:
            wall = self.state.wall_clock()
            said = transcript.text if transcript is not None and transcript.trusted else ''
            recent = ' '.join(m['content'] for m in self.history_messages()[-4:]
                              if m.get('role') in {'user', 'assistant'} and isinstance(m.get('content'), str))
            views = preferences.context(self.state.store, said, recent, wall) if views else None
            if views:
                context['rex_opinions'] = views
            # What he is into, on every reply to a person's words: only the reply model can tell that
            # "tell me about your interests" is about him.
            own = preferences.own_tastes(self.state.store, wall) if said else None
            if own:
                context['rex_tastes'] = own
            how = rapport.context(self.state.store, self.session_id, person, wall)
            if how:
                context['rapport'] = how
            if views or how or own:
                self.trace.emit('tastes_offered', turn_id=turn_id, topics=preferences.offered_keys(views, own),
                                rapport=sorted(k for k in (how or {}) if k != 'meaning'), own=bool(own))
        except Exception as exc:
            self.trace.emit('tastes_failed', turn_id=turn_id, error_type=type(exc).__name__)

    def _experiences(self, context, person, transcript, turn_id):
        """Offer the reply what happened to him lately and what he lived through that the talk names
        (experience.py). Local lookups, no model call, and a failure here never reaches the reply. Returns
        whether anything offered belongs to a private audience."""
        from . import experience
        try:
            with self._lock:
                self.state.experience_tick(self.session_id, context)
            said = transcript.text if transcript is not None and transcript.trusted else ''
            recent = ' '.join(m['content'] for m in self.history_messages()[-4:]
                              if m.get('role') in {'user', 'assistant'} and isinstance(m.get('content'), str))
            names = {p['id']: p.get('name') for p in context.get('people', ()) if p.get('id')}
            lived, private = experience.context(self.state.store, said, recent, person, self.state.wall_clock(), names)
            if not lived:
                return False
            context['experiences'] = lived
            self._experiences_offered = lived
            self.trace.emit('experiences_offered', turn_id=turn_id,
                            lately=[e['experience_id'] for e in lived.get('lately', ())],
                            brought_up=[e['experience_id'] for e in lived.get('the_talk_brings_up', ())])
            return private
        except Exception as exc:
            self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)
            return False

    def _lived_lately(self, person):
        from . import experience
        try:
            return experience.unaired(self.state.store, person, self.state.wall_clock())
        except Exception as exc:
            self.trace.emit('state_finalize_failed', error_type=type(exc).__name__)
            return []

    def _experiences_heard(self, heard, calls, transcript, context, turn_id, step=None):
        """After a heard line: the words it answered join the experience its reply tool named, and an
        offered experience his own line named has now been talked about."""
        from . import experience
        offered = experience.offered_ids(self._experiences_offered)
        if not offered or self.state.frozen:
            return
        try:
            about = next((c.arguments.get('about_experience') for c in calls
                          if c.name in {'respond_with_intent', 'respond_with_gesture'} and c.arguments.get('about_experience')), None)
            with self._lock:
                if isinstance(about, str) and transcript is not None and transcript.trusted and transcript.text.strip():
                    if about in offered:
                        self.state.experience_told(about, transcript.text, context, turn_id)
                    else:
                        self.trace.emit('experience_not_offered', turn_id=turn_id, experience_id=about[:40])
                aired = self.state.experience_aired(offered, heard, (step or {}).get('lived'))
            if aired:
                self.trace.emit('experience_aired', turn_id=turn_id, experience_ids=aired)
        except Exception as exc:
            self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)

    def _tastes_voiced(self, heard, context, turn_id, calls):
        """A view of his that a heard line voiced has had its turn: only what was actually heard counts,
        never generated words or a gesture that did not go with a heard line."""
        from . import preferences
        from .output import plain_text
        try:
            wall = self.state.wall_clock()
            gestured = not context.get('agency_step') and any(c.name in {'respond_with_gesture', 'react'} for c in calls)
            keys = preferences.expressed(preferences.current(self.state.store, wall), context.get('rex_opinions'),
                                         plain_text(heard), gestured, context.get('rex_tastes'))
            if keys:
                with self.state.store.transaction() as conn:
                    preferences.note_said(conn, keys, wall)
                self.trace.emit('taste_voiced', turn_id=turn_id, topics=keys)
        except Exception as exc:
            self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)

    def _talked_about(self, heard, context, turn_id):
        """The words of a heard line of his, counted across days so what he keeps saying wears out
        (owner, October 31: the telescope at every start). Names of people and pets are never spent.
        A Star Tours line heard here starts its rest (signature_lines)."""
        from . import familiarity, signature_lines
        from .output import plain_text
        places = getattr(self.state, 'places', None)
        if places is not None and hasattr(places, 'change_said'):
            places.change_said(plain_text(heard))   # A new thing he has now spoken of is not brought up again.
        album = self.state.photo_memory.catalog() if getattr(self.state, 'photo_memory', None) else ()
        keep = {w for row in [*self.state.store.people(), *album] for w in str(row.get('name') or '').lower().split()}
        try:
            with self.state.store.transaction() as conn:
                familiarity.record(conn, plain_text(heard), (context.get('personal_memory') or {}).get('person_id'),
                                   self.state.wall_clock(), keep)
                said = signature_lines.heard(conn, plain_text(heard), self.state.wall_clock())
            if said:
                self.trace.emit('signature_line_heard', turn_id=turn_id, lines=list(said))
        except Exception as exc:
            self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)

    def _curiosity_followup(self, heard, context, calls, turn_id):
        """A question he was heard asking about something he did not know yet is spent for a while, and
        stays open for their answer (owner, October 24). Only the reply knows which question it asked.
        A planned topic may have been replaced when the conversation moved on."""
        from . import curiosity
        topic = next((c.arguments.get('asked_about') for c in calls
                      if c.name in {'respond_with_intent', 'respond_with_gesture'} and c.arguments.get('asked_about')), None)
        if not isinstance(topic, str) or self.state.frozen: return
        row = curiosity.offered(context.get('curiosity'), topic)
        if row is None:
            self.trace.emit('curiosity_topic_not_offered', turn_id=turn_id, topic=topic[:80])
            return
        person = ((context.get('agency_step') or {}).get('getting_to_know')
                  or (context.get('personal_memory') or {}).get('person_id'))
        try:
            with self.state.store.transaction() as conn:
                curiosity.record(conn, row, person, self.state.wall_clock())
        except Exception as exc:
            self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)
            return
        self.last_question = {'text': heard, 'row': row, 'person_id': person, 'at': self.trace.clock()}
        self.trace.emit('curiosity_asked', turn_id=turn_id, topic=topic, about=row.get('about'))

    def look_directions(self):
        """Head directions a look may take before its picture: none without an awake robot head."""
        robot = getattr(self.output, 'robot', None)
        owner = getattr(robot, 'owner', None)
        if owner is None or getattr(owner, 'state', None) not in ('active', 'moving') or not hasattr(robot, 'keep_requested_look'):
            return []
        recent = owner.requested_look and self.trace.clock() - owner.requested_look['at'] <= REQUESTED_LOOK_SECONDS
        return [*HEAD_LOOKS, *(['last_look'] if recent else [])]

    def _look_toward(self, direction, cancel, request_id, turn_id, *, requested, why):
        """Point the head for a look and return when it arrived, or None when it did not move.

        A person's look (requested) is held against the voice reflex and remembered as last_look;
        Rex's own look is not."""
        from dataclasses import asdict
        robot = self.output.robot
        earlier = robot.owner.requested_look if direction == 'last_look' else None
        if direction == 'last_look' and not earlier:
            return None
        pose = dict(earlier['pose']) if earlier else HEAD_LOOKS[direction]
        from .servo_poses import at_pose
        if not earlier and at_pose(pose, robot.owner.commanded):
            # Already looking that way (probe October 23: "He's white" while held left asked for left
            # again): the look is taken from there, not swung on to the neck's limit.
            arrived = robot.owner.head_moved_at if robot.owner.head_moved_at > float('-inf') else self.trace.clock()
        else:
            receipt = self.output.execute_pose(pose, cancel, request_id, hold_pose=requested)
            self.trace.emit('robot_pose_result', turn_id=turn_id, pose=direction if earlier else pose, **asdict(receipt))
            self.history.append({'role': 'developer', 'content': 'Robot pose controller receipt: ' +
                                 json.dumps({'look': direction, **asdict(receipt)})})
            if receipt.status != 'pulses_reached':
                return None
            arrived = receipt.at
        where = earlier['where'] if earlier else pose.replace('_', ' ')
        if requested:
            robot.keep_requested_look(LOOK_ANSWER_SECONDS, where=where, why=why)
            self._look_kept_turn, self._look_kept_after = turn_id, LOOK_HOLD_SECONDS
        self.state.present.rex_looked(where, why, self.trace.clock())
        return arrived

    def _trip_without_unavailable_moves(self, call, context, turn_id):
        """A trip written with head and arm moves while those are unavailable (a person's pose still held on his
        own beat, the servos not awake) goes on without them. Review, November 28: the state owner refused the
        whole plan, so he never rolled, and on his own beat the turn failed."""
        args = call.arguments
        if not (args.get('poses_before') or args.get('poses_after')) or context.get('robot_pose_enabled'):
            return call
        from dataclasses import replace
        self.trace.emit('trip_moves_dropped', turn_id=turn_id, reason='RobotPoseUnavailable',
                        poses_before=args.get('poses_before'), poses_after=args.get('poses_after'))
        self.history.append({'role': 'developer', 'content': 'The head and arm moves written with this trip were not '
                             'made: they are unavailable right now. The trip itself goes on.'})
        return replace(call, arguments={**args, 'poses_before': None, 'poses_after': None})

    def _trip_poses(self, poses, when, call, cancel, turn_id, delivery):
        """Moves of the head, arms and visor made with a trip (owner, November 28, OWN_THREAD_PROPOSAL.md step 3):
        before the wheels start or once every step completed, never while they turn (October 24 ruling). Each
        goes through the one servo owner and its checks and runs after the previous arrives; the first that
        cannot run ends these moves, and the trip itself goes on. Receipts go to history like a pose's."""
        from dataclasses import asdict
        robot = getattr(self.output, 'robot', None)
        shown_all = []
        if not poses or robot is None:
            return shown_all
        if when == 'after' and hasattr(robot, 'arms_returned') and any(takes_an_arm(step) for step in poses):
            # The arms swing back from the drive stance first, or an arm move is refused as busy. A move of the
            # head or visor alone does not wait (review, November 28: it delayed the arrival line).
            robot.arms_returned(cancel)
        for index, step in enumerate(poses):
            cancel.check()
            receipt = self.output.execute_pose(step, cancel, f'{turn_id}:{call.call_id}:{when}{index}', hold_pose=False,
                                               delivery=delivery, turn_id=turn_id)
            shown = {'pose': step, 'with_trip': when, **asdict(receipt)}
            if pose_refusal(receipt.reason):
                shown['meaning'] = pose_refusal(receipt.reason)[1]
            self.trace.emit('robot_pose_result', turn_id=turn_id, pose=step, with_trip=when, **asdict(receipt))
            self.history.append({'role': 'developer', 'content': 'Robot pose controller receipt: ' + json.dumps(shown)})
            shown_all.append(shown)
            if receipt.status != 'pulses_reached':
                break
            if step.startswith(('look_', 'tilt_')):
                self.state.present.rex_looked(step.replace('_', ' '), call.arguments.get('purpose'), self.trace.clock())
        return shown_all

    def _looking(self, faces, names):
        """Where Rex's head points, why, and what sits in the middle of his view and where the people
        are in it. October 14 (1662b007): his own plan tipped his head up; asked "what are you looking
        at?" he took a new look and recited the view, though the owner was at the edge of his sight.
        The wide lens means a turned head still sees people: they are at the side of his view."""
        robot = getattr(self.output, 'robot', None)
        if robot is None or not hasattr(robot.owner, 'neck_degrees'):
            return None
        from .servo_poses import HEAD_PAIR, degrees_from_pitch, head_pose
        from .present import ago
        owner, now = robot.owner, self.trace.clock()
        side = owner.neck_degrees()
        commanded = owner.commanded
        pitch = degrees_from_pitch(head_pose(commanded)[0]) if set(HEAD_PAIR) <= set(commanded) else 0.
        across = ('straight ahead' if abs(side) < 8 else
                  f"{'a little ' if abs(side) < 25 else ''}to his {'left' if side > 0 else 'right'}")
        vertical = 'up' if pitch > 8 else 'down' if pitch < -8 else ''
        toward = ' and '.join(part for part in (vertical, across if across != 'straight ahead' or not vertical else '') if part)
        kind, since = getattr(robot.idle, 'activity', ('following_people', float('-inf')))
        look = self.state.present.last_look
        chosen = look and now - look['at'] <= 45 and kind in {'holding_chosen_direction'}
        # October 23 (1e626e07): held left where the owner had asked him to look, he was told "looking at
        # the person he is with, since a couple of minutes ago" (the idle gaze's last phrase, minutes
        # old), and nothing said the voice reflex had since swung his head back. Where the head is now
        # comes from the servo owner: a person's look it still points at, or the move that took it away.
        requested = getattr(owner, 'requested_look', None)
        if requested and now - requested['at'] > REQUESTED_LOOK_SECONDS:
            requested = None
        there = bool(requested) and all(abs(commanded.get(ch, value) - value) <= (400 if ch == 0 else 150)
                                        for ch, value in requested['pose'].items())
        moved_by, moved_at = getattr(owner, 'head_moved_by', None), getattr(owner, 'head_moved_at', float('-inf'))
        if there:
            look, chosen, since = {'why': 'where you were asked to look (' + requested['why'] + ')'}, True, requested['at']
        elif moved_by == 'reflex' and moved_at >= since:
            kind, since = 'turned_to_a_voice', moved_at
        elif kind in {'peripheral_movement', 'peripheral_arrival', 'returning_from_glance'} and (
                now - since > 5. or moved_at > since and moved_by != 'idle'):
            kind, since = 'looking_around_the_room', float('-inf')
        def where(x):
            return ('at the left edge of his view' if x < .15 else 'on the left of his view' if x < .38 else
                    'in the middle of his view' if x < .62 else 'on the right of his view' if x < .85 else
                    'at the right edge of his view')
        boxed = sorted((f for f in faces if f.get('box')), key=lambda f: abs(f['box'][0] + f['box'][2] / 2 - .5))
        people = [f"{names.get(f.get('identity')) or 'someone'} {where(f['box'][0] + f['box'][2] / 2)}" for f in boxed]
        nearest = (names.get(boxed[0].get('identity')) or 'the person he is with') if boxed else 'the person he is with'
        if (kind == 'following_people' and not chosen and boxed
                and where(boxed[0]['box'][0] + boxed[0]['box'][2] / 2) != 'in the middle of his view'):
            # October 31 (f6d5a0b7): his head had wandered off to the left of Bret, who sat at the edge of
            # his view; told "looking at Bret Benziger", he answered "what are you looking at?" with "you".
            # He looks at what is in the middle of his view, not at whoever is somewhere in sight.
            kind = 'glancing_away'
        why = (look['why'] if chosen and look['why'] else
               'his head turned toward the voice of whoever spoke' if kind == 'turned_to_a_voice' else
               'a look he chose' if kind == 'holding_chosen_direction' else
               'something seemed to move at the edge of his view' if kind == 'peripheral_movement' else
               'something appeared at the edge of his view' if kind == 'peripheral_arrival' else
               'turning back after a brief distraction' if kind == 'returning_from_glance' else
               f'nothing in particular: his eyes wandered off {nearest if boxed else "them"} for a moment' if kind == 'glancing_away' else
               'just looking around the room' + ('' if boxed else '; no face in view') if kind == 'looking_around_the_room' else
               f'looking at {nearest}' if boxed else 'no face in view')
        middle = []
        objects = getattr(self.state, 'objects', None)
        for row in (objects.snapshot(min_samples=1) if objects else ()):
            pos = row.get('image_position') or {}
            if abs(pos.get('center_x', 0) - .5) < .2 and abs(pos.get('center_y', 0) - .5) < .3:
                middle.append(row['label'])
        looking = {'toward': toward or 'straight ahead', 'since': ago(now - since) if since > float('-inf') else None,
                   'why': why, 'people_in_his_view': people or None,
                   'in_the_middle_of_his_view': sorted(set(middle)) or None,
                   'meaning': GUIDE['right_now.rex.looking']}
        if requested and not there:
            looking['earlier_look'] = (f"{ago(now - requested['at'])} you looked {requested['where'].removeprefix('look ')} "
                                       f"where you were asked ({requested['why']}); your head has moved away from there "
                                       "since. To look there again, use direction last_look.")
        caught = self.state.attention.peripheral.noticed(now)
        if caught:
            # December 12: what his head actually turned toward lately. A label and a side, never who.
            looking['caught_his_eye'] = {
                'lately': [{'what': {'face': 'someone'}.get(row['label'], 'a ' + row['label']),
                            'where': f"to his {row['side']}", 'when': ago(now - row['at']),
                            'how': 'it had just appeared' if row['reason'] == 'arrival' else 'it moved',
                            'on_a_second_look': {True: 'still there', False: 'gone', None: 'not checked yet'}[row['still_there']]}
                           for row in caught],
                'meaning': GUIDE['right_now.rex.looking.caught_his_eye']}
        if kind not in {'following_people', 'turned_to_a_voice'} and not chosen:
            looking['if_asked'] = ('Answer the way a person would, lightly: what caught your eye ("Oh, that clock '
                                   'caught my eye") or "just stretching my neck". What you look at is what is straight '
                                   'ahead of your head, never someone off to the side of your sight. Never internal words '
                                   'such as idle glance, view, edge or middle, and never claim a reason you were given none of.')
        return looking

    def _right_now(self, faces=()):
        """Rex's sense of the moment, from the picture of the present (October 14, step 1). What he did
        lately joins it once the private audience of the request is known (_recent_acts)."""
        names = {p['id']: p['name'] for p in self.state.store.people()}
        rex = {}
        if mood := self.state.mood.describe():
            rex['mood'] = mood
        if feeling := self.state.director.describe(self.trace.clock()):
            rex['feeling_now'] = feeling
        looking = self._looking(faces, names)
        if looking:
            rex['looking'] = looking
        drive = getattr(self.output, 'drive', None)
        if drive is not None and getattr(drive, 'moving', None) is not None:
            rex['driving_now'] = drive.moving.is_set()
        robot = getattr(self.output, 'robot', None)
        if robot is not None and getattr(robot.owner, 'hold_until_released', False):
            rex['holding_arms_until_told'] = True
        from datetime import datetime
        wall = datetime.fromtimestamp(self.state.wall_clock())   # Local time: he has a clock.
        picture = self.state.present.describe(self.trace.clock(), names, rex=rex or None, wall=wall)
        familiar = self._familiar(here=[p['person_id'] for p in picture['people_here']])
        if familiar:
            picture['familiar'] = familiar
        new = acquaintance.picture(self.state, self.trace.clock())
        if new:
            picture['getting_to_know'] = new
        return picture

    def _familiar(self, context=None, here=None):
        """What he keeps saying (with the people here) and how often he sees this view, across days
        (owner, October 31). Without a picture yet, the people here are the recognized faces in context."""
        from . import familiarity
        if here is None:
            here = [f.get('identity') for f in (context or {}).get('faces', ())]
            here.append(((context or {}).get('visual_arrival') or {}).get('person_id'))
        places = getattr(self.state, 'places', None)
        return familiarity.familiar(familiarity.context(self.state.store, here, self.state.wall_clock()),
                                    places.view_context() if places is not None and hasattr(places, 'view_context') else None,
                                    places.woke_context() if places is not None and hasattr(places, 'woke_context') else None)

    def _beat_voices(self, context, step):
        """The voices one of his own beats may perform in, or None: no cloner, the cameo budget
        spent, or nobody answering his lines (a big bit is the wrong reply to being ignored)."""
        from .director import IGNORED_LINES
        if (not context.get('impression_enabled') or step.get('unanswered_lines', 0) >= IGNORED_LINES
                or step.get('wonder')):
            return None
        from .impersonation import beat_context
        now = self.trace.clock()
        here = [p['id'] for p in context.get('people', []) if self.state.present.here(p['id'], now)]
        return beat_context(self.state, now, step['scope'], here)

    def _curiosity(self, context, person_id=None):
        """What he does not know yet about the person he may talk privately with and the saved pets
        (owner, October 24: "True friends ask to know more"). Only with a known private audience:
        their topics and interests are theirs, and a guest is not asked about the house's dogs."""
        person = person_id or (context.get('personal_memory') or {}).get('person_id')
        if not self.state or not person: return None
        from . import curiosity
        name = next((p.get('name') for p in context.get('people', []) if p.get('id') == person), None)
        # An animal in view is background. A person actually talking about one can
        # open that subject. Rex's own lines cannot keep it going.
        named = self.state.recently_named_pets() if not context.get('trigger') else ()
        pets = [e for e in (context.get('photo_memory') or {}).get('entities', [])
                if e.get('kind') == 'pet' and e['entity_id'] in named]
        return curiosity.context(self.state.store, person, name, pets, self.state.wall_clock())

    def _subject_person(self, context):
        """Who Rex's next goal is about: an arrival, the private-memory person, or one known face."""
        pending = self.state.agency.pending_subject or {}
        if pending.get('person_id'):
            return pending['person_id']
        memory = (context.get('personal_memory') or {}).get('person_id')
        if memory:
            return memory
        known = {f.get('identity') for f in context.get('faces', []) if f.get('identity')}
        if len(known) == 1:
            return next(iter(known))
        if not context.get('faces') and self.state.current and getattr(self.state.current[4], 'person_id', None):
            return self.state.current[4].person_id
        return None

    @staticmethod
    def _general_beat(context):
        # An audience-specific question or joke must not become general material.
        context.pop('curiosity', None)
        context.pop('callbacks', None)
        if (context.get('personal_memory') or {}).get('person_id'):
            spent = context.pop('humor', {}).get('spent_shapes')
            if spent:
                context['humor'] = {'spent_shapes': spent, 'meaning': GUIDE['humor']}
        context['memory_opportunities'] = []
        context['visual_memory'] = [r for r in context.get('visual_memory', []) if r.get('audience') == 'general']

    def _own_interests(self):
        """A couple of his own stronger interests he has not voiced for days, for a goal in a lull."""
        if not self.tastes_enabled:
            return {}
        from . import preferences
        try:
            mine = preferences.own_interests(self.state.store, self.state.wall_clock())
        except Exception:
            return {}
        return {'rex_own_interests': {'subjects': mine, 'meaning':
                'His own interests, rested and ready. One can lead where he has a real angle.'}} if mine else {}

    def _planning_job(self, turn_id, context, planning_context, audience, capabilities, opportunity):
        """Everything the planner sees, captured now; planning itself may finish later."""
        from .agency import evidence_catalog, recent_dialogue
        from .servo_poses import DANCE_STEPS, HAND_STEPS, POSE_COMMANDS, TOAST_STEPS
        from . import jokes
        agency = self.state.agency
        now = self.trace.clock()
        evidence = evidence_catalog(context)
        subject_person = self._subject_person(context)
        people = {p['id']: p for p in context.get('people', [])}
        faces = context.get('faces', [])
        memory = context.get('personal_memory') or {}
        subject = None
        if subject_person:
            same = memory.get('person_id') == subject_person
            subject = {'person_id': subject_person, 'display_name': people.get(subject_person, {}).get('name'),
                'visible_now': any(f.get('identity') == subject_person for f in faces),
                'known_facts': [{k: r[k] for k in ('id', 'predicate', 'value', 'told', 'planned_time') if k in r}
                                for r in memory.get('interests_and_facts', [])] if same else [],
                'recent_exchanges': memory.get('recent_exchanges', []) if same else [],
                'episodes': [{'id': r.get('id'), 'summary': r.get('summary')} for r in memory.get('episodes', [])] if same else [],
                'meaning': 'A known person. Saved facts are private to them: audience scope only.'}
            targets = (context.get('drive') or {}).get('targets', [])
            curious = self._curiosity(context, subject_person)
            if curious: subject['curiosity'] = curious
            face = next((t for t in targets if t.get('kind') == 'face' and t.get('person_id') == subject_person), None)
            if face and face.get('approx_range_m'):
                # Owner, October 24: "He needs to get closer if people are far."
                far = face['approx_range_m'] > FAR_PERSON_M
                subject['distance'] = {'approx_m': face['approx_range_m'], 'far': far, 'target_id': face['target_id'],
                                       'meaning': (f'Farther than about {FAR_PERSON_M:g} m: roll over to them early in the '
                                                   'goal (approach this target), stopping about 1.2 m away.') if far else
                                                  'Close enough to talk.'}
            if self.tastes_enabled and same:
                # How things stand with them, for the goal: private to this person's audience (December 12).
                from . import rapport
                how = rapport.arrival(self.state.store, subject_person, self.state.wall_clock())
                if how: subject['rapport'] = how
        elif faces:
            subject = {'person_id': None, 'unknown_visitor': True, 'visible_now': True,
                'meaning': 'Someone Rex does not know yet. Visibility is not identity.'}
        images = ()
        if opportunity is not None and opportunity.scene_images:
            images = tuple(i for i in opportunity.scene_images[-1:] if 0 <= now - i.at <= 30)
        targets = (context.get('drive') or {}).get('targets', [])
        facts = {'request_id': turn_id, 'revision': agency.revision,
            'goal_trigger': agency.ending_reason(now) or 'beats_running_out',
            'subject': subject,
            'visible_people': [{'track_id': f.get('track_id'), 'person_id': f.get('identity'),
                                'display_name': people.get(f.get('identity'), {}).get('name'),
                                'position': f.get('position')} for f in faces],
            'conversation': recent_dialogue(self.history_messages()),
            'evidence': evidence, 'capabilities': capabilities,
            'capability_contract': {'gesture': 'A short spoken thought with a finite head expression that shows its feeling (nod, tilt, wink, perplexed, wiggle, sympathetic, surprised, laugh, skeptical, deflated, proud, angry) that your lights show too; not a silent pose.',
                'attention_mode': context.get('attention', {}).get('mode'),
                'pose': {'enabled': 'pose' in capabilities, 'commands': [c for c in POSE_COMMANDS if c not in HAND_STEPS and c not in DANCE_STEPS and c not in TOAST_STEPS],
                         'reach_out_hand': 'throttle_offer', 'look_and_comment': 'pose with look_after',
                         **context.get('robot_pose_state', {})},
                'drive': context.get('drive'),
                'inspection_directions': context.get('inspection_directions', [])},
            'place': context.get('place'),
            'room': {'image_attached': bool(images),
                     'objects': [t for t in targets if t.get('kind') == 'object'],
                     'visual_memory': [r for r in context.get('visual_memory', []) if r.get('audience') == 'general'][:8],
                     'meaning': 'Detector labels are coarse and miss photos, paintings and small things; the image shows more. '
                                'Seek a described thing to drive to something without a target.'},
            'current_goal': agency.context(now),
            # What happened to him this visit that nobody has talked about yet (experience.py, December 12).
            'lived_lately': self._lived_lately(subject_person),
            'recent_goals': agency.goal_history(now),
            'engagement': agency.engagement(),
            'spent_joke_shapes': jokes.spent_shapes(self.history_messages()),
            # October 13: in long silences the planner kept riffing on the last line said;
            # interests and news never came up.
            # In a lull, what to open with, most personal first (October 13 probe: with a story
            # about Sam's own interest offered, the planner chose a library-hours headline).
            'for_a_lull': {'news_about_their_interests': [
                               {'evidence_id': c.get('cue_id'), 'interest': c.get('topic'),
                                'headline': (json.loads(c['text']).get('headline') if str(c.get('text', '')).startswith('{') else None)}
                               for c in context.get('observations', []) if c.get('kind') == 'interest_news'],
                           'their_interests': [r.get('value') for r in memory.get('interests_and_facts', [])
                                               if memory.get('person_id') == subject_person][:6],
                           **self._own_interests()},
            'quiet': {'seconds_since_anyone_spoke': round(now - self.last_trusted_speech_at)
                          if self.last_trusted_speech_at > float('-inf') else None,
                      'lull': now - self.last_trusted_speech_at >= LULL_FRESH_TOPIC_SECONDS,
                      'meaning': 'Elapsed time only. They may still be thinking or taking a breath.'},
            'boundaries': context.get('participation', {}),
            'actual_actions': context.get('action_continuity', {}),
            'pending_question': context.get('pending_question'),
            'invitations': context.get('invitations'),
            'right_now': context.get('right_now'),
            'dialogue_use': 'Private continuity and feedback, not proof an earlier speaker is present. '
                            'Do not disclose prior personal facts to a changed audience.'}
        self._household_plan(facts, memory, subject_person, now)
        if 'impression' in capabilities:
            from .impersonation import planner_voices
            here = [p for p in people if self.state.present.here(p, now)]
            facts['voices'] = planner_voices(self.state, now, here, private=subject_person is not None)
        return {'turn_id': turn_id, 'facts': facts, 'evidence': evidence, 'capabilities': capabilities,
                'audience': audience, 'subject_person': subject_person, 'revision': agency.revision, 'images': images}

    def _household_plan(self, facts, memory, person, now):
        """Filter conversational suggestions only. Physical target evidence stays intact."""
        if self.state.frozen or self.state.jeopardy.active or self.state.sentry.active:
            return
        from . import household
        habits = self.state.household
        wall = self.state.wall_clock()
        familiar = (facts.get('right_now') or {}).get('familiar') or {}
        view = familiar.get('view') or {}
        avoid = set()
        for word in (familiar.get('talked_about') or {}).get('worn_out', ()):
            avoid.update(household.topics(word))
        for boundary in facts['boundaries'].get('feedback', ()):
            if boundary['action'] in {'topic_closed', 'topic_avoid'}:
                avoid.update(household.topics(boundary['topic']))
        try:
            if (self.tastes_enabled and person and memory.get('person_id') == person
                    and self.state.present.alone_with(person, now)):
                engaged, declined = household.feedback(self.state.store, person, wall)
                avoid.update(declined)
                played = [k for k in engaged if k not in avoid and k != 'pet']
                if played and household.offer_topic(self.state.store, person, played[0], wall):
                    facts['subject']['engaged_on_separate_days'] = played[:1]
                    facts['subject']['meaning'] += ' Past participation can inspire a fresh private angle. It proves no preference.'
            if avoid and facts.get('right_now'):
                facts['right_now'] = dict(facts['right_now'])
                habits.in_picture(facts['right_now'], initiating=True, avoid=avoid)
            background = habits.background | avoid
            facts['room']['objects'] = [r for r in facts['room']['objects']
                                        if household.category(r.get('label')) not in background]
            if not (view.get('new_here') or view.get('gone_from_here')):
                cue = habits.suggestion(now, wall, avoid)
                if cue:
                    facts['room']['unusual'] = cue
        except Exception as exc:
            self.trace.emit('household_failed', error_type=type(exc).__name__)

    def _start_planning(self, job):
        cancel = Cancellation()
        self._planning_cancel = cancel
        def run():
            try:
                self._run_planning(job, cancel)
            except BaseException as exc:  # A planner bug must never take the conversation down.
                with self._lock:  # Back off like any failure; never a paid retry every few seconds.
                    self.state.agency.failed('PlanningCrashed:'+type(exc).__name__, self.trace.clock())
                self.trace.emit('agency_planning_crashed', turn_id=job['turn_id'], error_type=type(exc).__name__)
        thread = threading.Thread(target=run, name='r3x-agency-planner', daemon=True)
        self._planning_thread = thread
        thread.start()

    def _run_planning(self, job, cancel):
        """One planner call, one bounded repair; failure leaves a timed retry, never silence."""
        agency = self.state.agency
        facts = job['facts']
        started = self.trace.clock()
        agency.plan_started = started
        try:
            for attempt in range(2):
                self.trace.emit('model_request', turn_id=job['turn_id'], primary_calls=0,
                    purpose='agency_planning' if attempt == 0 else 'agency_plan_repair',
                    model=self.agency_planner.capability.model, image_count=len(job['images']),
                    reasoning_effort=self.agency_planner.reasoning_effort, goal_trigger=facts.get('goal_trigger'))
                proposed = self.agency_planner.plan(facts, cancel, images=job['images'])
                cancel.check()
                try:
                    with self._lock:
                        if self.closed: raise Cancelled()
                        agency.install(proposed, job['audience'], job['evidence'], job['capabilities'],
                                       job['revision'], self.trace.clock(), subject_person=job['subject_person'],
                                       prepare=job.get('prepare', False))
                    return True
                except ValueError as exc:
                    if str(exc) == 'StaleAgencyPlan': raise Cancelled() from None
                    self.trace.emit('agency_plan_rejected', turn_id=job['turn_id'], attempt=attempt+1,
                        reason=str(exc), proposal=proposed, offered_evidence_ids=list(job['evidence']))
                    if attempt: raise
                    facts = {**facts, 'repair': {'validation_error': str(exc), 'rejected_proposal': proposed,
                        'instruction': 'Correct this proposal. Use only offered evidence and capabilities.'}}
        except Cancelled:
            self.trace.emit('agency_planning_cancelled', turn_id=job['turn_id'])
            if cancel is not self._planning_cancel and cancel.event.is_set():
                raise  # Inline planning inside an opportunity follows that opportunity.
            return False
        except (ValueError, ProviderFailure) as exc:
            with self._lock:
                agency.failed(str(exc), self.trace.clock())
            return False
        finally:
            self.trace.emit('agency_planning_finished', turn_id=job['turn_id'],
                model=self.agency_planner.capability.model, planning_seconds=self.trace.clock()-started)

    def cancel(self, reason='explicit_stop', *, quiet=False) -> None:
        # Stop signals need no lock. Shutdown never waits for a worker that holds the
        # conversation lock (October 12: one stuck there kept Rex from shutting down).
        self._last_cancel = (reason, quiet)
        self._planning_cancel.event.set()
        if self._cancel:
            self._cancel.event.set()
        if not self._lock.acquire(timeout=SHUTDOWN_LOCK_SECONDS if reason == 'shutdown' else -1):
            self.trace.emit('cancel_state_skipped', reason='conversation_lock_held')
        else:
            try:
                self.proactive_hold_until = self.trace.clock()+120
                self._reply_focus = None
                self._previews.clear()
                self._group_turns.recent.clear()
                self.revision += 1
                self._planning_cancel.event.set()
                if self._cancel:
                    self._cancel.event.set()
                if self.state:
                    self.state.initiative.cancel_schedule(reason)
                    self.state.conversation_intent.suspend(reason)
                    self.state.cancel()
                    if quiet and not self.state.frozen:
                        # Same switch the model uses for "stop starting conversations". Direct
                        # questions still get answers; an invitation to talk again resumes him.
                        self.state.initiative.quiet = True
                        self.state.initiative.policy_source = None
                        self.state.initiative.cancel_schedule('initiative_quiet')
            finally:
                self._lock.release()
        self.output.cancel()
        dance = getattr(getattr(self.output, 'robot', None), 'dance', None)
        if dance is not None and reason != 'shutdown':
            dance.stop('stop_phrase')   # "Stop" ends a dance too (it carries on beside the conversation).
        self.trace.emit("cancel", revision=self.revision)
        if quiet and self.state and self.state.initiative.quiet:
            self.trace.emit('initiative_quiet', source='stop_phrase')

    def interrupt_speech(self, word) -> bool:
        """Cut what he is saying so the person can talk over him (owner, October 25: "Hey Rex" or
        "Hey DJ Rex"). Not a stop: no quiet, his goals and questions stand, nothing heard is set
        aside. The reply's own cancellation ends its audio within one playback callback and its
        unsaid phrases with it; a drive the reply started would end too, so the runtime never
        calls this while the wheels run. Takes no lock: it is called from the listening loop."""
        cancel = self._cancel
        speaking = getattr(self.output, 'echo_risk', None)
        if cancel is None or cancel.event.is_set() or not (speaking and speaking()):
            return False
        self._woken = cancel
        cancel.event.set()
        self.proactive_hold_until = max(self.proactive_hold_until, self.trace.clock() + WAKE_HOLD_SECONDS)
        self.trace.emit('speech_interrupted', word=word)
        return True

    def _change_initiative(self, call, snapshot, context, turn_id, cancel, went_silent):
        """Apply conversation_settings now; the snapshot that answers the rest of the turn."""
        from dataclasses import replace
        self.trace.emit("tool_proposed", turn_id=turn_id, call_id=call.call_id, name=call.name,
                        arguments=dict(call.arguments))
        with self._lock:
            cancel.check()
            result = self.state.execute(call, context["state_revision"], cancel, context=context)
            data = result.data if result.outcome == 'ok' else None
            talk = data and data.get('talk')
            if talk in ('quiet', 'silent'):
                self.proactive_hold_until = self.trace.clock() + 120
                self.state.initiative.cancel_schedule('quiet_or_human_floor')
                went_silent[0] = talk == 'silent'
            elif talk and data['was_talk'] in ('quiet', 'silent'):
                self.proactive_hold_until = float('-inf')
            participation = self.state.initiative.context(self.trace.clock())
        self.trace.emit("tool_executed", turn_id=turn_id, request_id=result.request_id, outcome=result.outcome)
        if data:
            self.trace.emit('conversation_settings', talk=participation['talk'], idle_motion=participation['idle_motion'],
                            every_minutes=participation['own_line_every_minutes'],
                            talk_minutes_left=participation['talk_minutes_left'],
                            idle_motion_minutes_left=participation['idle_motion_minutes_left'])
        rest = (' If their words also asked you to do something (move, pose, lights, look, drive), do it now with '
                'its tool, its text saying so; otherwise answer in plain words.')
        lasts = lambda left: f' for about {left} minutes' if left else ' until someone changes it or you restart'
        notes = []
        if data is None:
            notes.append('The change was refused (' + str(result.reason) + '). Answer them normally.')
        elif talk == 'silent':
            # October 3: "Well, you have eyes, don't you?" was taken as a request for quiet and executed
            # without a word; the owner waited 69 seconds. Quiet is always heard.
            notes.append('You have just gone silent: you will say nothing at all, not even answers, until they release '
                         'you' + ('' if participation['talk_minutes_left'] is None else
                                  ' or about ' + str(participation['talk_minutes_left']) + ' minutes pass') +
                         '. Say so in one short sentence, in character, naming what will release you.')
        elif talk == 'quiet':
            notes.append('You have just switched yourself to quiet: you will not start conversations' +
                         lasts(participation['talk_minutes_left']) + ', and you still answer when spoken to. Tell them '
                         'so in one short sentence, in character. If their words were not really a request to stop '
                         'talking, say you may have misread them and that they only need to say you can talk again.')
        elif talk in ('less', 'rare'):
            notes.append('You will now start a line of your own only about once every ' +
                         f"{participation['own_line_every_minutes']:g}" + ' minutes' + lasts(participation['talk_minutes_left'])
                         + '; you still answer whenever spoken to. Say so in one short sentence, in character, the '
                         'spacing in plain words; not silence, just less.')
        elif talk == 'normal' and data['was_talk'] in ('quiet', 'silent'):
            notes.append('You may chime in again: you just switched that back on, so do not ask permission or announce '
                         'it at length.')
        elif talk == 'normal':
            notes.append('You are back to your usual chattiness. Acknowledge it in a few words at most.')
        if data and data.get('idle_motion'):
            notes.append({'calm': 'Your idle fidgeting between lines is now calmer and slower',
                          'still': 'Between lines your arms and visor now stay still and your head only follows people',
                          'lively': 'Your idle movement between lines is now livelier',
                          'normal': 'Your idle movement between lines is back to usual'}[data['idle_motion']] +
                         lasts(participation['idle_motion_minutes_left']) + '; your talking motion is unchanged. '
                         'Mention it in a few words.')
        released = talk == 'normal' and data['was_talk'] in ('quiet', 'silent')
        note = ' '.join(notes) + (rest if released else '')
        # Gone quiet or silent, the next words say so and no tool is offered (paid probe, October 22: given
        # tools, three of four such turns went on to remain_silent and he was never heard). The same for any
        # other change (paid probes, December 5: offered tools, the line came through conversation_feedback,
        # an accent, an empty joint move or hold_arms, which froze arms asked only to move less). Released
        # from quiet or silent, the turn still does the rest ("you can talk again, and raise your visor").
        changed = 'refused' if data is None else 'released' if released else talk if talk in ('quiet', 'silent') else 'changed'
        return replace(snapshot, context={**snapshot.context, 'initiative_changed': changed, 'participation': participation,
                                          'state_revision': result.revision},
                       messages=(*snapshot.messages, {'role': 'developer', 'content': note}))

    def _take_in_named_room(self, result, phrases, cancel, turn_id, worker):
        """Told which room this is, he turns once in place to photograph it from every side (owner, November 22:
        a look-around when he is told a room's name; November 24: "once he knows a place from a particular
        direction he doesn't know it from a different direction"). Only where the spot has photos fewer ways than
        it needs, once a spot per run, after his line has started; a refused or stopped turn is simply left."""
        places, drive = self.state.places, self.output.drive
        kept = (result.data or {}).get('kept') or {}
        if places is None or drive is None or kept.get('outcome') != 'this_spot' or not hasattr(places, 'wants_look_around'):
            return
        spot = places.wants_look_around()
        if spot is None:
            return
        from dataclasses import asdict
        import json
        from .drive import DriveAction, DrivePlan, DriveStep
        plan = DrivePlan(turn_id + ':take_in_room', (DriveStep('look_around'),), 'self_initiated',
                         'photograph the room just named from every side', {}, drive.clock() + 30.)
        action = DriveAction(plan)
        self.output.start_drive(action, phrases, cancel, turn_id)
        while not action.done.wait(.05):
            cancel.check()
            if not worker.is_alive():
                raise ProviderFailure('OutputWorkerStopped')
        receipt = asdict(action.receipt)
        self.trace.emit('room_taken_in', turn_id=turn_id, spot=spot[:8], status=receipt['status'],
                        reason=receipt['reason'], turned_deg=receipt.get('turned_deg'))
        self.history.append({'role': 'developer', 'content':
            'After the room was named he turned once in place to photograph it from every side, so he knows it '
            'from any direction: ' + json.dumps({k: receipt.get(k) for k in ('status', 'reason', 'turned_deg')})})

    def _mode_phrase(self, call, result, context, cancel):
        """A spoken result's line. An accent line is said in that accent's voice. Pride mode coming on
        adds V2's one-shot pose (head right down, visor wide open, hero hand flicked over, held a beat),
        started as the line begins: V2 threw it while the reply was generated; here the switch and its
        line arrive together."""
        text = call.arguments['text']
        if call.name == 'voice_mode' and result.data.get('switch') == 'line':
            from .output import AccentLine
            return AccentLine(text, result.data['mode'])
        if not (call.name == 'voice_mode' and result.data.get('flourish') and context.get('gesture_enabled')):
            return self._felt(call, result.request_id, context, cancel, text) or text
        from .performance import Gesture, Performance
        def valid():
            cancel.check()
            return self.state.voice_modes.on('pride', self.trace.clock())
        return Performance(text, Gesture(result.request_id + ':flourish', 'pride_flourish', 'unfocused', 'normal',
                                         self.trace.clock() + 30), 'with_speech', valid, lambda: None)

    def _felt(self, call, request_id, context, cancel, text=''):
        """A spoken result's line with the feeling it named shown as it is said (owner, November 15:
        news he saves is often the news he feels most about); None for a plain line or no body."""
        expression = call.arguments.get('expression')
        if not expression or getattr(self.output, 'gestures', None) is None:   # The follow-up's context is rebuilt.
            return None
        from .performance import Gesture, Performance
        def valid():
            cancel.check()
            return True
        return Performance(text, Gesture(request_id + ':expression', expression, 'unfocused', 'normal',
                                         self.trace.clock() + 30), 'with_speech', valid, lambda: None)

    def _room_laugh_rank(self, burst, turn_id, cancel):
        """One reply choice about an anonymous sound. No user turn or other actions."""
        from .semantics import validate
        from .laughter import TAGS
        context = {'trigger': 'room_laughter', 'room_laughter': {
            'seconds': round(burst.duration, 2), 'intensity': burst.score}}
        snapshot = Snapshot(self.session_id, turn_id, self.revision, self.history_messages(),
                            context=context, tools_enabled=True)
        self.trace.emit('model_request', turn_id=turn_id, primary_calls=1, purpose='room_laughter',
                        image_count=0, image_bytes=0, context_messages=len(snapshot.messages))
        result = list(self.brain.reply(snapshot, cancel))
        cancel.check()
        if len(result) != 1 or not isinstance(result[0], ToolCall):
            raise ValueError('ExpectedLaughDecision')
        call = result[0]
        if call.name == 'remain_silent':
            return None
        if call.name != 'react':
            raise ValueError('UnexpectedLaughTool')
        validate(call.name, call.arguments)
        ranks = [i for i, tag in enumerate(TAGS) if call.arguments['phrase'] == '[' + tag + ']']
        if not ranks:
            raise ValueError('ExpectedWordlessLaugh')
        return min(ranks, key=lambda i: abs(i - burst.rank))

    def answer_laugh(self, burst, available):
        """Play a preauthorized reply or ask the conversation owner about a new laugh."""
        exchange = self.state.laughter
        if not self._processing.acquire(blocking=False):
            return
        cancel = Cancellation()
        said = Delivery()
        turn_id = uuid4().hex
        try:
            with self._lock:
                if (self.closed or self._cancel or not self.state.can_laugh() or not available()
                        or not exchange.claim(burst, self.revision, cancel)):
                    return
                self._cancel, self._delivery = cancel, said
                if self.room_sounds:
                    self.room_sounds.laugh_claimed(burst.end)
                self._capture_end = burst.end
                cancel.guard = available
                cancel.committed = lambda: said.first_audio_at is not None
                rank = min(4, burst.rank) if exchange.choice == 'chuckle_once' else burst.rank
            if exchange.choice == 'ask':
                turn_id = exchange.turn_id
                try:
                    rank = self._room_laugh_rank(burst, turn_id, cancel)
                except Cancelled:
                    raise
                except Exception as exc:
                    self.trace.emit('provider_failed', capability='laugh_decision', error_type=type(exc).__name__)
                    exchange.end('decision_failed')
                    return
                self.trace.emit('laugh_decision', turn_id=turn_id, capture_id=exchange.review_capture_id,
                                choice='silent' if rank is None else 'join')
                if rank is None:
                    exchange.end('no_laugh_chosen')
                    return
            cancel.check()
            take = self.ranked_laugh(rank)
            if not take:
                exchange.end('take_unavailable')
                return
            number, line = take
            self.trace.emit('laugh_selected', turn_id=turn_id, source_turn=exchange.turn_id,
                            epoch=burst.epoch, onset=burst.start, end=burst.end, active=burst.duration,
                            level=burst.level, pulses=burst.pulses, confidence=burst.confidence,
                            intensity=burst.score, requested_step=rank+1, clip=number)
            phrases = Queue()
            put_phrase(phrases, line, cancel)
            put_phrase(phrases, None, cancel)
            self.output.run(phrases, cancel, turn_id, said)
            with self._lock:
                if (said.status == 'completed' and said.medium == 'audio' and said.completed_reaction
                        and not said.underruns
                        and said.first_audio_at is not None and said.completed_at is not None
                        and not cancel.event.is_set()):
                    if not exchange.delivered(burst, said.completed_reaction, said.completed_at, cancel):
                        return
                    self.state.mood.laughed_together(turn_id, said.completed_reaction)
                    self.state.director.amused(said.completed_at)
                    self.last_interaction_at = said.completed_at
                    self.trace.emit('laugh_delivered', turn_id=turn_id, tag=said.completed_reaction,
                                    onset_to_audio=said.first_audio_at-burst.start,
                                    end_to_audio=said.first_audio_at-burst.end, underruns=said.underruns)
                else:
                    exchange.end('incomplete')
        except Cancelled:
            exchange.end('interrupted')
        except Exception as exc:
            exchange.end('failed')
            self.trace.emit('provider_failed', capability='laugh_playback', error_type=type(exc).__name__)
        finally:
            with self._lock:
                if self._cancel is cancel:
                    self._cancel = self._delivery = None
                if self._woken is cancel:
                    self._woken = None
            self._processing.release()

    def _room_sound(self, now, *, take=False, token=None):
        state = self.state
        if not self.room_sounds or not state or state.frozen or state.sentry.active or state.jeopardy.active:
            return None
        if state.initiative.silent or state.initiative.quiet:
            return None
        from . import parlor
        sound = self.room_sounds.recent(now, token=token)
        if not sound or parlor.on(state.store, self.session_id):
            return None
        return self.room_sounds.recent(now, take=True, token=sound.token) if take else sound

    # ---- What he feels like doing (director.py; owner, December 23) ----
    def quiet_for(self, now):
        return now - max(self.last_trusted_speech_at, self.last_interaction_at)

    def _director_heard(self, heard, delivery, calls, opportunity, step, private_game):
        """A line of his was heard: was it a joke waiting for its laugh, and was it his own idea?"""
        director = self.state.director
        now = delivery.completed_at or self.trace.clock()
        invited = any(isinstance(c.arguments, dict) and c.arguments.get('if_they_laugh') for c in calls)
        joke = bool(delivery.medium == 'audio' and not private_game and not heard.rstrip().endswith('?')
                    and (invited or (step or {}).get('joke') or any(c.name == 'tell_joke' for c in calls)))
        own = (step.get('director') or 'aim') if step else None
        with self._lock:
            if opportunity is not None and opportunity.kind == 'visual_arrival':
                director.arrived(now)
            director.said(heard, now, joke=joke, own=own, person=(step or {}).get('subject_person'))
        if step and step.get('opener'):
            from . import parlor
            try:
                with self.state.store.transaction() as conn:
                    parlor.opener_used(conn, step['opener'], self.state.wall_clock())
            except Exception as exc:
                self.trace.emit('state_finalize_failed', turn_id='opener', error_type=type(exc).__name__)

    def feel_like(self, now, quiet, company):
        """The director's turn, once nothing pressing is waiting. True when a beat is ready to run now."""
        from . import director as directing, moves, parlor
        state = self.state
        director = state.director
        with self._lock:
            if director.settled:
                rows, director.settled = director.settled, []
                try:
                    with state.store.transaction() as conn:
                        directing.save(conn, rows)
                except Exception as exc:
                    self.trace.emit('state_finalize_failed', turn_id='director', error_type=type(exc).__name__)
            if (director.joke or director.owed) and state.present.smiled_at_last_line():
                director.amused(now)
            said = state.present.last_rex or {}
            # Company slows him down for people talking to each other, never for someone he is getting to know.
            decision = director.tick(now, quiet, company=company and acquaintance.newcomer(state, now) is None, uncertain=bool(state.present.empty_views >= 8),
                                     question=bool(said.get('question') and state.present.speech_at < said['at']),
                                     playing=bool(director.wait is None and not state.present.unanswered
                                                  and parlor.on(state.store, self.session_id)))
            if decision in (None, 'cue', 'wince'):
                cue = director.cue(now, decision) if decision else None
            else:
                cue = None
                options, person = moves.offered(state, self.session_id, now, human_turns=self.human_turns, rng=director.rng)
                if person and person != director.speaking_to:
                    director.speaking_to = person
                    director.outcomes.setdefault(person, directing.load(state.store, person))
                playing = state.present.unanswered < directing.IGNORED_LINES and parlor.on(state.store, self.session_id)
                if decision == 'act' and (sound := self._room_sound(now)):
                    options.append(directing.Move('sound',
                        'If it fits, make one brief observation or ask about room_sound. '
                        'Leave it alone if intrusive or uncertain. No guessing who made it.',
                        marks={'sound_token': sound.token}))
                if not playing and state.agency.idea_waiting(now) and state.agency.subject_present(now):
                    options.append(directing.Move('aim', ''))
                move = (director.dud(now) if decision == 'dud' else director.pick_up(now) if decision == 'pick_up'
                        else director.choose(options, now))
                if move is None:
                    director.acted('nothing', quiet)
                    return False
                levels = {name: round(director.level(name, now), 2) for name in (*directing.HALF_LIFE, 'boredom')}
                self.trace.emit('director_move', move=move.kind, quiet=round(quiet, 1), unanswered=state.present.unanswered,
                                feelings=levels, offered=sorted({o.kind for o in options}))
                if move.kind == 'aim':
                    return True
                if move.kind == 'company':
                    cue = director.cue(now)
                    director.acted('company', quiet)
                else:
                    return state.agency.insert_beat(move.direction, now, kind=move.kind_of_beat, director=move.kind,
                        scope='audience' if move.private else 'general', subject_person=person if move.private else None,
                        joke=move.joke, purpose='It was what I felt like doing.', **move.marks)
        if cue:
            self._flicker(*cue)
        return False

    def _flicker(self, name, primitive, size, sound):
        """A feeling shows for a moment with no words and no model call."""
        if getattr(self.output, 'gestures', None) is None or not self._processing.acquire(blocking=False):
            return
        cancel, turn_id = Cancellation(), 'feeling-' + uuid4().hex[:12]
        said = Delivery() if sound else Delivery(status='suppressed', medium='none')
        try:
            with self._lock:
                if self.closed or self._cancel is not None:
                    return
                self._cancel = cancel
                heard_from = self._latest_speech
            from .performance import Gesture, Performance
            def still_quiet():
                return self._latest_speech == heard_from and not self.closed
            cancel.guard = still_quiet
            gesture = Gesture(turn_id, primitive, 'unfocused', size, self.trace.clock() + 8.)
            phrases = Queue()
            put_phrase(phrases, Performance(sound, gesture, 'with_speech', still_quiet, lambda: None), cancel)
            put_phrase(phrases, None, cancel)
            self.trace.emit('director_cue', turn_id=turn_id, cue=name, expression=primitive, sound=sound or None)
            self.output.run(phrases, cancel, turn_id, said)
        except Cancelled:
            pass
        except Exception as exc:
            self.trace.emit('director_cue_failed', turn_id=turn_id, error_type=type(exc).__name__)
        finally:
            with self._lock:
                if self._cancel is cancel:
                    self._cancel = None
            self._processing.release()

    def _say_saved(self, text, turn_id):
        """Say one of the code's own lines, from its saved audio when there is any: no model call.
        (Delivery, error type or None), or None when he is mid-turn or closed and nothing was tried.
        A heard line joins the history, so the conversation knows he said it."""
        line_cancel, said = Cancellation(), Delivery()
        with self._lock:
            if self.closed or self._cancel is not None:
                return None
            self._cancel = line_cancel
        phrases, error = Queue(), None
        try:
            line = text
            if self.canned:
                from .startup_audio import Prerecorded
                line = Prerecorded(text, self.canned(text, line_cancel))   # Saved at startup (warm).
            put_phrase(phrases, line, line_cancel)
            put_phrase(phrases, None, line_cancel)
            self.output.run(phrases, line_cancel, turn_id, said)
        except Cancelled:
            pass
        except Exception as exc:
            error = type(exc).__name__
        finally:
            with self._lock:
                if self._cancel is line_cancel:
                    self._cancel = None
        if error is None and said.completed_text:
            self.history.append({'role': 'assistant', 'phase': 'final_answer', 'content': ' '.join(said.completed_text)})
        return said, error

    def _say_out_of_credit(self, turn_id, reason):
        """The saved line saying a service is out of credit, at most every CREDIT_NOTICE_SECONDS.
        Whether it was heard."""
        now = self.trace.clock()
        if now - self._credit_said.get(reason, float('-inf')) < CREDIT_NOTICE_SECONDS:
            return False
        outcome = self._say_saved(CREDIT_LINES[reason], turn_id + ':credit')
        if outcome is None:
            return False
        self._credit_said[reason] = now
        said, error = outcome
        if error:
            self.trace.emit('credit_notice', turn_id=turn_id, reason=reason, status='unspoken', error_type=error)
            return False
        self.trace.emit('credit_notice', turn_id=turn_id, reason=reason, heard=bool(said.completed_text))
        return bool(said.completed_text)

    def say_notice(self, text, kind, **facts):
        """A hardware notice at an idle moment (a depth sensor lost or back; owner, November 15): one of
        the code's own lines, no model call. Never over a turn in progress. Whether it was heard:
        None when he was busy and nothing was tried, False when it was started and not heard."""
        if not self._processing.acquire(blocking=False):
            return None
        try:
            turn_id = kind + '-' + uuid4().hex[:12]
            outcome = self._say_saved(text, turn_id)
            if outcome is None:
                return None
            said, error = outcome
            heard = error is None and bool(said.completed_text)
            self.trace.emit('hardware_notice', turn_id=turn_id, kind=kind, text=text, heard=heard,
                            **({'error_type': error} if error else {}), **facts)
            return heard
        finally:
            self._processing.release()

    def _say_stopped(self, turn_id):
        """Confirm a spoken stop that halted the wheels. October 16 (3af18a12): told to stop
        mid-drive, nothing said he had heard. A further stop cuts this line too."""
        line_cancel, said = Cancellation(), Delivery()
        with self._lock:
            if self.closed or self._cancel is not None:
                return
            self._cancel = line_cancel
        phrases = Queue()
        try:
            put_phrase(phrases, STOPPED_LINE, line_cancel)
            put_phrase(phrases, None, line_cancel)
            self.output.run(phrases, line_cancel, turn_id + ':stopped', said)
        except Cancelled:
            pass
        except Exception as exc:
            self.trace.emit('stop_acknowledgment_failed', turn_id=turn_id, error_type=type(exc).__name__)
        finally:
            with self._lock:
                if self._cancel is line_cancel:
                    self._cancel = None
        self.trace.emit('stop_acknowledged', turn_id=turn_id, heard=bool(said.completed_text))
        if said.completed_text:
            self.history.append({'role': 'assistant', 'phase': 'final_answer', 'content': ' '.join(said.completed_text)})
            self.history.append({'role': 'developer', 'content':
                'Rex said the line above because he was told to stop while driving; the wheels stopped.'})

    def _game_parts(self, parts, text, phrases, cancel):
        """Queue a game move in order (sounds, his words, code's facts, the clue); returns the line whose
        hearing starts the answer clock, or None."""
        from .output import Sound
        opening = None
        for kind, value in parts:
            if kind == 'model':
                if isinstance(text, str) and text.strip():
                    put_phrase(phrases, text, cancel)
            elif kind == 'sound':
                pcm = self.state.jeopardy.sound(value)
                if pcm:
                    put_phrase(phrases, Sound(value, pcm), cancel)
                else:
                    self.trace.emit('sound_missing', sound=value)
            else:
                put_phrase(phrases, value, cancel)
                if kind == 'open':
                    opening = value
        return opening

    def _game_delivered(self, opening, delivery, paused):
        """The answer clock starts only once the clue (or a rebound's call) was heard to its end; a clock this
        turn paused runs on (V2 review, September 7: a clue nobody heard left a clock running)."""
        from .output import plain_text
        with self._lock:
            game = self.state.jeopardy
            if opening is not None:
                heard = plain_text(opening) in delivery.completed_text
                if heard:
                    game.heard(opening, self.trace.clock())
                self.trace.emit('jeopardy_clue', heard=heard, status=delivery.status)
            if paused:
                game.resume(self.trace.clock())

    def game_tick(self, now: float, speech_in_flight: bool):
        """The game's own clock, in place of his initiative: time's up, a cut-off clue said again, or a game
        nobody is playing any more (owner, October 26). Code's lines only, no model call."""
        if self.state is None or not self.state.jeopardy.active or self.closed:
            return None
        if not self._processing.acquire(blocking=False):
            return None
        line_cancel, said = Cancellation(), Delivery()
        opening = None
        try:
            with self._lock:
                if self._cancel is not None:
                    return None
                parts = self.state.jeopardy.tick(now, speech_in_flight)
                if parts is None:
                    return None
                # Committed: what is said now is what the game did, so speech starting meanwhile does not
                # cut it before it is heard (a stop still does).
                self._capture_end = float('inf')
                if not parts:
                    self.trace.emit('jeopardy', status='ended', reason='nobody_playing')
                    self.history.append({'role': 'developer', 'content':
                        'The Jeopardy game ended by itself: nobody had spoken for ten minutes.'})
                    return None
                self._cancel = line_cancel
            turn_id = 'jeopardy-' + uuid4().hex[:12]
            self.trace.emit('jeopardy_tick', turn_id=turn_id, parts=parts)
            phrases = Queue()
            try:
                opening = self._game_parts(parts, None, phrases, line_cancel)
                put_phrase(phrases, None, line_cancel)
                self.output.run(phrases, line_cancel, turn_id, said)
            except Cancelled:
                pass
            except Exception as exc:
                self.trace.emit('jeopardy_tick_failed', turn_id=turn_id, error_type=type(exc).__name__)
            finally:
                with self._lock:
                    if self._cancel is line_cancel:
                        self._cancel = None
            if opening is not None:
                self._game_delivered(opening, said, False)
            if said.completed_text:
                self.history.append({'role': 'assistant', 'phase': 'final_answer', 'content': ' '.join(said.completed_text)})
            self.last_interaction_at = self.trace.clock()
            return said
        finally:
            self._processing.release()

    def reply_focus(self, now):
        focus = self._reply_focus
        return focus if focus and focus.active(now) else None

    def _same_fragment_voice(self, fragment, observation, context):
        """A failed onset comparison alone cannot join two people's source turns."""
        voice = fragment['voice']
        if voice and distinct_voice(voice, observation):
            return False
        if not self.state or not fragment['current']:
            return True
        before, after = fragment['current'][4], self.state.current[4]
        if before.speaker_id and after.speaker_id:
            return before.speaker_id == after.speaker_id
        if not (before.speaker_id or after.speaker_id or context.get('group_conversation')):
            # Preserve an ordinary anonymous speaker's unfinished thought without
            # requiring a biometric match when the microphone lacks evidence.
            if voice and not voice.embedding and not observation.embedding and not (voice.mixed or observation.mixed):
                return True
        return self.state.tracker.same_voice(voice, observation)

    def finish_preview(self, preview: VoicePreview, voice: VoiceObservation | None):
        with self._lock:
            if not preview.pending:
                return
            preview.voice, preview.pending = voice, False
            if preview in self._previews:
                self._check_continuation()

    def _check_continuation(self):
        """Called under the session lock, including when ASR arrives after the next onset."""
        cancel = self._cancel
        if not cancel:
            return
        if cancel.event.is_set() or cancel.is_committed():
            cancel.checking_voice.clear()
            return
        end = self._capture_end
        if self._resumed_speech <= end:
            return
        if (self._reply_voice and self._uncompared_speech <= end
                and (self._resumed_speech <= end + FRAGMENT_JOIN_SECONDS
                     or self._kept_through > end)):
            # The first switch must arrive within five seconds. Once protected,
            # check every later onset against the original voice, even during
            # a long generation. Chatter alone must not time out the reply.
            for sample in self._previews:
                if sample.at <= self._kept_through:
                    continue
                if sample.pending:
                    cancel.checking_voice.set()
                    if cancel.is_committed():
                        cancel.checking_voice.clear()
                    return
                if not distinct_voice(self._reply_voice, sample.voice):
                    break
                self._kept_through = sample.at
                self.trace.emit('reply_kept', reason='different_voice', source_end=end, onset=sample.at)
            else:
                if self._kept_through > end:
                    cancel.checking_voice.clear()
                    return
        if cancel.is_committed():
            cancel.checking_voice.clear()
            return
        self._yielded = True
        cancel.event.set()
        cancel.checking_voice.clear()
        self.trace.emit("reply_yielded", reason="user_resumed_speaking")

    def note_speech(self, ended_at: float, sustained: bool = True, *, preview: VoicePreview | None = None) -> None:
        """Yield an unheard reply to resumed, non-echo microphone speech.

        This is not an explicit stop: keep revision, pending questions, and the
        original user history so the continuation can be understood normally.
        Only sustained speech yields, except for a distinctly different voice
        during the reply window. September 28: single noise frames that ASR
        heard as "Oh." cancelled five unheard replies in a row; the noise still
        becomes its own turn, it just no longer silences the answer before it.
        """
        with self._lock:
            self._latest_speech = max(self._latest_speech, ended_at)
            if not sustained:
                return
            if self.state and ended_at > self._resumed_speech:
                self.state.initiative.cancel_schedule("human_speech")
            self._reply_focus = None
            self._resumed_speech = max(self._resumed_speech, ended_at)
            if preview is None:
                self._uncompared_speech = max(self._uncompared_speech, ended_at)
            elif not self._previews or self._previews[-1] is not preview:
                self._previews.append(preview)
            self._previews = [p for p in self._previews if ended_at - p.at <= FRAGMENT_JOIN_SECONDS]
            self._check_continuation()

    def check_opportunity(self):
        cancel_output = False
        with self._lock:
            audible = self._cancel is not None and self._cancel.is_committed()
            if self._opportunity_guard and self._cancel and not self._cancel.event.is_set() and not audible and not self._opportunity_guard():
                self._cancel.event.set()
                cancel_output = True
        if cancel_output: self.output.cancel()

    def close(self) -> None:
        self.closed = True
        self.cancel('shutdown')
        self.join_planning(2.)
        for adapter in (getattr(self.output,"attention",None),getattr(self.output,"gestures",None),getattr(self.output,"inspection",None)):
            if adapter is not None:
                adapter.close()

    def observe_attention(self, frame):
        """Publish explicit simulated perception through the owner, never from model text."""
        with self._lock:
            if self.closed or self.state is None or self.state.frozen or (getattr(self.output, 'attention', None) is None and getattr(self.output,'gestures',None) is None):
                raise ValueError('AttentionUnavailable')
            self.state.attention.scene.publish(frame)
            self.state.attention.context()
            self.trace.emit('attention_frame', observation_id=frame.observation_id,
                            view_epoch=frame.view_epoch, target_count=len(frame.targets), medium=frame.medium)

    def history_messages(self):
        return self.history.messages()

    def _send_photo(self, call, images, turn_id):
        """The picture a look just took goes to the owner's phone with Rex's caption (owner, November 26: "go see if
        the dog's on the couch"). Returns the line to say: his own once ntfy took it, a plain one if it did not,
        never one that says it went before it did."""
        import base64
        push, image = getattr(self, 'photo_push', None), images[0] if images else None
        sent = {'outcome': 'unavailable'}
        if push is not None and image is not None and ',' in image.data_url:
            try:
                photo = base64.b64decode(image.data_url.split(',', 1)[1])
                sent = push.send('Rex', call.arguments['caption'], photo, priority='default', tags='camera')
            except Exception as exc:
                sent = {'outcome': 'failed', 'error': type(exc).__name__}
        ok = sent.get('outcome') == 'sent'
        self.trace.emit('photo_sent' if ok else 'photo_not_sent', turn_id=turn_id,
                        **{k: v for k, v in sent.items() if k in ('outcome', 'status', 'error')})
        self.history.append({'role': 'developer', 'content': ('Photo sent to the owner\'s phone, captioned: '
                             + call.arguments['caption']) if ok else 'The photo did not reach the owner\'s phone.'})
        if ok:
            return call.arguments.get('text')
        return PHOTO_FAILED_LINE

    def _perform_impression(self, data, phrases, delivery, cancel, worker, turn_id):
        """Intro in Rex's voice, the prepared take in the cloned voice, then the outro.

        Preparation starts at once so Rex's own intro covers the engine. The take is
        awaited before it is queued: a failed render gets a fixed cover line (like a
        failed movement), never a half-rendered impression or a silent turn.

        An impression beat of his own (October 23) has nobody waiting, so its take is
        rendered before he says a word and the bit plays straight through; a failed render
        there says nothing at all. On a person's turn the thinking chirps fill any wait after
        his line, for a cameo as for a request: live, takes needed 13-31 s to render.
        """
        from .impersonation import CloneReference, VoiceReference
        from .output import ClonedPhrase
        if data.get('engine') == 'elevenlabs':
            # The speaker's own clone (November 19); its first take uploads their recording.
            take = self.output.voice_clones.prepare(data['script'],
                CloneReference(data['voice'],data['subject'],data.get('clone_audio')))
        else:
            reference = VoiceReference(data['reference_wav'],data['reference_text'],data['voice'],data['subject'])
            take = self.output.cloner.prepare(data['script'],reference)
        record = {'take':take,'data':data,'status':'preparing','heard_before':len(delivery.completed_text)}
        self.trace.emit('impression_started',turn_id=turn_id,voice=data['voice'],subject=data['subject'],
                        requested=data['requested'],occasion=data.get('occasion'),words=len(data['script'].split()),
                        script_capped=data['script_capped'])
        delivery.status, delivery.medium = 'requested', 'audio'
        try:
            if data.get('occasion') == 'beat':
                rendered = self.output.await_take(take,cancel,filler=False)
                record['stats'] = dict(take.stats)
                if not rendered:
                    record['status'] = 'failed'
                    record['error'] = take.error
                    self.trace.emit('impression_failed',turn_id=turn_id,voice=data['voice'],reason=take.error)
                    delivery.status, delivery.medium = 'suppressed', 'none'
                    return record
                for phrase in (data['intro'], ClonedPhrase(data['script'],take,data['voice']), data['outro']):
                    if phrase:
                        put_phrase(phrases,phrase,cancel)
                record['status'] = 'queued'
                return record
            if data['intro']:
                heard = len(delivery.completed_text)
                put_phrase(phrases,data['intro'],cancel)
                while len(delivery.completed_text) <= heard:
                    cancel.check()
                    if not worker.is_alive() or delivery.error:
                        raise ProviderFailure('OutputWorkerStopped')
                    time.sleep(.02)
            rendered = self.output.await_take(take,cancel,filler=True)
            record['stats'] = dict(take.stats)
            if not rendered:
                record['status'] = 'failed'
                record['error'] = take.error
                self.trace.emit('impression_failed',turn_id=turn_id,voice=data['voice'],reason=take.error)
                put_phrase(phrases,"Huh. My impression module just blew a fuse. We'll try that one again later.",cancel)
                return record
            record['heard_before'] = len(delivery.completed_text)
            put_phrase(phrases,ClonedPhrase(data['script'],take,data['voice']),cancel)
            record['status'] = 'queued'
            if data['outro']:
                put_phrase(phrases,data['outro'],cancel)
            return record
        except BaseException:
            take.close()
            raise

    def _finish_impression(self, record, delivery, turn_id):
        """Only completed cloned audio counts as a performed impression. Returns whether it was."""
        import json
        from .output import plain_text
        data = record['data']
        take = record['take']
        take.close()
        heard = ' '.join(delivery.completed_text[record['heard_before']:])
        performed = record['status']=='queued' and plain_text(data['script']).split() and \
            ' '.join(plain_text(data['script']).split()) in heard
        self.trace.emit('impression_done',turn_id=turn_id,voice=data['voice'],subject=data['subject'],
                        requested=data['requested'],occasion=data.get('occasion'),performed=bool(performed),status=record['status'],
                        reason=record.get('error'),delivery_status=delivery.status,**record.get('stats',{}))
        if performed and self.state:
            with self._lock:
                self.state.impressions.record(data['voice'],data['subject'],data['script'],data['requested'],self.trace.clock())
            occasion = {'requested':'requested','cameo':'spontaneous cameo','beat':'your own impression beat'}.get(
                data.get('occasion'), 'requested' if data['requested'] else 'spontaneous cameo')
            self.history.append({'role':'developer','content':'Impression performed: the line '+json.dumps(data['script'])+
                ' was spoken in '+data['subject']+"'s cloned voice ("+occasion+
                '). It is parody you performed, not something they said and not a fact about them.'})
        elif record['status']=='failed':
            # The cause stays in the trace: Rex does not explain keys, credit or engines (November 19 run).
            self.history.append({'role':'developer','content':'The impression of '+data['subject']+
                ' did not play; '+('nothing was said.' if data.get('occasion')=='beat' else 'only the cover line was spoken.')+
                ' Do not explain or guess why.'+(' Their recording is kept, so asking again goes straight to the bit.'
                if data.get('engine')=='elevenlabs' else '')})
        return bool(performed)

    def process_turn(self, capture: Capture, transcript: Transcript, submitted_revision: int, observation=None, faces=(), *, latest_faces=None, queued_turns=None) -> Delivery:
        return self._process(capture,transcript,submitted_revision,observation,faces,
                             latest_faces=latest_faces, queued_turns=queued_turns)

    def process_opportunity(self, event, submitted_revision, still_valid, *, planning_only=False):
        return self._process(None,None,submitted_revision,faces=event.faces,opportunity=event,still_valid=still_valid,
                             planning_only=planning_only)

    def _process(self, capture, transcript, submitted_revision, observation=None, faces=(), opportunity=None, still_valid=None, latest_faces=None, planning_only=False, queued_turns=None):
        if not self._processing.acquire(blocking=False):
            raise RuntimeError("Only one conversation owner may process turns")
        worker = None
        delivery = Delivery()
        turn_id = uuid4().hex
        began = self.trace.clock()
        from .proactive import OpportunityCancellation
        cancel = OpportunityCancellation(still_valid) if opportunity else Cancellation()
        cancel_reason = [None]  # Why a human reply was withheld; always traced.
        # Owner rule: audible speech finishes unless explicitly stopped.
        cancel.committed = lambda: delivery.first_audio_at is not None
        source_session = opportunity.session_id if opportunity else capture.session_id
        source_id = opportunity.event_id if opportunity else capture.capture_id
        source_end = opportunity.at if opportunity else capture.ended_at
        speech_end = None if opportunity else capture.speech_ended_at
        model_at = None
        first_token_at = None
        first_output_at = None
        model_error = None
        question = None
        memory_selected = None
        message_selected = None
        observation_selected = None
        def refresh_current_view(context):
            if latest_faces is None or opportunity or not self.state:
                return
            from .face_attribution import public_face
            from .faces import fresh
            now = self.trace.clock()
            rows = latest_faces(now)
            people = {p['id'] for p in self.state.store.people()}
            visible = []
            for row in rows:
                if not fresh(row, now) or row.get('face_epoch',0) < self.state.min_face_epoch:
                    continue
                face = public_face(row)
                if face.get('identity') not in people:
                    face['identity'] = None
                    face['evidence'] = 'face_unresolved'
                visible.append(face)
            context['current_view'] = {'sampled_at':now,'faces':visible, 'meaning':GUIDE['current_view']}
            self.trace.emit('reply_visual_context',turn_id=turn_id,**context['current_view'])
            self.state.note_audience(context)   # The same visit survives a restarted face track.

        def observation_ready():
            # Camera/feed freshness authorizes starting this remark. Ordinary
            # scene movement or cue expiry must not interrupt words already audible.
            if delivery.first_audio_at is not None:
                return True
            ready = self.state.observation_available(observation_selected,
                                                     opportunity.faces if opportunity else faces)
            if not ready and not cancel.event.is_set():
                self.trace.emit('observation_output_rejected', turn_id=turn_id,
                                cue_id=observation_selected['cue_id'],
                                reason='observation_changed_or_expired_before_speech')
            return ready
        attention_intent = None
        performance_gesture = None
        light_request = None
        visual_selected = None
        visual_proposed_text = None
        action_started = False
        state_started = False
        opportunity_attempted = False
        drive_action = None
        drive_noted = False
        invitation_proposal = None
        schedule_proposal = None
        schedule_accepted = False
        schedule_guard = None
        schedule_action_ok = True
        agency_step = None
        went_dark = [False]   # The visor shut over his eyes this turn.
        agency_revision_reason = None
        agency_deferred = False
        context = {}
        driving = [False]   # A drive plan is running: the private-memory guard waits for speech.
        calls = []
        streamed = {}   # call_id -> reply-tool text already queued for speech while it streamed.
        motion_words = None
        def before_motion(phrase):
            nonlocal motion_words
            if opportunity:
                return phrase
            from .tool_text import motion_opening
            words, key = motion_opening(phrase, self._motion_openers)
            if key:
                motion_words = (words, key)
            return words
        streamed_phrases = {}   # call_id -> how many phrases of that text were queued.
        fortunes = set()   # call_ids of tell_fortune, run as animate_lights: their line is the fortune teller's voice.
        phrases = None
        finishing = False   # Words already streamed to the voice finish although the turn failed.
        laugh_choice = None
        requested_material = []
        setback = [False]   # A refused move, failed look or rejected tool this turn: no joke material.
        action_outcome = None
        impression = None
        sitting_line = None   # A repeat-after-me line said this turn (owner, November 19).
        sitting_note = None
        offered_dream = None
        dream_exchange = False
        self_talk = bool(opportunity and opportunity.kind == 'self_talk')
        company_change = self_talk or bool(opportunity and opportunity.kind == 'welcome_back')
        offered_at = None
        wonder_person = None   # Whose private audience a "what if" beat was asked in.
        shutdown_requested = False
        music_cue = None          # 'start' or 'resume': the music after this turn's line (owner, November 18).
        sentry_requested = None   # The checked sentry_mode plan, started once this turn ends.
        from .sentry import SENTRY_KINDS
        sentry_kind = bool(opportunity and opportunity.kind in SENTRY_KINDS)   # Speaking for the guard.
        sentry_reply = None
        noise_after = None   # A yielded request this untrusted sound came right after: it is answered instead.
        # Jeopardy (owner, October 26): a game on when the turn began, its clock paused while Rex handles the
        # turn, and the line whose hearing starts the answer clock.
        game_on = bool(self.state is not None and not opportunity and self.state.jeopardy.active)
        game_paused = False
        game_open = None
        twenty_proposal = None
        review_note = None
        try:
            with self._lock:
                if self.closed or source_session != self.session_id or submitted_revision != self.revision:
                    self.trace.emit("turn_rejected", capture_id=source_id, reason="stale")
                    delivery.status = "rejected"
                    return delivery
                # A rejected sound (often a motor transcribed as "Okay.") has
                # no conversational floor and cannot cancel the joke's invitation.
                if (self.ranked_laugh and self.state.laughter and not planning_only
                        and (opportunity or (transcript.trusted and transcript.text.strip() and not capture.echo_risk))):
                    self.state.laughter.end('next_turn')
                self._cancel = cancel
                self._delivery = delivery
                self._opportunity_guard = still_valid if opportunity else None
                self._proactive_delivery = delivery if opportunity else None
                self._audience_bound_output = False
                self._yielded = False
                self._kept_through = source_end
                self._reply_voice = None
                self._capture_end = opportunity.speech_marker if opportunity else float("inf")
                if opportunity and not sentry_kind and self.state and self.state.initiative.floor_held(self.trace.clock()):
                    cancel.check()
                    delivery.status,delivery.medium = 'suppressed','none'
                    self.trace.emit('proactive_deferred',event_id=opportunity.event_id,reason='human_floor_held')
                    return delivery
                if opportunity and self.state and not planning_only and not sentry_kind:
                    self.state.initiative.attempted(opportunity)
                    opportunity_attempted = True
                if opportunity and self._latest_speech!=opportunity.speech_marker: cancel.event.set()
                cancel.check()
            if opportunity:
                self.trace.emit('agency_preparation' if planning_only else 'proactive_turn',turn_id=turn_id,event_id=opportunity.event_id,kind=opportunity.kind,
                    face_track_id=opportunity.target_track,person_id=opportunity.person_id,revision=self.revision)
            else:
                self._utterance = None   # Set once this turn's words enter the conversation.
                self.trace.emit("turn", turn_id=turn_id, capture_id=capture.capture_id, parent_capture_id=capture.parent_capture_id,
                            original_text=transcript.text, min_confidence=transcript.min_confidence, avg_logprob=transcript.avg_logprob,
                            trusted=transcript.trusted, speaker="unresolved", revision=self.revision)
            if not opportunity:
                self.resolved_audio_at = max(self.resolved_audio_at, source_end)
            if not opportunity and (capture.echo_risk or not transcript.text.strip()):
                delivery.status = "rejected"
                self.trace.emit("turn_rejected", turn_id=turn_id,
                                reason="echo_risk" if capture.echo_risk else "empty_transcript")
                return delivery
            # Syntax-only emergency control. No names/facts are parsed in Python.
            if not opportunity and interrupt_command(transcript):
                self.cancel(quiet=is_quiet_command(transcript.text))
                delivery.status = "interrupted"
                return delivery
            context = {}
            if self.state:
                with self._lock:
                    cancel.check()
                    if opportunity:
                        if self.state.initiative.quiet and not sentry_kind:   # An alarm is not chiming in.
                            raise ProviderFailure('InitiativeQuietRequested')
                        context = self.state.opportunity_context(
                            opportunity, advance_memory_cursor=not planning_only and not company_change)
                    else:
                        observation = observation or VoiceObservation(self.state.tracker.namespace)
                        if game_on:
                            self.state.jeopardy.pause(self.trace.clock())
                            game_paused = True
                            if transcript.trusted:
                                self.state.jeopardy.heard_people(speech_end)
                        attribution = self.state.begin(turn_id,capture,transcript,observation,faces)
                        context = self.state.context(faces)
                        owed = self._fragment
                        if (not transcript.trusted and self._owed_reply and owed and owed.get('current')
                                and -CAPTURE_EDGE_SLACK <= capture.started_at - owed['end'] <= FRAGMENT_JOIN_SECONDS
                                and self.history.turns and self.history.turns[-1] is owed['exchange']
                                and all(m.get('role') in {'user', 'developer'} for m in owed['exchange'])):
                            # October 25 (c5ad0deb): "Jeremy Thomas is a major volleyball celebrity..." yielded to a
                            # half-second "Oh." (0.54 s voiced, his own motors, untrusted), and the reply he owed
                            # took the sound as the thing to answer and stayed silent; the request was never
                            # saved. A noise is not words: the owed reply answers what they said, as that turn.
                            self.state.resume(owed['current'])
                            context = self.state.context(faces)
                            noise_after = owed
                        if self.last_spoken_reply:
                            context['reply_timing'] = {
                                **self.last_spoken_reply,
                                'human_speech_ended_at':capture.speech_ended_at,
                                'human_preceded_previous_reply':capture.speech_ended_at < self.last_spoken_reply['started_at']}
                    state_started = not planning_only
                # Keep capture-time attribution/audience across tool continuations
                # and camera changes during the response.
                from copy import deepcopy
                archive_context = deepcopy(context)
                from .conversation_memory import subject
                self.history.audience_changed(subject(context))
                if not opportunity:
                    scored_turn, track_scores = self.state.track_scores
                    self.trace.emit("speaker_evidence",turn_id=turn_id,**context["speaker"],
                                    group=context.get('group_conversation', False),
                                    namespace=observation.namespace,window_consistency=observation.consistency,
                                    track_scores=list(track_scores) if scored_turn == turn_id else None)
            if self.state and self.sentry is not None:
                sentry_reply = self.sentry.reply_context(opportunity)
                if sentry_reply:
                    context['sentry'] = sentry_reply['context']
            if self.brain is None:
                delivery.status = "observed"  # Frozen acoustic replay through the same state path.
                delivery.medium = "none"
                return delivery
            if not opportunity and transcript.trusted:
                self._reply_focus = None
                self.last_trusted_speech_at = max(self.last_trusted_speech_at, speech_end)
                self.human_turns += 1
                if self.state:
                    with self._lock:
                        # Presence for Rex's own goal: a person talking is a person here.
                        speaker = context.get('speaker') or {}
                        self.state.agency.human_spoke(
                            speaker.get('person_id') if speaker.get('state') == 'supported' else None, speech_end)
                        self.state.initiative.heard_people(speech_end)
                        self.state.director.person_spoke(speech_end)
                        self.state.present.saw_faces(context.get('faces', []), self.trace.clock())
            if (self.state and not opportunity and not game_on and not transcript.trusted and not self._owed_reply
                    and not self.state.frozen and not self.state.initiative.silent and not observation.mixed
                    and not self.state.sentry.active and transcript.voice_score is not None):
                review_note = twenty.review(self.state.store, subject(context), capture, transcript)
                if review_note:
                    self.trace.emit('twenty_review', turn_id=turn_id, reason=review_note)
            if (not opportunity and not transcript.trusted and not self._owed_reply and not review_note
                    and not (game_on and self.state.jeopardy.answering() and not transcript.not_a_voice)):
                # Preserve the source in the trace/store, not as a conversational turn. A Jeopardy response
                # recognized unclearly still reaches the ruling, marked so, and is asked for again
                # (owner, October 26: a lost answer is the old game's complaint; degrade, never discard),
                # but a sound the voice check found was not a voice does not (owner, same day).
                # Rejected audio cannot displace real dialogue or postpone the next lull.
                delivery.status, delivery.medium = 'suppressed', 'none'
                self.trace.emit('untrusted_not_answered', turn_id=turn_id, capture_id=capture.capture_id,
                                **({'not_a_voice': True} if transcript.not_a_voice else {}))
                return delivery
            if not opportunity and transcript.trusted and self.state:
                with self._lock:
                    self.state.initiative.cancel_schedule("human_turn")
            if not opportunity and self.state is not None and self.state.sitting is not None:
                with self._lock:
                    sitting_step = self.state.sitting_heard(self.trace.clock())
                if sitting_step and sitting_step['kind'] != 'ended':
                    # Owner, November 19: "repeat after me" for an impression of the speaker. Code says the
                    # model's next line with no model call; the last repeat makes their clone and plays the bit.
                    phrases = Queue(maxsize=4)
                    line_worker = threading.Thread(target=self.output.run, args=(phrases, cancel, turn_id, delivery),
                                                   name="r3x-output", daemon=True)
                    if sitting_step['kind'] == 'done':
                        worker = line_worker   # The bit is heard speech: it enters history like a reply.
                    self.output_worker = line_worker
                    line_worker.start()
                    if sitting_step['kind'] == 'done':
                        self.history.begin_turn()
                        self.history.append({'role': 'developer', 'content':
                            f"They repeated {sitting_step['lines']} lines ({sitting_step['voiced_seconds']} s of their voice) "
                            'for the impression of them; their cloned voice is being made now and the impression follows.'})
                        impression = self._perform_impression(sitting_step['impression'], phrases, delivery, cancel,
                                                              line_worker, turn_id)
                    else:
                        sitting_line = sitting_step['line']
                        put_phrase(phrases, sitting_line, cancel)
                    put_phrase(phrases, None, cancel)
                    line_worker.join(timeout=5 * (40 + 30) + 5)
                    if line_worker.is_alive():
                        raise ProviderFailure("OutputWorkerTimeout")
                    return delivery
                if sitting_step:
                    sitting_note = ('The repeat-after-me recording for the impression of them has stopped ('
                                    + {'said_something_else': 'what they just said was not the line',
                                       'no_repeat_in_time': 'nobody repeated the last line for a minute',
                                       'too_little_voice': 'the lines ran out before enough of their voice was in'
                                       }.get(sitting_step['reason'], sitting_step['reason'])
                                    + '); nothing was kept. Answer them normally; if they still want it, impersonate '
                                      'self with new lines starts again.')
            if not planning_only: self.history.begin_turn()
            if sitting_note:
                self.history.append({'role': 'developer', 'content': sitting_note})
            if (not opportunity and self.state is not None and transcript is not None
                    and self.trace.clock() < self.state.repeat_line_until):
                # Owner, December 2 (522663b2): "Repeat after me." meant wait for his next words and say them
                # back, in Rex's own voice, "even if there's a pause"; Rex performed an impression instead. The
                # model heard the request and armed this with repeat_after_me; the words heard next are said back
                # as heard, with no model call (asked in prose to repeat them, it answered with a comeback, 4 of 4).
                self.state.repeat_line_until = float('-inf')
                line = transcript.text.strip() if transcript.trusted else ''
                if line:
                    self.trace.emit('repeat_line_said_back', turn_id=turn_id)
                    phrases = Queue(maxsize=4)
                    line_worker = threading.Thread(target=self.output.run, args=(phrases, cancel, turn_id, delivery),
                                                   name="r3x-output", daemon=True)
                    self.output_worker = line_worker
                    line_worker.start()
                    put_phrase(phrases, line, cancel)
                    put_phrase(phrases, None, cancel)
                    line_worker.join(timeout=45)
                    if line_worker.is_alive():
                        raise ProviderFailure("OutputWorkerTimeout")
                    self.history.begin_turn()
                    self.history.extend(({'role': 'user', 'content': line},
                                         {'role': 'developer', 'content': 'That was the line they asked you to repeat '
                                          'after them; you said it back word for word. That request is done.'},
                                         {'role': 'assistant', 'content': ' '.join(delivery.completed_text)}))
                    return delivery
            pet_prompt = None
            if opportunity:
                import json
                last_reply = next((m['content'] for m in reversed(self.history_messages())
                                   if m.get('role') == 'assistant' and isinstance(m.get('content'), str)), None)
                context['conversation_continuity'] = {
                    'last_completed_reply': last_reply,
                    'new_human_utterance': False,
                }
                evidence = {"kind":opportunity.kind,"event_id":opportunity.event_id,
                            "quiet_seconds":opportunity.quiet_seconds,
                            "source_turn_id":opportunity.source_turn_id,
                            "faces":context['faces']}
                if opportunity.kind=='visual_arrival': evidence['arrival']=context['visual_arrival']
                if opportunity.kind=='pet_arrival': evidence['pet']=context['pet_arrival']
                if not planning_only and sentry_kind: self.history.append({'role':'developer','content':
                    str((sentry_reply or {}).get('note') or 'Sentry mode.')+' Observation: '+json.dumps(evidence)})
                elif not planning_only and opportunity.kind == 'pet_arrival':
                    # Keep this instruction and its target off later human turns, even if
                    # the comparison fails. Only the entrance Rex actually speaks persists.
                    pet_prompt = {'role': 'developer', 'content':
                        'A standing pet entrance may be due. Check quietly with inspect_visual_memory (intent look, '
                        'that target and saved pet references), or remain_silent if it would interrupt. A detector '
                        'label cannot identify the animal. No spoken lead-in or identity question. Observation: '
                        + json.dumps(evidence)}
                elif not planning_only and not company_change: self.history.append({'role':'developer','content':
                    ('Startup greeting: a stable person is visible and no human has spoken in this run. '
                     'Greet them now. A restart is not a first meeting. '
                     + familiar_hello(context, self._familiar(context))
                     if context.get('visual_arrival',{}).get('startup_greeting') else
                    'Proactive opportunity; nobody spoke and no face is visible, but the base radar reports a moving body '
                    'outside the camera view (see drive.targets). Nobody has been identified. You may turn to look with '
                    'drive_base (face or find_person), optionally saying something, or use remain_silent. '
                     if opportunity.kind=='unseen_presence' else
                    'Someone just came into view. Greet them now, briefly, without resuming an old reply. '
                    + familiar_hello(context, self._familiar(context))
                     if opportunity.kind=='visual_arrival' else
                    'Proactive opportunity; nobody spoke. The previous exchange was already processed. '
                    'There is no new human reply; do not answer the earlier utterance again. '
                    'Continue the next grounded step of the private agency plan; do not repeat the previous answer. ')+'Observation: '+json.dumps(evidence)})
            elif self.state:
                import json
                self.history.append({"role":"developer","content":"Evidence for the immediately following utterance: "+json.dumps({
                    "speaker":{k:v for k,v in context["speaker"].items() if k != 'candidates'},
                    "source_turn_id":noise_after['turn_id'] if noise_after else turn_id,
                    "speech_ended_at":capture.speech_ended_at,"transcript_trusted":transcript.trusted or bool(noise_after),
                    "reply_timing":context.get('reply_timing'),
                    "faces":context["faces"]},ensure_ascii=False)})
                if sentry_reply and sentry_reply.get('note'):
                    self.history.append({'role':'developer','content':sentry_reply['note']})
            if not opportunity:
                utterance = transcript.text
                fragment, self._fragment = self._fragment, None
                turns = self.history.turns
                adjacent = (fragment and transcript.trusted and len(turns) >= 2 and turns[-2] is fragment['exchange']
                            and not fragment['exchange'].private_to
                            and -CAPTURE_EDGE_SLACK <= capture.started_at - fragment['end'] <= FRAGMENT_JOIN_SECONDS
                            and all(m.get('role') in {'user', 'developer'} for m in fragment['exchange']))
                if noise_after:
                    # Their words, once, in place of the sound; the yielded exchange is this one.
                    del turns[-2]
                    utterance = noise_after['text']
                    context['current_utterance'] = utterance
                    self.trace.emit('owed_reply_after_noise', turn_id=turn_id, earlier_turn_id=noise_after['turn_id'],
                                    noise=transcript.text)
                # Only the exchange just before this one, with nothing Rex said in it or since.
                elif adjacent and self._same_fragment_voice(fragment, observation, context):
                    # October 23 (1e626e07): "Look to your left and notice there is a." then "Duckling
                    # droid on the counter." was answered as the second piece alone, a look straight ahead.
                    # Owner, October 20: one reply to everything they said. The unanswered piece and this
                    # one are one utterance; the separate source turns stay in the trace and store.
                    del turns[-2]
                    utterance = fragment['text'].rstrip() + ' ' + transcript.text.lstrip()
                    context['current_utterance'] = utterance
                    self.trace.emit('fragments_joined', turn_id=turn_id, earlier_turn_id=fragment['turn_id'],
                                    utterance=utterance)
                elif adjacent:
                    self.history.append({'role': 'developer', 'content':
                        'The preceding turn went unanswered. Keep its speaker and words separate. '
                        'Answer the earlier request first if addressed to you, even through side talk. '
                        'Only the current turn supplies evidence for new writes.'})
                self._utterance = utterance
                self.history.append({"role": "user", "content": utterance})
            # A newer capture can arrive while the previous ASR result waits in
            # the queue. Retain its source/history, but do not answer it belatedly.
            with self._lock:
                self._capture_end = opportunity.speech_marker if opportunity else source_end
                if (not opportunity and not game_on and transcript.trusted and not noise_after
                        and not capture.overlap and not capture.self_noise_risk):
                    self._reply_voice = observation
                self._check_continuation()
                if self._yielded:
                    cancel_reason[0] = cancel_reason[0] or 'newer_speech_arrived'
                    cancel.event.set()
                cancel.check()
            if self.reviewed_laughs and self.saved_reaction and not opportunity:
                if offered_laughs := self.reviewed_laughs():
                    context['reviewed_laughs'] = offered_laughs
            if self.state and not self.state.frozen and (getattr(self.output, 'attention', None) is not None or getattr(self.output, 'gestures', None) is not None or getattr(self.output,'inspection',None) is not None):
                with self._lock:
                    cancel.check()
                    context['attention_enabled'] = getattr(self.output,'attention',None) is not None
                    context['inspection_enabled'] = getattr(self.output,'inspection',None) is not None
                    context['inspection_directions'] = list(getattr(getattr(self.output,'inspection',None),'directions',('current','left','right','behind')))
                    context['inspection_mode'] = 'current_camera_only' if context['inspection_directions']==['current'] else 'simulation'
                    context['gesture_enabled'] = getattr(self.output,'gestures',None) is not None
                    context['recent_performances'] = list(self.state.performances)
                    self.state.attention.medium = getattr(self.output.attention or self.output.gestures,'medium','simulation')
                    context['attention'] = self.state.attention.context()
                    for key,adapter in (('attention_targets',self.output.attention),('gesture_targets',self.output.gestures)):
                        if hasattr(adapter,'targets'):context[key] = list(adapter.targets)
            if self.state and not self.state.frozen and getattr(self.output,'leds',None):
                from .leds import PATTERNS
                led = self.output.leds
                context.update(led_enabled=led.state=='ready',led_version=led.version,
                    led_patterns=list(PATTERNS))
            from .hypotheticals import OPEN_SECONDS
            if (self.state and not opportunity and self.last_hypothetical
                    and self.trace.clock() - self.last_hypothetical['at'] <= OPEN_SECONDS):
                context['your_hypothetical'] = {'asked': self.last_hypothetical['text'],
                                                'meaning': GUIDE['your_hypothetical']}
            local_voices = getattr(self.output,'cloner',None) is not None and self.state is not None \
                and self.state.voice_references is not None
            own_voices = getattr(self.output,'voice_clones',None) is not None and self.state is not None \
                and self.state.voice_clones is not None
            if self.state and not self.state.frozen and (local_voices or own_voices):
                if not opportunity and not game_on:
                    from . import impersonation
                    context['impersonation'] = impersonation.context(self.state, self.trace.clock())
                elif not sentry_kind and local_voices:
                    # Rex's own impression beats (October 23); the voices are looked up only when one runs.
                    context['impression_enabled'] = True
            # Awake: 'moving' while any motion runs, the listening cue as a person finishes above all. October 22:
            # requiring 'active' hid the pose tool on 15 of 20 visor requests in three runs (silence, a nod saying
            # "Down it goes", the lights, "be quiet", "the visor tool isn't available"); a pose stops those first.
            context['photo_push'] = getattr(self, 'photo_push', None) is not None   # send_photo (November 26).
            context['robot_pose_enabled'] = bool(self.state and not self.state.frozen and getattr(self.output,'robot',None)
                                                 and self.output.robot.owner.state in ('active', 'moving'))
            if context['robot_pose_enabled']:
                from .servo_poses import HEAD_POSES, HELD_PARTS, NAMED_POSES, NECK_POSES, at_pose, joint_percents, visor_over_eyes
                owner = self.output.robot.owner
                if opportunity and hasattr(owner,'yield_stale_hold'):
                    owner.yield_stale_hold()  # An aged human pose no longer blocks his own beats.
                held = set(getattr(owner,'held_channels',()))
                commanded = getattr(self.output.robot.owner,'commanded',{})
                context['robot_pose_state'] = {'already_at':[
                    name for name in (*NAMED_POSES, *NECK_POSES, *HEAD_POSES) if at_pose(name, commanded)],
                    'joint_percent':joint_percents(commanded),
                    'gaze': ({'people': 'following_faces', 'direction': 'holding_chosen_direction'}.get(
                        self.output.robot.idle.mode()) if hasattr(getattr(self.output.robot, 'idle', None), 'mode') else None), 'held_parts':
                    [name for name,channels in HELD_PARTS if held.intersection(channels)],
                    'arms_held_until_told': bool(getattr(owner,'hold_until_released',False)),
                    'arms_tucked_for_clearance': sorted(getattr(owner,'kept_arms',()))}
                if 'poker' in context['robot_pose_state']['arms_tucked_for_clearance']:
                    check = getattr(self.output.robot, 'poker_clearance', None)
                    context['robot_pose_state']['poker_rear_left'] = check() if check else 'no_reading'
                hand = {
                    # Owner, November 20: holding something light, like a card.
                    'taking': 'reaching out open and turning to look at it; nothing is in it yet',
                    'open': 'held out open for them to put it in; it closes by itself three seconds after it got there. You cannot see or feel your hand: if they say it is in sooner ("there you go", "okay", "I did"), close it with hand_grip at once',
                    'holding': 'holding what a person gave you, fingers closed, arm folded in, until asked to give it back or let go (hand_let_go) or put it down (hand_put_down)',
                    # Owner, November 20: "If I didn't make it in time I can say so and he should open his hand to try again."
                    'closed_on_time': 'fingers closed by themselves three seconds after the hand was out, arm folded in; you cannot feel whether anything is in it. If they say they missed it or were not ready ("I didn\'t make it", "too fast", "again"), hand_take, with say_before and text null, opens it and reaches out again for another three seconds (you say "Okay, ready." by yourself). Otherwise treat it as holding what they gave you (hand_let_go, hand_put_down)',
                    # Review, November 20: giving back opened only when a sensor saw someone come close, and the
                    # same sensors had not seen a book brought to the hand (run fe1d4fea).
                    'offering': 'holding it out to give it back, fingers still closed; you cannot see or feel your hand: when they say they have hold of it or tell you to let go ("got it", "I have it", "okay, let go"), open it with hand_let_go at once. It also opens by itself if your range sensors see someone come close',
                    'letting_go': 'fingers just opened to let go; the arm goes back to rest in a moment',
                }.get('closed_on_time' if getattr(self.output.robot, 'hand_closed_on_time', lambda: False)() else
                      getattr(self.output.robot, 'hand_state', lambda: 'empty')())
                if hand:
                    context['robot_pose_state']['throttle_hand'] = hand
                dance = getattr(self.output.robot, 'dance', None)
                dancing = dance.state() if dance is not None and hasattr(dance, 'state') else {}
                if dancing.get('dancing') or dancing.get('stopped_for_this_song'):
                    context['robot_pose_state']['dance'] = dancing   # Only while it matters: the request stays small.
                own_visor = bool(getattr(owner, 'may_raise_visor', lambda: False)())
                if visor_over_eyes(commanded):
                    context['visor_over_eyes'] = {'closed': True, 'yours_to_raise': own_visor, 'meaning':
                        GUIDE['visor_over_eyes (yours to raise)' if own_visor else 'visor_over_eyes']}
                # What he holds in his hand stays held for as long as he holds it, across launches; like an arm
                # tucked beside an obstacle it is no reason to stop his own looks and poses (review, November 20:
                # holding something switched them all off).
                if opportunity and (held - set(getattr(owner,'kept_channels',())) - set(getattr(owner,'grip_channels',()))
                                    - ({3} if own_visor else set())):
                    context['robot_pose_enabled']=False
            # October 23: the camera rides on his head, so a look in a direction turns the head there first.
            # His own look never moves a head a person has pointed somewhere.
            context['head_look_directions'] = (self.look_directions() if context.get('robot_pose_enabled') and not
                (opportunity and getattr(self.output.robot.owner, 'holding_requested_look', lambda: False)()) else [])
            if context.get('inspection_directions') == ['current'] and context['head_look_directions']:
                context['inspection_directions'] = ['current', *context['head_look_directions']]
                context['inspection_mode'] = 'head_looks'
            if self.state and not self.state.frozen and getattr(self.output,'drive',None) is not None:
                context['drive'] = self.output.drive.context('self_initiated' if opportunity else 'requested',
                    speaker_direction=None if opportunity else (context.get('speaker') or {}).get('direction'),
                    speaker_person=None if opportunity else (context.get('speaker') or {}).get('speaker_id'),
                    **({'speaker_likely': likely} if not opportunity and (likely := self.state.likely_asker()) else {}))
                if not opportunity:
                    recent = context['drive'].get('recent_motion') or ()
                    if recent and capture.ended_at <= (recent[-1].get('started_at') or 0):
                        context['drive']['heard_before_last_drive'] = True
                    if self.portrait:
                        from .portrait import closer_target
                        target = closer_target(context)
                        if target and self.output.drive.plan_availability('self_initiated')[0]:
                            context['closer_face'] = target['target_id']
            elif self.state and not self.state.frozen and getattr(self.output,'drive_unavailable',None):
                from .drive import LIMITS, unavailable_meaning
                origin = 'self_initiated' if opportunity else 'requested'
                context['drive'] = {'available':False,'unavailable_reason':self.output.drive_unavailable,
                    'unavailable_meaning':unavailable_meaning(self.output.drive_unavailable),
                    'origin':origin,'targets':[],'limits':dict(LIMITS[origin]),
                    'meaning':GUIDE['drive (unavailable)']}
            if self.state and not self.state.frozen and getattr(self.state,'places',None) is not None:
                context['place'] = self.state.places.context()
            scene_images = opportunity.scene_images if opportunity and any(c['kind']=='scene' for c in context.get('observations',[])) else ()
            if self.state and not self.state.frozen:
                from . import visual_memory
                context['visual_memory'] = visual_memory.context(self.state.store,self.session_id,visual_memory.audience(context))
                scene_observer = self.state.scene_observer
                if scene_observer and hasattr(scene_observer,'continuity'):
                    context['camera_continuity'] = scene_observer.continuity()
                if not opportunity:
                    context['visual_correction_candidates'] = visual_memory.correction_candidates(self.state.store,self.session_id,visual_memory.audience(context))
                if 0<len(scene_images)<=2 and all(0<=self.trace.clock()-i.at<=2 for i in scene_images):
                    from hashlib import sha256
                    latest = scene_images[-1]
                    context['scene_description'] = {
                        'request_id':turn_id+':scene', 'status':'observed', 'stage':'complete',
                        'medium':'camera', 'acquisition':'proactive_snapshot', 'motion_status':'not_requested',
                        'frame_id':latest.frame_id, 'captured_at':latest.at,
                        'frames':[{'frame_id':i.frame_id,'captured_at':i.at} for i in scene_images],
                        'image_digest':sha256(latest.data_url.encode()).hexdigest() if len(scene_images)==1 else None,
                        'event_id':opportunity.event_id, 'source_turn_id':opportunity.source_turn_id,
                        'cue_id':opportunity.scene_id, 'question':None,
                        'camera_continuity':context.get('camera_continuity')}
                else:
                    scene_images = ()
            if self.state and not self.state.frozen:
                context['visual_novelty'] = visual_memory.novelty(context['visual_memory'],scene_images)
                context['visual_novelty']['recent_selections'] = [r for r in self.state.visual_selections if r['audience']==visual_memory.audience(context)]
                context['action_continuity'] = self.state.actions.context(visual_memory.audience(context))
            refresh_current_view(context)
            if self.state:
                context['right_now'] = self._right_now(
                    context.get('current_view', {}).get('faces', context.get('faces', [])))
                if not game_on and not sentry_kind and not self.state.frozen:
                    initiating = bool(opportunity and opportunity.kind != 'pet_arrival' and not (
                        opportunity.kind == 'reconsideration' and self._unanswered_turn is not None))
                    self.state.household.in_picture(context['right_now'], initiating=initiating)
                if sentry_kind:
                    context['right_now'].pop('someone_new', None)   # The guard deals with strangers its own way.
                # Kept in the session log so a run can be read back the way Rex saw it.
                self.trace.emit('right_now', turn_id=turn_id, picture=context['right_now'])
                company = company_evidence(context, None if opportunity else transcript.text)
                if company:
                    context['company'] = company
                if not opportunity and getattr(self.state, 'observations', None) is not None:
                    context['news_available'] = True   # news_today reads the fetched headlines.
                if not opportunity and getattr(self.state, 'weather', None) is not None:
                    context['weather_available'] = True
                if not opportunity and getattr(self.state, 'web_search', None) is not None:
                    context['web_search_available'] = True
                if not opportunity and getattr(self.state, 'systems_status', None) is not None:
                    context['systems_status_available'] = True
                    from .systems import climate_note
                    note = climate_note(self.state.systems_status)
                    if note:
                        context['room_climate'] = note
                if (not opportunity and self.joke_writer and not game_on and not context.get('sentry')
                        and transcript.trusted and not self.state.initiative.silent):
                    if hasattr(self.joke_writer, 'roast'):
                        context['roast_available'] = True
                    if hasattr(self.joke_writer, 'joke'):
                        context['joke_available'] = True
                if not opportunity and getattr(self.state, 'house', None) is not None:
                    house = self.state.house.offer()   # The house's devices: a person's turns only.
                    if house:
                        context['house'] = house
                if not opportunity and getattr(self.state, 'music', None) is not None:
                    context['music'] = self.state.music.offer()   # The owner's Apple Music: a person's turns only.
                if not opportunity and self.sentry is not None and not self.sentry.active:
                    context['sentry_available'] = True
            if self.state:
                from . import conversation_memory
                context["personal_memory"] = conversation_memory.context(
                    self.state.store, context, self.session_id, self.state.wall_clock())
                from . import jokes
                humor_person = context["personal_memory"].get('person_id')
                humor_audience = jokes.audience_key(humor_person)
                humor = jokes.context(self.state.store, humor_person, humor_audience, self.state.wall_clock())
                spent = jokes.spent_shapes(self.history_messages())
                if spent:
                    humor = {**humor, 'spent_shapes': spent, 'meaning': GUIDE['humor']}
                if humor: context['humor'] = humor
                arriving = opportunity and opportunity.kind in {'visual_arrival', 'unseen_presence'}
                # A shared joke can be a hello only to its own private audience.
                familiar_arrival = (arriving and humor_person
                                    and context.get('visual_arrival', {}).get('person_id') == humor_person)
                if (not game_on and not context.get('sentry') and not self.state.frozen
                        and (not arriving or familiar_arrival) and context.get('trigger') != 'pet_arrival'):
                    from . import parlor
                    game = parlor.context(self.state.store, humor_person, self.session_id, self.state.wall_clock())
                    if game:
                        context['parlor'] = game
                        if review_note:
                            game['playing']['board']['review'] = review_note
                    offered_back = jokes.callbacks(self.state.store, self.session_id, humor_person, humor_audience,
                                                   self.state.wall_clock())
                    if offered_back: context['callbacks'] = offered_back
                # Standing celebrity bits people asked for, for whoever is around (owner, October 25).
                offered = self.state.callout_context(context)
                if offered: context['callouts'] = offered
                # Messages left with him for someone here (owner, November 25).
                messages = self.state.relay_context(context)
                if messages: context['messages'] = messages
                # His own tastes that fit the talk, and how things stand with this person (December 12).
                if self.tastes_enabled and not game_on and not context.get('sentry'):
                    self._tastes(context, humor_person, None if opportunity else transcript, turn_id,
                                 views=not arriving)   # A hello is about the person, not an old subject.
            if self.state and not self.state.frozen:
                with self._lock:
                    self.state.intent_context(context, human=not opportunity)
                from .photo_flow import context as photo_context
                # A hello or his own idea doesn't need the household photo album. Preserve
                # direct answers (including one he still owes) and requested pet entrances.
                if not opportunity or opportunity.kind == 'pet_arrival' or (
                        opportunity.kind == 'reconsideration' and self._unanswered_turn is not None):
                    context.update(photo_context(self.state))
                curious = self._curiosity(context) if not arriving and context.get('trigger') != 'pet_arrival' else None
                if curious and not context.get('sentry') and not game_on: context['curiosity'] = curious
                from .curiosity import OPEN_SECONDS as QUESTION_OPEN_SECONDS
                if (not opportunity and self.last_question
                        and self.trace.clock() - self.last_question['at'] <= QUESTION_OPEN_SECONDS
                        and context['personal_memory'].get('person_id') == self.last_question['person_id']):
                    row = self.last_question['row']
                    context['your_question'] = {'asked': self.last_question['text'], 'about': row.get('about'),
                                                'wanted_to_know': row.get('want_to_know'), 'meaning': GUIDE['your_question'],
                                                **({'when_they_answer': row['when_they_answer']}
                                                   if row.get('when_they_answer') else {})}
            memory_subject = context.get('personal_memory',{}).get('person_id')
            # A game turn's request leaves private memory out (request_view), so a face coming or going never
            # cancels it (October 26, third game: "Exzunica and Jeremy." was dropped that way).
            memory_accessed = [not game_on and (any(context.get('personal_memory',{}).get(key) for key in
                                   ('recent_exchanges','earlier_greetings','interests_and_facts','episodes','current_session_exchanges'))
                                   or bool(context.get('callbacks'))
                                   # His impression of this person is private to them too (December 12).
                                   or any(key in (context.get('rapport') or {}) for key in ('warmth','teasing','what_works','win_over')))]
            self._audience_bound_output = bool(memory_subject and memory_accessed[0])
            self._memory_subject = memory_subject
            if self.state and context.get('right_now') is not None:
                # Owner, November 28: asked why he danced, he could not say. What he did lately, and why, for
                # the private audience of this request (review: not the faces the camera saw that instant).
                acts = self.state.actions.recent_acts(memory_subject, self.trace.clock())
                if acts:
                    context['right_now'].setdefault('rex', {})['recent_acts'] = {
                        'acts': acts, 'meaning': GUIDE['right_now.rex.recent_acts']}
                    self.trace.emit('recent_acts', turn_id=turn_id, acts=acts)   # After the right_now row above.
                # What happened to him lately, and anything he lived through that the talk names (December 12).
                self._experiences_offered = None
                if not game_on and not context.get('sentry'):
                    if self._experiences(context, memory_subject, None if opportunity else transcript, turn_id):
                        memory_accessed[0] = self._audience_bound_output = True
            if memory_subject and latest_faces:
                previous_memory_guard = cancel.guard
                from .faces import fresh
                def fresh_faces():
                    now = self.trace.clock()
                    # A tiny or weak detection (a portrait, a false positive) is not a newcomer. October 23
                    # (1e626e07): one blurry frame (detector .51, sharpness 8) dropped the reply to "There's
                    # also a marionette puppet next to him." An unknown face counts once it has been seen
                    # NEWCOMER_SECONDS and the detector is fairly sure of it.
                    return [f for f in latest_faces(now) if fresh(f, now)
                            and f.get('face_epoch', 0) >= self.state.min_face_epoch
                            and (f.get('identity') or ((f.get('face_width_px') or 48) >= 48
                                 and (f.get('detector_score') or 1.) >= NEWCOMER_SCORE
                                 and f['at'] - f.get('track_first_seen', f['at'] - NEWCOMER_SECONDS) >= NEWCOMER_SECONDS))]
                # The reply's own current-view sample: no extra camera read.
                faces_at_start = max(len(context.get('current_view', {}).get('faces', [])), 1)
                def memory_audience_valid():
                    if previous_memory_guard and not previous_memory_guard(): return False
                    if not memory_accessed[0]: return True
                    if driving[0]:
                        # October 14 (e1f8b2c6): "back up five feet" was cancelled halfway because
                        # backing up changed who the camera saw. The guard protects private words,
                        # not a move: it applies again before anything is said after the move.
                        return True
                    # Live October 1: two direct requests lost their replies, without a logged
                    # reason, because the owner's face flickered unrecognized for a moment.
                    # Private memory now waits only for a real audience change: someone else,
                    # recognized, in place of its person, or one more face than at the start.
                    # A dropout or a renumbered track is the same visit.
                    current = fresh_faces()
                    known = {f.get('identity') for f in current if f.get('identity')}
                    if (known and memory_subject not in known) or len(current) > faces_at_start:
                        cancel_reason[0] = cancel_reason[0] or 'private_memory_audience_changed'
                        return False
                    return True
                cancel.guard = memory_audience_valid
            from .conversation_intent import audience as intent_audience
            request_audience = intent_audience(context)
            if (not planning_only and self.joke_writer and not game_on and not context.get('sentry')
                    and (opportunity or transcript.trusted)):
                person = (context.get('personal_memory') or {}).get('person_id')
                self.history.turns[-1].audience = ('private', person) if person else ('room', request_audience)
            # People first: a person's words he still owes an answer take the lull, not his own goal.
            owed_answer = (opportunity is not None and not planning_only and not sentry_kind
                           and opportunity.kind == 'reconsideration' and self._unanswered_turn is not None)
            if owed_answer:
                self.trace.emit('owed_answer', turn_id=turn_id, source_turn_id=self._unanswered_turn)
                self._unanswered_turn = None
                context['owed_answer'] = True   # A person asked: what they asked for is on offer (semantics).
            if (self.state and self.agency_planner and opportunity and not sentry_kind and not owed_answer
                    and not company_change and opportunity.kind not in {'visual_arrival', 'pet_arrival', 'unseen_presence'}):
                # Arrivals and changes in company leave the current goal alone.
                from .agency import audience_key, capabilities_for
                agency = self.state.agency
                planning_context = context
                if not context.get('faces') and self.state.current:
                    planning_context = {**context,'speaker':{'track_id':self.state.current[4].track_id,
                                                            'person_id':self.state.current[4].person_id}}
                bound_audience = audience_key(planning_context)
                capabilities = capabilities_for(context)
                now = self.trace.clock()
                with self._lock:
                    self.state.present.saw_faces(context.get('faces', []), now)
                    job = None
                    from .agency import PLAN_MIN_INTERVAL_SECONDS
                    agency.adopt_prepared(now)
                    ahead = planning_only and agency.wants_next_plan(now) and not self.planning_active()
                    if ahead or (agency.needs_plan(now) and not self.planning_active() and now >= agency.planner_retry_at
                            and now-agency.plan_started >= PLAN_MIN_INTERVAL_SECONDS):
                        job = self._planning_job(turn_id, context, planning_context, bound_audience, capabilities, opportunity)
                        job['prepare'] = ahead
                        if ahead:
                            agency.prepared_for = agency.record['id']
                if job and planning_only:
                    # Runs beside conversation: a human turn neither waits for it nor cancels it.
                    self._start_planning(job)
                elif job:
                    self._run_planning(job, cancel)  # Direct callers without a prepared goal.
                if planning_only:
                    delivery.status,delivery.medium='prepared','none'
                    return delivery
                with self._lock:
                    cancel.check()
                    if agency.needs_plan(self.trace.clock()):
                        if self.planning_active():
                            delivery.status,delivery.medium='suppressed','none'
                            self.trace.emit('agency_waiting_for_plan',turn_id=turn_id)
                            return delivery
                        # The planner is unavailable or failed: still do something people notice.
                        agency.install_recovery_step(bound_audience,agency.revision,self.trace.clock(),capabilities,
                            subject_person=self._subject_person(context))
                    agency_step = agency.step(self.trace.clock())
                    if agency_step and agency_step.get('requires_visor_shut') and not context.get('visor_over_eyes'):
                        agency.let_go('visor_open', self.trace.clock())   # Raised again before he got to it.
                        agency_step = agency.step(self.trace.clock())
                    if agency_step and agency_step.get('dark_room'):
                        places = getattr(self.state, 'places', None)
                        if places is None or (places.dark_room() or {}).get('room_id') != agency_step['dark_room']:
                            agency.let_go('room_lit', self.trace.clock())   # Lit, or he left, before he got to it.
                            agency_step = agency.step(self.trace.clock())
                    if agency_step and agency_step.get('new_thing'):
                        places = getattr(self.state, 'places', None)
                        if places is None or not places.change_open(agency_step['new_thing']):
                            agency.let_go('new_thing_said', self.trace.clock())   # He or the talk got to it first.
                            agency_step = agency.step(self.trace.clock())
                    from . import curiosity
                    while agency_step:
                        if agency_step.get('director') == 'sound':
                            now = self.trace.clock()
                            if sound := self._room_sound(now, take=True, token=agency_step['sound_token']):
                                context['room_sound'] = sound.context(now)
                                break
                            agency.let_go('sound_passed', now)
                        elif (agency_step['kind'] == 'inspect'
                                and self.trace.clock() - self.last_look_at < RECENT_LOOK_SECONDS):
                            # October 22 (0421a222): "one more peek", "one last look" at the same droid on top
                            # of four looks asked for. A closer look this soon after the last is let go.
                            agency.let_go('looked_just_now', self.trace.clock())
                        elif (agency_step.get('curious_about')
                              and curiosity.offered(context.get('curiosity'), agency_step['curious_about']) is None):
                            # Paid probe, October 24: a planned "what do you do for work?" came after Sam had
                            # answered it. A question whose topic he already asked (or that is not on offer)
                            # is let go before any model call; the goal goes on.
                            agency.let_go('curiosity_already_asked', self.trace.clock())
                        elif agency_step['kind'] == 'impression':
                            # Owner, October 23: impressions of his own. The voices are offered only while
                            # the budget allows one now (a cameo in a reply counts too); otherwise the beat
                            # is let go before any model call, and the goal goes on.
                            voices = self._beat_voices(context, agency_step)
                            if voices is not None:
                                context['impersonation'] = voices
                                break
                            agency.let_go('impression_unavailable', self.trace.clock())
                        else:
                            if agency_step['kind'] == 'contribute':
                                # A spoken beat may become one too, when the talk since it was planned handed him a
                                # voice (paid probe, October 23: plans written before the Reagan library came up
                                # never held an impression beat).
                                voices = self._beat_voices(context, agency_step)
                                if voices is not None:
                                    context['impersonation'] = voices
                            break
                        agency_step = agency.step(self.trace.clock())
                    if agency_step is None:
                        delivery.status,delivery.medium='suppressed','none'
                        self.trace.emit('agency_no_runnable_beat',turn_id=turn_id,reason=agency.ending_reason(self.trace.clock()))
                        return delivery
                self.agency_scope=agency_step['scope']
                cancel.check()
                context['agency_step'] = agency_step
                if agency_step.get('wonder'):
                    # Owner, October 23: one "Do you ever think..." after a long quiet; what he already asked is spent.
                    from . import hypotheticals
                    wonder_person = agency_step.get('subject_person') if agency_step['scope'] == 'audience' else None
                    context['hypotheticals'] = {'asked_before': hypotheticals.asked_before(self.state.store, wonder_person),
                                                'meaning': GUIDE['hypotheticals']}
                if agency_step['scope']=='general':
                    self._general_beat(context)
                elif agency_step.get('director') in (None, 'callback', 'question', 'tease', 'follow_up'):
                    from .conversation_memory import earlier_play
                    earlier = earlier_play(self.state.store, self.session_id, context, agency_step)
                    if earlier:
                        context['earlier_play'] = earlier
                if agency_step.get('wants'):
                    # The general question he has for someone new, recorded as asked only if he asks it.
                    context['curiosity'] = {'still_unknown': [agency_step['wants']], 'meaning': GUIDE['curiosity']}
                if self.tastes_enabled and agency_step['kind'] == 'contribute' and not agency_step.get('overtaken'):
                    # The planner can introduce a subject nobody has mentioned. Give the performer
                    # the relevant stance too, so a heard line can put it to rest across visits.
                    from . import preferences
                    try:
                        view = preferences.context(self.state.store, agency_step['instruction'], '', self.state.wall_clock())
                        if view:
                            context['rex_opinions'] = view
                            self.trace.emit('tastes_offered', turn_id=turn_id, topics=preferences.offered_keys(view),
                                            rapport=[], own=False)
                    except Exception as exc:
                        self.trace.emit('tastes_failed', turn_id=turn_id, error_type=type(exc).__name__)
                if not agency_step.get('look') and (agency_step.get('director')
                        or agency_step['goal_kind'] not in {'get_to_know','investigate','explore'}):
                    # Hosted probe, October 2: a catch-up beat with a camera frame attached opened
                    # with a remark about the frame instead of the planned question. Only beats
                    # that need to see get one; looks and inspections fetch their own.
                    scene_images = ()
                    context.pop('scene_description', None)
                    context['observations'] = [c for c in context.get('observations', []) if c.get('kind') != 'scene']
                # A plan can outlive its audience. Reconsider against the current scene even
                # when it was already offered or the plan didn't call for a visual topic.
                if (not scene_images and (context['right_now'].get('audience_uncertain') or agency_step.get('look'))
                        and not self.state.frozen
                        and agency_step['kind'] in {'contribute', 'gesture', 'impression'}):
                    observer = self.state.scene_observer
                    view = observer.snapshot(True) if observer else None
                    if view and view[1]:
                        scene_images = view[1][-1:]
                        self.trace.emit('audience_view', turn_id=turn_id, frame_id=scene_images[0].frame_id)
                self.trace.emit('agency_step_started',turn_id=turn_id,**agency_step)
            elif self.state and self.agency_planner and not opportunity and not game_on:
                # The goal Rex chose steers this reply only when it fits; the human comes first.
                speaker = context.get('speaker') or {}
                context['agency_plan'] = self.state.agency.summary(self.trace.clock(),
                    audience_person=memory_subject,
                    recognized=[f.get('identity') for f in context.get('faces', [])] +
                               [speaker.get('person_id') if speaker.get('state') == 'supported' else None])
            # Replies to people speak a reply tool's words as they stream (October 14 plan, step 5);
            # Rex's own beats are checked for repeats before speaking, so they never stream.
            # For a side conversation, wait for a complete, permitted choice before even
            # a tool's first words can play. An ordinary addressed turn still streams.
            aside = guarded(context)
            if self.room_sounds and not opportunity and transcript.trusted and not aside:
                now = self.trace.clock()
                if sound := self._room_sound(now, take=True):
                    context['room_sound'] = sound.context(now)
            if context.get('side_conversation'):
                self.trace.emit('side_conversation', turn_id=turn_id, **context['side_conversation'])
            stream_tool_text = bool(not aside and not opportunity and self.state is not None and not self.state.initiative.silent
                                    and context.get('photo_inspection', {}).get('intent') != 'teach')
            if (self.ranked_laugh and self.state.can_laugh() and not opportunity and not game_on
                    and not context.get('photo_inspection') and not context.get('introduced_with_message')
                    and not context.get('sentry') and context.get('reviewed_laughs')):
                context['shared_laughter'] = True
                if summary := self.state.laughter.take_summary(self.trace.clock()):
                    context['recent_laughter'] = summary
                    ((context.get('right_now') or {}).get('conversation') or {}).pop('own_it', None)
            if (self.state and memory_subject and not self.state.frozen and not self.state.initiative.silent
                    and not game_on and not context.get('sentry') and not planning_only and not owed_answer
                    and ((opportunity and opportunity.kind in {'visual_arrival', 'conversation_lull', 'reconsideration'})
                         or (not opportunity and transcript.trusted and not capture.truncated
                             and not capture.echo_risk and capture.overlap is not True))):
                try:
                    offered_dream = self.state.dreams.offer(memory_subject, context, step=agency_step,
                                                          question=None if opportunity else transcript.text)
                    if offered_dream or context.get('dreams_recalled'):
                        memory_accessed[0] = self._audience_bound_output = True
                    if offered_dream:
                        self.trace.emit('dream_offered', turn_id=turn_id, origin=context.get('trigger', 'human_turn'))
                except Exception as exc:
                    self.trace.emit('dream_unavailable', turn_id=turn_id, error_type=type(exc).__name__)
            messages, shown = self.history_messages(), context
            if company_change:
                present = self.state.present
                scene_images = opportunity.scene_images[-1:] if self_talk else ()
                if self_talk:
                    if scene_images and not context.get('faces'):
                        offered_at = present.take_solitude(scene_images[0].at)
                    ready = offered_at is not None
                else:
                    ready = present.take_return(opportunity.faces, opportunity.person_id)
                if not ready:
                    delivery.status, delivery.medium = 'suppressed', 'none'
                    return delivery
                if self_talk:
                    lull_valid = cancel.valid
                    cancel.valid = lambda: lull_valid() and present.still_alone(offered_at)
                    self._opportunity_guard = cancel.valid
                    self.trace.emit('self_talk_offered', turn_id=turn_id, frame_id=scene_images[0].frame_id)
                else:
                    self.trace.emit('welcome_back_offered', turn_id=turn_id)
                archive_context = {}
                messages = ()
                rex = context['right_now'].get('rex', {})
                # Keep the usual lull model and provider instructions for both.
                shown = {'trigger': 'reconsideration', opportunity.kind: True,
                         'agency_step': {'kind': 'contribute', 'scope': 'general'},
                         'right_now': {'rex': {'mood': rex.get('mood'),
                             'looking_toward': (rex.get('looking') or {}).get('toward')}},
                         'camera_continuity': context.get('camera_continuity')}
            board = twenty.active(context)
            if review_note and not board:
                raise Cancelled()
            if pet_prompt:
                messages = (*messages, pet_prompt)
            if context.get('jeopardy'):
                # A game turn sees the game and the turn only: no goals, memories or jokes (owner, October 26).
                from .jeopardy import request_view
                shown = request_view(context)
            if sentry_reply:
                # The guard's lines see the intruder (sentry mode): one picture of them, nothing else visual.
                scene_images = tuple(sentry_reply.get('images') or ())
                context.pop('scene_description', None)
                if sentry_reply.get('messages'):
                    # And only their own brief and this intrusion's exchange: October 22, given ordinary Rex's
                    # history and context, the alarm roasted the telescope instead of the intruder.
                    messages = tuple(sentry_reply['messages'])
                    shown = {'sentry': context['sentry'], 'trigger': context.get('trigger'),
                             'state_revision': context.get('state_revision')}
            if (not opportunity and not game_on and not sentry_reply and not context.get('sentry')
                    and not noise_after and not capture.self_noise_risk and observation):
                # Freeze at dispatch. Arrivals during streaming get their own normal turn;
                # they never trigger a second read, a classifier, or a restarted response.
                queued = queued_turns() if queued_turns else ()
                with self._lock:
                    if cancel.event.is_set():
                        raise Cancelled()
                    group = self._group_turns.view(turn_id, capture, transcript, observation,
                        self.history, queued, submitted_revision, FRAGMENT_JOIN_SECONDS,
                        (context.get('speaker') or {}).get('person_id'))
                if group:
                    shown = {**shown, 'group_exchange': group}
                    self.trace.emit('group_exchange', turn_id=turn_id,
                                    earlier=len(group['earlier_other_voice']), later=len(group['later_other_voice']))
            snapshot = Snapshot(self.session_id, turn_id, self.revision, messages,
                                context.get("speaker",{}).get("person_id") or "unresolved",
                                shown, self.state is not None, images=scene_images,
                                stream_tool_text=stream_tool_text)
            phrases = Queue(maxsize=4)
            worker = threading.Thread(target=self.output.run, args=(phrases, cancel, turn_id, delivery),
                                      name="r3x-output", daemon=True)
            self.output_worker = worker
            worker.start()
            splitter = Phrases()
            generated = ""
            model_at = self.trace.clock()
            self.trace.emit("model_request", turn_id=turn_id, primary_calls=1,
                            image_count=len(snapshot.images),image_bytes=sum(len(i.data_url) for i in snapshot.images),
                            observation_count=len(context.get("observations",[])),
                            purpose=opportunity.kind if opportunity else "conversation",
                            context_messages=len(snapshot.messages),
                            history_turns=len(self.history.turns),
                            history_characters=self.history.size(snapshot.messages),
                            context_chars=context_sizes(context),
                            reasoning_effort=getattr(self.brain,"reasoning_effort",None))
            went_silent, withheld = [False], [False]
            from .semantics import VISUAL_CHECKS, VISUAL_CUE, blank_text_to_null
            def look_phrase(phrase):
                # Suppress a verbatim comma-tail echo on camera answers. This only removes
                # copied text from playback. It supplies no identity or attribution evidence.
                if not opportunity and phrase and ',' in utterance:
                    tail = utterance.rsplit(',', 1)[-1].strip().rstrip('.?!')
                    if tail and tail.isalpha() and tail[0].isupper():
                        for mark in ('.', '?', '!'):
                            phrase = phrase.replace(', ' + tail + mark, mark)
                        if phrase.startswith(tail + ', '):
                            phrase = phrase[len(tail) + 2:] or phrase
                return phrase

            def generate(request, *, already_queued=""):
                nonlocal first_token_at, first_output_at, generated
                opening = ""
                calls = []
                stream = None
                if not opportunity and first_output_at is None:
                    self.reply_wait_since = self.trace.clock()
                try:
                    stream = self.brain.reply(request, cancel)
                    for delta in stream:
                        cancel.check()
                        if first_output_at is None:
                            self.reply_wait_since = None
                            # Prose or a finished tool call, whichever comes first. 170 of 205
                            # recent replies went through a tool and had no model timing at all.
                            first_output_at = self.trace.clock()
                        if isinstance(delta, ToolText):
                            # The first fragment can play before the full tool is validated.
                            if delta.name in VISUAL_CHECKS:
                                if delta.call_id in streamed or not delta.text.strip():
                                    continue
                                delta = ToolText(delta.call_id, delta.name, VISUAL_CUE, True)
                            if request.stream_tool_text and not request.continuation:
                                # A completed empty field is a stream event, with no words to finish.
                                if delta.call_id not in streamed and not delta.text.strip():
                                    continue
                                if first_token_at is None:
                                    first_token_at = self.trace.clock()
                                    self.trace.emit("model_first_text", turn_id=turn_id, streamed_from=delta.name)
                                streamed[delta.call_id] = streamed.get(delta.call_id, '') + delta.text
                                ready = splitter.add(delta.text)
                                if delta.done:
                                    # The whole line is in: speak its last phrase now, not when the
                                    # rest of the call and the response have finished.
                                    tail = splitter.finish()
                                    ready = [*ready, tail] if tail else ready
                                for phrase in ready:
                                    if delta.name in {'set_robot_pose', 'drive_base'} and delta.call_id not in streamed_phrases:
                                        phrase = before_motion(phrase)
                                    streamed_phrases[delta.call_id] = streamed_phrases.get(delta.call_id, 0) + 1
                                    put_phrase(phrases, phrase, cancel)
                            continue
                        if isinstance(delta, ToolCall):
                            if company_change:
                                from .mood import valid_company_line
                                if not valid_company_line(delta, self_talk=self_talk):
                                    raise ProviderFailure('InvalidCompanyLine')
                            if aside and delta.name not in CONVERSATIONAL and delta.name != 'twenty_move':
                                raise ProviderFailure('ToolNotOffered')
                            from dataclasses import replace as replace_call
                            if delta.name in VISUAL_CHECKS:
                                cue = delta.arguments.get('say_first')
                                if isinstance(cue, str) and cue.strip():
                                    delta = replace_call(delta, arguments={**delta.arguments, 'say_first': VISUAL_CUE})
                            delta = replace_call(delta, arguments=blank_text_to_null(delta.name, delta.arguments))
                            from .semantics import as_existing_tool
                            if delta.name == 'tell_fortune':
                                fortunes.add(delta.call_id)
                            delta = as_existing_tool(delta)   # The fortune and the toast (November 26).
                            # General intent replies follow ordinary prose once audible.
                            # Questions and memory-bearing tools retain audience guards.
                            update = delta.arguments.get('intent_update') or {}
                            if delta.name == 'ask_face_question':
                                self._question_track = delta.arguments.get('face_track_id')
                            self._audience_bound_output = (memory_accessed[0] or
                                bool(agency_step and agency_step['scope']=='audience') or delta.name in
                                {'ask_face_question', 'use_memory_opportunity', 'use_visual_memory'}
                                or bool(update.get('memory_ids')))
                            calls.append(delta)
                            continue
                        if company_change:
                            raise ProviderFailure('ToolRequired')
                        if aside and not request.continuation and not request.context.get('initiative_changed'):
                            raise ProviderFailure('ToolRequired')
                        if agency_step and agency_step['kind'] != 'contribute' and not request.continuation:
                            raise ProviderFailure('AgencyStepRequiresActionTool')
                        if first_token_at is None:
                            first_token_at = self.trace.clock()
                            self.trace.emit("model_first_text", turn_id=turn_id)
                        if request.context.get('photo_inspection',{}).get('intent')=='teach':
                            raise ProviderFailure('PhotoTeachingRequiresDecision')
                        if (self.state and self.state.initiative.silent and not went_silent[0]
                                and not opportunity):
                            # Told not to speak until released (October 3: he answered an
                            # "okay" two minutes into such a request). Words are withheld
                            # unless this very turn set the silence or lifted it.
                            if not withheld[0]:
                                withheld[0] = True
                                self.trace.emit('silent_reply_withheld', turn_id=turn_id)
                            continue
                        generated += delta
                        if len(generated) > 4000:
                            raise ProviderFailure("ReplyLengthLimit")
                        if request.context.get('trigger') != 'pet_arrival':
                            # A result can echo the entire pre-tool line across several
                            # chunks. Release the text at the first difference.
                            if already_queued:
                                opening += delta
                                start = opening.lstrip()
                                if already_queued.startswith(start):
                                    continue
                                delta = opening
                                if start.startswith(already_queued) and start[len(already_queued)].isspace():
                                    delta = start[len(already_queued):].lstrip()
                                    if not delta:
                                        continue
                                    self.trace.emit('tool_opening_echo_removed', turn_id=turn_id)
                                already_queued = opening = ''
                            for phrase in splitter.add(delta):
                                put_phrase(phrases, look_phrase(phrase) if request.context.get('inspection') else phrase, cancel)
                    if request.context.get('inspection') and not calls:
                        splitter.pending = look_phrase(splitter.pending)
                    cancel.check()
                    if opening and opening.strip() == already_queued:
                        generated = ''  # Only the echo. Use the usual empty-result recovery.
                    elif opening:
                        for phrase in splitter.add(opening):
                            put_phrase(phrases, phrase, cancel)
                    if calls and generated.strip():raise ProviderFailure("SpeechToolProtocolViolation")
                    if request.context.get('trigger') == 'pet_arrival' and generated.strip():
                        # Check the whole unsolicited entrance before its first phrase can escape.
                        from .photo_flow import requested_entrance
                        if requested_entrance(request.context, generated):
                            for phrase in splitter.add(generated):
                                put_phrase(phrases, phrase, cancel)
                        else:
                            self.trace.emit('arrival_skipped', turn_id=turn_id, reason='not_requested_entrance')
                            generated = ''
                    return calls
                finally:
                    self.reply_wait_since = None
                    close = getattr(stream, "close", None)
                    if close:
                        close()
            try:
                calls = generate(snapshot)
            except ProviderFailure as exc:
                if not aside or str(exc) not in {'ToolRequired', 'ToolNotOffered', 'UnofferedTool'}:
                    raise
                # An out-of-scope choice cannot authorize speech, an action or an apology.
                self.trace.emit('reply_suppressed', turn_id=turn_id, reason='side_conversation',
                                refused=str(exc))
                with self._lock:
                    cancel.check()
                    self.state.keep_aside(turn_id)
                delivery.status, delivery.medium = 'suppressed', 'none'
                put_phrase(phrases, None, cancel)
                worker.join(timeout=2)
                return delivery
            if board and len(calls) == 1 and calls[0].name == 'twenty_move':
                # Repair an invalid move before its words enter history or the playback queue.
                try:
                    twenty.check(board, calls[0].arguments, transcript, review_note)
                except ValueError as exc:
                    from dataclasses import replace as replace_snapshot
                    self.trace.emit('model_request', turn_id=turn_id, primary_calls=0,
                                    purpose='twenty_move_retry', reason=str(exc))
                    calls = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {
                        'role':'developer', 'content':f'Unspoken move rejected ({exc}). Use the same board and '
                        'answer. Choose a valid twenty_move now. Use clarify if the answer is uncertain.'})))
            from .semantics import INITIATIVE_TOOLS
            if (len(calls) == 1 and calls[0].name in INITIATIVE_TOOLS and not generated.strip()
                    and self.state is not None and not opportunity):
                # October 22 (1072c10a): "You can talk again, but you can raise your visor too" lifted
                # quiet and promised the visor, and the visor never moved: one tool per turn, and the
                # follow-up after a mode change had none. The switch is applied first; the same turn
                # then answers the rest, any tool but the switch included.
                snapshot = self._change_initiative(calls[0], snapshot, context, turn_id, cancel, went_silent)
                calls = generate(snapshot)
            if (len(calls) == 1 and calls[0].name == 'animate_lights' and not generated.strip() and not opportunity
                    and not (calls[0].arguments.get('text') or '').strip() and self.state is not None
                    and not self.state.initiative.silent):
                # October 22 (1072c10a): "Okay, do it." and "No, not the sparkle..." each got a silent
                # sparkle and no word. Someone who spoke to him gets words with the lights; asked once,
                # and if the line still does not come the lights run on their own.
                from dataclasses import replace as replace_snapshot
                self.trace.emit('model_request', turn_id=turn_id, primary_calls=0, purpose='light_words_retry',
                                reasoning_effort=getattr(self.brain, 'reasoning_effort', None))
                retry = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {'role': 'developer', 'content':
                    'You are answering them, so animate_lights needs text: the short line you say right after the '
                    'lights. If lights are not what they asked for, use the tool for what they did ask instead.'})))
                if retry or generated.strip():
                    calls = retry
            if (game_on and len(calls) == 1 and calls[0].name == 'remain_silent' and not generated.strip()
                    and calls[0].arguments.get('reason') != 'unfinished_thought' and self.state.jeopardy.answering()
                    and (transcript.trusted or noise_after)):
                # October 26 (paid probe): "Who is Descartes?" got silence (no_response_needed), "Who is Hawthorne?"
                # too (background_conversation), and the clock would have run out on them. Words while a clue is
                # open are asked about once; then the silence stands. Words the recognizer was unsure of are not
                # asked about again (owner, October 26: a servo sound heard as "Okay." took a second call).
                from dataclasses import replace as replace_snapshot
                self.trace.emit('model_request', turn_id=turn_id, primary_calls=0, purpose='jeopardy_silence_retry',
                                reasoning_effort=getattr(self.brain, 'reasoning_effort', None))
                calls = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {'role': 'developer', 'content':
                    'A clue is open and someone just spoke. If their words were any attempt at a response, right or '
                    'wrong, rule on it now with jeopardy_ruling. Stay silent only if the words were not meant as a '
                    'response (talk to someone else or a pet, an unfinished thought).'})))
            new = (context.get('right_now') or {}).get('getting_to_know') if self.state else None
            if (new and not opportunity and not game_on and not context.get('sentry') and transcript.trusted
                    and len(calls) == 1 and calls[0].name == 'remain_silent' and not generated.strip()
                    and calls[0].arguments.get('reason') == 'no_response_needed' and not self.state.initiative.silent
                    and acquaintance.answering(self.state, new, self.trace.clock())):
                # December 23 (2439f5c1): "Bret told me you helped bring Max into the world." "I did." Silence.
                # Asked about once; then the silence stands.
                from dataclasses import replace as replace_snapshot
                self.trace.emit('model_request', turn_id=turn_id, primary_calls=0, purpose='newcomer_silence_retry',
                                reasoning_effort=getattr(self.brain, 'reasoning_effort', None))
                calls = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {'role': 'developer', 'content':
                    f"You were just talking to {new['name']}, who is new to you, and these words are most likely the answer. "
                    'However short, it is an opening: react to it in a few words and ask for more of the story. Stay '
                    'silent only if the words were plainly for someone else, a goodbye or a wish to be left alone.'})))
            repeated = (self._repeats_recent_line(calls[0], context.get('earlier_play', ()))
                        if (agency_step or company_change) and len(calls) == 1 and not generated.strip() else None)
            silence = (calls[0].arguments.get('reason') if agency_step and agency_step['kind'] in {'contribute', 'gesture'}
                       and len(calls) == 1 and calls[0].name == 'remain_silent' and not generated.strip() else None)
            from .proactive import HUMAN_FLOOR_SECONDS
            quiet = self.trace.clock() - self.last_trusted_speech_at
            if silence and ((agency_step.get('unanswered_lines') and not agency_step.get('wonder'))
                            or (agency_step.get('wonder') and silence == 'no_response_needed')):
                # A deliberate pause after noticing something or getting no response
                # is final. Don't pay for a second opinion that pressures him to fill it.
                silence = None
            if silence in {'other_addressee', 'background_conversation'} and quiet >= HUMAN_FLOOR_SECONDS:
                # October 24 (b5ef657c): the "what if", due after two quiet minutes with the owner alone, was let
                # go as talk between other people. Nobody talking is a fact of the clock, not a reading of
                # words; asked once more, then the silence stands.
                from dataclasses import replace as replace_snapshot
                self.trace.emit('model_request', turn_id=turn_id, primary_calls=0, purpose='quiet_room_silence_retry',
                                reasoning_effort=getattr(self.brain, 'reasoning_effort', None))
                calls = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {'role': 'developer', 'content':
                    f'Nobody has said a word for {round(quiet)} seconds, so nobody is talking to each other now. '
                    'Reconsider in light of that. If they need time or a change of subject would intrude, stay silent.'})))
                repeated = (self._repeats_recent_line(calls[0], context.get('earlier_play', ()))
                            if len(calls) == 1 and not generated.strip() else None)
            if (not repeated and agency_step and not agency_step.get('wonder') and not agency_step.get('opener') and not agency_step.get('new_thing')
                    and not agency_step.get('dark_room')
                    and len(calls) == 1 and not generated.strip() and self._asks_over_open_question(calls[0])):
                # A "what if" after 45 quiet seconds is the one new question the owner asked for (October 23), and
                # so is asking after something that just appeared or vanished ("where did your telescope go?",
                # December 4; paid probe: 1 of 3 such beats was refused here after an unanswered weekend question).
                # Owner ruling, September 18: after his own unanswered question Rex cracks a joke
                # rather than asking again. October 13 probe: a beat stacked a second question.
                self.trace.emit('agency_question_stacked', turn_id=turn_id, name=calls[0].name)
                from dataclasses import replace as replace_snapshot
                self.trace.emit('model_request',turn_id=turn_id,primary_calls=0,purpose='agency_question_retry',
                    reasoning_effort=getattr(self.brain,'reasoning_effort',None))
                calls = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {'role':'developer','content':
                    'Your last question has not been answered yet. Do not ask another one: make a short, light remark '
                    'or joke that fits the moment, or let this beat go with remain_silent.'})))
                if len(calls) == 1 and self._asks_over_open_question(calls[0]):
                    raise ProviderFailure('AgencyBeatStackedQuestion')
            if repeated and company_change:
                raise ProviderFailure('RepeatedCompanyLine')
            if repeated:
                # Hosted probe, October 2: a beat about a no-smiling challenge was delivered as a
                # word-for-word repeat of the previous line. One bounded retry, then the beat fails.
                self.trace.emit('agency_repeat_rejected', turn_id=turn_id, name=calls[0].name, repeated=repeated)
                from dataclasses import replace as replace_snapshot
                self.trace.emit('model_request',turn_id=turn_id,primary_calls=0,purpose='agency_repeat_retry',
                    reasoning_effort=getattr(self.brain,'reasoning_effort',None))
                calls = generate(replace_snapshot(snapshot, messages=(*snapshot.messages, {'role':'developer','content':
                    f'You already said "{repeated}". Leave that subject entirely. Surprise them with a fresh thought of your own. '
                    'A question in new words about the same thing is still a repeat.'})))
                if len(calls) == 1 and self._repeats_recent_line(calls[0], context.get('earlier_play', ())):
                    raise ProviderFailure('AgencyBeatRepeatedRecentLine')
            if len(calls)==1 and calls[0].name=='revise_agency_plan' and not generated.strip():
                from .semantics import validate
                from dataclasses import replace
                validate(calls[0].name,calls[0].arguments)
                if not agency_step or agency_step.get('origin')=='recovery':
                    raise ProviderFailure('AgencyStepUnavailable')
                reason=calls[0].arguments['reason']
                with self._lock:
                    cancel.check()
                    self.trace.emit('agency_revision_requested',turn_id=turn_id,reason=reason)
                    agency.finish(agency_step,Delivery(status='suppressed',medium='none'),None,self.trace.clock(),reason)
                    # The goal's premise failed: it ends (a fresh goal is planned next) and
                    # this lull still gets one improvised beat instead of silence.
                    agency.replace('revised')
                    agency.install_recovery_step(bound_audience,agency.revision,self.trace.clock(),capabilities,
                        subject_person=self._subject_person(context))
                    agency_step=agency.step(self.trace.clock())
                    if agency_step is None:
                        raise ProviderFailure('AgencyNoRunnableBeat')
                    self.agency_scope=agency_step['scope']
                context={**context,'agency_step':agency_step}
                self._general_beat(context)
                self.trace.emit('agency_step_started',turn_id=turn_id,**agency_step)
                self.trace.emit('model_request',turn_id=turn_id,primary_calls=0,purpose='agency_step_recovery',
                    reasoning_effort=getattr(self.brain,'reasoning_effort',None))
                # The improvised beat is an entertain beat: no camera frame (see goal frame filtering).
                context.pop('scene_description',None)
                recovery=replace(snapshot,context=context,images=(),messages=(*snapshot.messages,{'role':'developer','content':
                    'The previous beat was abandoned and nothing from it was spoken or performed. '
                    'Do the replacement beat now. Do not repeat the abandoned premise or explain the planning correction.'}))
                calls=generate(recovery)
            if not calls and not generated.strip() and withheld[0]:
                delivery.status, delivery.medium = 'suppressed', 'none'   # Silence kept, not a failure.
                self.trace.emit('reply_suppressed', turn_id=turn_id, reason='silent_until_released')
            elif not calls and not generated.strip():
                if context.get('trigger') == 'pet_arrival':
                    delivery.status, delivery.medium = 'suppressed', 'none'
                else:
                    raise ProviderFailure('EmptyModelResponse')
            if calls and len(calls)==1 and self.state and not generated.strip():
                from .semantics import LEAD_IN_TOOLS
                lead_in = calls[0].arguments.get('say_first') if calls[0].name in LEAD_IN_TOOLS else None
                if context.get('trigger') != 'pet_arrival' and isinstance(lead_in, str) and lead_in.strip():
                    # A few words now, while the look or lookup runs (October 14: 6-10 s of silence).
                    if calls[0].call_id not in streamed:
                        put_phrase(phrases, lead_in, cancel)
                    self.history.append({'role': 'developer', 'content': 'Already said aloud while checking: '
                        + json.dumps(lead_in, ensure_ascii=False) + '. The answer follows it; do not repeat it.'})
                from .photo_memory import PHOTO_TOOLS
                if calls[0].name in PHOTO_TOOLS:
                    from .photo_flow import run as photo_run
                    reply = photo_run(self,calls[0],snapshot,generate,cancel)
                    calls = [reply] if isinstance(reply, ToolCall) else []
                    if isinstance(reply, str) and reply:
                        generated += reply
                        for phrase in splitter.add(reply):put_phrase(phrases,phrase,cancel)
                    if not calls and not generated.strip() and context.get('trigger') == 'pet_arrival':
                        delivery.status, delivery.medium = 'suppressed', 'none'
            if calls:
                if not self.state or len(calls) != 1 or generated.strip():
                    raise ProviderFailure("SpeechToolProtocolViolation")
                call = calls[0]
                if call.name == 'revise_agency_plan':
                    raise ProviderFailure('AgencyRevisionRecoveryLimit')
                from .semantics import GAME_TOOLS, MEMORY_SAVES, SCHEDULE_TOOLS, SPOKEN_RESULT_TOOLS
                if call.name in SCHEDULE_TOOLS and call.arguments.get('next_opportunity') is not None:
                    from dataclasses import replace
                    try:
                        with self._lock:
                            schedule_proposal = self.state.initiative.prepare_schedule(call.arguments['next_opportunity'], context)
                    except ValueError as exc:
                        self.trace.emit('reconsideration_rejected', turn_id=turn_id, reason=str(exc))
                        call = replace(call, arguments={**call.arguments, 'next_opportunity': None})
                from .invitations import TOOLS as INVITATION_TOOLS
                if call.name in INVITATION_TOOLS and call.arguments.get('invitation_update') is not None:
                    from dataclasses import replace
                    try:
                        with self._lock:
                            if (isinstance(call.arguments['invitation_update'],dict) and call.arguments['invitation_update'].get('scope')=='general' and
                                (call.name=='use_memory_opportunity' or (call.arguments.get('intent_update') or {}).get('memory_ids') or
                                 (call.arguments.get('intent_update') or {}).get('target_ids'))):
                                raise ValueError('GeneralInvitationCannotUsePrivateMemoryOrTargets')
                            if (isinstance(call.arguments['invitation_update'],dict) and call.arguments['invitation_update'].get('scope')=='general' and
                                call.name=='use_visual_memory' and not any(r['id']==call.arguments.get('observation_id') and
                                    r.get('audience')=='general' for r in context.get('visual_memory',[]))):
                                raise ValueError('GeneralInvitationCannotUsePrivateVisualMemory')
                            invitation_proposal = self.state.initiative.invitations.prepare(
                                call.arguments['invitation_update'],context,call.arguments.get('text'),
                                schedule_proposal,self.trace.clock())
                    except ValueError as exc:
                        self.trace.emit('invitation_rejected',turn_id=turn_id,reason=str(exc))
                        call = replace(call,arguments={**call.arguments,'invitation_update':None})
                from .semantics import greeting_violation
                violation = None if agency_step else greeting_violation(context, call)
                if violation:
                    raise ProviderFailure(violation)
                if (call.name == 'music' and call.arguments.get('action') in {'play', 'next', 'now_playing'}
                        and call.arguments.get('text') is not None):
                    # The announcement names what was found, so it is written from the result (owner, November 18).
                    from dataclasses import replace
                    call = replace(call, arguments={**call.arguments, 'text': None})
                self.trace.emit("tool_proposed",turn_id=turn_id,call_id=call.call_id,name=call.name,arguments=dict(call.arguments))
                if call.name == 'tell_joke':
                    memory_accessed[0] = self._audience_bound_output = True
                    if opportunity or not transcript.trusted or self.state.initiative.silent:
                        raise ProviderFailure('JokeNotOffered')
                    result = self._requested_joke(call, context, utterance, cancel, turn_id)
                tool_context = context
                if (call.name == 'introduce_person' and self.portrait and not opportunity
                        and not self.state.frozen and not self.state.sentry.active and transcript.trusted):
                    from .portrait import introduction_view
                    with self._lock:
                        plan = self.state.portrait_plan(call, context, cancel)
                    if plan and self.output.drive.plan_availability(plan.origin)[0]:
                        from .drive import DriveAction
                        from .output import SpeechMark
                        mark = SpeechMark()
                        delivery.status, delivery.medium = 'requested', 'audio'
                        put_phrase(phrases, call.arguments['closer_line'], cancel)
                        put_phrase(phrases, mark, cancel)
                        while not mark.reached.wait(.05):
                            cancel.check()
                            if not worker.is_alive():
                                raise ProviderFailure('OutputWorkerStopped')
                        cancel.check()
                        if not delivery.completed_text:
                            raise ProviderFailure('IntroductionAnnouncementUnheard')
                        streamed[call.call_id] = call.arguments['closer_line']
                        drive_action = DriveAction(plan)
                        driving[0] = self.motion_committed = True
                        try:
                            self.output.start_drive(drive_action, phrases, cancel, turn_id)
                            while not drive_action.done.wait(.05):
                                cancel.check()
                        finally:
                            driving[0] = False
                        from dataclasses import asdict
                        drive_noted = True
                        self.trace.emit('drive_result', turn_id=turn_id, **asdict(drive_action.receipt))
                        tool_context = dict(context, _approach=drive_action.receipt.status)
                        cancel.check()
                    if not plan or drive_action.receipt.status == 'completed':
                        view = introduction_view(self.portrait, self.state.faces, call, cancel, self.trace)
                        if view:
                            tool_context = dict(tool_context, _portrait=view)
                with self._lock:
                    cancel.check()
                    if (call.name in {"recall_conversations","remember_episode","retract_episode"}
                            or call.name == 'recall' and call.arguments.get('query')):
                        memory_accessed[0] = True
                        refresh_current_view(context)
                        cancel.check()
                    if call.arguments.get('intent_update') is not None or call.name == 'respond_with_intent':
                        refresh_current_view(context)
                        if intent_audience(context) != request_audience:
                            if (call.name != 'respond_with_intent' or
                                    (call.arguments.get('intent_update') or {}).get('memory_ids')):
                                raise ProviderFailure('IntentAudienceChanged')
                            # Optional planning has no authority to withhold an ordinary reply.
                            # Do not transplant the old audience's intention to the new view.
                            from dataclasses import replace
                            call = replace(call, arguments={**call.arguments, 'intent_update': None})
                            self.trace.emit('conversation_intent_rejected', source_id=turn_id,
                                reason='IntentAudienceChanged', operation='continued_without_intent')
                    try:
                        if call.name == 'describe_view':
                            from .contracts import ToolResult
                            model = getattr(getattr(self.brain,'capability',None),'model',None) or 'scripted-or-unspecified'
                            try:
                                revision = self.state.save_visual(call,context,self.session_id,model,cancel)
                            except ValueError as exc:
                                if str(exc) != 'VisualEvidenceUnavailable': raise
                                result = ToolResult(call.call_id,'rejected','VisualEvidenceUnavailable',self.state.store.revision)
                                self.trace.emit('tool_result',name=call.name,request_id=result.request_id,
                                    outcome=result.outcome,reason=result.reason,revision=result.revision,data={})
                                delivery.status,delivery.medium='suppressed','none'
                                put_phrase(phrases,None,cancel)
                                worker.join(timeout=2)
                                return delivery
                            visual_selected = context['scene_description']['request_id']
                            result = ToolResult(visual_selected,'ok','VisualDescriptionSaved',revision)
                            self.trace.emit('visual_description_saved',turn_id=turn_id,observation_id=visual_selected,model=model)
                        elif call.name == 'wait_for':
                            # Not now: the beat waits for the moment the performer chose.
                            from .contracts import ToolResult
                            with self._lock:
                                self.state.agency.defer(agency_step, call.arguments, self.trace.clock())
                            agency_deferred = True
                            result = ToolResult(call.call_id,'ok','BeatDeferred',self.state.store.revision)
                        elif call.name == 'tell_joke':
                            if result.outcome == 'ok':
                                requested_material.append({'premise':result.data['premise'], 'line':result.data['text']})
                        elif call.name == 'roast':
                            result = self._roast(call, context, cancel, turn_id, requested_material)
                        elif call.name == 'inspect_view':
                            inspection_request = self.state.propose_inspection(call,context,cancel)
                            from .contracts import ToolResult
                            result = ToolResult(inspection_request.request_id,'ok','InspectionProposed',self.state.store.revision)
                        elif call.name == 'drive_base':
                            from .contracts import ToolResult
                            try:
                                call = self._trip_without_unavailable_moves(call, context, turn_id)
                                drive_plan = self.state.propose_drive(call,context,cancel)
                                result = ToolResult(drive_plan.request_id,'ok','DriveProposed',self.state.store.revision)
                            except ValueError as exc:
                                drive_plan = None
                                result = ToolResult(call.call_id,'rejected',str(exc),self.state.store.revision)
                                self.trace.emit('drive_rejected',turn_id=turn_id,reason=str(exc))
                        elif call.name in {'set_robot_pose','set_robot_joints'}:
                            pose = self.state.propose_pose(call,context,cancel)
                            from .contracts import ToolResult
                            result = ToolResult(call.call_id,'ok','PoseProposed',self.state.store.revision)
                        elif call.name == 'animate_lights':
                            if isinstance(call.arguments.get('text'), str) and not call.arguments['text'].strip():
                                call.arguments['text'] = None
                            if call.arguments.get('text') is None or call.arguments.get('pattern') == 'blink':
                                call.arguments['timing'] = 'before_speech'
                            elif call.arguments.get('pattern') == 'sparkle':
                                call.arguments['timing'] = 'during_speech'   # Words at once; the chest sparkles as he talks.
                            self.trace.emit('light_request_prepared',turn_id=turn_id,arguments=dict(call.arguments))
                            light_request = self.state.propose_lights(call,context,cancel)
                            from .contracts import ToolResult
                            result = ToolResult(light_request.request_id,'ok','LEDProposed',self.state.store.revision)
                        elif call.name == 'respond_with_gesture':
                            gesture, anchor = self.state.propose_performance(call, context, cancel)
                            performance_gesture = gesture
                            from .contracts import ToolResult
                            result = ToolResult(gesture.request_id,'ok','PerformanceProposed',self.state.store.revision)
                        elif call.name == 'shift_attention':
                            attention_intent = self.state.propose_attention(call, context, cancel)
                            from .contracts import ToolResult
                            result = ToolResult(attention_intent.request_id, 'ok', 'AttentionProposed', self.state.store.revision)
                        else:
                            result = self.state.execute_opportunity(call,context,cancel) if opportunity else self.state.execute(call,context["state_revision"],cancel,context=tool_context)
                            if call.name == 'music' and result.outcome == 'ok':
                                music_cue = result.data.get('cue')   # Queued after the line this turn says.
                    except ValueError as exc:
                        if opportunity and agency_step and call.name in {'shift_attention', 'set_robot_pose', 'set_robot_joints'}:
                            # October 22 (1072c10a): a look beat aimed at a person id failed its whole
                            # turn twice. The glance is let go with its reason; the goal goes on.
                            # November 28 (probe, own-reasons): the same for a pose the state owner refuses on
                            # his own beat (look_left on a look beat: OnlyHisOwnVisorThisBeat), which failed
                            # the whole turn. He says nothing about it (nobody asked for it).
                            agency_revision_reason = 'ToolRejected:' + (str(exc) or type(exc).__name__)
                            self.trace.emit('tool_refused', turn_id=turn_id, name=call.name, reason=agency_revision_reason[13:])
                            delivery.status, delivery.medium = 'suppressed', 'none'
                            put_phrase(phrases, None, cancel)
                            worker.join(timeout=2)
                            return delivery
                        if opportunity:
                            raise
                        # October 3: a look aimed at a face id the tool does not take raised an
                        # error, the whole turn failed, and the person's remark got no reply. A
                        # refused proposal goes back to the model, which still answers them.
                        from .contracts import ToolResult
                        result = ToolResult(call.call_id,'rejected',str(exc) or type(exc).__name__,self.state.store.revision)
                        self.trace.emit('tool_refused',turn_id=turn_id,name=call.name,reason=result.reason)
                    if result.outcome!='ok' and opportunity:
                        raise ProviderFailure(result.reason)
                    # Only the final reply knows what it actually raised. A plan's evidence can
                    # contain several claims, or the whole subject may have changed by delivery.
                    if call.name == 'use_memory_opportunity' and result.outcome == 'ok':
                        memory_selected = result.data
                    elif (agency_step and call.name in {'respond_with_intent', 'respond_with_gesture'}
                          and any(row['claim_id'] == call.arguments.get('asked_about')
                                  for row in context.get('memory_opportunities', ()))):
                        memory_selected = self.state.select_memory(context, call.arguments['asked_about'],
                                                                   call.arguments['text'])
                    if memory_selected:
                        previous_valid = cancel.valid
                        selected_revision = result.revision
                        selected_day = context['calendar_date']
                        cancel.valid = lambda: (previous_valid() and self.state.store.revision == selected_revision
                                                and self.state.calendar_today().isoformat() == selected_day)
                    if (result.outcome=='ok' and call.arguments.get('intent_update') is not None and latest_faces
                            and (call.name != 'respond_with_intent' or call.arguments['intent_update'].get('memory_ids'))):
                        previous_guard = cancel.guard
                        intent_bound = (call.name in {'ask_face_question','use_memory_opportunity'}
                            or bool(call.arguments['intent_update'].get('memory_ids')))
                        intent_rejection_logged = False
                        def intent_output_valid():
                            nonlocal intent_rejection_logged
                            if previous_guard is not None and not previous_guard():return False
                            # General words already playing may finish through a camera gap.
                            # Targeted questions/private memory retain their audience guard.
                            if delivery.first_audio_at is not None and not intent_bound:return True
                            fresh = latest_faces(self.trace.clock())
                            current = {'current_view':{'faces':fresh}, 'speaker':context.get('speaker',{})}
                            valid = intent_audience(current) == request_audience
                            if not valid and not intent_rejection_logged:
                                intent_rejection_logged = True
                                self.trace.emit('intent_output_rejected',turn_id=turn_id,
                                    reason='audience_changed_or_stale',speech_started=delivery.first_audio_at is not None)
                            return valid
                        cancel.guard = intent_output_valid
                    if result.outcome=='ok' and call.name in {'inspect_view','shift_attention','respond_with_gesture','drive_base','set_robot_pose','set_robot_joints'}:
                        from .visual_memory import audience
                        from .actions import act_words
                        heard_words = None if opportunity else (context.get('current_utterance') or
                                                                (transcript.text if transcript is not None else None))
                        self.state.actions.begin(result.request_id,call.name,call.arguments.get('question') or call.arguments.get('purpose') or
                            (agency_step or {}).get('instruction') or call.arguments.get('text') or str(call.arguments.get('poses') or call.arguments.get('positions')),turn_id,audience(context),self.trace.clock(),
                            # Owner, November 28: what he did and why, so "why did you do that?" has an answer.
                            did=act_words(call.name, call.arguments),
                            why=(call.arguments.get('purpose') or (call.arguments.get('reason') if call.name == 'shift_attention' else None)
                                 or (agency_step or {}).get('purpose')),
                            own=opportunity is not None, asked=(heard_words or '')[:160] or None,
                            # Any audience may hear the planner's reason for an impersonal beat; one the performer
                            # wrote itself, with someone's private memory in front of it, stays with that person.
                            general=bool(agency_step and agency_step.get('scope') == 'general'
                                         and call.arguments.get('purpose') in (None, agency_step.get('purpose'))
                                         and call.name != 'shift_attention'),
                            person=memory_subject)
                        action_started=True
                        self.trace.emit('action_started',turn_id=turn_id,request_id=result.request_id,kind=call.name)
                if agency_step and result.outcome != 'ok':
                    agency_revision_reason = 'ToolRejected:'+result.reason
                if (result.outcome == 'ok' and context.get('shared_laughter')
                        and call.name in ('respond_with_intent', 'respond_with_gesture')):
                    laugh_choice = call.arguments.get('if_they_laugh')
                schedule_accepted = result.outcome == 'ok'
                invitation_changed = False
                if invitation_proposal and invitation_proposal.action!='open' and result.outcome=='ok':
                    with self._lock:
                        cancel.check()
                        pending_invitation = self.state.initiative.invitations.pending
                        invitation_audience_valid = True
                        if pending_invitation and pending_invitation['scope']=='audience' and latest_faces:
                            from .conversation_intent import audience
                            invitation_audience_valid = audience({'faces':latest_faces(self.trace.clock()),
                                'speaker':context.get('speaker',{})})==invitation_proposal.audience
                        if invitation_audience_valid:
                            invitation_changed = self.state.initiative.invitations.transition(invitation_proposal,self.trace.clock())
                        else:
                            self.trace.emit('invitation_rejected',turn_id=turn_id,reason='InvitationAudienceChanged')
                        if invitation_changed and schedule_proposal is None:
                            self.state.initiative.cancel_schedule('invitation_closed')
                        invitation_proposal = None
                schedule_guard = cancel.guard
                self.trace.emit("tool_validated" if call.name in {"shift_attention","respond_with_gesture","inspect_view","animate_lights","set_robot_pose","set_robot_joints","drive_base"} else "tool_executed",
                                turn_id=turn_id,request_id=result.request_id,outcome=result.outcome)
                if (result.outcome=='ok' and call.name=='conversation_feedback' and
                    result.data['action']=='floor_resolved' and not self.state.initiative.floor_held(self.trace.clock())):
                    self.proactive_hold_until = float('-inf')
                if result.outcome=='ok' and call.name=='describe_view':
                    selected_revision=result.revision
                    previous_guard=cancel.guard
                    cancel.guard=lambda: (previous_guard is None or previous_guard()) and self.state.store.revision==selected_revision
                    observation_selected = next(c for c in context['observations'] if c['cue_id']==context['scene_description']['cue_id'])
                    previous_valid = cancel.valid
                    cancel.valid = lambda: previous_valid() and observation_ready()
                    if call.arguments['text'] is not None:
                        visual_proposed_text=call.arguments['text']
                        put_phrase(phrases,call.arguments['text'],cancel)
                    else:
                        delivery.status,delivery.medium='suppressed','none'
                elif result.outcome=='ok' and call.name=='inspect_view':
                    from dataclasses import asdict, replace
                    import json
                    expected_revision = result.revision
                    # On the robot a direction turns the head; the simulation harness keeps its own directions.
                    head_look = (inspection_request.direction if context.get('inspection_mode') == 'head_looks'
                                 and inspection_request.direction in {*HEAD_LOOKS, 'last_look'} else None)
                    head_arrived = None
                    if head_look:
                        head_arrived = self._look_toward(head_look, cancel, inspection_request.request_id + ':head', turn_id,
                            requested=not opportunity,
                            why=('asked to: ' + (context.get('current_utterance') or transcript.text)) if transcript is not None and not opportunity
                                else (agency_step or {}).get('instruction') or inspection_request.question)
                        with self._lock:
                            self.state.attention.scene.invalidate(self.trace.clock())
                            inspection_request = replace(inspection_request, direction='current',
                                view_epoch=self.state.attention.scene.view_epoch,
                                captured_after=None if head_arrived is None else head_arrived + .3)
                    elif (not opportunity and inspection_request.direction == 'current'
                          and hasattr(getattr(self.output, 'robot', None), 'keep_view')):
                        # "What are you looking at?" is answered from where his head points, and it stays
                        # there while he answers (October 31, f6d5a0b7: he turned to Bret and said "you").
                        # A look a person asked for that was already holding keeps its time after.
                        kept = self.output.robot.owner.holding_requested_look()
                        self.output.robot.keep_view(LOOK_ANSWER_SECONDS)
                        self._look_kept_turn, self._look_kept_after = turn_id, LOOK_HOLD_SECONDS if kept else 0.
                    expected_epoch = inspection_request.view_epoch
                    def inspection_valid():
                        with self._lock:
                            return self.state.store.revision==expected_revision and self.state.attention.scene.view_epoch==expected_epoch
                    cancel.guard = inspection_valid
                    if head_look and head_arrived is None:
                        data, images = {'request_id': inspection_request.request_id, 'status': 'failed', 'medium': 'controller',
                                        'stage': 'movement', 'motion_status': 'not_completed', 'reason': 'HeadLookFailed'}, ()
                    else:
                        data, images = self.output.execute_inspection(inspection_request,cancel,inspection_valid)
                    if head_look:
                        data = {**data, 'direction': head_look, 'head_look': head_look,
                                'motion_status': 'head_motion_finished' if head_arrived is not None else 'not_completed',
                                'reason': data.get('reason') if data.get('status') != 'observed' else
                                          f'Camera view captured after your head looked {head_look.replace("_", " ")}.'}
                    schedule_action_ok = data.get('status') in {'observed','simulated'} and data.get('stage') == 'complete' and bool(images)
                    self.trace.emit('inspection_result',turn_id=turn_id,**data,image_count=len(images))
                    self.last_look_at = self.trace.clock()   # For his own looks: not the same thing again so soon.
                    with self._lock:self.state.actions.observed({**data,'images_acquired':bool(images)})
                    cancel.check()
                    if images and data.get('image_digest'):
                        with self._lock:
                            prior = self.state.last_inspection
                            data['image_comparison'] = ('identical_transmitted_image' if prior and prior.get('image_digest')==data['image_digest'] else 'different_or_first_image')
                            data['compared_request_id'] = prior['request_id'] if prior else None
                            self.state.last_inspection = {key:data[key] for key in ('request_id','image_digest')}
                    data = {**data,'source_turn_id':context.get('source_turn_id'),'event_id':context.get('event_id'),
                            'question':inspection_request.question}
                    inspection_novelty=visual_memory.novelty(context.get('visual_memory',[]),images)
                    inspection_novelty['recent_selections']=context.get('visual_novelty',{}).get('recent_selections',[])
                    cached = next((r for r in context.get('visual_memory',[]) if data.get('image_digest') and
                        r['source'].get('image_digest')==data['image_digest']),None)
                    from .photo_flow import comparison
                    comparison_context,comparison_images=comparison(self.state,images)
                    if comparison_context:
                        self.trace.emit('photo_inspection',turn_id=turn_id,**comparison_context['photo_inspection'],image_count=len(comparison_images))
                    if images and cached and not comparison_context:
                        data['cached_description'] = {key:cached[key] for key in ('id','description','uncertainty','spoken')}
                        data['image_reused_without_upload'] = True
                        images = ()
                        visual_selected = cached['id']
                    result = ToolResult(result.request_id,'ok' if images or cached else 'failed',data.get('reason','InspectionFailed'),result.revision,data)
                    continuation = (*call.preamble,
                        {'type':'function_call','call_id':call.call_id,'name':call.name,'arguments':json.dumps(call.arguments)},
                        {'type':'function_call_output','call_id':call.call_id,'output':json.dumps(asdict(result))})
                    images=comparison_images if comparison_context else images
                    messages = self.history_messages()
                    if not images and not cached:
                        setback[0] = True
                        messages = (*messages, {'role':'developer','content':LOOK_FAILED})
                    followup = Snapshot(self.session_id,turn_id,self.revision,messages,
                        snapshot.speaker,{**{k:v for k,v in context.items() if k!='scene_description'},'attention':self.state.attention.context(),'inspection':data,
                            **comparison_context,'inspection_description_allowed':bool(images),'visual_novelty':inspection_novelty,'action_continuity':self.state.actions.context(visual_memory.audience(context))},bool(images),continuation,images)
                    self.trace.emit('model_request',turn_id=turn_id,primary_calls=0,
                        purpose='inspection_result_continuation',image_count=len(images),image_bytes=sum(len(i.data_url) for i in images))
                    description_calls = generate(followup)
                    if description_calls:
                        if (len(description_calls)!=1 or generated.strip() or not images
                                or description_calls[0].name not in {'describe_view','send_photo'}):
                            raise ProviderFailure('ToolContinuationLimit')
                        description_call = description_calls[0]
                    if description_calls and description_call.name=='send_photo':
                        line = self._send_photo(description_call, images, turn_id)
                        if line:
                            put_phrase(phrases, line, cancel)
                        else:
                            delivery.status,delivery.medium='suppressed','none'
                    elif description_calls:
                        with self._lock:
                            cancel.check()
                            model = getattr(getattr(self.brain,'capability',None),'model',None) or 'scripted-or-unspecified'
                            expected_revision = self.state.save_visual(description_call,followup.context,self.session_id,model,cancel)
                        visual_selected = data['request_id']
                        self.trace.emit('visual_description_saved',turn_id=turn_id,observation_id=visual_selected,model=model)
                        if not opportunity:
                            # A look a person asked for joins what happened to him; the description stays where it is.
                            with self._lock:
                                self.state.experience_look(self.session_id, visual_selected,
                                    description_call.arguments.get('description'), description_call.arguments.get('uncertainty'),
                                    inspection_request.question,
                                    None if description_call.arguments.get('description_scope') == 'general' else self._memory_subject)
                        if description_call.arguments['text'] is not None:
                            visual_proposed_text=description_call.arguments['text']
                            put_phrase(phrases,description_call.arguments['text'],cancel)
                        else:
                            delivery.status,delivery.medium='suppressed','none'
                    self.history.append({'role':'developer','content':'Inspection result (see medium and motion status): '+json.dumps(data)})
                elif call.name=='drive_base':
                    import json
                    from dataclasses import asdict
                    from .drive import DriveAction, UNCERTAIN_TURNS
                    args = call.arguments
                    spoke = False
                    origin = 'self_initiated' if opportunity else 'requested'
                    def speak(text):
                        nonlocal spoke
                        spoke = True
                        delivery.status, delivery.medium = 'requested', 'audio'
                        put_phrase(phrases,text,cancel)
                    def drive_followup(call, output, images=(), inspection=None, replan=False, wordless=False, arrived=False,
                                       retry=False, reached=None, short=None):
                        # Still the same person asking: a second try goes to them too.
                        asker = {} if origin != 'requested' else {
                            'speaker_person': (context.get('speaker') or {}).get('speaker_id'),
                            **({'speaker_likely': likely} if (likely := self.state.likely_asker()) else {})}
                        # One bounded continuation: explain a refusal/incomplete motion,
                        # or answer look_after from a frame captured after motion.
                        continuation = (*call.preamble,
                            {'type':'function_call','call_id':call.call_id,'name':call.name,'arguments':json.dumps(call.arguments)},
                            {'type':'function_call_output','call_id':call.call_id,'output':json.dumps(output)})
                        followup_context = {**{k:v for k,v in context.items() if k!='scene_description'},
                            'drive':self.output.drive.context(origin, **asker) if self.output.drive else None}
                        if retry:
                            followup_context['drive_refusal_replan'] = True
                        if inspection is not None:
                            if not images: setback[0] = True
                            followup_context.update(inspection=inspection,inspection_description_allowed=bool(images),
                                                    drive_replan_allowed=replan and bool(images))
                            if (not opportunity and replan and any(s.get('action') == 'go_to' for s in call.arguments.get('steps') or ())):
                                # Gone to check on something (November 26): who asked and where they were.
                                from .field_guide import GUIDE
                                room = (context.get('place') or {}).get('room') or {}
                                followup_context['errand'] = {
                                    'asked_by': (context.get('speaker') or {}).get('display_name'),
                                    'question': call.arguments.get('look_after'),
                                    'started_in': {'room_id': room['room_id'], 'name': room.get('name')} if room.get('room_id') else None,
                                    'meaning': GUIDE['errand']}
                        status = (output.get('drive') or {}).get('status') if isinstance(output, dict) else None
                        messages = self.history_messages()
                        if inspection is not None:
                            # September 27: every arrival became a paragraph about the hallway.
                            messages = (*messages, {'role':'developer','content':
                                'Answer the look question in one short sentence about what matters for the request. '
                                'Describe the scene in detail only if the person asked what you see.' + LOOK_ADDRESS
                                + ('' if images else ' ' + LOOK_FAILED)})
                        if call.arguments.get('shut_down_after') and status != 'completed':
                            messages = (*messages, {'role':'developer','content':
                                'The shutdown was cancelled because the trip did not complete. Tell them you are staying on.'})
                        if reached is not None:
                            check = next((s.get('ask_if_this_is') for s in ((output.get('drive') or {}).get('steps') or ())
                                          if isinstance(output, dict) and s.get('action') == 'go_to' and s.get('ask_if_this_is')), None)
                            if check:
                                note = ('The stop is unconfirmed. Do not claim arrival or guess whether you went too far. '
                                        'In one short question ask them whether this is '
                                        + (check if isinstance(check, str) else 'the room') + '.')
                            else:
                                note = ('You have arrived: the receipt shows the approach completed and you are there now, not '
                                        'on your way. Say one short line that fits being there ("Here I am.", or a word about '
                                        'the place). What you meant to say on arrival: ' + json.dumps(reached, ensure_ascii=False) +
                                        '. Do not repeat what you said before setting off.')
                            messages = (*messages, {'role':'developer','content':note})
                        elif short is not None:
                            messages = (*messages, {'role':'developer','content':
                                'The move finished short of what was asked: ' + short + ' The line you wrote before moving '
                                'assumed the whole move and was NOT spoken. Say in one short line what you actually did, '
                                'in everyday words (about how far you turned, or that you stayed put and why), and stop '
                                'there: no claim of the rest, no promise to try again, no sensor names or numbers.'})
                        elif arrived:
                            # October 14 (e1f8b2c6): he rolled up to the owner without a word and was
                            # asked "you're just gonna walk up on me like that, but not say anything?".
                            messages = (*messages, {'role':'developer','content':
                                'You just rolled up to them on your own and are now beside them. Say something to '
                                'them in one short line, the way a friend who just walked over would: a hello by name '
                                'if you know it, a tease about what they are doing, or a question that fits the '
                                'moment. Do not explain or narrate the move.'})
                        elif wordless:
                            # October 3: "do you have access to your compass?" was answered by a
                            # silent 17 degree turn; the person waited for words that never came.
                            messages = (*messages, {'role':'developer','content':
                                'You moved without a word, right after a person spoke to you. Now answer what they '
                                'actually said in one or two short sentences. Mention the move only if they asked for it.'})
                        elif status != 'completed':
                            # September 27: after a refused plan Rex repeated "I'm on it".
                            messages = (*messages, {'role':'developer','content':
                                'The movement did not happen as planned (receipt status: '+str(status or output.get('outcome'))+
                                '). Say plainly what did or did not happen and why; do not repeat an earlier acknowledgment '
                                'such as "on it", and do not claim you moved or found anything the receipt does not show.'
                                + (' If another way still does what they asked (looking around, getting away from a wall, '
                                   'a smaller turn or move), you may instead send one new drive_base plan toward the open '
                                   'directions in drive.clearance_m. Never turn or move opposite to a direction they named.'
                                   if retry else
                                   # Run e54062b9 (November 22): "I'll give it one more try straight at the archway."
                                   # and nothing moved: this line cannot move him.
                                   ' Saying this cannot move you, and you will not move again unless they ask: never say '
                                   'you will try again, give it another go or head somewhere next. If another try could '
                                   'work, ask them whether to.')})
                        followup = Snapshot(self.session_id,turn_id,self.revision,messages,snapshot.speaker,
                                            followup_context,bool(images) or retry,continuation,images)
                        self.trace.emit('model_request',turn_id=turn_id,primary_calls=0,purpose='drive_result_continuation',
                                        image_count=len(images),reasoning_effort=getattr(self.brain,'reasoning_effort',None))
                        delivery.status, delivery.medium = 'requested', 'audio'
                        return followup, generate(followup)
                    def run_drive(call, drive_plan, result, depth):
                        # depth 1 is the single follow-up plan chosen after looking.
                        nonlocal drive_action, drive_noted, visual_selected, visual_proposed_text, spoke, shutdown_requested
                        args = call.arguments
                        receipt = None
                        heard_early = bool(streamed.get(call.call_id, '').strip())
                        if heard_early:
                            # The acknowledgment was queued as it streamed, before the plan was checked.
                            spoke = True
                            delivery.status, delivery.medium = 'requested', 'audio'
                        if result.outcome=='ok':
                            from .output import ROLLING_WORDS, plain_text
                            if args['say_before'] and not heard_early:
                                speak(before_motion(args['say_before']))
                            # Owner, October 24: he talks while he rolls. say_while starts once the
                            # wheels do; one too long for that is said first and the wheels wait.
                            rolling_line = args.get('say_while')
                            if rolling_line and len(plain_text(rolling_line).split()) > ROLLING_WORDS:
                                speak(rolling_line)
                                rolling_line = None
                            if args.get('poses_before'):
                                # One act of several parts (owner, November 28): a wave as he sets off.
                                self.motion_committed = True   # His own moves may reframe his view, as the trip will.
                                self._trip_poses(args['poses_before'], 'before', call, cancel, turn_id, delivery)
                            drive_action = DriveAction(drive_plan)
                            drive_noted = False
                            # Once started, re-identified faces from the moving camera no longer
                            # invalidate a self-initiated plan; explicit stop still halts it.
                            self.motion_committed = True
                            driving[0] = True
                            try:
                                # The drive runs beside speech: the line playing goes on while the
                                # arms tuck and the wheels start.
                                self.output.start_drive(drive_action,phrases,cancel,turn_id)
                                def rolled():
                                    return getattr(self.output.drive,'rolled',None) == drive_plan.request_id
                                while not drive_action.done.wait(.05):
                                    cancel.check()
                                    if rolling_line and rolled():
                                        speak(rolling_line)
                                        rolling_line = None
                                    if not worker.is_alive():
                                        raise ProviderFailure('OutputWorkerStopped')
                                if rolling_line and rolled():
                                    speak(rolling_line)   # A move over before the line could start.
                            finally:
                                driving[0] = False
                            receipt = asdict(drive_action.receipt)
                            drive_noted = True
                            self.trace.emit('drive_result',turn_id=turn_id,**receipt)
                            with self._lock:
                                self.state.actions.drive_observed(receipt)
                                self.state.experience_trip(self.session_id, receipt)   # Kept when it was a trip toward something.
                            self.history.append({'role':'developer','content':
                                'Drive controller receipt (firmware/odometry/IMU, not visual confirmation): '+json.dumps(receipt)})
                            cancel.check()
                        if receipt and receipt['status'] == 'completed' and args.get('poses_after'):
                            # A hand held out on reaching someone (owner, November 28), before any look or arrival line.
                            self._trip_poses(args['poses_after'], 'after', call, cancel, turn_id, delivery)
                        uncertain_turn = (receipt or {}).get('reason') in UNCERTAIN_TURNS
                        returning = any(step.get('action') == 'return_to_start' for step in args['steps'])
                        if receipt and receipt['status'] in {'completed','partial'} and args['look_after'] and not uncertain_turn:
                            from .inspection import InspectionRequest
                            with self._lock:
                                self.state.attention.scene.invalidate(self.trace.clock())
                                look = InspectionRequest(drive_plan.request_id+':look','current',args['look_after'],
                                    self.state.attention.scene.view_epoch,self.trace.clock(),captured_after=(drive_action.receipt.finished_at or self.trace.clock())+.3)
                            try:
                                data, images = self.output.execute_inspection(look,cancel,lambda: True)
                            finally:
                                robot = getattr(self.output,'robot',None)
                                if robot is not None:
                                    robot.idle.wake()   # The picture is taken (or not): the head may wander again.
                            data = {**data,'question':args['look_after'],'source_turn_id':context.get('source_turn_id'),
                                    'event_id':context.get('event_id'),'after_drive':receipt['status']}
                            self.trace.emit('inspection_result',turn_id=turn_id,**data,image_count=len(images))
                            self.last_look_at = self.trace.clock()   # For his own looks: not the same thing again so soon.
                            self.history.append({'role':'developer','content':'Inspection after driving: '+json.dumps(data)})
                            followup, look_calls = drive_followup(call,{'drive':receipt,'inspection':data},images,data,replan=depth==0 and not returning)
                            if look_calls:
                                chosen = look_calls[0]
                                if len(look_calls)!=1 or not images or chosen.name not in {'describe_view','drive_base','send_photo'}:
                                    raise ProviderFailure('ToolContinuationLimit')
                                if chosen.name=='send_photo':
                                    line = self._send_photo(chosen, images, turn_id)
                                    if line:
                                        speak(line)
                                    return
                                if chosen.name=='drive_base':
                                    if depth or returning:
                                        raise ProviderFailure('ToolContinuationLimit')
                                    # Seen something after looking: one more plan from the fresh view.
                                    from .contracts import ToolResult
                                    try:
                                        with self._lock:
                                            chosen = self._trip_without_unavailable_moves(chosen, followup.context, turn_id)
                                            next_plan = self.state.propose_drive(chosen,followup.context,cancel)
                                        next_result = ToolResult(next_plan.request_id,'ok','DriveProposed',self.state.store.revision)
                                    except ValueError as exc:
                                        next_plan, next_result = None, ToolResult(chosen.call_id,'rejected',str(exc),self.state.store.revision)
                                        self.trace.emit('drive_rejected',turn_id=turn_id,reason=str(exc))
                                    return run_drive_with(chosen, next_plan, next_result, 1, followup.context['drive'])
                                with self._lock:
                                    cancel.check()
                                    model = getattr(getattr(self.brain,'capability',None),'model',None) or 'scripted-or-unspecified'
                                    self.state.save_visual(chosen,followup.context,self.session_id,model,cancel)
                                visual_selected = data['request_id']
                                if chosen.arguments['text'] is not None:
                                    visual_proposed_text = chosen.arguments['text']
                                    speak(visual_proposed_text)
                        elif receipt and receipt['status']=='completed':
                            reached = any(s.get('action') in {'approach', 'go_to'} and s.get('status') == 'completed'
                                          and (s.get('travelled_m') or 0) > .2 for s in receipt.get('steps', []))
                            check = any(s.get('action') == 'go_to' and s.get('ask_if_this_is') for s in receipt.get('steps', []))
                            short = drive_fell_short(receipt) if not opportunity else None
                            if short:
                                # December 1 (522663b2): asked for a half turn, an arm near a wall ended it at 101
                                # degrees and he said "There. Facing the other way now."; "Come here" turned him 42
                                # degrees, moved him nowhere and he said "Here I am."
                                if drive_followup(call,{'drive':receipt},short=short)[1]:
                                    raise ProviderFailure('ToolContinuationLimit')
                            elif check or (args['say_after'] and reached):
                                # October 16 (03bc4e1f): the line written before the trip, "I'm heading
                                # toward the doorway.", played on arrival. It is now written there. A room found by
                                # sight or directions also asks whether it is the one (November 22).
                                if drive_followup(call,{'drive':receipt},reached=args['say_after'] or '')[1]:
                                    raise ProviderFailure('ToolContinuationLimit')
                            elif args['say_after']:
                                speak(args['say_after'])
                            elif not opportunity and not spoke and not generated.strip() and not args.get('shut_down_after'):
                                if drive_followup(call,{'drive':receipt},wordless=True)[1]:
                                    raise ProviderFailure('ToolContinuationLimit')
                            elif opportunity and not spoke and not generated.strip() and any(
                                    s.get('action') == 'approach' and s.get('status') == 'completed' and
                                    str(s.get('target') or '').startswith(('face-', 'nearest_person'))
                                    for s in receipt.get('steps', [])):
                                # A silent approach is fine; arriving beside someone in silence is not.
                                if drive_followup(call,{'drive':receipt},arrived=True)[1]:
                                    raise ProviderFailure('ToolContinuationLimit')
                            if args.get('shut_down_after'):
                                cancel.check()
                                shutdown_requested = True
                        elif args.get('shut_down_after') and moved_until_blocked(receipt, drive_plan):
                            # The distance was an estimate. No retry or prewritten arrival claim.
                            cancel.check()
                            shutdown_requested = True
                        elif not opportunity:
                            # Refused, rejected or incomplete: the model explains from the receipt, or
                            # once tries another way that still does what was asked.
                            setback[0] = True
                            from .drive import rejection_meaning
                            output = {'drive':receipt} if receipt else {**asdict(result),'nothing_moved':True,
                                  'meaning':' '.join(filter(None, ('The plan was rejected before any motion. Rex did not move.',
                                                                   rejection_meaning(result.reason))))}
                            if receipt and str(receipt.get('reason') or '').startswith('ArmParkFailed'):
                                # November 19 (run a5963bfa): "...RouteOutsideClearance" was read as the room's
                                # clearance; Rex said he was boxed in by something 40 cm away and asked to be cleared.
                                output['meaning'] = ARM_PARK_MEANING
                            unknown_way = any(s.get('status') == 'route_unknown' for s in (receipt or {}).get('steps', ()))
                            if unknown_way:
                                output['meaning'] = ('The way is unclear. Say where you stopped if you moved and ask which '
                                                     'way to go. Do not claim arrival or try another direction.')
                            if uncertain_turn:
                                output['meaning'] = ('You turned but could not tell which way you ended up facing, so you '
                                                     'stopped. Do not claim a particular angle or suggest moving again.')
                            retry = (depth == 0 and not unknown_way and not uncertain_turn and not returning
                                     and not args.get('shut_down_after'))
                            followup, retry_calls = drive_followup(call, output, retry=retry)
                            if retry_calls:
                                chosen = retry_calls[0]
                                if not retry or len(retry_calls)!=1 or chosen.name!='drive_base' or generated.strip():
                                    raise ProviderFailure('ToolContinuationLimit')
                                from .contracts import ToolResult
                                self.trace.emit('drive_replanned',turn_id=turn_id,after=(receipt or {}).get('status') or result.reason,
                                                arguments=dict(chosen.arguments))
                                try:
                                    with self._lock:
                                        chosen = self._trip_without_unavailable_moves(chosen, followup.context, turn_id)
                                        next_plan = self.state.propose_drive(chosen,followup.context,cancel)
                                    next_result = ToolResult(next_plan.request_id,'ok','DriveProposed',self.state.store.revision)
                                except ValueError as exc:
                                    next_plan, next_result = None, ToolResult(chosen.call_id,'rejected',str(exc),self.state.store.revision)
                                    self.trace.emit('drive_rejected',turn_id=turn_id,reason=str(exc))
                                return run_drive_with(chosen, next_plan, next_result, 1, followup.context['drive'])
                    def run_drive_with(call, plan, result, depth, fresh_context):
                        nonlocal drive_context
                        drive_context = fresh_context
                        return run_drive(call, plan, result, depth)
                    drive_context = context.get('drive')
                    run_drive(call, drive_plan, result, 0)
                    if not spoke and not generated.strip():
                        delivery.status, delivery.medium = 'suppressed', 'none'
                elif result.outcome=='ok' and call.name in {'set_robot_pose','set_robot_joints'}:
                    from dataclasses import asdict
                    cancel.check()
                    if opportunity and not any(call.arguments.get(key) for key in ('text','say_before','look_after')):
                        # Like silent directional attention, a finite body action may
                        # reframe its own audience. Speech/stop/state guards still apply.
                        self.motion_committed = True
                    expected_revision = result.revision
                    previous_guard = cancel.guard
                    cancel.guard = lambda: (previous_guard is None or previous_guard()) and not self.state.frozen and self.state.store.revision==expected_revision
                    # The model chains steps from the request's wording; each runs once
                    # the previous one's pulses arrive, and the first failure stops the rest.
                    from .leds import LIGHT_STEPS, LightPerformance, LightRequest
                    from .servo_poses import HEAD, pose_channels
                    heard = None
                    if call.arguments.get('say_before'):
                        # Live September 28: "On it." arrived after a long sequence. Speak the
                        # acknowledgment first, then move once it has played (talking motion
                        # and the requested steps share one servo owner). A streamed one is
                        # already queued: its phrases are the only words before the moves.
                        heard = len(delivery.completed_text)
                        delivery.status, delivery.medium = 'requested', 'audio'
                        if call.call_id in streamed:
                            heard = streamed_phrases.get(call.call_id, 0) - 1
                        else:
                            put_phrase(phrases,before_motion(call.arguments['say_before']),cancel)
                        # The hand moves while he says it (owner, November 20, run fe1d4fea: Bret stood holding
                        # the book out while "Got it." played before the fingers closed).
                        from .servo_poses import HAND_STEPS, TOAST_STEPS
                        at_once = (all(isinstance(p, str) and p in HAND_STEPS for p in (pose if isinstance(pose, tuple) else (pose,)))
                                   or pose == TOAST_STEPS)   # The glass goes up as the toast begins (owner, November 27).

                        while not at_once and len(delivery.completed_text) <= heard:
                            cancel.check()
                            if not worker.is_alive() or delivery.error:
                                raise ProviderFailure('OutputWorkerStopped')
                            time.sleep(.02)
                    moved, last_at, refusal = True, self.trace.clock(), None
                    poker_limit = None
                    changed_channels = set()
                    look_question = call.arguments.get('look_after')
                    steps = pose if isinstance(pose, tuple) else (pose,)
                    looks = [i for i, step in enumerate(steps) if isinstance(step, str) and step in LOOK_STEPS]
                    if (looks and not opportunity and look_question is None and transcript is not None
                            and getattr(self.output, 'inspection', None) is not None):
                        # Owner ruling October 23: a look a person asks for always ends in a picture.
                        # "Look left first" turned his head and he said "now we're back to searching"
                        # without seeing anything (1e626e07).
                        look_question = LOOK_QUESTION.format(context.get('current_utterance') or transcript.text)
                    # The picture comes right after the last look step, before any step after it: October
                    # 23, "look left first and then find him" became look_left, look_at_people with no
                    # picture between them.
                    capture_at = (looks[-1] if looks else len(steps) - 1) if look_question else None
                    look_data, look_images = None, ()
                    def capture_look(after):
                        from .inspection import InspectionRequest
                        with self._lock:
                            self.state.attention.scene.invalidate(self.trace.clock())
                            look = InspectionRequest(turn_id+':'+call.call_id+':look','current',look_question,
                                self.state.attention.scene.view_epoch,self.trace.clock(),captured_after=after+.3)
                        data, images = self.output.execute_inspection(look,cancel,lambda: True)
                        data = {**data,'question':look_question,'source_turn_id':context.get('source_turn_id'),
                                'after_poses':list(steps[:capture_at+1])}
                        self.trace.emit('inspection_result',turn_id=turn_id,**data,image_count=len(images))
                        self.last_look_at = self.trace.clock()   # For his own looks: not the same thing again so soon.
                        with self._lock:self.state.actions.observed(data)
                        self.history.append({'role':'developer','content':'Inspection after moving: '+json.dumps(data)})
                        return data, images
                    for index, step in enumerate(steps):
                        suffix = f':{index}' if isinstance(pose, tuple) and len(pose) > 1 else ''
                        if step == 'glass_down' and heard is not None:
                            # The arm stays raised until the toast's last word has played (owner, November 27).
                            while len(delivery.completed_text) <= heard:
                                cancel.check()
                                if not worker.is_alive() or delivery.error:
                                    raise ProviderFailure('OutputWorkerStopped')
                                time.sleep(.02)
                        if isinstance(step, str) and step in LIGHT_STEPS:
                            # Lights run in sequence with the moves; the LED owner reports commands sent.
                            leds = self.output.leds
                            light = LightRequest(turn_id+':'+call.call_id+suffix,LIGHT_STEPS[step],2.5,
                                                 self.trace.clock()+30,leds.version)
                            self.output._light_demo(LightPerformance(light,None,'before_speech',lambda: True),cancel,delivery,turn_id)
                            moved = bool(delivery.lights) and delivery.lights[-1]['status']=='commands_sent'
                        else:
                            if opportunity and step == 'neck_up':
                                step = 'neck_up_a_little'   # Full height is for a person's request.
                            receipt = self.output.execute_pose(step,cancel,turn_id+':'+call.call_id+suffix,
                                hold_pose=not bool(opportunity),delivery=delivery,turn_id=turn_id)
                            self.trace.emit('robot_pose_result',turn_id=turn_id,pose=step,**asdict(receipt))
                            shown = {'pose':step,**asdict(receipt)}
                            if pose_refusal(receipt.reason):
                                shown['meaning'] = pose_refusal(receipt.reason)[1]
                            self.history.append({'role':'developer','content':'Robot pose controller receipt: '+json.dumps(shown)})
                            moved, last_at = receipt.status == 'pulses_reached', receipt.at
                            refusal = receipt.reason
                            if refusal in {'PokerArmLimitedByObstacle', 'PokerArmReadingUnavailable',
                                           'PokerArmWaitingForClearance'}:
                                poker_limit = refusal
                            changed_channels.update(receipt.changed_channels)
                            if moved and step == 'visor_down':
                                went_dark[0] = True
                            if moved and isinstance(step, str) and step.startswith(('look_', 'tilt_')):
                                # Why his head is where it is, for when someone asks.
                                why = (call.arguments.get('purpose') or (agency_step or {}).get('purpose') or
                                       (agency_step or {}).get('instruction') or
                                       ('asked to: ' + (context.get('current_utterance') or transcript.text) if transcript is not None else None))
                                self.state.present.rex_looked(step.replace('_', ' '), why, self.trace.clock())
                                if step in LOOK_STEPS and not opportunity and hasattr(self.output.robot, 'keep_requested_look'):
                                    # A person's look holds while he answers from it (owner ruling, October 23).
                                    self.output.robot.keep_requested_look(LOOK_ANSWER_SECONDS, where=step.replace('_', ' '), why=why)
                                    self._look_kept_turn, self._look_kept_after = turn_id, LOOK_HOLD_SECONDS
                                elif step == 'look_at_people' and not opportunity:
                                    self._look_kept_turn = None
                            if (moved and not opportunity and not (isinstance(step, str) and step in LOOK_STEPS)
                                    and set(pose_channels(step)) & set(HEAD) and hasattr(self.output.robot, 'keep_requested_look')):
                                # Any other head pose a person asks for (a cock, level, the neck pole) holds the
                                # same way, then the head is his again (October 31).
                                self.output.robot.keep_requested_look(LOOK_ANSWER_SECONDS)
                                self._look_kept_turn, self._look_kept_after = turn_id, LOOK_HOLD_SECONDS
                        cancel.check()
                        if not moved:
                            break
                        if index == capture_at:
                            look_data, look_images = capture_look(last_at)
                    with self._lock:
                        # Pulses for the limited pose can arrive even though the requested
                        # extension never happened. Remember the outcome of the request.
                        reason = poker_limit if moved else refusal
                        self.state.actions.motion_observed({
                            'status': 'failed' if not moved else 'partial' if poker_limit else 'pulses_reached',
                            'stage':'complete','medium':'controller','changed_channels':sorted(changed_channels),
                            **({'reason': reason} if reason else {})})
                    if not moved:
                        if opportunity:
                            delivery.status,delivery.medium='suppressed','none'
                        else:
                            put_phrase(phrases,(pose_refusal(refusal) or ("I couldn't complete that movement.",))[0],cancel)
                    elif poker_limit:
                        if not opportunity:
                            put_phrase(phrases, pose_refusal(poker_limit)[0], cancel)
                        elif not call.arguments.get('say_before'):
                            delivery.status, delivery.medium = 'suppressed', 'none'
                    elif 'hand_take' in steps:
                        # Owner, November 20: holding it out, he says "Okay, ready." and nothing more. The three
                        # seconds count from when the arm got there (owner, November 21), not from this line.
                        delivery.status, delivery.medium = 'requested', 'audio'
                        put_phrase(phrases, HAND_READY_LINE, cancel)
                    elif call.arguments['text'] is not None:
                        put_phrase(phrases,call.arguments['text'],cancel)
                    elif not look_question and not call.arguments.get('say_before'):
                        delivery.status,delivery.medium='suppressed','none'
                    if moved and look_data is not None:
                        # September 28: "look down and tell me what you see" was answered from
                        # the old view, then a head move was made with nothing said at all.
                        data, images = look_data, look_images
                        continuation = (*call.preamble,
                            {'type':'function_call','call_id':call.call_id,'name':call.name,'arguments':json.dumps(call.arguments)},
                            {'type':'function_call_output','call_id':call.call_id,'output':json.dumps({'poses':'pulses_reached','inspection':data})})
                        messages = (*self.history_messages(), {'role':'developer','content':
                            ('You looked out of your own curiosity, as a beat of your goal. React to what is actually '
                             'in the new frame like a friend would: a specific, funny opinion, or one personable question '
                             'to the humans about it ("what is the story with that?"). Never list or announce what is '
                             'visible. Keep it to one or two short sentences. '
                             if agency_step else
                             'Answer the look question from the new frame in one or two short sentences. ' + LOOK_ADDRESS + ' ')+
                            'Do not repeat the movement acknowledgment.' + ('' if images else ' ' + LOOK_FAILED)})
                        followup = Snapshot(self.session_id,turn_id,self.revision,messages,snapshot.speaker,
                            {**{k:v for k,v in context.items() if k!='scene_description'},'inspection':data,
                             'inspection_description_allowed':bool(images)},bool(images),continuation,images)
                        self.trace.emit('model_request',turn_id=turn_id,primary_calls=0,purpose='pose_look_continuation',
                                        image_count=len(images),reasoning_effort=getattr(self.brain,'reasoning_effort',None))
                        delivery.status, delivery.medium = 'requested', 'audio'
                        look_calls = generate(followup)
                        if look_calls and look_calls[0].name=='send_photo' and len(look_calls)==1 and images:
                            line = self._send_photo(look_calls[0], images, turn_id)
                            if line:
                                put_phrase(phrases, line, cancel)
                        elif look_calls:
                            if len(look_calls)!=1 or not images or look_calls[0].name!='describe_view':
                                raise ProviderFailure('ToolContinuationLimit')
                            with self._lock:
                                cancel.check()
                                model = getattr(getattr(self.brain,'capability',None),'model',None) or 'scripted-or-unspecified'
                                # Saving changes the store revision this pose's guard checks; without
                                # this the comment about what he saw was cancelled unheard (probe, October 2).
                                expected_revision = self.state.save_visual(look_calls[0],followup.context,self.session_id,model,cancel)
                            visual_selected = data['request_id']
                            if look_calls[0].arguments['text'] is not None:
                                visual_proposed_text = look_calls[0].arguments['text']
                                put_phrase(phrases,visual_proposed_text,cancel)
                elif result.outcome=='ok' and call.name=='animate_lights':
                    from .leds import LightPerformance
                    expected_revision = result.revision
                    def valid_lights():
                        with self._lock:
                            return not self.state.frozen and self.state.store.revision==expected_revision
                    words = call.arguments['text']
                    if words and call.call_id in fortunes:
                        from .output import FortuneLine
                        words = FortuneLine(words)   # Owner, November 27: the fortune sounds like one.
                    put_phrase(phrases,LightPerformance(light_request,words,
                        call.arguments['timing'],valid_lights),cancel)
                elif result.outcome=='ok' and call.name=='respond_with_gesture':
                    from .performance import Performance
                    expected_revision = result.revision
                    expected_attention = self.state.attention.version
                    def valid_gesture():
                        with self._lock:
                            cancel.check()
                            return (self._resumed_speech<=self._capture_end and
                                    self.state.store.revision==expected_revision and
                                    self.state.attention.version==expected_attention and
                                    (anchor is None or self.state.attention.scene.valid(anchor)))
                    def delivered_gesture():
                        with self._lock:
                            cancel.check()
                            if not valid_gesture():
                                raise ProviderFailure('GestureEvidenceStale')
                            self.state.attention.clear()
                            self.state.attention.scene.invalidate(self.trace.clock())
                    express = getattr(self.output, 'express', None)
                    if call.call_id in streamed and call.arguments['timing'] == 'with_speech' and express:
                        # Its words streamed ahead and are being said: the feeling shows now, beside
                        # them, not once they are over (November 15).
                        express(Performance('', gesture, 'with_speech', valid_gesture, delivered_gesture),
                                cancel, turn_id, delivery)
                    else:
                        # After the line: the gesture follows the words already streamed ahead.
                        put_phrase(phrases, Performance('' if call.call_id in streamed else call.arguments['text'],gesture,
                            call.arguments['timing'],valid_gesture,delivered_gesture),cancel)
                elif result.outcome=='ok' and call.name=='shift_attention':
                    # Output owns execution; never hold the state lock over an adapter call.
                    cancel.check()
                    if getattr(self.output.attention,'medium','simulation')=='controller':
                        self.motion_committed = True  # Silent directional motion may reframe its own arrival cue.
                    receipt = self.output.execute_attention(attention_intent, cancel)
                    with self._lock:
                        cancel.check()
                        if self.state.store.revision != result.revision:
                            raise ProviderFailure('StaleStateRevision')
                        self.state.attention.complete(attention_intent, receipt)
                        self.state.present.rex_looked(call.arguments.get('target'),
                            call.arguments.get('reason') or call.arguments.get('purpose'), self.trace.clock())
                    from dataclasses import asdict
                    self.state.actions.observed(asdict(receipt))
                    self.trace.emit('attention_result', turn_id=turn_id, **asdict(receipt),
                                    target=attention_intent.target, purpose=attention_intent.purpose)
                    delivery.status, delivery.medium = 'suppressed', 'none'
                    self.history.append({'role':'developer','content':
                        'Attention outcome: ' + str(asdict(receipt)) + '; target=' + attention_intent.target +
                        '. No speech or new observation. Controller receipts verify output pulses only; simulation never means physical motion.'})
                elif result.outcome=="ok" and (call.name=="remain_silent" or
                    call.name in {"conversation_feedback","repeat_after_me"} and result.data['text'] is None):
                    from dataclasses import asdict
                    import json
                    delivery.status, delivery.medium = "suppressed", "none"
                    if call.name in {'remain_silent','repeat_after_me'} and result.data['reason']!='no_response_needed':
                        # Talk that is not for him holds his own beats until nobody has spoken for a while,
                        # counted from the last words heard: on his own beat long after anyone spoke, nothing
                        # is held. October 13: "Max, why are you crying?" held him two minutes; October 24
                        # (b5ef657c): two fixed two-minute holds with the owner alone.
                        from .proactive import HUMAN_FLOOR_SECONDS, UNFINISHED_FLOOR_SECONDS
                        # December 23 (2439f5c1): JT's story, left at "He started crying, and then", waited
                        # twenty seconds. A thought left hanging holds him only a moment, then he asks for the rest.
                        hanging = result.data['reason'] == 'unfinished_thought' and not opportunity
                        if hanging:
                            self.state.director.left_hanging((noise_after['current'][2] if noise_after else transcript).text,
                                                             self.trace.clock())
                        self.proactive_hold_until = max(self.proactive_hold_until, self.last_trusted_speech_at
                                                        + (UNFINISHED_FLOOR_SECONDS if hanging else HUMAN_FLOOR_SECONDS))
                        if result.data['reason']!='talking_to_animal':
                            self.state.initiative.cancel_schedule('quiet_or_human_floor')
                    self.history.extend((
                        {"type":"function_call","call_id":call.call_id,"name":call.name,"arguments":json.dumps({**call.arguments, **({"intent_update":None} if "intent_update" in call.arguments else {}), **({"next_opportunity":None} if "next_opportunity" in call.arguments else {})})},
                        {"type":"function_call_output","call_id":call.call_id,"output":json.dumps(asdict(result))}))
                    self.trace.emit("reply_suppressed",turn_id=turn_id,reason=result.data["reason"])
                elif result.outcome=='ok' and call.name=='wait_for':
                    delivery.status, delivery.medium = 'suppressed', 'none'
                    self.trace.emit('reply_suppressed', turn_id=turn_id, reason='beat_waiting:'+str(call.arguments.get('when')))
                elif result.outcome=='ok' and call.name=='sentry_mode':
                    # The guard speaks the settings and the countdown itself, from the checked plan.
                    from dataclasses import asdict
                    import json
                    sentry_requested = (result.data, (context.get('speaker') or {}).get('speaker_id'))
                    delivery.status, delivery.medium = 'suppressed', 'none'
                    self.history.extend((
                        {"type":"function_call","call_id":call.call_id,"name":call.name,"arguments":json.dumps(call.arguments)},
                        {"type":"function_call_output","call_id":call.call_id,"output":json.dumps(asdict(result))}))
                elif result.outcome=='ok' and call.name=='shut_down':
                    # October 13: "I need you to shut down" lowered the visor and he claimed he
                    # could not power off; only the exact words "shut down" reached the fast path.
                    shutdown_requested = True
                    if result.data['text']:
                        put_phrase(phrases,result.data['text'],cancel)
                    else:
                        delivery.status, delivery.medium = 'suppressed', 'none'
                elif result.outcome=='ok' and call.name=='impersonate' and result.data.get('recording'):
                    # The impression waits for a repeat-after-me recording: his setup, then the first line.
                    if result.data['intro']:
                        put_phrase(phrases,result.data['intro'],cancel)
                    sitting_line = result.data['line']
                    put_phrase(phrases,sitting_line,cancel)
                elif result.outcome=='ok' and call.name=='impersonate':
                    impression = self._perform_impression(result.data,phrases,delivery,cancel,worker,turn_id)
                elif result.outcome=='ok' and call.name=='use_visual_memory':
                    visual_selected = result.data['observation_id']
                    visual_proposed_text=result.data['text']
                    selected_revision=result.revision
                    previous_guard=cancel.guard
                    cancel.guard=lambda: (previous_guard is None or previous_guard()) and self.state.store.revision==selected_revision
                    put_phrase(phrases,result.data['text'],cancel)
                elif result.outcome=='ok' and call.name=='revise_visual':
                    import json
                    self.history.append({'role':'developer','content':'Visual interpretation revision executed: '+json.dumps(result.data)})
                    if result.data['text'] is not None:put_phrase(phrases,result.data['text'],cancel)
                    else:delivery.status,delivery.medium='suppressed','none'
                elif result.outcome=='ok' and call.name=='retract_visual':
                    import json
                    self.history.append({'role':'developer','content':
                        'Visual correction executed: '+json.dumps(result.data)+
                        '. Entire selected descriptions were withdrawn, including other details they contained; no replacement was saved. This is not a failure to see the original image. Do not treat withdrawn interpretations as available visual evidence.'})
                    if result.data['text'] is not None:
                        put_phrase(phrases,result.data['text'],cancel)
                    else:
                        delivery.status,delivery.medium='suppressed','none'
                elif result.outcome=='ok' and call.name=='use_observation':
                    observation_selected = result.data['cue']
                    previous_valid = cancel.valid
                    selected_revision = result.revision
                    cancel.valid = lambda: (previous_valid() and self.state.store.revision==selected_revision
                        and observation_ready())
                    put_phrase(phrases,result.data['text'],cancel)
                elif result.outcome=='ok' and call.name=='use_memory_opportunity':
                    put_phrase(phrases,result.data['text'],cancel)
                elif result.outcome=="ok" and call.name in {"conversation_feedback","respond_with_intent","react","tell_joke"}:
                    if call.call_id not in streamed:   # Streamed words are already queued.
                        line = result.data['text']
                        if call.name == 'react' and self.saved_reaction:
                            # A reaction said before plays from disk, with no wait for the voice service.
                            try:
                                pcm = self.saved_reaction(line)
                            except Exception:
                                pcm = None
                            from .laughs import REVIEWED
                            from .embodiment import reaction_sound
                            if not pcm and reaction_sound(line) in REVIEWED:
                                raise ProviderFailure('SelectedLaughUnavailable')
                            if pcm:
                                from .startup_audio import Prerecorded
                                line = Prerecorded(line, pcm)
                        put_phrase(phrases,line,cancel)
                elif result.outcome=="ok" and call.name in {"ask_question","ask_face_question"}:
                    question = result.data
                    put_phrase(phrases,question["question"],cancel)
                elif result.outcome=='ok' and call.name in GAME_TOOLS:
                    from dataclasses import asdict
                    import json
                    self.history.extend((
                        {"type":"function_call","call_id":call.call_id,"name":call.name,"arguments":json.dumps(call.arguments)},
                        {"type":"function_call_output","call_id":call.call_id,"output":json.dumps(asdict(result))}))
                    game_open = self._game_parts(result.data['parts'], result.data.get('text'), phrases, cancel)
                    self.trace.emit('jeopardy_move', turn_id=turn_id, name=call.name, arguments=dict(call.arguments),
                                    parts=result.data['parts'])
                elif (result.outcome=='ok' and call.name in SPOKEN_RESULT_TOOLS and isinstance(call.arguments.get('text'),str)
                      and call.arguments['text'].strip()):
                    if call.name == 'deliver_message':
                        message_selected = result.data   # Passed on once this line is heard in full.
                    # The reply came with the tool and the executor succeeded: no second model call
                    # (October 16: about 1-1.5 s). A fact kept as a candidate is saved too (October 25).
                    from dataclasses import asdict
                    import json
                    self.history.extend((
                        {"type":"function_call","call_id":call.call_id,"name":call.name,"arguments":json.dumps({**call.arguments, **({"intent_update":None} if "intent_update" in call.arguments else {}), **({"next_opportunity":None} if "next_opportunity" in call.arguments else {})})},
                        {"type":"function_call_output","call_id":call.call_id,"output":json.dumps(asdict(result))}))
                    if self.state.initiative.silent:
                        # Told not to speak until released: the save stands, the words are withheld.
                        withheld[0] = True
                        self.trace.emit('silent_reply_withheld', turn_id=turn_id)
                        delivery.status, delivery.medium = 'suppressed', 'none'
                    else:
                        if (call.name == 'voice_mode' and result.data.get('mode') == 'christmas'
                                and result.data.get('switch') == 'on'):
                            # Jingle bells first, fading out, then Santa's line (owner, November 27).
                            from .output import Sound
                            from .voice_modes import jingle_bells
                            pcm = jingle_bells()
                            if pcm:
                                put_phrase(phrases, Sound('jingle_bells', pcm), cancel)
                            else:
                                self.trace.emit('sound_missing', sound='jingle_bells')
                        if call.name in ('parlor_game', 'twenty_move') and result.data.get('question'):
                            twenty_proposal = result.data
                            put_phrase(phrases, result.data['text'], cancel)
                        else:
                            put_phrase(phrases,self._mode_phrase(call,result,context,cancel),cancel)
                    if call.name == 'name_room':
                        self._take_in_named_room(result, phrases, cancel, turn_id, worker)
                elif (call.name == 'jeopardy_ruling' and result.outcome != 'ok'
                      and result.reason in {'ResponseBeganBeforeThisTurn', 'ClueAlreadySettled'}):
                    # Words from before the clue, or about one already settled, are not ruled on and he says
                    # nothing about it (October 27: "That ruling didn't stick; the clue is still open.").
                    self.trace.emit('jeopardy_ruling_refused', turn_id=turn_id, reason=result.reason)
                    delivery.status, delivery.medium = 'suppressed', 'none'
                elif call.call_id in streamed and call.name in {'respond_with_intent', 'respond_with_gesture'}:
                    # Its words were already heard as they streamed; a second answer would repeat
                    # them. The rejected part (a gesture, an intention note) is simply not done.
                    self.trace.emit('streamed_reply_tool_rejected', turn_id=turn_id, name=call.name,
                                    reason=result.reason)
                else:
                    from dataclasses import asdict
                    import json
                    offered_callouts = context.get('callouts')
                    if result.outcome == 'ok' and isinstance(result.data.get('callout'), dict):
                        # An introduced person's callout: heard lines are checked against it too.
                        entry = {k: v for k, v in result.data['callout'].items() if k != 'meaning'}
                        here = [e for e in (offered_callouts or {}).get('here', ()) if e['callout_id'] != entry['callout_id']]
                        offered_callouts = {**(offered_callouts or {}), 'here': [*here, entry]}
                    context = self.state.context(faces)
                    refresh_current_view(context)
                    from . import conversation_memory
                    context['personal_memory'] = conversation_memory.context(
                        self.state.store,context,self.session_id,self.state.wall_clock())
                    if offered_callouts:
                        context['callouts'] = offered_callouts
                    if result.outcome == 'ok' and call.name == 'introduce_person':
                        # The person just introduced may have a message waiting (November 29, "It's JT"); the
                        # reply to the introduction may then pass it on, the one tool after a result.
                        messages = self.state.relay_context(context)
                        if messages: context['messages'] = messages
                        if (messages or {}).get('for_someone_here') and self.state.message_waiting_for(result.data['person_id']):
                            context['introduced_with_message'] = True
                    if not self.state.frozen:
                        with self._lock:self.state.intent_context(context)
                    if call.name=='recall_conversations':
                        # Keep the requested evidence window distinct from automatic
                        # recent memories; the result is already in continuation.
                        memory = context['personal_memory']
                        context['personal_memory'] = {k:memory[k] for k in ('person_id','now','local_now')}
                    continuation = (*call.preamble,
                        {"type":"function_call","call_id":call.call_id,"name":call.name,
                         "arguments":json.dumps({**call.arguments, **({"intent_update":None} if "intent_update" in call.arguments else {}), **({"next_opportunity":None} if "next_opportunity" in call.arguments else {})})},
                        {"type":"function_call_output","call_id":call.call_id,
                         "output":json.dumps(asdict(result))})
                    # Forgotten information is not sent back in the continuation history.
                    if self.state.forgotten:
                        self.history.clear()
                        self.history.append({"role":"developer","content":"A person was forgotten. Do not reuse previous personal context."})
                    if result.outcome != 'ok':
                        setback[0] = True
                    if context.get('jeopardy'):
                        from .jeopardy import request_view
                        context = request_view(context)
                    followup = Snapshot(self.session_id,turn_id,self.revision,self.history_messages(),
                                        snapshot.speaker,context,bool(context.get('introduced_with_message')),continuation)
                    if streamed.get(call.call_id, '').strip():
                        from dataclasses import replace
                        followup=replace(followup,messages=(*followup.messages,{'role':'developer','content':
                            'Already said aloud before this result: '+json.dumps(streamed[call.call_id],ensure_ascii=False)+
                            '. Do not repeat it.'}))
                    if result.outcome != 'ok' and call.name == 'introduce_person':
                        from dataclasses import replace
                        followup = replace(followup, messages=(*followup.messages, {'role':'developer','content':
                            'The introduction was rejected. The proposed name was your guess, not recognition. '
                            'Do not address the speaker by that name or attach it to a face. If they asked who '
                            'you see or hear, give only the supported match for that question or admit uncertainty.'}))
                    if result.outcome == 'ok' and call.name == 'look_back':
                        # His own pictures from then go with the answer (owner, December 12); nothing is looked at now.
                        from dataclasses import replace
                        with self._lock:
                            _, past = self.state.experience_images(result.data['experience_id'], self._memory_subject)
                        if past:
                            followup = replace(followup, images=past, messages=(*followup.messages, {'role': 'developer',
                                'content': LOOKED_BACK}))
                        elif result.data.get('pictures'):
                            setback[0] = True
                            followup = replace(followup, messages=(*followup.messages, {'role': 'developer',
                                'content': LOOK_BACK_FAILED}))
                        self.trace.emit('experience_looked_back', turn_id=turn_id, experience_id=result.data['experience_id'],
                                        image_count=len(past), image_bytes=sum(len(i.data_url) for i in past))
                    if result.outcome!='ok' and call.name in MEMORY_SAVES:
                        # The save was refused and its line unsaid, but what he felt about the news still
                        # shows, at once, while the line that replaces it is written (November 15, c36ecba3).
                        felt, express = self._felt(call, result.request_id, context, cancel), getattr(self.output, 'express', None)
                        if felt and express:
                            express(felt, cancel, turn_id, delivery)
                        from dataclasses import replace
                        followup=replace(followup,messages=(*followup.messages,{'role':'developer','content':
                            'That save did not go through, and its draft text was NOT spoken. Never tell them a save '
                            'failed or that you could not save, note, add or remember something, and do not bring up '
                            'saving or memory at all. Reply to what they told you the way a friend would. Only when '
                            'the result means you cannot tell who or which pet or thing they mean, ask that plainly.'}))
                    if context.get('introduced_with_message'):
                        from dataclasses import replace
                        followup=replace(followup,messages=(*followup.messages,{'role':'developer','content':
                            'The person just introduced has a message waiting for them (messages.for_someone_here). '
                            'Pass it on now with deliver_message: its text is your whole reply, greeting them and '
                            'saying who it is from and what they said.'}))
                    if result.outcome!='ok' and call.name=='respond_with_intent':
                        from dataclasses import replace
                        followup=replace(followup,messages=(*followup.messages,{'role':'developer','content':
                            'The optional conversation note was rejected. Its draft text was NOT spoken. Do not mention '
                            'the note, notes or the rejection. Answer the human normally now in plain prose. Do not repeat a promise of future '
                            'work, claim a save or action succeeded, or use unsupported facts from the rejected note.'}))
                    self.trace.emit("model_request",turn_id=turn_id,primary_calls=0,purpose="tool_result_continuation",
                                    reasoning_effort=getattr(self.brain,"reasoning_effort",None))
                    queued = streamed.get(call.call_id, '').strip() if streamed_phrases.get(call.call_id) else ''
                    more = generate(followup, already_queued=queued)
                    if more:
                        # Only one thing may follow a result: someone just introduced in person is passed
                        # the message waiting for them (November 29, "It's JT"), as the reply's own line.
                        passing = more[0]
                        if not (len(more) == 1 and passing.name == 'deliver_message' and
                                call.name == 'introduce_person' and result.outcome == 'ok' and
                                isinstance(passing.arguments.get('text'), str) and passing.arguments['text'].strip()):
                            raise ProviderFailure("ToolContinuationLimit")
                        passed = self.state.execute(passing, context["state_revision"], cancel, context=context)
                        self.trace.emit('tool_executed', turn_id=turn_id, request_id=passed.request_id,
                                        outcome=passed.outcome)
                        if passed.outcome == 'ok':
                            message_selected = passed.data   # Passed on once this line is heard in full.
                            self.history.extend((
                                {"type":"function_call","call_id":passing.call_id,"name":passing.name,
                                 "arguments":json.dumps(passing.arguments)},
                                {"type":"function_call_output","call_id":passing.call_id,
                                 "output":json.dumps(asdict(passed))}))
                            generated += passed.data['text']
                            put_phrase(phrases, passed.data['text'], cancel)
                    if not generated.strip():
                        # Recover an empty tool-result answer once, without re-executing
                        # the tool or adding another call to ordinary streamed replies.
                        from dataclasses import replace
                        recovery = replace(followup, messages=(*followup.messages, {
                            'role':'developer', 'content':
                            'Your tool-result response contained no final speech. The operation has already '
                            'finished; do not repeat it. Give a brief final_answer to the human now using '
                            'the actual result. A rejected memory write does not prevent discussing what '
                            'they said. Never claim an unsuccessful save succeeded.'}))
                        self.trace.emit('model_request', turn_id=turn_id, primary_calls=0,
                            purpose='empty_tool_reply_recovery')
                        if generate(recovery, already_queued=queued):
                            raise ProviderFailure('ToolContinuationLimit')
                        if not generated.strip():
                            raise ProviderFailure('EmptyToolContinuation')
            self.trace.emit("model_completed", turn_id=turn_id, original_text=generated)
            tail = splitter.finish()
            if tail:
                put_phrase(phrases, tail, cancel)
            if music_cue:
                from .output import MusicCue
                put_phrase(phrases, MusicCue(music_cue), cancel)   # After his announcement has been heard.
            put_phrase(phrases, None, cancel)
            worker.join(timeout=5 * (40 + 30) + 5)  # Five queued/active phrases: audio plus transport bounds.
            if worker.is_alive():
                raise ProviderFailure("OutputWorkerTimeout")
        except Cancelled:
            if delivery.status != "failed":
                delivery.status = "interrupted"
            if not opportunity:
                self.trace.emit('reply_cancelled', turn_id=turn_id, reason=cancel_reason[0] or (
                    'newer_speech_arrived' if self._yielded else
                    'stopped' if self.revision != submitted_revision or self.closed else 'cancelled'),
                    audible=delivery.first_audio_at is not None)
        except Exception as exc:
            delivery.status = "failed"
            delivery.error = str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__
            model_error = delivery.error
            self.trace.emit("turn_failed", turn_id=turn_id, reason=delivery.error)
            # October 17 review: words already streamed to the voice (step 5) or already playing
            # finish; only a stop word cuts audible speech. The output owner's own failure has
            # set cancel itself, and then nothing is left to finish.
            finishing = (phrases is not None and worker is not None and worker.is_alive() and not cancel.event.is_set()
                         and (bool(streamed) or delivery.first_audio_at is not None))
            if finishing:
                try:
                    phrases.put(None, timeout=.5)
                except Full:
                    finishing = False
            if finishing:
                self.trace.emit("speech_finishing_after_failure", turn_id=turn_id, reason=delivery.error)
            else:
                cancel.event.set()
        finally:
            if drive_action is not None and not drive_noted:
                drive_action.done.wait(5.)
                if drive_action.receipt is not None:
                    import json
                    from dataclasses import asdict
                    self.history.append({'role':'developer','content':
                        'Drive controller receipt (turn interrupted): '+json.dumps(asdict(drive_action.receipt))})
            if attention_intent:
                with self._lock:
                    if self.state.attention.pending == attention_intent:
                        self.state.attention.clear()
                        self.trace.emit('attention_aborted', turn_id=turn_id, request_id=attention_intent.request_id)
            if worker and worker.is_alive() and finishing:
                worker.join(timeout=5 * (40 + 30) + 5)   # The queued phrases, as a completed turn waits.
            if worker and worker.is_alive():
                cancel.event.set()
                self.output.cancel()
                worker.join(timeout=2)
                if worker.is_alive():
                    self.closed = True  # A stuck owner must never overlap another turn.
                    import sys, traceback
                    frame = sys._current_frames().get(worker.ident)
                    stack = [f.name for f in traceback.extract_stack(frame, limit=12)] if frame else []
                    self.trace.emit("worker_stuck", worker="output", stack=stack)
            if model_error:
                delivery.status, delivery.error = "failed", model_error
            if twenty_proposal:
                try:
                    counted = twenty.delivered(self.state.store, twenty_proposal, turn_id, delivery, self.trace.clock())
                    self.trace.emit('twenty_question', turn_id=turn_id, number=twenty_proposal['number'], counted=counted)
                except Exception as exc:
                    self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)
            if self.state is not None and (game_open is not None or game_paused):
                self._game_delivered(game_open, delivery, game_paused)
            if self._look_kept_turn == turn_id:
                # His answer from a look a person asked for is over: the look holds about
                # LOOK_HOLD_SECONDS more, then the voice reflex may turn him again (owner, October 23)
                # and talking and idle move his head again (October 31).
                self._look_kept_turn = None
                self.output.robot.keep_requested_look(self._look_kept_after)
            # Only completed phrases enter history; no generated unheard tail.
            if worker and not worker.is_alive():
                heard = " ".join(delivery.completed_text)
                if heard:
                    self.history.append({"role": "assistant", "phase":"final_answer", "content": heard})
                    if self_talk:
                        self.history.append({'role': 'developer', 'content':
                            'Rex said that to himself. He expects no answer and knows of no listener.'})
                    elif opportunity:
                        # Live October 11: after Rex offered an unprompted lap, a puzzled "What."
                        # got "You asked me for an unnecessary lap". Mark whose idea the line was.
                        self.history.append({"role": "developer", "content":
                            "Rex said the line above on his own initiative. Nobody asked for it or suggested it; "
                            "any request or offer in it is Rex's own, and the next human words are their first response."})
                elif delivery.completed_reaction and delivery.status == 'completed':
                    # Keep the exchange intelligible without creating words for memory or a tool receipt.
                    from .embodiment import REACTION_SOUNDS
                    sound = REACTION_SOUNDS[delivery.completed_reaction]
                    self.history.append({'role': 'developer', 'content':
                        f'Rex answered with a {sound} alone. The audio played to completion.' if delivery.medium == 'audio'
                        else f'Rex chose a {sound} alone in text simulation. No audio played.'})
                if delivery.status not in {"completed","suppressed"}:
                    self.history.append({"role": "developer", "content":
                        "The last reply was interrupted or failed. Only completed phrases above are known delivered; any partial phrase is unknown."})
                if self._woken is cancel:
                    self._woken = None
                    self.history.append({"role": "developer", "content":
                        "They said \"Hey Rex\" over you and you stopped mid-line to listen. Answer what they say next; "
                        "do not finish or repeat the cut-off line unless they ask for it."})
            if self.state and state_started and not self.state.frozen and not self.state.forgotten:
                try:
                    from .conversation_memory import record
                    # After a noise, the exchange kept is their words and his answer to them.
                    said = noise_after['current'][1:3] if noise_after else (capture, transcript)
                    receipt = record(self.state.store, turn_id, self.session_id, archive_context, *said,
                                     delivery, self.state.wall_clock(), dream_id=offered_dream,
                                     recalled=bool(context.get('dreams_recalled')))
                    dream_exchange = receipt.get('dream_exchange', False)
                    if dream_exchange and self.history.turns:
                        self.history.turns[-1].private_to = receipt['audience_person_id']
                    if receipt.get('dream_shared'):
                        self.state.dreams.waiting = None
                        self.trace.emit('dream_shared', turn_id=turn_id)
                    self.trace.emit('conversation_memory_record', turn_id=turn_id, **receipt)
                    if receipt.get('status') == 'recorded' and (context.get('rex_opinions') or context.get('rex_tastes')):
                        # Which of his own views this reply had in front of it, kept with the exchange: a later
                        # reflection must not take his echo of one for a fresh experience of the subject.
                        from . import preferences
                        with self.state.store.transaction() as conn:
                            keys = preferences.offered_keys(context.get('rex_opinions'), context.get('rex_tastes'))
                            preferences.note_shown(conn, turn_id, keys, self.state.wall_clock())
                except Exception as exc:
                    self.trace.emit('conversation_memory_failed', turn_id=turn_id, error_type=type(exc).__name__)
            if not opportunity and delivery.status != 'rejected':
                if delivery.completed_text or delivery.status in {'completed','suppressed'}:
                    self._owed_reply = False
                elif transcript.trusted and delivery.status == "interrupted" and delivery.first_audio_at is None:
                    self._owed_reply = True
            if not opportunity and delivery.status == "interrupted" and delivery.first_audio_at is None and self._yielded:
                if transcript.trusted and self.history.turns and self._utterance is not None:
                    self._fragment = {'text': self._utterance, 'end': source_end, 'turn_id': turn_id,
                                      'voice': self._reply_voice, 'exchange': self.history.turns[-1],
                                      'current': self.state.current if self.state else None}
                self.history.append({"role":"developer","content":
                    "Rex yielded without speaking because microphone speech resumed after source turn " + turn_id +
                    ". The preceding user words remain part of the conversation; the next fragment may continue them. "
                    "This timing event does not establish that the voices are the same person."})
            if (not opportunity and transcript.trusted and delivery.first_audio_at is None
                    and cancel_reason[0] == 'private_memory_audience_changed'):
                # October 23 (1e626e07): the reply to "There's also a marionette puppet next to him" was
                # dropped this way and his next lull went to his own goal, so it was never answered.
                self.history.append({"role": "developer", "content":
                    "Rex's reply to the user's words above was dropped unheard because someone new seemed to "
                    "come into view; nothing was said. Answer those words at the next chance, keeping private "
                    "memories out of it if someone new is there."})
                self._unanswered_turn = turn_id
            elif not opportunity and (delivery.completed_text or delivery.status in {'completed', 'suppressed'}):
                self._unanswered_turn = None
            if self.state and state_started and (opportunity or not self.state.forgotten):
                try:
                    with self._lock:
                        if not opportunity and context.get('side_conversation'):
                            self.state.rejoined(turn_id, delivery)
                        self.state.conversation_intent.delivered(
                            opportunity.event_id if opportunity else turn_id,turn_id,delivery)
                        from .output import plain_text
                        def fully_heard(text):
                            return (delivery.medium=='audio' and bool(delivery.completed_text) and
                                    plain_text(text).split()==' '.join(delivery.completed_text).split())
                        if visual_selected and delivery.medium=='audio' and delivery.completed_text:
                            from .visual_memory import delivered, audience as visual_audience
                            delivered(self.state.store,visual_selected,turn_id,' '.join(delivery.completed_text),self.state.wall_clock(),
                                      visual_audience(context),
                                      general=call.name=='describe_view' and call.arguments.get('description_scope')=='general')
                        if observation_selected and fully_heard(call.arguments['text']):
                            self.state.observation_delivered(observation_selected)
                            self.trace.emit('observation_delivered',turn_id=turn_id,cue_id=observation_selected['cue_id'],kind=observation_selected['kind'])
                        if memory_selected and delivery.status == 'completed' and fully_heard(memory_selected['text']):
                            self.state.memory_delivered(memory_selected)
                            self.trace.emit('followup_asked', turn_id=turn_id, claim_ids=[memory_selected['claim_id']])
                        if message_selected and fully_heard(message_selected['text']):
                            self.state.message_delivered(message_selected['message_id'], message_selected['text'])
                            self.trace.emit('message_delivered', turn_id=turn_id, message_id=message_selected['message_id'])
                        directed = question if question and fully_heard(question['question']) else {}
                        if directed:
                            self.state.question_delivered(question["question"],question["addressee_id"],delivery.completed_at or self.trace.clock(),question.get("face_track_id"),
                                                          unknown_face=bool(question.get("unknown_face")))
                        if (delivery.status == 'completed' and delivery.medium == 'audio'
                                and delivery.has_reply and delivery.completed_at is not None
                                and not cancel.event.is_set() and self._resumed_speech <= self._capture_end
                                and not self.state.jeopardy.active):
                            asking = bool(directed) or bool(delivery.completed_text and delivery.completed_text[-1].rstrip().endswith('?'))
                            # A proactive line cannot inherit an earlier conversation's speaker.
                            speaker = self.state.current[4].speaker_id if not opportunity and self.state.current else None
                            self._reply_focus = (ReplyFocus(delivery.completed_at, asking,
                                directed.get('addressee_id') or speaker, directed.get('face_track_id'),
                                group=bool(context.get('group_conversation')))
                                if asking or not opportunity else None)
                except Exception as exc:
                    self.trace.emit("state_finalize_failed",turn_id=turn_id,error_type=type(exc).__name__)
            if performance_gesture and not any(r['request_id']==performance_gesture.request_id for r in delivery.gestures):
                row = {'request_id':performance_gesture.request_id,'status':'cancelled','at':self.trace.clock(),
                       'medium':getattr(self.output.gestures,'medium','simulation'),'reason':'OutputNotReached','primitive':performance_gesture.primitive,
                       'target':performance_gesture.target,'intensity':performance_gesture.intensity,
                       'timing':call.arguments['timing']}
                delivery.gestures.append(row)
                self.trace.emit('gesture_delivery',turn_id=turn_id,**row)
            if light_request and not delivery.lights:
                delivery.lights.append(dict(request_id=light_request.request_id,status='cancelled',
                    reason='OutputNotReached',medium='serial',evidence='commands_only_display_unverified'))
            if delivery.lights:
                import json
                self.history.append({'role':'developer','content':'LED command outcomes (visible display unverified): '+json.dumps(delivery.lights)})
            if self.state and delivery.gestures:
                self.state.performances.extend(delivery.gestures)
                import json
                self.history.append({'role':'developer','content':'Gesture outcomes (receipt medium applies; separate from heard speech; pulses do not verify mechanical movement): '+json.dumps(delivery.gestures)})
            if self.state and not self.state.forgotten:
                from .visual_memory import audience
                with self._lock:
                    if visual_selected:
                        self.state.visual_selections.append({'observation_id':visual_selected,'turn_id':turn_id,
                            'audience':audience(context),'interpretation_revision':next((r['source'].get('interpretation_revision',0) for r in context.get('visual_memory',[]) if r['id']==visual_selected),0),
                            'selected_text':visual_proposed_text or generated[:1200],
                            'heard_text':' '.join(delivery.completed_text) if delivery.medium=='audio' else '',
                            'delivery_status':delivery.status,'at':self.trace.clock()})
            if sitting_line is not None and self.state is not None:
                # The wait for their repeat starts only once the line was heard to its end.
                from .output import plain_text
                heard = ' '.join(plain_text(sitting_line).split()) in ' '.join(delivery.completed_text)
                with self._lock:
                    self.state.sitting_prompted(heard, self.trace.clock())
                    if heard:   # No chiming in while they get ready to say it back.
                        self.proactive_hold_until = max(self.proactive_hold_until, self.trace.clock() + 20.)
            if impression is not None:
                performed = self._finish_impression(impression,delivery,turn_id)
                if agency_step:
                    action_outcome = {'kind':'impersonate','executor':{'status':'performed' if performed else impression['status']}}
            if self.state and action_started:
                with self._lock:
                    outcome=self.state.actions.finish(delivery,self.trace.clock())
                    if outcome:
                        action_outcome = outcome
                        self.trace.emit('action_finished',turn_id=turn_id,**outcome)
            with self._lock:
                self._cancel = None
                self._reply_voice = None
                self._delivery = None
                self._opportunity_guard = None
                self._proactive_delivery = None
                self._audience_bound_output = False
                self._memory_subject = None
                self._question_track = None
                self.motion_committed = False
                self.preparing_plan = False
                self.agency_scope = None
            halted_drive = (drive_action is not None and drive_action.receipt is not None
                            and drive_action.receipt.status == 'cancelled')   # The stop cut the drive off.
            if (halted_drive and self.revision != submitted_revision   # A stop came during this turn.
                    and self._last_cancel == ('explicit_stop', False) and not self.closed):
                self._say_stopped(turn_id)
            switched = self.model_switch is not None and self.model_switch.notice_owed
            if not opportunity and not self.closed and (delivery.error in CREDIT_LINES or switched):
                reason = 'ClaudeCreditSwitchedToOpenAI' if switched else delivery.error
                if self._say_out_of_credit(turn_id, reason) and switched:
                    self.model_switch.notice_owed = False   # Said once; until then it waits for the next turn.
            audio_at = delivery.first_audio_at
            self.trace.emit("turn_done", turn_id=turn_id, status=delivery.status, medium=delivery.medium, timings={
                "endpoint": None if opportunity else source_end - speech_end,
                # October 17: replies of 8-15 s were words that waited while Rex was still talking
                # or driving (his speech finishes unless stopped), not slow models. Recognition
                # plus that wait, from the end of the capture to the start of this turn.
                "before_turn": None if opportunity else began - source_end,
                "context": model_at - began if model_at is not None else None,
                "model_first_text": first_token_at - model_at if first_token_at is not None else None,
                "model_first_output": first_output_at - model_at if first_output_at is not None else None,
                "end_of_speech_to_first_audio": audio_at - speech_end if audio_at is not None and not opportunity else None,
                "opportunity_to_first_audio": audio_at - source_end if audio_at is not None and opportunity else None,
                "total": self.trace.clock() - began,
            })
            # A beat nobody heard (a silent glance, or one let go) does not start a new lull: its own
            # short pause follows instead (agency SILENT_BEAT_SECONDS). October 22 (1072c10a).
            unheard_beat = bool(opportunity and agency_step and not delivery.completed_text)
            if state_started and not unheard_beat and (opportunity or transcript.trusted or delivery.completed_text):
                self.last_interaction_at = self.trace.clock()
                if not opportunity and delivery.status=='completed': self.proactive_hold_until = float('-inf')
            if delivery.medium == 'audio' and delivery.first_audio_at is not None:
                self.last_spoken_reply = {'turn_id':turn_id,'started_at':delivery.first_audio_at,
                                          'finished_at':self.trace.clock()}
                if (self.state and context.get('shared_laughter') and len(calls) == 1
                        and not setback[0] and not switched and delivery.status == 'completed'
                        and delivery.completed_at is not None and not delivery.underruns and not question):
                    # A deliberate wordless laugh can start the exchange too. Never infer
                    # that invitation from a transcript, inline tag or nervous reaction.
                    from .embodiment import reaction_sound
                    from .laughter import PLAYFUL_REACTIONS
                    from .output import plain_text
                    call = calls[0]
                    if (call.name == 'react' and not delivery.completed_text
                            and delivery.completed_reaction in PLAYFUL_REACTIONS
                            and delivery.completed_reaction == reaction_sound(call.arguments['phrase'])):
                        laugh_choice = 'laugh_along'
                    elif (call.name == 'tell_joke' and requested_material and delivery.completed_text
                          and ' '.join(delivery.completed_text).split() == requested_material[0]['line'].split()):
                        laugh_choice = 'laugh_along'
                    elif laugh_choice and (not delivery.completed_text or
                            ' '.join(delivery.completed_text).split() != plain_text(call.arguments['text']).split()):
                        laugh_choice = None
                    if laugh_choice:
                        with self._lock:
                            if (self.revision == submitted_revision and not cancel.event.is_set()
                                    and self.state.can_laugh()):
                                self.state.laughter.arm(laugh_choice, turn_id, self.revision, delivery.completed_at)
                if motion_words and motion_words[0] in delivery.completed_text:
                    self._motion_openers = [*self._motion_openers[-2:], motion_words[1]]
                if (self.state and not self.state.frozen and not self.state.forgotten
                        and not context.get('sentry') and not game_on and not switched and not setback[0]
                        and not cancel.event.is_set() and self.revision == submitted_revision):
                    self.state.mood.answered(turn_id, delivery, calls, self_talk=self_talk)
                    if (self_talk and delivery.completed_text and delivery.medium == 'audio'
                            and delivery.status == 'completed' and not delivery.underruns):
                        self.state.present.thought_aloud(offered_at)
                    elif opportunity and opportunity.kind == 'visual_arrival' and delivery.completed_text:
                        self.state.present.end_return()
                if self.state and delivery.completed_text:
                    # What was actually heard, for the conversation clock in the picture of the present.
                    heard = ' '.join(delivery.completed_text)
                    self.state.present.rex_said(heard, self.trace.clock(), turn_id=turn_id, own_initiative=opportunity is not None,
                                                answering=None if self_talk else (context.get('speaker') or {}).get('speaker_id') or self._memory_subject,
                                                started=delivery.first_audio_at, self_talk=self_talk)
                    playing = self.state.jeopardy.active or bool(context.get('jeopardy'))
                    self._director_heard(heard, delivery, calls, opportunity, agency_step, self_talk or playing)
                    if not self_talk and not context.get('sentry') and not playing and not self.state.frozen:
                        if delivery.medium == 'audio' and delivery.status == 'completed':
                            self._joke_followup(heard, context, turn_id, calls, requested_material)
                        self._talked_about(heard, context, turn_id)
                        if context.get('rex_opinions') or context.get('rex_tastes'):
                            self._tastes_voiced(heard, context, turn_id, calls)
                        if not dream_exchange:
                            self._experiences_heard(heard, calls, None if opportunity else transcript, context, turn_id, agency_step)
                        self.state.rex_said_pet_names(heard)   # "What's the weirdest thing Toby does?"
                    if not self_talk and context.get('callouts'):
                        try:
                            used = self.state.callout_heard(context['callouts'], heard)
                        except Exception as exc:
                            used = []
                            self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)
                        for callout_id, kind in used:
                            self.trace.emit('callout_heard', turn_id=turn_id, callout_id=callout_id, kind=kind)
                    if delivery.medium == 'audio' and delivery.status == 'completed' and not playing and not self_talk:
                        if not memory_selected:
                            self._curiosity_followup(heard, context, calls, turn_id)
            if self.state and (schedule_proposal is not None or invitation_proposal is not None):
                with self._lock:
                    valid = (schedule_accepted and schedule_action_ok and not self.closed and not cancel.event.is_set()
                             and submitted_revision == self.revision and not self.state.forgotten)
                    if valid and schedule_guard:
                        valid = schedule_guard()
                    invitation_valid = valid and not self.state.initiative.quiet and not self.state.initiative.floor_held(self.trace.clock())
                    if invitation_proposal and invitation_proposal.action=='open':
                        invitation_valid = invitation_valid and schedule_proposal is not None and schedule_proposal.revision==self.state.initiative.schedule_revision
                    if invitation_valid and invitation_proposal and latest_faces and (invitation_proposal.scope=='audience' or
                        invitation_proposal.action!='open' and self.state.initiative.invitations.pending and
                        self.state.initiative.invitations.pending['scope']=='audience'):
                        from .conversation_intent import audience
                        invitation_valid = audience({'faces':latest_faces(self.trace.clock()),'speaker':context.get('speaker',{})})==invitation_proposal.audience
                    changed = self.state.initiative.invitations.finish(invitation_proposal,delivery,self.trace.clock(),valid=invitation_valid)
                    if changed and invitation_proposal.action!='open' and schedule_proposal is None:
                        self.state.initiative.cancel_schedule('invitation_closed')
            if agency_step and self.state and not agency_deferred:
                with self._lock:
                    self.state.agency.finish(agency_step,delivery,action_outcome,self.trace.clock(),agency_revision_reason)
                    if not delivery.completed_text and delivery.status != 'interrupted':
                        # A silent move, or an idea he let go: the same quiet goes on.
                        self.state.director.acted(agency_step.get('director') or 'aim', self.quiet_for(self.trace.clock()))
                if (agency_step.get('wonder') and delivery.completed_text and delivery.medium == 'audio'
                        and not self.state.frozen):
                    # Only a question actually heard is spent, so the next long quiet gets a different one.
                    from . import hypotheticals
                    heard = ' '.join(delivery.completed_text)
                    try:
                        with self.state.store.transaction() as conn:
                            hypotheticals.record(conn, wonder_person, heard, self.state.wall_clock())
                        self.last_hypothetical = {'text': heard, 'at': self.trace.clock()}
                        self.trace.emit('hypothetical_asked', turn_id=turn_id, text=heard)
                    except Exception as exc:
                        self.trace.emit('state_finalize_failed', turn_id=turn_id, error_type=type(exc).__name__)
            if went_dark[0] and self.state and not self.state.frozen:
                # Owner, October 22: lowered, the visor blinds him and he should make light of it. Run
                # 0421a222: told so only in the instructions, he never did. His next beat does it.
                with self._lock:
                    self.state.agency.insert_beat(DARK_BEAT, self.trace.clock(), requires_visor_shut=True)
            if opportunity_attempted:
                outcome = self.state.initiative.finished(opportunity,delivery,self.trace.clock())
                if self_talk:
                    outcome.update(response='not_applicable', target_person_id=None, self_talk=True)
                else:
                    outcome['exchange_id'] = turn_id  # Optional feedback must bind to this exact private delivery.
                self.trace.emit('proactive_outcome',**outcome)
            self._processing.release()
        if shutdown_requested and self.on_shutdown and not self.closed:
            self.on_shutdown(turn_id)   # After the goodbye played (or was cut short).
        if sentry_requested and self.on_sentry and not self.closed:
            try:
                self.on_sentry(sentry_requested[0], turn_id, sentry_requested[1])
            except Exception as exc:
                self.trace.emit('sentry', status='start_failed', turn_id=turn_id, error_type=type(exc).__name__)
        return delivery
