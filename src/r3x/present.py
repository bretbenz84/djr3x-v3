"""Rex's picture of the present: who is here, what animals and things are around, the
conversation clock, and what Rex himself is doing. One bookkeeper, no model, no device.

October 14 improvement plan, step 1. Before this, each feature kept its own short memory
with its own time limit: the goal's 45/180-second presence, the memory gate's 90-second
visit carry and 10-minute company rule, a 60-second "spoke recently" arrival check, the
pet arrival gaps. Faces get a new track ID about 32 times a minute (October 5-13 logs) and
6 of 8 arrival greetings went to someone recognized under two minutes earlier. Everything
that asks "is this person still here", "whose private memory may be used" or "is the dog
still around" now asks this one owner, which answers with the rules below.

The model cannot feel time: "40 seconds ago" is a fact to it, not a feeling. describe()
turns the clock into what it means ("just now", "still waiting for an answer", "that moment
has passed") so every reply, beat and plan sees the moment the way a person would.

Recognition here is evidence of presence only. Nothing in this module names a speaker,
enrolls a voice or face, or interprets what anyone said; alone_with() is one input to the
state owner's speaker deduction (state.CoreState.infer_speaker).
"""
from collections import deque
from datetime import datetime
import threading
from uuid import uuid4

from .field_guide import GUIDE

# A person recognized (face or supported voice) this recently is here.
HERE_SECONDS = 45.
# An unrecognized face or voice continues a known person's visit this long after their last
# recognition, while nobody else is recognized. Live sessions showed recognition gaps of up to
# 50 seconds while the owner stayed put; beyond this, an unrecognized person is someone else.
STAYS_SECONDS = 180.
# A known person whose current visit began this recently has just arrived. A visit only
# breaks after STAYS_SECONDS without recognition, so looking away, a renumbered face track or
# Rex's own turning is not leaving and coming back.
ARRIVAL_SECONDS = 60.
# With nobody seen or heard this long, nobody is around: no new goals, no pet remarks.
ALONE_SECONDS = 300.
# Private memory: how long a recognized person stays the private audience while the camera
# cannot confirm them (October 3: his own movement restarted the owner's face track a second
# before a recall). Stricter than presence: memory must not reach the wrong person.
PRIVATE_CARRY_SECONDS = 90.
# After two faces are seen together, only direct recognition opens private memory for this
# long (October 3: a guest briefly alone in view was answered as the owner).
COMPANY_SECONDS = 600.
# November 19 (a5963bfa): Joy's face, about 100 px wide and followed for up to two seconds at a
# time, scored -0.1 to 0.13 against every saved face (Bret's own face scored .5 to .76 that run),
# yet nothing counted her as company and four lines were credited to Bret. A followed face that
# looks like nobody he knows, below this, is someone else here. Bret's followed frames that did not
# yet resemble him scored .29 and .42 that run; a far face too small to compare has no embedding.
STRANGER_FACE_BELOW = .12
# December 23 (b0d0a3e0): two lone blurred views of Bret's own face (-.02 and .09, taken as the head
# moved) each counted as company for ten minutes. A stranger is seen again within this long, with no
# view of someone known between; JT's and other guests' faces were, on nearly every frame.
STRANGER_AGAIN_SECONDS = 5.
# Owner, November 26: JT talked for 15 minutes and Joy longer (November 24) and Rex never asked
# either name; the room was never quiet enough for his hello and nothing told a reply someone new
# was there. Someone new is in the picture once a stranger's face has been in view this many seconds
# in all, in a visit at least NEWCOMER_AFTER_SECONDS old; any stranger face counts, whatever its track
# number. Replayed over 34 saved sessions (November 20-26): JT's, Joy's and a November 22 run with a
# guest got there at 96-220 s, a short driving run after Joy's reached 18 s, and Bret alone at most 4 s.
NEWCOMER_SEEN_SECONDS = 20.
NEWCOMER_AFTER_SECONDS = 60.
NEWCOMER_FRAME_GAP = 1.     # A longer gap between stranger views adds only this much.
# A detector drops and relabels animals (dog, cat, nothing) from one frame to the next.
# Screens show moving faces, and furniture does not move: its box only shifts with the detector.
# Replay of 278 sessions, December 12: 4 of 72 glances were at a couch that "moved".
BACKGROUND_LABELS = frozenset({'person', 'tv', 'laptop', 'couch', 'chair', 'bed', 'bench', 'dining table', 'potted plant',
                     'refrigerator', 'oven', 'microwave', 'sink', 'toilet'})
PET_LABELS = frozenset({'dog', 'cat'})
PET_RECALL_SECONDS = 10.    # A pet seen this recently is still targetable between detections.
PET_GAP_SECONDS = 4.        # Dropouts shorter than this are the same sighting.
PET_SETTLE_SECONDS = 2.5    # In view this long before its arrival counts.
PET_ABSENT_SECONDS = 120.   # Gone this long, a reappearance is a new arrival.
PET_COOLDOWN_SECONDS = 300. # At most one pet arrival this often.
THINGS_KEPT = 8             # Recently seen object labels kept for the picture.
# October 18 (6aaf22aa): the detector read a "cake" in 14 of 671 looks, never more than three in a
# row; it entered the picture and Rex teased the owner about a cake
# that was not there (also pizza, a kite, a frisbee). Real things in the room are seen for minutes
# on end. A thing joins the picture only once the detector has seen it this many looks running
# (about seven seconds); pets keep their own, separate path.
STEADY_SAMPLES = 5
# Changes are about the view, never proof that something just entered the room.
VIEW_GAP = 45.   # A brief occlusion or a lost track must not reannounce the object.
VIEW_FRESH = 12. # Let an interruption or a human turn overtake it.
# October 14 live run (e1f8b2c6): with only his last line in the picture, Rex owned one clock
# mistake four times in five minutes. His last few heard lines are kept as "already said".
RECENT_LINES = 6
# The person Rex answered, recognized this recently, was spoken with: the same run showed a
# greeting prepared for the owner 74 s in, after they had already talked.
ENGAGED_SECONDS = 10.
# What a face shows (owner, November 3: V2's smile awareness). A smile is a moment, not a standing
# fact: a look stays in the picture this long after it was last seen (V2 kept a reaction 90 s), and
# only until he has spoken one heard line with it in front of him.
LOOK_KEEP_SECONDS = 60.
LOOK_STILL_SECONDS = 1.5    # Seen this recently, the face is still showing it.
# A look that begins while his line plays or this soon after it is about that line (V2's window).
AFTER_LINE_SECONDS = 5.
# At most this often is he told to let a smile show (V2's smile cooldown); between, it is just a fact.
OWN_A_SMILE_SECONDS = 75.
LOOK_NOW = {'smile': 'smiling', 'surprise': 'looking surprised', 'frown': 'frowning'}
LOOK_PAST = {'smile': 'smiled', 'surprise': 'looked surprised', 'frown': 'frowned'}


def ago(seconds):
    """How long ago, the way a person would say it."""
    if seconds is None:
        return None
    if seconds < 3: return 'just now'
    if seconds < 15: return 'a few seconds ago'
    if seconds < 60: return 'under a minute ago'
    if seconds < 180: return 'a couple of minutes ago'
    if seconds < 600: return 'several minutes ago'
    if seconds < 3600: return 'a while ago'
    return 'a long time ago'


def quiet_meaning(seconds):
    """What a stretch of quiet means in conversation."""
    if seconds is None: return 'nobody has spoken yet this run'
    if seconds < 3: return 'conversation is active'
    if seconds < 10: return 'a short pause: people may still be thinking'
    if seconds < 45: return 'a lull'
    if seconds < 180: return 'a long quiet stretch'
    return 'nobody has talked for minutes'


def local_time(moment):
    """The wall clock the way a person keeps it in mind: 'Wednesday evening, 6:24 PM, October 14, 2026'."""
    if moment is None:
        return None
    hour = moment.hour
    part = ('night' if hour < 5 else 'early morning' if hour < 9 else 'morning' if hour < 12 else
            'afternoon' if hour < 17 else 'evening' if hour < 21 else 'night')
    clock = moment.strftime('%I:%M %p').lstrip('0')
    return f"{moment.strftime('%A')} {part}, {clock}, {moment.strftime('%B')} {moment.day}, {moment.year}"


# Owner, October 17: "The 'you're right' is getting old" (nine concessions in two runs).
CONCESSION_SECONDS = 600.
CONCESSION_OPENINGS = ("you're right", "you are right", 'fair point', 'fair—', 'fair,', 'fair.', 'my mistake',
                       'my bad', 'sorry', "i'm sorry", 'apologies', 'i lost the thread', "i should've",
                       'i should have', 'good catch')
CONCESSION_PREFIXES = ('yeah', 'yes', 'okay', 'ok', 'oh', 'ah', 'right', 'no', 'and')


def conceded(text):
    """Whether a sentence or clause of one of Rex's own heard lines opens with a concession.
    Wording of his own output only; nothing a person said is read here.
    October 18: lead-ins come first ("Let me check what's there now. You're right..."), so every
    sentence and dash-separated clause counts, not only the start of the line."""
    import re
    for part in re.split(r'(?<=[.!?])\s+|—|\s-\s', (text or '').replace('’', "'")):
        opening = part.strip().lower().lstrip('"\'(').lstrip()
        if opening.startswith(CONCESSION_OPENINGS) or opening.rstrip(' .,!') in {'fair', 'fair enough', 'true'}:
            return True
        for word in CONCESSION_PREFIXES:
            if opening.startswith(word) and opening[len(word):len(word) + 1] in {',', '.', ' '}:
                if opening[len(word) + 1:].lstrip(' .,-').startswith(CONCESSION_OPENINGS):
                    return True
    return False


def across_view(row):
    """Where a detected thing sits across Rex's view, from its box; None when unknown."""
    position = row.get('image_position') or {}
    x = position.get('center_x')
    if x is None:
        box = row.get('box')
        x = box[0] + box[2] / 2 if box and len(box) == 4 else None
    if x is None:
        return None
    return 'on his left' if x < .38 else 'on his right' if x > .62 else 'in the middle of his view'


def stranger(face):
    """A face compared against the saved faces that resembles none of them: not a far face too
    small to tell, not one this track has ever looked like someone on."""
    similarity = face.get('similarity')
    return (not face.get('identity') and not face.get('resembles') and bool(face.get('embedding_available'))
            and isinstance(similarity, (int, float)) and similarity < STRANGER_FACE_BELOW)


def followed(faces):
    """The faces the camera has followed past their first frame: people, not flickers.

    October 25 (a0afcf85): a large, faint "face" at the right edge of his view (detector .54-.67,
    mostly no embedding, a new track each time) flickered into ten single frames beside the owner.
    Each one counted as company for ten minutes, so his voice was never carried through Rex's own
    motion noise that evening and two things he said about himself were refused. A real second
    person stays in view: in the October 24 visit, 588 of 827 two-face frames had both faces
    followed. A face without track timing (scripted callers) counts."""
    from .faces import followed as is_followed
    return [f for f in faces or () if is_followed(f)]


def line_meaning(line, answered, seconds):
    """What became of Rex's last line, in words."""
    if line.get('self_talk'):
        return 'said to himself, no answer expected'
    if answered:
        return 'someone has spoken since'
    if line['question']:
        if seconds < 8: return 'his question was just asked: give them time to answer'
        if seconds < 30: return 'his question is still waiting for an answer'
        return 'his question went unanswered and that moment has passed: do not repeat it or ask again'
    if seconds < 15: return 'just said; nobody has answered yet'
    return 'nobody answered; that moment has passed'


class Pets:
    """Track a steady sighting locally. Only an entrance someone requested can prompt a look."""

    def __init__(self):
        self.since = self.last_seen = None
        self.fresh = False
        self.last_attempt = float('-inf')
        self.target = None

    def observe(self, rows, now):
        pets = [r for r in rows if r.get('label') in PET_LABELS and not r.get('recently_seen')]
        if not pets:
            return
        at = max(r.get('at', now) for r in pets)
        if self.last_seen is None or at - self.last_seen > PET_GAP_SECONDS:
            if self.last_seen is None or at - self.last_seen >= PET_ABSENT_SECONDS:
                self.fresh = True
            self.since = at
        self.last_seen = max(self.last_seen or at, at)
        self.target = dict(max(pets, key=lambda r: r['box'][2] * r['box'][3]))

    def take(self, session_id, now, speech_marker, faces=()):
        if (not self.fresh or self.since is None or now - self.last_seen > PET_GAP_SECONDS
                or self.last_seen - self.since < PET_SETTLE_SECONDS or now - self.last_attempt < PET_COOLDOWN_SECONDS):
            return None
        from .proactive import Opportunity
        self.fresh, self.last_attempt = False, now
        return Opportunity(uuid4().hex, session_id, now, self.target['target_id'], None, tuple(faces),
                           speech_marker, False, 'pet_arrival',
                           pet={k: self.target.get(k) for k in ('target_id', 'label', 'box', 'at')})

    def seen_ago(self, now):
        return None if self.last_seen is None else now - self.last_seen


class Present:
    def __init__(self):
        self.lock = threading.RLock()
        self.recognized = {}     # person_id -> last face or supported-voice recognition
        self.visit_since = {}    # person_id -> when their current visit began
        self.spoke = {}          # person_id -> last supported speech
        self.face_at = float('-inf')     # Any eligible face.
        self.speech_at = float('-inf')   # Any trusted human speech.
        self.empty_views = 0
        self.last_company_view = float('-inf')
        self.sole_companion = None
        self.expected_return = None
        self.solitude_offered = float('-inf')
        self.view_at = float('-inf')
        self.audience_seen = None        # (person_id, at): last evidenced private audience.
        self.company_at = float('-inf')  # When more than one person was last in evidence.
        self.pets = Pets()
        self.view_started = None
        self.view_changes = deque(maxlen=4)
        self.routine = frozenset()
        self.steady_at = {}  # label -> last steady detection, independent of picture eviction.
        self.things = {}         # label -> {'at', 'position'} for recently seen objects.
        self.last_human = None   # {'person_id', 'at'}
        self.last_rex_turn = None
        self.last_rex = None     # {'text', 'at', 'question', 'own_initiative'}
        self.recent_rex = deque(maxlen=RECENT_LINES)   # His last heard lines, oldest first.
        self.engaged = {}        # person_id -> last time Rex spoke with them in view or heard them
        self.last_look = None    # {'where', 'why', 'at'}: the last look Rex chose, and why.
        self.unanswered = 0      # Rex's own heard lines since a human last spoke.
        self.concessions = deque(maxlen=12)   # When his heard lines opened with a concession.
        self.looks = {}          # moment id -> what one face showed: see saw_expressions.
        self.smile_owned_at = float('-inf')   # When a heard line was last told to own a smile.
        self.smile_offered = False            # The line being written has been told to.
        # One stranger visit: someone Rex does not know in view. Ends after COMPANY_SECONDS unseen.
        self.stranger_hint = float('-inf')    # One view like nobody he knows, not yet seen again.
        self.stranger_first = None            # When it began.
        self.stranger_last = float('-inf')    # The latest stranger view.
        self.stranger_seconds = 0.            # Seconds in view, frame gaps capped.
        self.stranger_asked_at = None         # A name question to a stranger was heard (or they were introduced).

    # People ------------------------------------------------------------------
    def _recognize(self, person, at):
        last = self.recognized.get(person)
        if last is None or at - last > STAYS_SECONDS:
            self.visit_since[person] = at
        self.recognized[person] = max(last or at, at)

    def saw_faces(self, faces, now):
        """Fresh camera faces. A tiny far face is not company; two faces in one view are.

        October 17 review: company used to be recorded only when a reply or beat context was
        built (note_audience), so a second person seen between turns left Rex believing the
        owner was alone, which is the gate for deducing his voice."""
        with self.lock:
            seen = []
            strangers, known = [], False
            people = {id(f) for f in followed(faces)}
            for face in faces or ():
                at = face.get('at', now)
                if at is None or at > now + 1:
                    continue
                if (face.get('face_width_px') or 48) < 48:
                    continue
                self.face_at = max(self.face_at, at)
                if id(face) in people:
                    seen.append(at)
                    if stranger(face):
                        # A row without track timing (scripted callers) counts at once.
                        if face.get('track_first_seen') is None or self._stranger_again(at):
                            self.company_at = max(self.company_at, at)
                            strangers.append(at)
                    elif at > self.stranger_hint and (face.get('identity') or face.get('resembles')):
                        known = True
                if face.get('identity'):
                    self._recognize(face['identity'], at)
            if known and len(seen) == 1:
                self.stranger_hint = float('-inf')   # It was theirs, blurred.
            if len(seen) > 1:
                self.company_at = max(self.company_at, max(seen))
            if strangers:
                self._saw_stranger(max(strangers))
            self.saw_expressions(faces, now)

    def _stranger_again(self, at):
        """Whether this view follows another like it. The same view arriving again changes nothing."""
        if at <= self.stranger_hint:
            return False
        again = at - self.stranger_hint <= STRANGER_AGAIN_SECONDS
        self.stranger_hint = at
        return again

    def _saw_stranger(self, at):
        # The same camera pass arrives again with each caller; only a newer view adds time.
        if at <= self.stranger_last:
            return
        if self.stranger_first is None or at - self.stranger_last > COMPANY_SECONDS:
            self.stranger_first, self.stranger_seconds, self.stranger_asked_at = at, 0., None
        else:
            self.stranger_seconds += min(at - self.stranger_last, NEWCOMER_FRAME_GAP)
        self.stranger_last = at

    def note_stranger_asked(self, at, start_visit=True):
        """A name question to a face Rex does not know was heard (start_visit), or someone was
        introduced while a stranger was in view lately: once per stranger visit, even when they
        decline (owner: never ask again after a decline)."""
        with self.lock:
            current = self.stranger_first is not None and at - self.stranger_last <= COMPANY_SECONDS
            if not current:
                if not start_visit:
                    return
                self.stranger_first, self.stranger_seconds = at, 0.
                self.stranger_last = max(self.stranger_last, at)
            elif not start_visit and at - self.stranger_last > HERE_SECONDS:
                return   # Nobody unknown in view lately: an introduction of someone else.
            self.stranger_asked_at = at

    def stranger_asked(self, now):
        """Someone Rex does not know has been asked their name in the current stranger visit."""
        with self.lock:
            return (self.stranger_asked_at is not None and self.stranger_first is not None
                    and now - self.stranger_last <= COMPANY_SECONDS)

    def someone_new(self, now):
        """Someone Rex does not know has been in view a while and nobody has asked their name."""
        with self.lock:
            if (self.stranger_first is None or self.stranger_asked_at is not None
                    or now - self.stranger_last > 3 or now - self.stranger_first < NEWCOMER_AFTER_SECONDS
                    or self.stranger_seconds < NEWCOMER_SEEN_SECONDS):
                return None
            return {'in_view_since': ago(now - self.stranger_first), 'name_asked': False,
                    'meaning': GUIDE['right_now.someone_new']}

    def camera_view(self, faces, at):
        """Count actual analyzed frames only. Polling an empty cache tells us nothing."""
        with self.lock:
            if at <= self.view_at:
                return
            self.view_at = at
            self.empty_views = 0 if faces else self.empty_views + 1
            if any((f.get('face_width_px') or 48) >= 48 for f in faces):
                self.last_company_view = at
                # Recognition can drop as someone turns to leave. An unknown face
                # cannot establish a return. Different or additional company ends it.
                if len(faces) != 1 or faces[0].get('identity'):
                    self.sole_companion = faces[0].get('identity') if len(faces) == 1 else None
                    if self.sole_companion != self.expected_return:
                        self.expected_return = None
            self.saw_expressions(faces, at)

    def reset_solitude(self):
        with self.lock:
            self.sole_companion = self.expected_return = None
            self.solitude_offered = max(self.view_at, self.speech_at, (self.last_rex or {}).get('at', float('-inf')))

    def solitude_ready(self, image_at=float('inf')) -> bool:
        with self.lock:
            return bool(self.empty_views and self.last_rex and self.last_human
                        and min(self.speech_at, self.last_company_view, self.last_rex['at']) > self.solitude_offered
                        and min(image_at, self.view_at) > max(self.last_company_view, self.face_at,
                                                            self.speech_at, self.last_rex['at']))

    def take_solitude(self, image_at: float) -> float | None:
        """One chance to think aloud after company. Only a fresh exchange can renew it.
        A pass counts as a decision. Repeated face dropouts cannot start a monologue."""
        with self.lock:
            if not self.solitude_ready(image_at):
                return None
            self.solitude_offered = max(image_at, self.view_at)
            return self.solitude_offered

    def still_alone(self, offered: float) -> bool:
        with self.lock:
            return bool(self.empty_views and self.solitude_offered == offered and
                        max(self.speech_at, self.face_at, self.last_company_view) < offered)

    def thought_aloud(self, offered):
        with self.lock:
            if self.still_alone(offered):
                self.expected_return = self.sole_companion

    def returning_companion(self, faces):
        with self.lock:
            if (not self.empty_views and len(faces) == 1 and faces[0]['at'] > self.solitude_offered
                    and faces[0].get('identity') == self.expected_return):
                return self.expected_return

    def take_return(self, faces, person_id):
        with self.lock:
            if not person_id or person_id != self.returning_companion(faces):
                return False
            self.expected_return = None
            return True

    def end_return(self):
        with self.lock:
            self.expected_return = None

    def saw_expressions(self, faces, now):
        """The looks on faces in view, every camera pass and at each turn. For the picture only:
        no attribution, presence or memory reads them. A smile at his line is a response, so it
        also clears the count of lines nobody answered (being ignored is about silence and blank
        faces; a person grinning at him is neither)."""
        with self.lock:
            for face in faces or ():
                moment = face.get('expression_moment')
                if not moment or (face.get('face_width_px') or 48) < 48:
                    continue
                at = face.get('at', now)
                row = self.looks.get(moment)
                if row is None:
                    row = self.looks[moment] = {'look': face['expression'], 'since': face['expression_since'],
                                                'at': at, 'person': None, 'unprompted': False,
                                                'shown': False, 'spent': False}
                row['at'] = max(row['at'], at)
                row['person'] = face.get('identity') or row['person']
                row['unprompted'] = row['unprompted'] or bool(face.get('expression_unprompted'))
            self.looks = {k: r for k, r in self.looks.items() if now - r['at'] <= LOOK_KEEP_SECONDS}
            self._smile_answers()

    def _at_last_line(self, row):
        """Did this look begin while his last line played, or just after? A face already showing
        it when he started is not reacting (V2's rule)."""
        line = self.last_rex
        return bool(line) and line['started'] <= row['since'] <= line['at'] + AFTER_LINE_SECONDS

    def smiled_at_last_line(self):
        with self.lock:
            return any(r['look'] == 'smile' and self._at_last_line(r) for r in self.looks.values())

    def _smile_answers(self):
        if self.unanswered and any(r['look'] == 'smile' and self._at_last_line(r) for r in self.looks.values()):
            self.unanswered = 0

    def heard(self, person_id, at):
        """Trusted human speech; person_id only for a supported voice. Rex's lines are answered."""
        with self.lock:
            self.expected_return = None  # They took the floor. Follow their subject.
            self.speech_at = max(self.speech_at, at)
            self.unanswered = 0
            self.last_human = {'person_id': person_id, 'at': at}
            if person_id:
                self._recognize(person_id, at)
                self.spoke[person_id] = max(self.spoke.get(person_id, at), at)
                self.engaged[person_id] = max(self.engaged.get(person_id, at), at)

    def recently_recognized(self, now, seconds):
        """Someone Rex knows was recognized by face or voice within `seconds`."""
        with self.lock:
            return now - max(self.recognized.values(), default=float('-inf')) <= seconds

    def here(self, person, now):
        """Is this person still here? None asks whether anyone is."""
        with self.lock:
            if not person:
                return now - max(self.face_at, self.speech_at) <= HERE_SECONDS
            recognized = self.recognized.get(person, float('-inf'))
            if now - recognized <= HERE_SECONDS:
                return True
            # Their face and voice can both go unrecognized while they stay (live October 1).
            # An unrecognized face or trusted speech, with nobody else recognized, continues
            # their visit for a bounded time after the last positive recognition.
            others = any(p != person and now - t <= HERE_SECONDS for p, t in self.recognized.items())
            return (now - recognized <= STAYS_SECONDS and not others and
                    now - max(self.face_at, self.speech_at) <= HERE_SECONDS)

    def alone_with(self, person, now):
        """Only this person has been in evidence lately: recognized within HERE_SECONDS, and no
        second face or other recognized person for COMPANY_SECONDS. Evidence for the state
        owner's speaker deduction; this module still names nobody as a speaker."""
        with self.lock:
            if now - self.recognized.get(person, float('-inf')) > HERE_SECONDS:
                return False
            if now - self.company_at < COMPANY_SECONDS:
                return False
            return not any(p != person and now - t <= COMPANY_SECONDS for p, t in self.recognized.items())

    def recognized_other(self, person, now, seconds):
        """Somebody other than this person was recognized within `seconds`."""
        with self.lock:
            return any(p != person and now - t <= seconds for p, t in self.recognized.items())

    def arriving(self, person, now):
        """A known person counts as arriving only when their visit just began and Rex has not
        already spoken with them in it. Someone seen or heard within STAYS_SECONDS never left,
        whatever the camera's track numbers say."""
        with self.lock:
            since = self.visit_since.get(person)
            if since is None:
                return True
            return now - since <= ARRIVAL_SECONDS and self.engaged.get(person, float('-inf')) < since

    def someone_around(self, now, since=float('-inf')):
        with self.lock:
            return now - max(self.face_at, self.speech_at, since) <= ALONE_SECONDS

    def last_seen(self, person):
        with self.lock:
            return self.recognized.get(person, float('-inf'))

    def forget(self, person_id):
        with self.lock:
            if person_id == self.sole_companion:
                self.sole_companion = self.expected_return = None
            for table in (self.recognized, self.visit_since, self.spoke, self.engaged):
                table.pop(person_id, None)
            self.looks = {k: r for k, r in self.looks.items() if r['person'] != person_id}
            self.audience_seen = None   # A fresh recognition is needed after any forget.
            if self.last_human and self.last_human.get('person_id') == person_id:
                self.last_human = {**self.last_human, 'person_id': None}

    # Private audience -----------------------------------------------------------
    def note_audience(self, context, now):
        """Remember the private audience while evidence supports it, and offer it back to the
        memory gate for a short while after (conversation_memory.subject). A contradiction
        (several faces, somebody else recognized) ends the carry at once."""
        from . import conversation_memory as cm
        with self.lock:
            who = cm.evidenced_subject(context)
            faces = context.get('current_view', {}).get('faces', context.get('faces', []))
            carried = self.audience_seen[0] if self.audience_seen else None
            if len(faces) > 1 or (carried and cm.contradicted(context, carried)):
                self.audience_seen = None
                # Any doubt ends the carry; a face caught in one frame is not company (followed).
                people = followed(faces)
                if len(people) > 1 or (carried and cm.contradicted(context, carried, people)):
                    self.company_at = now
            if who:
                self.audience_seen = (who, now)
            context.pop('recent_audience', None)
            if self.audience_seen and now - self.company_at >= COMPANY_SECONDS:
                context['recent_audience'] = {'person_id': self.audience_seen[0],
                    'seconds_ago': round(now - self.audience_seen[1], 1),
                    'meaning': GUIDE['recent_audience']}
            return context

    # Things ------------------------------------------------------------------
    def saw_things(self, rows, now, *, routine=frozenset()):
        """Detected objects. Pets have their own place in the picture; a thing's position is
        where it sits across his view, worked out from the detector's box (October 17: the
        ranking phrase "only detected object of this category" was reaching every prompt)."""
        with self.lock:
            self.routine = routine
            self.pets.observe(rows, now)
            if self.view_started is None:
                self.view_started = now
            self.steady_at = {k:v for k,v in self.steady_at.items() if now-v <= VIEW_GAP}
            for row in rows:
                if row.get('recently_seen') or not row.get('label') or row['label'] in PET_LABELS:
                    continue
                if (row.get('samples') or 0) < STEADY_SAMPLES and row['label'] not in self.things:
                    continue   # A flicker is not a thing in the room yet.
                label, at = row['label'], row.get('at', now)
                previous = self.things.get(label)
                if previous and at <= previous['at']:
                    continue
                if (label not in BACKGROUND_LABELS and row.get('score', 1.) >= .6
                        and (row.get('label_samples', row.get('samples')) or 0) >= STEADY_SAMPLES
                        and 0 <= now-at <= 4):
                    last = self.steady_at.get(label, float('-inf'))
                    if label not in routine and at-self.view_started >= VIEW_FRESH and at-last >= VIEW_GAP:
                        self.view_changes.append((at, label))
                    self.steady_at[label] = at
                self.things[label] = {'at': at, 'position': across_view(row)}
            while len(self.things) > THINGS_KEPT:
                oldest = min(self.things, key=lambda k: self.things[k]['at'])
                self.things.pop(oldest)

    def changes_since(self, since, now):
        """Only a fresh, steady observation can wake a waiting plan. No person inference."""
        with self.lock:
            return [{'label': label, 'noticed': ago(now-at), 'where': self.things[label]['position']}
                    for at, label in self.view_changes if since < at <= now and now-at <= VIEW_FRESH
                    and label not in self.routine and label in self.things
                    and 0 <= now-self.steady_at.get(label, float('-inf')) <= 4]

    def pet_arrival(self, session_id, now, speech_marker, faces=()):
        with self.lock:
            return self.pets.take(session_id, now, speech_marker, faces)

    # Conversation clock --------------------------------------------------------
    def rex_said(self, text, at, *, own_initiative=False, answering=None, started=None, turn_id=None,
                 self_talk=False):
        """A line of Rex's that was actually heard (complete audible delivery). `answering` is
        the person the line was for (the identified speaker, else the private audience): they
        have been spoken with. October 17 review: marking everyone recognized within a few
        seconds would have kept a known guest who walked in mid-reply from ever being greeted.
        `started` is when its audio began; looks in front of him as he wrote it are now used."""
        from .output import plain_text
        text = plain_text(text or '').strip()
        if not text:
            return
        with self.lock:
            self.last_rex_turn = turn_id
            self.last_rex = {'text': text[:300], 'at': at, 'question': text.endswith('?'),
                             'own_initiative': own_initiative, 'started': at if started is None else started}
            if self_talk:
                self.last_rex['self_talk'] = True
            if self.smile_offered:
                self.smile_owned_at, self.smile_offered = at, False
            for row in self.looks.values():
                row['spent'] = row['spent'] or row['shown']
            self._smile_answers()
            self.recent_rex.append({'text': text[:200], 'at': at})
            if conceded(text):
                self.concessions.append(at)
            if answering and at - self.recognized.get(answering, float('-inf')) <= ENGAGED_SECONDS:
                self.engaged[answering] = max(self.engaged.get(answering, at), at)

    def rex_looked(self, where, why, at):
        """Rex chose to look somewhere (his own beat or a request), and why."""
        with self.lock:
            self.last_look = {'where': where, 'why': (why or '').strip()[:200], 'at': at}

    def beat_heard(self):
        with self.lock:
            self.unanswered += 1
            self._smile_answers()

    # The picture -----------------------------------------------------------------
    def _looks_now(self, now, names):
        """(faces reacting to his last line, other looks worth knowing). Each is shown until a
        heard line of his has had it in front of him, whether or not he used it: one beat to
        enjoy it, then it is just warmth (V2's reaction awareness, owner August 5)."""
        reactions, others = [], []
        for row in sorted(self.looks.values(), key=lambda r: r['since']):
            if row['spent'] or now - row['at'] > LOOK_KEEP_SECONDS:
                continue
            who = names.get(row['person']) or 'someone'
            still = now - row['at'] <= LOOK_STILL_SECONDS
            if self._at_last_line(row):
                entry = {'who': who, 'look': LOOK_PAST[row['look']]}
                if entry not in reactions:
                    reactions.append(entry)
            elif row['unprompted']:
                others.append({'who': who, 'look': (LOOK_NOW if still else LOOK_PAST)[row['look']],
                               'since' if still else 'when': ago(now - row['since'])})
            else:
                continue
            row['shown'] = True
        return reactions, others

    def describe(self, now, names=None, *, rex=None, wall=None):
        """Rex's sense of the moment in words. Names are display data for recognized people;
        wall is the local wall-clock datetime."""
        names = names or {}
        with self.lock:
            no_face = self.empty_views > 0 and self.view_at > max(self.face_at, self.speech_at)
            people, uncertain = [], []
            for person, at in sorted(self.recognized.items(), key=lambda item: -item[1]):
                if not self.here(person, now):
                    continue
                seen = now - at
                if no_face:
                    uncertain.append({'person_id': person, 'name': names.get(person),
                                      'last_recognized': ago(seen)})
                    continue
                status = 'recognized just now' if seen < 3 else f'last recognized {ago(seen)}'
                people.append({'person_id': person, 'name': names.get(person), 'status': status,
                               'here_since': ago(now - self.visit_since.get(person, at))})
            unknown = not no_face and now - self.face_at <= 3 and not any(now - t <= 3 for t in self.recognized.values())
            pet_ago = self.pets.seen_ago(now)
            things = [{'thing': label, 'seen': ago(now - row['at']), 'where': row['position']}
                      for label, row in sorted(self.things.items(), key=lambda item: -item[1]['at'])
                      if now - row['at'] <= 600]
            conversation = {}
            spoke = self.last_human['at'] if self.last_human else None
            quiet = now - max(spoke if spoke is not None else float('-inf'),
                              self.last_rex['at'] if self.last_rex else float('-inf'))
            quiet = None if quiet == float('inf') else quiet
            if self.last_human:
                who = names.get(self.last_human['person_id']) or 'someone'
                conversation['last_human_words'] = f'{who} spoke {ago(now - spoke)}'
            if self.last_rex:
                line = self.last_rex
                answered = spoke is not None and spoke > line['at']
                conversation['rex_last_line'] = {'text': line['text'], 'said': ago(now - line['at']),
                    'what_became_of_it': line_meaning(line, answered, now - line['at'])}
            reactions, looks = self._looks_now(now, names)
            if reactions and self.last_rex:
                conversation['rex_last_line']['faces_at_it'] = reactions
            smile = next((f['who'] for f in reactions if f['look'] == LOOK_PAST['smile']), None)
            smiling_now = next((f['who'] for f in looks if f['look'] == LOOK_NOW['smile']), None)
            self.smile_offered = bool(smile or smiling_now) and now - self.smile_owned_at >= OWN_A_SMILE_SECONDS
            if self.smile_offered:
                conversation['own_it'] = {'who': smile or smiling_now, 'at_your_line': bool(smile)}
            conversation['quiet'] = quiet_meaning(quiet)
            recent = [at for at in self.concessions if now - at <= CONCESSION_SECONDS]
            if recent:
                conversation['concessions'] = (f'{len(recent)} of his lines in the last ten minutes opened with a '
                                               'concession or apology ("You\'re right...", "Sorry..."). No more: take '
                                               'the next point with a comeback or simply carry on.')
            if self.unanswered:
                conversation['unanswered_lines'] = (f'{self.unanswered} of his own lines in a row went unanswered: '
                                                    'they may be occupied or listening. Give them space.')
            earlier = list(self.recent_rex)[:-1] if self.last_rex else list(self.recent_rex)
            if earlier:
                conversation['his_earlier_lines'] = {
                    'lines': [{'said': ago(now - line['at']), 'text': line['text']} for line in earlier],
                    'meaning': GUIDE['right_now.conversation.his_earlier_lines']}
            picture = {'local_time': local_time(wall),
                       'people_here': people,
                       'unrecognized_face_in_view': unknown,
                       'pet': (None if pet_ago is None or pet_ago > 600 else
                               {'seen': ago(pet_ago), 'in_view': pet_ago <= PET_GAP_SECONDS}),
                       'things_seen': things,
                       'conversation': conversation,
                       'meaning': GUIDE['right_now']}
            if no_face:
                picture['audience_uncertain'] = {
                    'recent_people': uncertain,
                    'consecutive_views_without_a_face': self.empty_views,
                    'last_camera_sample': ago(now - self.view_at),
                    'heard_since_your_last_line': self.speech_at > (self.last_rex or {}).get('at', float('-inf')),
                    'meaning': 'No face detected. They may have left, turned away or been lost when you moved. '
                               'Judge from the scene, your movements and the conversation. A visit or plan alone '
                               'is no evidence anyone is still listening.'}
            if wall is not None:
                from .occasions import calendar_note
                calendar = calendar_note(wall.date())   # Owner, November 27: holidays near today.
                if calendar:
                    picture['calendar'] = calendar
            changes = self.changes_since(self.view_started or 0, now)
            if changes:
                picture['newly_in_view'] = changes
            new = self.someone_new(now)
            if new:
                picture['someone_new'] = new
            if looks:
                picture['expressions'] = {'faces': looks, 'meaning': GUIDE['right_now.expressions']}
            if rex:
                picture['rex'] = rex
            return picture
