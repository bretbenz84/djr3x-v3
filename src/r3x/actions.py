"""Session-only conversational action continuity; no autonomous task execution."""
from .field_guide import GUIDE
from collections import deque
from copy import deepcopy


RECENT_ACTS = 4              # Acts shown in the picture of the present.
RECENT_ACTS_SECONDS = 600.   # Older ones are not "what I just did".
DONE = {'completed', 'pulses_reached', 'observed', 'simulated', 'performed'}
# Why a move did not happen or stopped short, in words, by how its receipt's reason begins. Run 7813a081
# (November 28): asked "Why not?" after a refused dance, his record said only "it didn't happen" and he answered
# "The controller rejected the whole-body routine". A reason not listed here is left out, never shown as a code.
WHY_NOT = (
    (('ServoBusy', 'HandBusy'), 'you were in the middle of another move'),
    (('ServoUnavailableOrParked',), 'your head and arms were not ready to move'),
    (('ServoArrivalTimeout',), 'the move got stuck partway'),
    (('ThrottleExtensionBlocked', 'ArmKeptClearOfObstacle'), 'something was too close for that arm'),
    (('AlreadyHoldingSomething',), 'your hand was already holding something'),
    (('HandNotOut',), 'your hand was not out'),
    (('NotHoldingAnything',), 'you were not holding anything'),
    (('ArmParkFailed',), 'an arm could not tuck in for the trip'),
    (('turn_stalled',), 'your wheels stalled'),
    (('path_blocked', 'turn_path_blocked', 'blocked_on_the_way', 'still_blocked', 'front stand-off',
      'front_clearance'), 'something was in the way'),
    (('no_person_found', 'person not found', 'not_seen', 'not_in_view'),
     'you could not find who or what you were heading for'),
)


def how_it_went(row: dict) -> str:
    """An act's outcome from its own receipts, in words; never a reason code."""
    executor = row.get('motion') or row.get('executor') or {}
    status = executor.get('status') or executor.get('outcome')
    if status in DONE:
        return 'done'
    reason = str(executor.get('reason') or '')
    why = next((words for starts, words in WHY_NOT if reason.startswith(starts)), None)
    because = f': {why}' if why else ''
    if status == 'partial':
        # Review, November 28: a trip blocked after half a metre read "it didn't happen" (10 of 68 baseline trips).
        return 'got part of the way, then stopped' + because
    if row.get('disposition') == 'abandoned' or status == 'cancelled':
        return 'stopped before it finished'
    return "it didn't happen" + because


def target_words(step: dict) -> str:
    """Where a drive step was aimed, in words: its description, else what kind of target it was. Never an
    internal label (review, November 28: "rolled over to face-7f3a91")."""
    described, target = (step.get('description') or '').strip(), str(step.get('target') or '')
    if described:
        return described
    if target.startswith('face') or target == 'nearest_person':
        return 'the person there'
    if target == 'speaker':
        return 'the voice'
    if target.startswith('radar'):
        return 'someone out of view'
    if target == 'sought':
        return 'what you were looking for'
    return 'something there' if target else ''


def act_words(name: str, args: dict) -> str | None:
    """What an act was, in plain words, from its tool call."""
    if name == 'drive_base':
        parts = []
        for step in args.get('steps') or ():
            action, target = step.get('action'), target_words(step)
            parts.append({'turn': f"turned {step.get('direction') or ''} {round(step.get('degrees') or 0)} degrees",
                          'move': f"rolled {step.get('direction') or ''} {step.get('meters') or 0:g} m",
                          'face': f'turned to face {target or "someone"}',
                          'approach': f'rolled over to {target or "someone"}',
                          'find_person': 'turned looking for someone', 'seek': f'went looking for {target or "something"}',
                          'go_to': f"went to {(step.get('description') or '').strip() or 'another room'}",
                          'look_around': 'turned to look around the room'}.get(action, str(action)).replace('  ', ' '))
        before = [p.replace('_', ' ') for p in args.get('poses_before') or ()]
        after = [p.replace('_', ' ') for p in args.get('poses_after') or ()]
        parts = [*(['moved: ' + ', '.join(before)] if before else []), *parts, *(['moved: ' + ', '.join(after)] if after else [])]
        return ', then '.join(parts) or None
    if name == 'set_robot_pose':
        poses = [p.replace('_', ' ') for p in args.get('poses') or () if isinstance(p, str)]
        return ('moved: ' + ', then '.join(poses)) if poses else None
    if name == 'shift_attention':
        target = args.get('target')
        return (f'looked {target}' if target in {'left', 'right', 'up', 'down'} else 'looked back at the people'
                if target == 'people' else 'looked straight ahead' if target == 'forward' else 'looked away')
    if name == 'set_robot_joints':
        return 'moved some joints'
    if name == 'inspect_view':
        return 'took a close look' + ('' if args.get('direction') in {None, 'current'} else f" {args['direction']}")
    return None


class Actions:
    def __init__(self) -> None:
        self.active: dict | None = None
        self.recent: deque[dict] = deque(maxlen=8)
        # His moves, kept apart from the lines he said with a nod. Run 7813a081 (November 28): five such lines
        # in three and a half minutes pushed a dance he had been asked for out of the eight rows above.
        self.moves: deque[dict] = deque(maxlen=8)
        # Turns and backing up can displace a sighting long before anyone asks about it.
        self.sightings: deque[dict] = deque(maxlen=8)

    def begin(self, request_id: str, kind: str, purpose: str, source_turn_id: str, audience: str, now: float, *,
              did: str | None = None, why: str | None = None, own: bool = False, asked: str | None = None,
              general: bool = False, person: str | None = None) -> None:
        """did/why/own/asked (owner, November 28): what Rex did in words, his reason, whether it was his own
        idea, and the person's words it answered. person: whose private memory this turn could use (the private
        audience, as for his goals), None when nobody's; general: an impersonal beat of his own with the planner's
        own reason, which any audience may hear."""
        if self.active is not None:raise ValueError('ActionAlreadyActive')
        self.active = {'request_id':request_id,'kind':kind,'purpose':purpose,
                       'source_turn_id':source_turn_id,'audience':audience,'started_at':now,
                       'stage':'executing','executor':None,'resume_policy':'never_automatic',
                       'did':did,'why':why,'own':own,'asked':asked,'general':general,'person':person}

    def observed(self, result: dict) -> None:
        if self.active is None:return
        keys=('images_acquired','status','outcome','stage','reason','medium','motion_status','motion_completed_at','settled_at','captured_at','frame_id','changed_channels')
        self.active['executor']={key:result[key] for key in keys if key in result}
        self.active['stage']='responding'

    def finish(self, delivery, now: float) -> dict | None:
        if self.active is None:return None
        row=self.active;self.active=None
        row.update(stage='finished',ended_at=now,turn_status=delivery.status,
                   speech={'status':delivery.status,'medium':delivery.medium,'heard_text':' '.join(delivery.completed_text)},
                   gestures=deepcopy(delivery.gestures))
        row['disposition']='abandoned' if delivery.status in {'interrupted','failed'} else 'finished'
        if row['executor'] is None and delivery.gestures:
            row['executor']=deepcopy(next((g for g in delivery.gestures if g['request_id']==row['request_id']),None))
        self.recent.append(row)
        if row.get('did') and row['kind'] != 'respond_with_gesture':
            self.moves.append(row)
        return deepcopy(row)

    def note_own_move(self, did: str, why: str, now: float, status: str, reason: str | None = None) -> None:
        """A move of his own made outside any turn (the body turning to face a conversation), so he can
        say what he did and why. Impersonal: it holds nothing from anyone's private memory."""
        self.moves.append({'did': did, 'why': why, 'own': True, 'general': True, 'person': None, 'ended_at': now,
                           'kind': 'own_move', 'executor': {'status': status, 'reason': reason}})

    def drive_observed(self, receipt: dict) -> None:
        self.motion_observed({'status': receipt['status'], 'stage': 'complete', 'reason': receipt['reason'],
                              'medium': receipt['medium'], 'motion_status': receipt['status']})
        if not self.active or self.active['kind'] != 'drive_base' or receipt.get('finished_at') is None:
            return
        # A stop can cancel the approach after a successful search. Only the completed
        # search attests to seeing anything. A target or an odometry result cannot.
        for step in receipt['steps']:
            if (step.get('action'), step.get('status'), step.get('reason')) != ('seek', 'completed', 'found'):
                continue
            note = (step.get('note') or '').strip()
            if note:
                self.sightings.append({'at': receipt['finished_at'], 'source_turn_id': self.active['source_turn_id'],
                                       'person': self.active.get('person'), 'note': note[:160]})

    def earlier_sights(self, person: str | None, now: float) -> tuple[list[dict], bool]:
        """Camera notes for this reply and whether any need the private audience guard."""
        from .present import ago
        rows = [row for row in self.sightings if row['person'] in (None, person)
                and 0 <= now - row['at'] <= RECENT_ACTS_SECONDS][-4:]
        return ([{'when': ago(now - row['at']), 'saw': row['note']} for row in rows],
                any(row['person'] is not None for row in rows))

    def motion_observed(self, result: dict) -> None:
        self.observed(result)
        if self.active is not None:
            # An optional inspection must not overwrite the movement's own receipt.
            self.active['motion'] = deepcopy(self.active['executor'])

    def context(self, audience: str) -> dict:
        return {'active':deepcopy(self.active) if self.active and self.active['audience']==audience else None,
                'recent':deepcopy([r for r in self.recent if r['audience']==audience]),
                'meaning':GUIDE['action_continuity']}

    def recent_acts(self, person: str | None, now: float, limit: int = RECENT_ACTS) -> list[dict]:
        """What Rex did lately with his wheels, head and arms, why, and how it went, in words for the picture of
        the present (owner, November 28). A spoken gesture with a line is the line's feeling, not an act.

        person is the private audience of this request. Review, November 28: acts were filed under the faces
        the camera saw that instant (recognized or a track number), and in ten days of logs that matched between
        a move and the very next reply 54 of 107 times, so half his moves were already gone one turn later. An act
        made while somebody's private memory was in play is shown only with that person, as his goals are; one
        made with nobody's (or an impersonal beat with the planner's reason) holds nothing private."""
        from .present import ago
        rows = [r for r in self.moves if now - r['ended_at'] <= RECENT_ACTS_SECONDS
                and (r.get('general') or r.get('person') is None or r.get('person') == person)]
        acts = []
        for row in rows[-limit:]:
            act = {'did': row['did'], 'when': ago(now - row['ended_at']),
                   'whose_idea': 'yours' if row['own'] else 'in reply to what someone said',
                   'how_it_went': how_it_went(row)}
            if row.get('why'):
                act['why'] = row['why']
            elif row['own']:
                # Probe, November 28: left out, the model gave his goal as the reason (2 of 2). Said outright.
                act['why'] = 'none in particular'
            if row.get('asked') and not row['own']:
                act['their_words'] = row['asked']
            acts.append(act)
        return acts

    def clear(self) -> None:
        self.active=None;self.recent.clear();self.moves.clear();self.sightings.clear()
