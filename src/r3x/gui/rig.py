"""Read-only servo-to-rig mapping for the 3D avatar (V2 gui/avatar_rig.py, adapted).

Coordinates keep the source assembly's Z-up metres. Input is the servo owner's last
commanded pulses (controller output, not joint feedback); nothing here sends commands.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path


from ..drive_space import neck_degrees
from ..servo_poses import (DRIVE_HEAD, HEAD_PAIR, LIMITS, NECK_CENTER, UNPOWERED_REST, VISOR_DOWN, VISOR_OPEN,
                           AWAKE_ARMS, REST, POKER_UP, SHOULDER_45,
                           POKER_ELBOW_45, POKER_WRIST_LEVEL, POKER_WRIST_STRAIGHT, degrees_from_pitch, head_pose)

ASSET_DIR = Path(__file__).resolve().parent / 'assets' / 'rex'
SPEC = json.loads((ASSET_DIR / 'rig.json').read_text())

# Rig joint -> V3 channel whose pulse range spans the rig limits (V2 SERVO_CHANNELS order).
CHANNELS = {'headlift': 1, 'elbow': 4, 'hand': 5, 'pokerarm': 6, 'heroarm': 7}
VISOR_OPEN_DEG = SPEC['limits']['visor'][0] * (1 - (6560 - 4544) / (6976 - 4544))
SIDE_TILT_DEG = 12.   # Display estimate for a full V3 side tilt; unmeasured on the robot.
# The rig head's forward direction (perpendicular to its pitch axis, level).
HEAD_FORWARD = (SPEC['head_axis'][1], -SPEC['head_axis'][0], 0.)
# The exported eye grilles are already vertical. Their normal points about
# 38 degrees from -Y. Align that neutral direction with the portrait camera.
PORTRAIT_YAW = 22.
NEUTRAL_YAW = PORTRAIT_YAW - math.degrees(math.atan2(HEAD_FORWARD[0], -HEAD_FORWARD[1]))
# Powered-off pose before the first readback (visor down, head parked).
BOOT_PULSES = dict(UNPOWERED_REST)
# Shown when no servo controller is attached (dev Mac): awake, level, visor open.
AWAKE_PULSES = {**BOOT_PULSES, 0: NECK_CENTER, **dict(DRIVE_HEAD), 3: VISOR_OPEN, **dict(AWAKE_ARMS),
                **dict(REST), **dict(POKER_UP)}

# Display angles relative to the exported assembly, in pulse order. Servo limits
# and reference poses are the owner's. Angular travel between them is estimated.
# At REST the throttle upper link points 45 degrees forward, the short wrist link angled forward.
# The exported poker link is 38 degrees above horizontal with a level hand.
POKER_MOUNT_DEG = 62.  # Reworked rear mount, relative to the original side bracket.


def _travel(channel, low, high, *anchors):
    minimum, maximum = LIMITS[channel]
    return channel, ((minimum, low), *anchors, (maximum, high))


ARM_CURVES = {
    # Mechanical reference angles stay fixed when the software clips travel.
    'throttle_shoulder': (8, ((4280, -60), (SHOULDER_45, -45), (7400, 0), (7840, 8))),
    'throttle_elbow': _travel(9, 124, -28, (5589, 49), (dict(REST)[9], 25)),
    'throttle_forearm': _travel(10, 6, 86, (dict(REST)[10], 23), (9511, 79)),
    'poker_elbow': _travel(12, 52, -38, (POKER_ELBOW_45, 7)),
    'poker_forearm': _travel(13, -65, 130, (POKER_WRIST_LEVEL, -7), (POKER_WRIST_STRAIGHT, 38)),
    'throttle_wrist': _travel(14, -90, 50, (BOOT_PULSES[14], 0)),
    'throttle_fingers': _travel(15, -8, 20, (BOOT_PULSES[15], 0)),
    'poker_wrist': _travel(16, -90, 90, (BOOT_PULSES[16], 0)),
    'hero_fingers': _travel(17, -13, 23, (BOOT_PULSES[17], 0)),
}


def _fraction(value, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return .5
    if not math.isfinite(value) or high == low:
        return .5
    return max(0., min(1., (value - low) / (high - low)))


def rig_values(pulses) -> dict[str, float]:
    """Rig degrees (lift in metres) for commanded pulses; missing channels use the boot pose."""
    pulses = {**BOOT_PULSES, **{ch: v for ch, v in dict(pulses or {}).items() if ch in LIMITS
                                and isinstance(v, (int, float)) and math.isfinite(v)}}
    values = {}
    for name, channel in CHANNELS.items():
        lo, hi = SPEC['limits'][name]
        values[name] = lo + (hi - lo) * _fraction(pulses[channel], *LIMITS[channel])
    for name, (channel, curve) in ARM_CURVES.items():
        pulse = min(pulses[channel], curve[-1][0])
        for (lo, start), (hi, end) in zip(curve, curve[1:]):
            if pulse <= hi:
                values[name] = start + (end - start) * _fraction(pulse, lo, hi)
                break
    # 27 (closed) .. 0 (open). V3's visor runs inverted; its open neutral shows at V2's open
    # neutral angle (6560 of 4544..6976), the surprise limit fully open.
    closed, opened = SPEC['limits']['visor']
    if pulses[3] >= VISOR_OPEN:
        values['visor'] = VISOR_OPEN_DEG + (closed - VISOR_OPEN_DEG) * _fraction(pulses[3], VISOR_OPEN, VISOR_DOWN)
    else:
        values['visor'] = opened + (VISOR_OPEN_DEG - opened) * _fraction(pulses[3], LIMITS[3][0], VISOR_OPEN)
    pitch, tilt = _head(*(int(pulses[ch]) for ch in HEAD_PAIR))
    values['neck'] = neck_degrees(max(LIMITS[0][0], min(LIMITS[0][1], pulses[0])))
    values['headtilt'] = degrees_from_pitch(pitch)
    values['headside'] = SIDE_TILT_DEG * tilt
    values['headlift'] -= SPEC['lift_reference'] * (SPEC['limits']['headlift'][1] - SPEC['limits']['headlift'][0])
    return values


@lru_cache(maxsize=256)
def _head(left, right):
    """head_pose searches 201 pitches; the avatar asks 30 times a second for few distinct pairs."""
    try:
        return head_pose({HEAD_PAIR[0]: left, HEAD_PAIR[1]: right})
    except (TypeError, ValueError):
        return 0., 0.


def smooth(current: dict, target: dict, fraction: float) -> dict:
    """Ease displayed rig values toward their targets (V2 GUI_AVATAR_SMOOTHING .25 per frame)."""
    return {k: current.get(k, v) + (v - current.get(k, v)) * fraction for k, v in target.items()}


def translation(p):
    import numpy as np
    m = np.eye(4)
    m[:3, 3] = p
    return m


def rotation(axis, degrees):
    import numpy as np
    a = np.asarray(axis, dtype=float)
    a /= np.linalg.norm(a)
    x, y, z = a
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    m = np.eye(4)
    m[:3, :3] = c * np.eye(3) + (1-c) * np.outer(a, a) + s*k
    return m


def around(p, axis, angle):
    import numpy as np
    return translation(p) @ rotation(axis, angle) @ translation(-np.asarray(p))


def point(m, p):
    import numpy as np
    return (m @ np.r_[p, 1])[:3]


def align(a, b):
    import numpy as np
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    axis = np.cross(a, b)
    dot = float(np.clip(a @ b, -1, 1))
    if np.linalg.norm(axis) < 1e-9:
        if dot > 0:
            return np.eye(4)
        axis = np.cross(a, [1, 0, 0] if abs(a[0]) < .9 else [0, 1, 0])
    return rotation(axis, math.degrees(math.acos(dot)))


def pose_matrices(v, spec=SPEC):
    """Group transforms for rig values (rig_values output)."""
    import numpy as np
    v = {k: (x if math.isfinite(x) else 0.) for k, x in v.items()}
    m = {'fixed': np.eye(4)}
    m['poker'] = rotation([0, 0, 1], POKER_MOUNT_DEG + v['pokerarm'])
    m['hero'] = rotation([0, 0, 1], v['heroarm'])
    m['elbow'] = m['hero'] @ around(spec['elbow_pivot'], spec['elbow_axis'], v['elbow'])
    m['wrist'] = m['elbow'] @ around(spec['wrist_pivot'], spec['wrist_axis'], v['hand'])
    # The parallel pair closes against the opposing single finger.
    hinge = (-.179, .984, 0)
    m['hero_pair'] = m['wrist'] @ around((.389, .073, .768), hinge, -v['hero_fingers'])
    m['hero_thumb'] = m['wrist'] @ around((.403, .074, .758), hinge, v['hero_fingers'])

    x = (1, 0, 0)
    m['throttle_upper'] = around((-.211, -.007, .503), x, v['throttle_shoulder'])
    m['throttle_lower'] = m['throttle_upper'] @ around((-.211, -.008, .296), x, v['throttle_elbow'])
    m['throttle_bend'] = m['throttle_lower'] @ around((-.205, -.187, .376), x, v['throttle_forearm'])
    m['throttle_cuff'] = m['throttle_bend'] @ around((-.205, -.224, .436), (.01, -.48, .88), v['throttle_wrist'])
    m['throttle_front'] = m['throttle_cuff'] @ around((-.204, -.261, .472), x, v['throttle_fingers'])
    m['throttle_back'] = m['throttle_cuff'] @ around((-.204, -.236, .486), x, -v['throttle_fingers'])

    axis = (-.02, -1, 0)
    m['poker_upper'] = m['poker'] @ around((.187, -.004, .412), axis, v['poker_elbow'])
    m['poker_bend'] = m['poker_upper'] @ around((.325, -.007, .520), axis, v['poker_forearm'])
    m['poker_cuff'] = m['poker_bend'] @ around((.406, -.008, .520), (1, -.02, 0), v['poker_wrist'])
    # Telescoping strut between the swing bracket and the moving wrist.
    base, tip = np.array([.228, -.005, .406]), np.array([.366, -.008, .520])
    target = point(np.linalg.inv(m['poker']) @ m['poker_bend'], tip)
    direction = m['poker'] @ align(tip-base, target-base)
    m['poker_rod'] = translation(point(m['poker'], base)) @ direction @ translation(-base)
    m['poker_ram'] = translation(point(m['poker_bend'], tip)) @ direction @ translation(-tip)
    m['poker_wire'] = np.eye(4)
    m['neck'] = translation([0, 0, v['headlift']]) @ rotation([0, 0, 1], NEUTRAL_YAW + v['neck'])
    m['head'] = (m['neck'] @ around(spec['head_pivot'], HEAD_FORWARD, v.get('headside', 0.))
                 @ around(spec['head_pivot'], spec['head_axis'], -v['headtilt']))
    m['visor'] = m['head'] @ around(spec['visor_pivot'], spec['visor_axis'], v['visor'])
    lower, upper = np.array(spec['piston_lower']), np.array(spec['piston_upper'])
    a, b = point(m['hero'], lower), point(m['elbow'], upper)
    r = m['hero'] @ align(upper-lower, point(np.linalg.inv(m['hero']), b)-lower)
    m['piston_body'] = translation(b) @ r @ translation(-upper)
    m['piston_rod'] = translation(a) @ r @ translation(-lower)
    return m


def spring_points(matrices, spec=SPEC, count=181):
    import numpy as np
    a = np.array(spec['spring_bottom'])
    b = point(matrices['head'], spec['spring_top'])
    t = np.linspace(0, 1, count)
    p = a[None, :] + t[:, None] * (b-a)[None, :]
    p[:, 0] += .045 * np.cos(t * 5 * math.pi)
    p[:, 1] += .045 * np.sin(t * 5 * math.pi)
    return p

def poker_wire_points(matrices):
    """Flexible lead from the swing bracket to the wrist."""
    import numpy as np
    start = point(matrices['poker'], (.207, -.021, .473))
    end = point(matrices['poker_bend'], (.367, -.009, .530))
    t = np.linspace(0, 1, 12)[:, None]
    return start + t * (end-start) + 4*t*(1-t)*np.array([0, -.014, .022])
