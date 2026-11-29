"""Session-only conversational action continuity; no autonomous task execution."""
from .field_guide import GUIDE
from collections import deque
from copy import deepcopy


RECENT_ACTS = 4              # Acts shown in the picture of the present.
RECENT_ACTS_SECONDS = 600.   # Older ones are not "what I just did".
DONE = {'completed', 'pulses_reached', 'observed', 'simulated', 'performed'}


def how_it_went(row: dict) -> str:
    """An act's outcome from its own receipts, in words; never a reason code."""
    executor = row.get('motion') or row.get('executor') or {}
    status = executor.get('status') or executor.get('outcome')
    if status in DONE:
        return 'done'
    if row.get('disposition') == 'abandoned' or status == 'cancelled':
        return 'stopped before it finished'
    return "it didn't happen"


def act_words(name: str, args: dict) -> str | None:
    """What an act was, in plain words, from its tool call."""
    if name == 'drive_base':
        parts = []
        for step in args.get('steps') or ():
            action, target = step.get('action'), (step.get('description') or step.get('target') or '').replace('_', ' ')
            parts.append({'turn': f"turned {step.get('direction') or ''} {round(step.get('degrees') or 0)} degrees",
                          'move': f"rolled {step.get('direction') or ''} {step.get('meters') or 0:g} m",
                          'face': f'turned to face {target or "someone"}',
                          'approach': f'rolled over to {target or "someone"}',
                          'find_person': 'turned looking for someone', 'seek': f'went looking for {target or "something"}',
                          'go_to': f'went to {target or "another spot"}',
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

    def begin(self, request_id: str, kind: str, purpose: str, source_turn_id: str, audience: str, now: float, *,
              did: str | None = None, why: str | None = None, own: bool = False, asked: str | None = None,
              general: bool = False) -> None:
        """did/why/own/asked (owner, November 28): what Rex did in words, his reason, whether it was his own
        idea, and the person's words it answered. general: an impersonal beat of his own, whose reason any
        audience may hear; everything else stays with the audience it happened in."""
        if self.active is not None:raise ValueError('ActionAlreadyActive')
        self.active = {'request_id':request_id,'kind':kind,'purpose':purpose,
                       'source_turn_id':source_turn_id,'audience':audience,'started_at':now,
                       'stage':'executing','executor':None,'resume_policy':'never_automatic',
                       'did':did,'why':why,'own':own,'asked':asked,'general':general}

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
        return deepcopy(row)

    def motion_observed(self, result: dict) -> None:
        self.observed(result)
        if self.active is not None:
            # An optional inspection must not overwrite the movement's own receipt.
            self.active['motion'] = deepcopy(self.active['executor'])

    def context(self, audience: str) -> dict:
        return {'active':deepcopy(self.active) if self.active and self.active['audience']==audience else None,
                'recent':deepcopy([r for r in self.recent if r['audience']==audience]),
                'meaning':GUIDE['action_continuity']}

    def recent_acts(self, audience: str, now: float, limit: int = RECENT_ACTS) -> list[dict]:
        """What Rex did lately with his wheels, head and arms, why, and how it went, in words for the picture of
        the present (owner, November 28). A spoken gesture with a line is the line's feeling, not an act."""
        from .present import ago
        rows = [r for r in self.recent if r.get('did') and r['kind'] != 'respond_with_gesture'
                and now - r['ended_at'] <= RECENT_ACTS_SECONDS and (r['audience'] == audience or r.get('general'))]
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
        self.active=None;self.recent.clear()
