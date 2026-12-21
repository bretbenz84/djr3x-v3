"""Replay a saved session log through the production gaze, glance and posture rules.

Open loop: the log holds what the camera and microphones reported while the head moved as
the code of that day moved it. Each decision is re-made from those reports with today's
rules; the head is not re-simulated, so a decision's effect on later frames is not modelled.
Before `head_settled` rows existed (December 12) the neck angle is unknown and taken as 0,
which only matters where a microphone bearing is compared with a face. No devices, models
or network. Nothing here attributes a speaker or learns anything.
"""
from collections import Counter
import json
import random

from .embodiment import Embodiment, Feeling
from .faces import VISIBLE_FACE_MAX_AGE
from .gaze import FaceTurns, ReplyFocus, SPOKE_SECONDS, TrackNames, aiming_faces, reply_choice
from .drive_space import image_bearing, neck_degrees
from .output import voice_motion
from .present import COMPANY_SECONDS
from .peripheral import PeripheralAttention
from .social_turn import SocialTurn

GLANCE_QUIET_SECONDS = 2.   # app.may_glance: nothing said or played this recently.


def load(path):
    rows = []
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue   # A run that was killed mid-write.
            if isinstance(row, dict) and isinstance(row.get('at'), (int, float)):
                rows.append(row)
    return rows


class Replay:
    def __init__(self, rows, seed=0):
        self.rows = rows
        self.now = rows[0]['at'] if rows else 0.
        clock = lambda: self.now
        self.turns = FaceTurns(random.Random(seed), clock)
        self.peripheral = PeripheralAttention()
        self.posture_rows = []
        self.embodiment = Embodiment(clock, lambda event, **data: self.posture_rows.append({'at': self.now, **data}))
        self.social = SocialTurn()
        self.names = TrackNames()

    def run(self):
        out = {
            'seconds': 0., 'human_turns': 0, 'replies_played': 0, 'neck_known': False,
            'reply_gaze': Counter(), 'reply_gaze_notes': Counter(),
            'group': {'seconds': 0., 'switches': 0, 'left_recent_speaker': 0, 'second_face_flickers': 0},
            'reply_focus': Counter(), 'reply_focus_seconds': [],
            'glances': Counter(), 'glance_rechecks': Counter(), 'quiet_seconds': 0.,
            'postures': Counter(), 'posture_seconds': Counter(), 'posture_endings': Counter(),
            'gestures': Counter(), 'speaking_seconds': 0., 'voice_tags': Counter(), 'phrases': 0,
            'social_turns': Counter(), 'social_turn_examples': [],
        }
        if not self.rows:
            return out
        out['seconds'] = self.rows[-1]['at'] - self.rows[0]['at']
        faces, objects, moving, moved_at, neck = [], [], set(), float('-inf'), 0.
        captures, turn_capture, speakers, human = {}, {}, {}, set()
        # Older logs predate the group flag. Use only recorded introductions and named voices.
        participants = {}
        speaker = None            # (person_id, spoke_at): what app.idle_face reads from the state owner.
        playing, played_turns, last_sound = {}, set(), float('-inf')
        asked = set()             # Turns whose reply used a question tool.
        focus, focus_done = None, True
        group_at, group_who = None, None
        pending_glance = None     # (cue, at): a glance waiting for its second look.
        quiet_at = None
        seen_speaker_face = {}    # person -> last time their recognized face was fresh
        for row in self.rows:
            self.now = now = row['at']
            event = row.get('event')
            if event == 'camera_motion':
                key = (row.get('source'), row.get('request_id'))
                if row.get('moving'):
                    moving.add(key)
                else:
                    moving.discard(key)
                moved_at = now
            elif event == 'head_settled' and row.get('neck_deg') is not None:
                neck, out['neck_known'] = float(row['neck_deg']), True
            elif event == 'voice_reflex' and row.get('neck') is not None and not out['neck_known']:
                neck = neck_degrees(row['neck'])
            elif event == 'capture':
                captures[row.get('capture_id')] = row.get('speech_ended_at') or row.get('ended_at') or now
            elif event == 'turn':
                human.add(row.get('turn_id'))
                turn_capture[row.get('turn_id')] = row.get('capture_id')
                out['human_turns'] += 1
                if row.get('trusted'):
                    last_sound = now
                    focus_done = True   # Sustained speech releases the reply focus.
            elif event == 'association_result' and row.get('operation') == 'introduce_person' and row.get('person_id'):
                participants[row['person_id']] = now
            elif event == 'speaker_evidence':
                turn_id = row.get('turn_id')
                person = row.get('speaker_id')
                if person:
                    participants[person] = now
                group = row.get('group', sum(now-at <= COMPANY_SECONDS for at in participants.values()) > 1)
                speakers[turn_id] = (person, row.get('direction'), group)
                ended = captures.get(turn_capture.get(turn_id), now)
                speaker = (person, ended) if person else None
                self.social.spoke(person, ended)
            elif event == 'tool_proposed':
                if row.get('name') in ('ask_question', 'ask_face_question'):
                    asked.add(row.get('turn_id'))
            elif event == 'gesture_delivery':
                out['gestures'][(row.get('primitive'), row.get('status'))] += 1
                version = self.embodiment.begin_gesture(row.get('turn_id'))
                if row.get('status') in ('pulses_reached', 'simulated'):
                    self.embodiment.delivered(version, row.get('turn_id'), row.get('request_id'),
                                              Feeling.for_gesture(row.get('primitive'), row.get('intensity')))
            elif event == 'speech_generated':
                out['phrases'] += 1
                quiet, cue = voice_motion(row.get('text') or '')
                if quiet:
                    out['voice_tags']['quiet'] += 1
                if cue:
                    out['voice_tags'][cue.value] += 1
            elif event == 'playback_started':
                turn_id = row.get('turn_id')
                playing.setdefault(turn_id, now)
                self.embodiment.playback(turn_id)
                if turn_id in human and turn_id not in played_turns:
                    played_turns.add(turn_id)
                    out['replies_played'] += 1
                    self._reply_gaze(out, faces, now, moved_at, bool(moving), neck, speakers.get(turn_id, (None, None, False)),
                                     seen_speaker_face)
            elif event == 'delivery':
                turn_id = row.get('turn_id')
                started = playing.pop(turn_id, None)
                if started is not None:
                    out['speaking_seconds'] += now - started
                    last_sound = now
                completed = row.get('status') == 'completed' and row.get('medium') == 'audio'
                self.embodiment.finish(turn_id, completed)
                text = row.get('completed_text') or []
                if completed and (text or row.get('completed_reaction')) and turn_id in human:
                    said = text[-1] if text and isinstance(text, list) else str(text)
                    question = turn_id in asked or said.rstrip().endswith('?')
                    person, _, group = speakers.get(turn_id, (None, None, False))
                    focus, focus_done = ReplyFocus(now, question, person, None, group=group), False
                    self.social.replied(now)
            elif event == 'camera_frame':
                raw_faces = [f for f in row.get('face_details') or [] if f.get('box')]
                faces = self.names.fill(raw_faces, now)
                for face in faces:
                    if face.get('identity') and 0 <= now - face.get('at', now) <= VISIBLE_FACE_MAX_AGE:
                        seen_speaker_face[face['identity']] = now
                fresh = [f for f in faces if 0 <= now - f.get('at', now) <= VISIBLE_FACE_MAX_AGE]
                # Reply focus: how soon the head could find its listener after a line.
                if focus and not focus_done:
                    if not focus.active(now):
                        out['reply_focus']['never_found'] += 1
                        focus_done = True
                    elif not moving and focus.aim(fresh, neck) is not None:
                        out['reply_focus']['found'] += 1
                        out['reply_focus_seconds'].append(round(now - focus.at, 2))
                        focus_done = True
                # Group gaze: who the idle head stays with, and how often it changes. Only recognized
                # people are compared: without the neck angle an unnamed face seems to move with the head.
                known = [f for f in fresh if f.get('identity')]
                if len(known) >= 2 and len(known) == len(fresh) and not playing:
                    self.turns(fresh, neck, speaker)
                    who = self.turns.current and self.turns.current['identity']
                    if group_at is not None and now - group_at < 3.:
                        out['group']['seconds'] += now - group_at
                        if who and group_who and who != group_who:
                            out['group']['switches'] += 1
                            recent = speaker and 0 <= now - speaker[1] <= SPOKE_SECONDS and speaker[0]
                            if recent and group_who == recent and any(f.get('identity') == recent for f in fresh):
                                out['group']['left_recent_speaker'] += 1
                    elif group_at is not None and now - group_at < 8.:
                        out['group']['second_face_flickers'] += 1   # The group was briefly one face or none.
                    group_at, group_who = now, who
                elif len(fresh) == 1:
                    self.turns(fresh, neck, speaker)   # Production forgets its dwell with one face in view.
                # A wheel turn toward someone he keeps talking with far off to one side.
                if out['neck_known'] and not moving:
                    # Name carry belongs to gaze alone. Wheel turns require current recognition.
                    settled = [f for f in raw_faces if 'at' in f and f['at'] > moved_at + .1
                               and 0 <= now - f['at'] <= VISIBLE_FACE_MAX_AGE]
                    turn = self.social.consider(now, settled, neck, speaking=bool(playing))
                    if turn:
                        out['social_turns'][turn.reason] += 1
                        if len(out['social_turn_examples']) < 5:
                            out['social_turn_examples'].append({'at': round(now, 1), 'degrees': turn.degrees})
                        self.social.turned(now)
            elif event == 'object_sample':
                objects = row.get('objects') or []
            if event in ('camera_frame', 'object_sample', 'camera_motion'):
                self.peripheral.observe(now, faces, () if moving else objects, neck, moved_at, bool(moving))
                quiet = (not moving and not playing and now - last_sound > max(SPOKE_SECONDS, GLANCE_QUIET_SECONDS)
                         and not (focus and not focus_done and focus.active(now)) and self.embodiment.sample() is None)
                if quiet and quiet_at is not None and now - quiet_at < 5.:
                    out['quiet_seconds'] += now - quiet_at
                quiet_at = now if quiet else None
                if quiet:
                    if pending_glance and now - pending_glance[1] >= .85:
                        cue, at = pending_glance
                        seen, _ = self.peripheral.recheck(cue, now, at - .5)
                        if seen or now - at >= (1.3 if cue.label == 'face' else 2.1):
                            out['glance_rechecks']['still_there' if seen else 'gone'] += 1
                            pending_glance = None
                    elif not pending_glance:
                        cue = self.peripheral.take(now, neck, moved_at)
                        if cue:
                            out['glances'][(cue.label, cue.reason)] += 1
                            pending_glance = (cue, now)
                elif pending_glance:
                    out['glance_rechecks']['interrupted'] += 1
                    pending_glance = None
            self.embodiment.sample()   # Lets a finished fade end at the right time.
        for item in self.posture_rows:
            if item['phase'] == 'started':
                out['postures'][item['feeling']] += 1
            elif item['phase'] == 'ended':
                out['posture_seconds'][item['feeling']] += item['seconds']
                out['posture_endings'][item['reason']] += 1
        return out

    def _reply_gaze(self, out, rows, now, moved_at, moving, neck, evidence, seen):
        person, direction, group = evidence
        faces = aiming_faces(rows, now, now if moving else moved_at)
        if faces is None:
            out['reply_gaze']['waiting_for_view'] += 1
            return
        choice = reply_choice(faces, neck, person, direction if isinstance(direction, dict) else None, group=group)
        out['reply_gaze'][choice.source] += 1
        if person and (choice.face is None or choice.face.get('identity') != person):
            if choice.face is not None:
                key = ('speaker_unseen_looked_at_another_face' if choice.face.get('identity')
                       else 'speaker_unseen_looked_at_unidentified_face')
                out['reply_gaze_notes'][key] += 1
            if now - seen.get(person, float('-inf')) <= 5.:
                out['reply_gaze_notes']['speaker_face_seen_within_5s_but_not_at_onset'] += 1
        if choice.face is not None and not person:
            out['reply_gaze_notes']['speaker_unknown_looked_at_a_face'] += 1
        if choice.face is not None:
            off = abs(image_bearing(choice.face['box'], 0.))
            out['reply_gaze_notes']['face_over_20_deg_off_centre' if off > 20 else 'face_within_20_deg'] += 1


def merge(reports):
    total = {}
    for report in reports:
        for key, value in report.items():
            if isinstance(value, Counter):
                total.setdefault(key, Counter()).update(value)
            elif isinstance(value, dict):
                bucket = total.setdefault(key, Counter())
                bucket.update(value)
            elif isinstance(value, list):
                total.setdefault(key, []).extend(value)
            elif isinstance(value, bool):
                total[key] = total.get(key, 0) + int(value)
            else:
                total[key] = total.get(key, 0) + value
    return total


def plain(value):
    """JSON-ready: tuple keys become 'a/b'."""
    if isinstance(value, dict):
        return {('/'.join(str(part) for part in key) if isinstance(key, tuple) else str(key)): plain(item)
                for key, item in value.items()}
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, list):
        return [plain(item) for item in value]
    return value
