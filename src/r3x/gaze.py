"""Where the head points while Rex replies: the addressee, not a separate authority.

Both the early voice turn and talking motion use visual targets for aim only.
A microphone bearing can select a visible face or aim away from a bystander
in a group. Without a clear target, hold the current gaze.
"""
from dataclasses import dataclass

from .drive_space import image_bearing, neck_pulse
from .faces import VISIBLE_FACE_MAX_AGE

MAX_GAZE_DEG = 40.
FACE_Y = .40
Y_DEAD = .08
VERTICAL_HALF_FOV = 29.


def framing_pitch(pitch, y):
    """Correct half the vertical error, with a stronger response to standing up or sitting down."""
    from .servo_poses import degrees_from_pitch, pitch_from_degrees
    error = y - FACE_Y
    if abs(error) <= Y_DEAD:
        return pitch
    gain = .8 if abs(error) >= .2 else .5
    return pitch_from_degrees(degrees_from_pitch(pitch) - gain * error * 2 * VERTICAL_HALF_FOV)


@dataclass(frozen=True)
class SpeakerAim:
    neck: int
    pitch: float


def aiming_faces(rows, now, moved_at):
    """Empty view permits audio. A delayed or pre-turn face frame calls for a pause."""
    boxes = [f for f in rows if f.get('box')]
    ready = [f for f in boxes if moved_at + .1 < f['at'] <= now and now - f['at'] <= VISIBLE_FACE_MAX_AGE]
    return None if boxes and not ready else ready


def voice_face_index(boxes, neck_deg, bearing):
    """Choose a visual target for a voice. Never infer a speaker's identity."""
    if len(boxes) == 1:
        return 0
    errors = sorted((abs(image_bearing(box, neck_deg) - bearing), i)
                    for i, box in enumerate(boxes))
    # In a group, a distant or nearly tied beam cannot justify switching people.
    if len(errors) >= 2 and errors[0][0] <= 25. and errors[1][0] - errors[0][0] >= 10.:
        return errors[0][1]
    return None


CARRY_SECONDS = 10.   # A face keeps its name on the same camera track this long after the last match.


class TrackNames:
    """Recognition flickers on a face that has not moved: named in one frame, unresolved in the
    next (135 of 2,840 replayed replies had lost the speaker's name at the moment Rex answered).
    For aiming only, a face keeps the name last matched on its own camera track for a few seconds,
    unless another face in view has that name now. Never written anywhere and never evidence."""

    def __init__(self):
        self._names = {}   # track_id -> (identity, at)

    def fill(self, faces, now):
        named = {f['identity'] for f in faces if f.get('identity')}
        for face in faces:
            if face.get('identity') and face.get('track_id'):
                self._names[face['track_id']] = (face['identity'], now)
        self._names = {track: row for track, row in self._names.items() if now - row[1] <= CARRY_SECONDS}
        out = []
        for face in faces:
            carried = None if face.get('identity') else self._names.get(face.get('track_id'))
            if carried and carried[0] not in named:
                named.add(carried[0])
                face = {**face, 'identity': carried[0], 'identity_carried': True}
            out.append(face)
        return out


@dataclass(frozen=True)
class ReplyChoice:
    """Where a reply looks and why. `source` is for the trace and replay, never for attribution."""
    neck: int | None
    face: dict | None
    source: str


def reply_choice(faces, neck_deg, speaker_id=None, speaker_direction=None, *, group=False) -> ReplyChoice:
    """The neck pulse and the face it came from, or the current bearing held, with the reason."""
    face = next((f for f in faces if speaker_id and f.get('identity') == speaker_id), None)
    source = ('speaker_track' if face.get('identity_carried') else 'speaker_face') if face is not None else None
    bearing = (speaker_direction.get('bearing_deg') if speaker_direction
               and speaker_direction.get('status') == 'observed' else None)
    if bearing is not None:
        bearing = float(bearing)
    if face is None and faces and (group or speaker_id):
        # Do not follow a known bystander when the talker is off camera.
        if speaker_id:
            faces = [f for f in faces if not f.get('identity')]
        if group and (bearing is None or abs(bearing) > 90):
            return ReplyChoice(neck_pulse(neck_deg), None, 'held_group')
        if len(faces) == 1 and bearing is not None and abs(bearing) <= 90 and (
                abs(image_bearing(faces[0]['box'], neck_deg) - bearing) > 25):
            faces = []
    if face is None and faces:
        if len(faces) > 1 and speaker_direction and speaker_direction.get('status') == 'ambiguous':
            return ReplyChoice(neck_pulse(neck_deg), None, 'held_ambiguous_voice')
        if bearing is None:
            face = max(faces, key=lambda f: f['box'][2]*f['box'][3])
            source = 'only_face' if len(faces) == 1 else 'largest_face'
        else:
            index = voice_face_index([f['box'] for f in faces], neck_deg, bearing)
            if index is None:
                return ReplyChoice(neck_pulse(neck_deg), None, 'held_unclear_voice')
            face = faces[index]
            source = 'only_face' if len(faces) == 1 else 'voice_picked_face'
    if face is not None:
        bearing = image_bearing(face['box'], neck_deg)
    if bearing is None:
        return ReplyChoice(None, None, 'nothing')
    return ReplyChoice(neck_pulse(max(-MAX_GAZE_DEG, min(MAX_GAZE_DEG, bearing))), face, source or 'voice_bearing')


def reply_target(faces, neck_deg, speaker_id=None, speaker_direction=None):
    """Return the neck pulse and the same face for pitch, or hold the current bearing."""
    choice = reply_choice(faces, neck_deg, speaker_id, speaker_direction)
    return choice.neck, choice.face


def addressee_neck(faces, neck_deg, speaker_id=None, speaker_direction=None):
    return reply_target(faces, neck_deg, speaker_id, speaker_direction)[0]


def face_aim(faces, neck_deg):
    """Where the idle gaze finds the nearest (largest) face: the neck pulse centring it,
    how far down the frame it sits (0 top, 1 bottom) and when it was seen."""
    if not faces:
        return None
    face = max(faces, key=lambda f: f['box'][2]*f['box'][3])
    return aim_at(face, neck_deg)


def aim_at(face, neck_deg):
    return {'neck': addressee_neck([face], neck_deg), 'y': face['box'][1] + face['box'][3]/2, 'at': face['at']}


@dataclass(frozen=True)
class ReplyFocus:
    """Short visual handoff after playback. Never evidence of who answers."""
    at: float
    question: bool
    person: str | None
    track: str | None
    group: bool = False

    def active(self, now):
        return 0 <= now - self.at < (8. if self.question else 2.5)

    def aim(self, faces, neck_deg):
        # An explicit target going missing cannot promote a bystander. Without
        # a target, follow a single visible face only while the view is unambiguous.
        if self.track:
            faces = [f for f in faces if f.get('track_id') == self.track]
        elif self.person:
            faces = [f for f in faces if f.get('identity') == self.person]
        elif self.group:
            return None  # Keep the reply aim. A listener can be the only face in view.
        return aim_at(faces[0], neck_deg) if len(faces) == 1 else None


# Owner, October 17 (three on the couch): "turn to each person periodically, and look away too";
# Jeremy asked "Why are you looking at him?" and "Are you obsessed with me?" while the head held
# the largest face. With two or more people in view the gaze stays with one for a while, then
# moves to whoever it looked at least recently, and goes to someone who just spoke. Looking away
# is the idle motion's own glance.
DWELL_SECONDS = (4., 9.)     # How long the gaze stays with one person among several.
SPOKE_SECONDS = 6.           # Someone identified as speaking this recently draws the gaze.
SAME_PERSON_DEG = 12.        # Two faces this close in bearing are one person (track ids churn).


class FaceTurns:
    """Which face the idle gaze follows. Aims the head only: it attributes no speaker, and a
    recognized identity is used only to keep looking at the same person."""

    def __init__(self, rng, clock):
        self.rng, self.clock = rng, clock
        self.current = None      # {'bearing', 'identity', 'until'}
        self.visited = []        # [(bearing, identity, at)] of people looked at, newest last.

    def _key(self, face, neck_deg):
        return image_bearing(face['box'], neck_deg), face.get('identity')

    def _same(self, bearing, identity, other_bearing, other_identity):
        if identity and other_identity:
            return identity == other_identity
        return abs(bearing - other_bearing) <= SAME_PERSON_DEG

    def __call__(self, faces, neck_deg, speaker=None, *, player=None):
        """faces: fresh boxes; speaker: (person_id, spoke_at) of the latest identified speaker."""
        if not faces:
            return None
        now = self.clock()
        keyed = [(face, *self._key(face, neck_deg)) for face in faces]
        recent = speaker[0] if speaker and 0 <= now - speaker[1] <= SPOKE_SECONDS else None
        # A game can prefer a player for a whole turn. Only actual speech defers glances.
        focus = player or recent
        if focus:
            talker = next((row for row in keyed if row[2] == focus), None)
            if talker is not None:
                # A dwell expiring mid-answer must not turn the head away. Keep the
                # original dwell clock so the others still get a turn afterwards.
                if self.current and self.current['identity'] == talker[2]:
                    self.current['bearing'] = talker[1]
                    aim = aim_at(talker[0], neck_deg)
                else:
                    aim = self._look(talker, now, neck_deg)
                return {**aim, 'engaged': True} if focus == recent else aim
            if recent and all(f.get('identity') for f in faces):
                return None
        if len(faces) == 1:
            self.current = None
            return aim_at(faces[0], neck_deg)
        if self.current is not None:
            here = [row for row in keyed if self._same(row[1], row[2], self.current['bearing'], self.current['identity'])]
            if here and now < self.current['until']:
                face, bearing, identity = min(here, key=lambda row: abs(row[1] - self.current['bearing']))
                self.current['bearing'] = bearing
                return aim_at(face, neck_deg)
        others = [row for row in keyed if not (self.current and self._same(
            row[1], row[2], self.current['bearing'], self.current['identity']))] or keyed
        def last_seen(row):
            return max((at for b, i, at in self.visited if self._same(row[1], row[2], b, i)), default=float('-inf'))
        return self._look(min(others, key=lambda row: (last_seen(row), self.rng.random())), now, neck_deg)

    def _look(self, row, now, neck_deg):
        face, bearing, identity = row
        self.current = {'bearing': bearing, 'identity': identity, 'until': now + self.rng.uniform(*DWELL_SECONDS)}
        self.visited = [v for v in self.visited if not self._same(bearing, identity, v[0], v[1])][-7:]
        self.visited.append((bearing, identity, now))
        return aim_at(face, neck_deg)
