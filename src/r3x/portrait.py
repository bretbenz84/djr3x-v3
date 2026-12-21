"""One settled camera view during a spoken introduction. No identity decisions here."""
from .contracts import Cancelled
from .face_attribution import appearance, stranger
from .faces import people_in_view
from .servo_poses import HEAD_PAIR, VISOR_UP, head_pose, head_pulses, degrees_from_pitch, pitch_from_degrees
from .speakers import cosine


def portrait(robot, camera, face, cancel, request_id):
    owner = robot.owner
    anchor = appearance(face)
    if not anchor or not stranger(face) or owner.operator or owner.holding_requested_look():
        return None
    channels = {*HEAD_PAIR, 3}
    if channels & owner.held_channels or not channels <= owner.commanded.keys():
        return None
    now = owner.clock()
    live = people_in_view(camera.latest(now))
    if (len(live) != 1 or not stranger(live[0]) or live[0]['track_id'] != face['track_id']
            or not 0 <= now-live[0]['at'] <= 1.5):
        return None
    # Keep the pan and a face near the upper edge in frame.
    y = live[0]['box'][1]
    previous = {ch:owner.commanded[ch] for ch in channels}
    pitch, tilt = head_pose(previous)
    down = min(6., max(0., (y - .08) * 58))
    pose = {**head_pulses(pitch_from_degrees(degrees_from_pitch(pitch)-down), tilt), 3:VISOR_UP}
    cancel.check()
    receipt = robot.execute_pose(pose, cancel, request_id, hold_pose=False)
    if receipt.status != 'pulses_reached':
        return None
    version = owner.version
    settled = owner.clock() + .25
    try:
        while owner.clock() < settled + 2.:
            cancel.check()
            if owner.version != version or owner.operator:
                return None
            now = owner.clock()
            if now >= settled:
                rows = people_in_view(camera.during(settled, now))
                if len(rows) > 1:
                    return None
                if rows and rows[0]['at'] >= settled:
                    row = rows[0]
                    # The dip alone can move a small face by its whole height and restart
                    # its box track. Require a sole, matching embedding across the dip.
                    if not row.get('sole_face_throughout') or not stranger(row):
                        return None
                    for sample in reversed(row.get('_samples', ())):
                        if (settled <= sample.at <= now and sample.eligible and sample.vector
                                and cosine(anchor, sample.vector) >= .6):
                            return sample
            robot.wait(.05)
        return None
    finally:
        if not cancel.event.is_set() and owner.version == version and not owner.operator:
            robot.execute_pose(previous, cancel, request_id + ':return', hold_pose=False)


def introduction_view(take, faces, call, cancel, trace):
    visible = people_in_view(faces)
    if len(visible) != 1 or call.arguments.get('face_track_id') not in (None, visible[0]['track_id']):
        return None
    face = visible[0]
    if not stranger(face) or not face.get('sole_face_throughout'):
        return None
    try:
        sample = take(face, cancel, call.call_id + ':portrait')
    except Cancelled:
        raise
    except Exception as exc:
        trace.emit('introduction_view', status='failed', error_type=type(exc).__name__)
        return None
    trace.emit('introduction_view', status='captured' if sample else 'unavailable')
    return (face['track_id'], sample) if sample else None


def closer_target(context):
    """Offer one tracked, distant stranger, never a generic nearest-person target."""
    drive = context.get('drive') or {}
    if (not drive.get('available') or drive.get('on_charger') or drive.get('heard_before_last_drive')
            or context.get('trigger') or context.get('sentry') or context.get('jeopardy')):
        return None
    faces = people_in_view(context.get('faces'))
    if len(faces) != 1 or not stranger(faces[0]) or not faces[0].get('sole_face_throughout'):
        return None
    face = faces[0]
    targets = [t for t in drive.get('targets', ()) if t.get('kind') == 'face'
               and t.get('target_id') != 'speaker' and t.get('counts_as_person', True)]
    if len(targets) != 1 or targets[0]['target_id'] != face['track_id']:
        return None
    target = targets[0]
    distance = target.get('approx_range_m') or 0
    if (target.get('person_id') or distance < 1.7 or abs(target.get('bearing_deg', 180)) > 20
            or (target.get('path') or {}).get('direct_approach') != 'clear'):
        return None
    if distance >= 2.3 or 0 < (face.get('face_width_px') or 0) < 120:
        return target
    return None
