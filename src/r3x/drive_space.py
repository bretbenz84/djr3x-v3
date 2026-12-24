"""Deterministic base geometry: clearance, swing, bearings and radar bodies.

Adapted from V2 intelligence/motion_swing.py, approach.py and hardware/radar.py.
Frames follow the firmware (REP-103): +x forward, +y left, +angle left/CCW.
Nothing here is a map, localization or identity. Missing sensing stays missing.
"""
import math

# Radial ring bearings about the ring centre (V2 docs/motion_system.md §6.2).
RING = (('fl', 22.5), ('fr', -22.5), ('rl', 157.5), ('rr', -157.5),
        ('lf', 67.5), ('lb', 112.5), ('rf', -67.5), ('rb', -112.5))
AXLE_AFT = .23          # V2 estimate; spin pivots about the rear axle midpoint.
RING_RADIUS = .27
ARMS = (('front-left arm', 45., .73), ('back-left arm', 135., .73))  # V2 eyeball estimates, arms out.
# Owner, September 27: the drive stance now tucks the left arms (hero elbow up, throttle parked),
# so they no longer hang out. Estimated 6 cm beyond the ring; the long reach refused left turns
# beside any wall within ~0.9 m. Used only when the servo owner parks the arms before wheels move.
ARMS_TUCKED = (('front-left arm (tucked)', 45., .33), ('back-left arm (tucked)', 135., .33))
SWING_MARGIN = .10
SWING_PAD = 20.
MIN_TURN = 10.
# Wide-angle head camera at the robot's 1920x1080 capture. Measured September 27:
# an IMU-verified 20 degree base turn moved a face 22.5% of the frame width
# (about 44 degrees per half frame), and face range then matched the owner's
# 4-5 ft estimate. V2's 25 degrees came from a commanded turn that overshoots.
HALF_FOV = 45.
from .servo_poses import LIMITS, NECK_CENTER
# Neck pulses per degree the head actually turns: its whole calibrated travel (1984-8960) is 78 degrees,
# 39 either side of the centre (owner, November 25, from the gearing: a 270 degree servo on a large gear
# drives a semicircle gear of about 90 degrees' sweep; the calibrated pulses use about 87% of the servo's
# travel). From October 23 to November 25 the code used 51 degrees, fitted from how far faces moved in the
# picture when the neck turned (runs 1e626e07, e72ab522, 0421a222, 1072c10a, then 7261d8ce). Two things
# made that fit read low: faces seen while the head was still turning counted as seen after it (fixed
# November 16), and the lens squeezes the picture's edges. With it, every aim overshot about 1.5 times:
# the owner saw the turn toward a speaker always off. Idle and talking motion keep their own sizes
# (servo_poses.NECK_PER_DEG), tuned by eye.
NECK_TRAVEL_DEG = 78.
NECK_PULSES_PER_DEG = (LIMITS[0][1] - LIMITS[0][0]) / NECK_TRAVEL_DEG
FACE_WIDTH = .16
MATRIX_CLEAR = 3.5
FRONT_MARGIN = .35      # Host stop short of a front return; firmware still stops at its zone.
# Approaching a person: knees/chair legs may be this close, never closer. Was 0.22 m until
# October 3, when he stopped 21 cm from the owner's knees: "you're a little too close to me".
# 0.32 m until October 25: approaches to Jeremy ended with feet or legs a foot away.
PERSON_MARGIN = .45
# October 5 hallway run: guarded legs stopped at 0.22 m on the 22.5 degree radial while he
# was angled a dozen degrees into a 1.2 m hallway's wall, and the firmware alone did not
# straighten him. In tight space the host now steers a slow crawl (drive.py _crawl); a
# return this near on the path means the crawl failed to clear it and must stop.
WALL_HOLD_M = .12
SCRAPE_M = .07          # A side return this close is the body about to touch the wall.
WALL_SEEN_M = .6        # Both side sensors within this: they see one wall, so its angle is known.
REAR_MARGIN = .30


def wrap(degrees: float) -> float:
    return (degrees + 180.) % 360. - 180.


def _meters(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value / 1000. if math.isfinite(value) and value >= 0 else None


ZONE_AGREE_M = .10      # A neighbouring zone within this (or 20%) corroborates a return.


def matrix_zones(matrix):
    """Returns above the floor that a neighbouring zone agrees with: zone index -> metres.

    October 10 (run b954c14c): with the person nine degrees away and every column and ring
    sensor reading open, path_m was 0.16 m from a few lone zones scattered across one
    band, and "come here" stalled after six centimetres. A real surface at any range the
    host cares about fills neighbouring zones (each is 5.6 degrees wide, under 4 cm at
    0.4 m), so a return counts only when one of its eight neighbours returns about the
    same range. rej holds the firmware's per-row floor thresholds: at/beyond it is floor.
    """
    if not matrix or len(matrix.get('grid', ())) != 64 or len(matrix.get('rej', ())) != 8:
        return None
    grid, rej = matrix['grid'], matrix['rej']
    ok = {i: value/1000. for i, value in enumerate(grid) if 25 <= value < min(rej[i//8], 3500)}
    zones = {}
    for i, value in ok.items():
        row, col = divmod(i, 8)
        for other in (r*8+c for r in (row-1, row, row+1) for c in (col-1, col, col+1)
                      if 0 <= r < 8 and 0 <= c < 8 and (r, c) != (row, col)):
            if other in ok and abs(ok[other] - value) <= max(ZONE_AGREE_M, .2*value):
                zones[i] = value
                break
    return zones


def matrix_sectors(matrix):
    """Nearest corroborated zone per left/centre/right column band.

    The firmware reduces the 8x8 grid to two fused front values; the host keeps
    three bands so one phantom half cannot hide an open corridor.
    """
    zones = matrix_zones(matrix)
    if zones is None:
        return None
    bands = {'left': range(0, 3), 'center': range(3, 5), 'right': range(5, 8)}
    return {name: min((v for i, v in zones.items() if i % 8 in columns), default=MATRIX_CLEAR)
            for name, columns in bands.items()}


BODY_HALF_WIDTH = .27   # About the sensor ring radius.
PATH_MARGIN = .05       # Lateral gap kept when driving straight past something beside the path.
# The front matrix looks level from the front of the ring across 45 degrees (V2 calib.h),
# so each of its eight columns is 5.6 degrees wide; column 0 is the robot's left.
MATRIX_COLUMN_DEG = tuple(19.6875 - 5.625*col for col in range(8))
PATH_SIDES = {'left': range(0, 3), 'center': range(3, 5), 'right': range(5, 8)}


def matrix_path(matrix):
    """Forward room inside the body's straight corridor, per left/centre/right columns.

    October 3 hallway run: the side bands counted every wall they saw, so a hallway's own
    walls shortened or refused each forward move even when he was pointed straight down it.
    A zone now counts only when its return lies inside the corridor the body sweeps
    (half-width plus margin); a wall beside the path does not. Only corroborated zones
    count (matrix_zones), so a lone speckle cannot block."""
    zones = matrix_zones(matrix)
    if zones is None:
        return None
    result = {}
    for name, columns in PATH_SIDES.items():
        ahead = [value for i, value in zones.items() if i % 8 in columns
                 and value*abs(math.sin(math.radians(MATRIX_COLUMN_DEG[i % 8]))) < BODY_HALF_WIDTH + PATH_MARGIN]
        result[name] = min(ahead) if ahead else MATRIX_CLEAR
    return result


# Owner, November 17 (run e7d8c980): stopped facing a door standing open at an angle, with
# something 18 cm beside his left. The eight columns read 0.34 m on the right rising evenly to
# 0.76 m and then nothing on the left: one flat surface about 50 degrees off square-on, ending
# 15-20 degrees to his left. The three bands above kept only "0.34, 0.49, 0.64", so the centre
# being under 0.40 m was a block like any wall, and the weak pull toward the open side lost to
# the push off the thing beside him. "Does the front ToF array read obstacles as a gradient at
# all?" It now does: the columns are read as one surface with a slant and an end.
SURFACE_WITHIN_M = 1.2      # Only a surface whose nearest part is this close matters to the next roll.
SURFACE_GAP_M = .25         # Neighbouring columns whose returns are farther apart are different things.
SURFACE_MIN_COLUMNS = 3     # 17 degrees of view: fewer is a post or a corner, not a surface.
SURFACE_FLAT_M = .04        # One flat surface: no column this far off the line between its ends.
SURFACE_SLANT_DEG = 25.     # This far off square-on it can be run along; squarer is something ahead.
SURFACE_OPEN_MORE_M = .3    # Past its far end the next reading is this much farther, or nothing.
# The roll toward it ends with the body this far from touching it straight ahead (with the path's
# margin, 15 cm). 7 cm left the spin toward its open end refused: the door was then inside the 10 cm
# the arm-swing check keeps round his turning body.
SURFACE_HOLD_M = .1
SURFACE_STEER_MAX = .3      # rad/s toward its open side...
SURFACE_CREEP_MPS = .12     # ...sized for reaching it at the creep he closes on things with.
SURFACE_SIDE_HOLD_M = .2    # Something this near beside him on that side: no turning toward it yet...
SURFACE_SIDE_FREE_M = .35   # ...and freely from here.
SURFACE_PARALLEL_DEG = 8.   # Turned this far past running parallel, so the roll leads away from it.


def front_points(matrix, tof=None):
    """What stands in front of him as points on the floor (metres; x ahead of the ring's centre,
    y to his left): the nearest corroborated return of each depth column, by column, and the two
    front corner sensors. None for a column or corner that sees nothing in range."""
    zones = matrix_zones(matrix)
    if zones is None:
        return None
    columns = []
    for col, bearing in enumerate(MATRIX_COLUMN_DEG):
        near = min((v for i, v in zones.items() if i % 8 == col), default=None)
        b = math.radians(bearing)
        columns.append(None if near is None else (RING_RADIUS + near*math.cos(b), near*math.sin(b)))
    corners = {}
    for side, key, bearing in ((1, 'fl_radial', 22.5), (-1, 'fr_radial', -22.5)):
        value = _meters((tof or {}).get(key))
        corners[side] = _point(bearing, RING_RADIUS + value) if value is not None and value < MATRIX_CLEAR else None
    return {'columns': columns, 'corners': corners, 'corner_known': {side: _meters((tof or {}).get(key)) is not None
                                                                     for side, key in ((1, 'fl_radial'), (-1, 'fr_radial'))}}


def body_room(points):
    """How far he can roll straight ahead before his round body, with the path's margin, reaches
    the nearest of these points. A point beside the body's path does not count, nor one already
    inside that margin beside or behind his middle: he is passing it, and the side sensors'
    own hold covers it."""
    reach = BODY_HALF_WIDTH + PATH_MARGIN
    rooms = [x - math.sqrt(reach*reach - y*y) for x, y in points if abs(y) < reach]
    rooms = [room for room in rooms if room >= -PATH_MARGIN]
    return min(rooms) if rooms else MATRIX_CLEAR


def out_of_view(seen, centre, heading):
    """Remembered front points (room x, y) that the depth columns cannot see from here, in his
    frame (x ahead of the ring's centre, y left): what slid out of the 45 degree view as he turned
    or rolled on is still where it was. centre is the ring's centre in the room, heading degrees."""
    h = math.radians(heading)
    points = []
    for px, py in seen:
        dx, dy = px - centre[0], py - centre[1]
        x, y = dx*math.cos(h) + dy*math.sin(h), -dx*math.sin(h) + dy*math.cos(h)
        if x > RING_RADIUS and abs(math.degrees(math.atan2(y, x - RING_RADIUS))) <= 22.5:
            continue    # In view: what the columns read there now is the truth.
        points.append((x, y))
    return points


def _flat_runs(columns, lo, hi):
    """Column runs (lo, hi) that each lie on one flat surface: a run that bends by more than
    SURFACE_FLAT_M off the straight line between its ends is split at the bend (a door and the
    frame it hangs from are two surfaces)."""
    if hi - lo < 2:
        return [(lo, hi)]
    (ax, ay), (bx, by) = columns[lo], columns[hi]
    length = math.hypot(bx - ax, by - ay) or 1e-9
    off = {c: abs((columns[c][0] - ax)*(by - ay) - (columns[c][1] - ay)*(bx - ax)) / length for c in range(lo + 1, hi)}
    bend = max(off, key=off.get)
    if off[bend] <= SURFACE_FLAT_M:
        return [(lo, hi)]
    return _flat_runs(columns, lo, bend) + _flat_runs(columns, bend, hi)


def _front_seen(front):
    return [p for p in front['columns'] if p is not None] + [p for p in front['corners'].values() if p is not None]


def seen_points(matrix, tof=None):
    """Every point the range sensors see now, in his frame: the front depth columns, the front
    corner sensors, and the side and rear sensors on the ring."""
    front = front_points(matrix, tof)
    if front is None:
        return None
    points = _front_seen(front)
    for key, bearing in RING[2:]:
        value = _meters((tof or {}).get(f'{key}_radial' if f'{key}_radial' in (tof or {}) else key))
        if value is not None and value < MATRIX_CLEAR:
            points.append(_point(bearing, RING_RADIUS + value))
    return points


def beside_gap(points, side):
    """The gap between his ring and the nearest of these points beside him on one side (+1 left,
    -1 right): from just behind his middle to his front corner. None when there is none."""
    gaps = [math.hypot(x, y) - RING_RADIUS for x, y in points if y * side > .1 and -.35 <= x <= .45]
    return min(gaps) if gaps else None


def front_room(matrix, tof=None, remembered=()):
    """How far he can roll straight ahead before his body reaches anything the front depth
    columns or the front corner sensors see, or a remembered point now out of their view
    (out_of_view); None without the depth columns."""
    front = front_points(matrix, tof)
    return None if front is None else body_room(_front_seen(front) + list(remembered))


def front_surface(matrix, tof=None, remembered=()):
    """A slanted surface with an open end among what the front depth columns see, or None.

    slant_deg is how far it is turned from square-on (0 faces him, 90 runs along his heading);
    side is the side it falls away to (+1 left, -1 right), which is also where it ends: the
    column past its far end, or the front corner sensor when it reaches the edge of the view,
    reads well beyond it. edge_bearing_deg is where that end is from the ring's centre;
    ahead_other_m the nearest thing straight ahead that is not part of it, if any; room_m
    how far he can roll straight ahead before his body reaches anything in front (front_room,
    with any remembered points passed in); along_deg the
    turn (+ left) that leaves him running along it. None when the columns do not show that:
    nothing near, separate things, only surfaces facing him, or no reading past the far end.
    With two such surfaces (a corner pointing at him) it is the one with the nearer return."""
    front = front_points(matrix, tof)
    if front is None:
        return None
    columns = front['columns']
    def reach(c):
        return math.hypot(columns[c][0] - RING_RADIUS, columns[c][1])
    runs, start = [], None
    for c in range(9):
        here = c < 8 and columns[c] is not None
        if here and start is not None and math.dist(columns[c - 1], columns[c]) > SURFACE_GAP_M:
            runs.append((start, c - 1))
            start = c
        elif here and start is None:
            start = c
        elif not here and start is not None:
            runs.append((start, c - 1))
            start = None
    found = []
    for lo, hi in (flat for run in runs for flat in _flat_runs(columns, *run)):
        if hi - lo + 1 < SURFACE_MIN_COLUMNS or min(reach(c) for c in range(lo, hi + 1)) > SURFACE_WITHIN_M:
            continue
        (ax, ay), (bx, by) = columns[hi], columns[lo]       # From his right to his left.
        slant = math.degrees(math.atan2(bx - ax, by - ay))   # + when it falls away to his left.
        if abs(slant) < SURFACE_SLANT_DEG:
            continue
        side = 1 if slant > 0 else -1
        end = lo if side > 0 else hi                         # Column 0 is his left.
        past, far = end - side, reach(end)
        if (0 <= past <= 7 and columns[past] is not None and math.dist(columns[past], columns[end]) <= SURFACE_GAP_M
                and reach(past) < far + SURFACE_OPEN_MORE_M):
            # A ragged end: the column half on the surface's edge reads off its line (live, November
            # 17: the column at the door's edge read 0.57-0.80 m from one frame to the next). It is
            # still the surface; what counts is the reading past it.
            end, far = past, max(far, reach(past))
            past = end - side
        if 0 <= past <= 7:
            beyond = columns[past]
            open_end = beyond is None or math.hypot(beyond[0] - RING_RADIUS, beyond[1]) >= far + SURFACE_OPEN_MORE_M
        else:
            corner = front['corners'][side]
            open_end = front['corner_known'][side] and (
                corner is None or math.hypot(*corner) - RING_RADIUS >= far + SURFACE_OPEN_MORE_M)
        if open_end:
            found.append((min(reach(c) for c in range(lo, hi + 1)), slant, side, end, min(lo, end), max(hi, end)))
    if not found:
        return None
    near, slant, side, end, lo, hi = min(found)
    ex, ey = columns[end]
    # What stands straight ahead that is not this surface (someone's legs, a box in front of the
    # door) keeps the ordinary stand-off: the nearest return of the two middle columns off it.
    other = [reach(c) for c in (3, 4) if columns[c] is not None and not lo <= c <= hi]
    return {'slant_deg': round(slant, 1), 'side': side, 'columns': hi - lo + 1,
            'ahead_other_m': round(min(other), 2) if other else None,
            'edge_bearing_deg': round(math.degrees(math.atan2(ey, ex)), 1), 'edge_m': round(math.hypot(ex, ey), 2),
            'near_m': round(near, 2), 'room_m': round(front_room(matrix, tof, remembered), 2),
            'along_deg': round(side * (90. - abs(slant) + SURFACE_PARALLEL_DEG), 1)}


# The rear matrix (owner, October 19) is the same module at the same height and distance
# from the centre, turned to face straight back: its column 0 is its own left, which is
# the robot's rear-right. Its grid arrives in that sensor frame.
REAR_MATRIX_COLUMN_DEG = tuple(wrap(180. + deg) for deg in MATRIX_COLUMN_DEG)


def _rear_radials(ring):
    """The radial rear pair alone; firmware 0.2.9 folds the rear matrix into rl/rr."""
    return [ring.get(f'{key}_radial') if f'{key}_radial' in ring else ring.get(key) for key in ('rl', 'rr')]


def open_directions(telemetry, matrix, now, *, rear_matrix=None, telemetry_age=.5, matrix_age=1.):
    """How far each range sensor sees, by bearing: the room around him as the sensors know it.

    Owner, October 3: the planner needs "which directions have the most open area relative
    to the camera view". The eight matrix columns cross the middle of the picture (nearest
    corroborated zone above the floor, so one speckle does not close a direction); the ring adds
    the front corners, both sides and behind. image_x is where that bearing falls in the
    head camera picture with the neck centred, None when it is outside the view. 3.5 means
    nothing within range. Missing or stale sensors are simply absent."""
    rows = []
    zones = matrix_zones(matrix) if matrix and 0 <= now - matrix['received_at'] <= matrix_age else None
    if zones is not None:
        for col in range(8):
            rows.append((MATRIX_COLUMN_DEG[col], min((v for i, v in zones.items() if i % 8 == col), default=MATRIX_CLEAR),
                         'front matrix'))
    zones = (matrix_zones(rear_matrix)
             if rear_matrix and 0 <= now - rear_matrix['received_at'] <= matrix_age else None)
    if zones is not None:
        for col in range(8):
            rows.append((REAR_MATRIX_COLUMN_DEG[col], min((v for i, v in zones.items() if i % 8 == col),
                                                          default=MATRIX_CLEAR), 'rear matrix'))
    if telemetry and 0 <= now - telemetry['received_at'] <= telemetry_age:
        tof = telemetry.get('tof_mm') or {}
        rear = tuple((f'{key}_radial' if f'{key}_radial' in tof else key, bearing) for key, bearing in RING[2:4])
        for key, bearing in (('fl_radial', 22.5), ('fr_radial', -22.5)) + rear + RING[4:]:
            value = _meters(tof.get(key))
            if value is not None:
                rows.append((bearing, min(value, 4.), 'ring'))
    return [{'bearing_deg': round(bearing, 1), 'open_m': round(value, 2), 'sensor': sensor,
             'image_x': round(.5 - bearing/(2*HALF_FOV), 2) if abs(bearing) < HALF_FOV else None}
            for bearing, value, sensor in sorted(rows, key=lambda r: -r[0])]


def _path_sides(ring, sectors, corridor):
    """Forward room along the body's straight path, by side (September 27 hallway run).

    Matrix zones count when they lie inside the corridor. A 22.5 degree front radial counts
    in full unless the matrix band on its side is clear well beyond its return: then the
    return lies outside the matrix view (at least ~22 degrees off-axis) and counts only
    when that places it inside the body's path. A hallway corner beside the robot no
    longer blocks the hallway."""
    if sectors is None or corridor is None:
        return None
    sides = dict(corridor)
    sine = math.sin(math.radians(22.5))
    for side, keys in (('left', ('fl_radial', 'fl')), ('right', ('fr_radial', 'fr'))):
        radial = next((ring[k] for k in keys if ring.get(k) is not None), None)
        if radial is None:
            continue
        beside = (sectors[side] > radial + .15 and
                  RING_RADIUS*sine + radial*sine >= BODY_HALF_WIDTH + PATH_MARGIN)
        if not beside:
            sides[side] = min(sides[side], radial)
    return sides


def _radial_path(ring):
    """The straight path from the two 22.5 degree front beams alone, for when the depth grid is out.

    Owner, November 24: "if the 8x8 arrays are down, he can still drive but at a slower pace. We used
    to drive by only the single eight ToF sensors." Both beams count in full and the centre is the
    nearer of them (nothing sees straight ahead between them), as before the grid was fitted; with
    either beam silent the path is unknown. The drive caps his speed while this is all he has
    (drive.BLIND_SPEED): thin chair legs between the beams go unseen."""
    beams = [next((ring[k] for k in keys if ring.get(k) is not None), None)
             for keys in (('fl_radial', 'fl'), ('fr_radial', 'fr'))]
    if None in beams:
        return None
    return {'left': beams[0], 'center': min(beams), 'right': beams[1]}


def clearance(telemetry, matrix, now, *, rear_matrix=None, telemetry_age=.5, matrix_age=1.):
    """Open distance by direction, with explicit unknowns and sensor health.

    rear_matrix is the backward-facing matrix's latest frame, None when it has never been
    seen (not fitted): then the rear is the radial pair alone, as before October 19. Once
    seen, a stale frame leaves the radial pair alone (both needed) and reversing slows, as
    the front does on its two beams when its grid is out (owner, November 24)."""
    health = []
    ring = {}
    if telemetry and 0 <= now - telemetry['received_at'] <= telemetry_age:
        tof = telemetry.get('tof_mm') or {}
        ring = {key: _meters(tof.get(key)) for key, _ in RING + (('fl_radial', 0), ('fr_radial', 0))}
        ring.update({key: _meters(tof.get(key)) for key in ('rl_radial', 'rr_radial') if key in tof})
    else:
        health.append('drive_telemetry_stale')
    fresh = matrix if matrix and 0 <= now - matrix['received_at'] <= matrix_age else None
    sectors = matrix_sectors(fresh)
    sides = _path_sides(ring, sectors, matrix_path(fresh))
    if sectors is None:
        health.append('front_depth_matrix_unavailable')
        sides = _radial_path(ring)
    radial_front = [v for v in (ring.get('fl_radial'), ring.get('fr_radial')) if v is not None]
    if ring and not radial_front:
        # Older firmware only reports fused fronts; treat them as radial evidence.
        radial_front = [v for v in (ring.get('fl'), ring.get('fr')) if v is not None]
    if ring and ring.get('fr_radial') is None and 'fr_radial' in (telemetry.get('tof_mm') or {}):
        health.append('front_right_radial_unavailable')
    def least(values):
        values = [v for v in values if v is not None]
        return min(values) if values else None
    front = least(radial_front + (list(sectors.values()) if sectors else []))
    # Behind: both radial beams count in full, as before; a rear matrix zone counts when it
    # lies inside the corridor the body sweeps backing straight up (matrix_path is symmetric
    # about the sensor's axis, so its sensor-frame sides need no mirroring for this).
    rear_radial = _rear_radials(ring) if ring else []
    if rear_matrix is None:
        rear = least(rear_radial)
    else:
        rear_path = matrix_path(rear_matrix if 0 <= now - rear_matrix['received_at'] <= matrix_age else None)
        if rear_path is None:
            # Gone quiet: the radial pair alone, both needed, and reversing slows (owner, November 24).
            health.append('rear_depth_matrix_unavailable')
            rear = least(rear_radial) if ring and None not in rear_radial else None
        else:
            rear = least(rear_radial + [min(rear_path.values())]) if ring else None
    result = {
        'front_m': front,
        'path_m': min(sides.values()) if sides else None,
        # What limits the straight path, by side: one short side beside an open centre is a
        # wall to straighten away from, not an obstacle ahead.
        'path_left_m': sides['left'] if sides else None,
        'path_center_m': sides['center'] if sides else None,
        'path_right_m': sides['right'] if sides else None,
        'front_left_m': least([ring.get('fl_radial') or ring.get('fl')] + ([sectors['left']] if sectors else [])),
        'front_center_m': sectors['center'] if sectors else None,
        'front_right_m': least([ring.get('fr_radial')] + ([sectors['right']] if sectors else [])),
        'left_m': least([ring.get('lf'), ring.get('lb')]),
        'right_m': least([ring.get('rf'), ring.get('rb')]),
        'rear_m': rear,
        # The rear-left beam alone (the rear depth grid folded into rl looks straight back, not
        # where the poker arm reaches): the poker arm's sensor since December 11, with left-back
        # beside it since December 23.
        'rear_left_m': least([ring.get('rl_radial') if 'rl_radial' in ring else ring.get('rl')]),
        'left_back_m': ring.get('lb'),
        'front_radial_left_m': least([ring.get('fl_radial') or ring.get('fl')]),
        'front_radial_right_m': least([ring.get('fr_radial') or ring.get('fr')]),
        'front_band_left_m': sectors['left'] if sectors else None,
        'front_band_right_m': sectors['right'] if sectors else None,
        'health': health,
    }
    if ring and all(ring.get(key) is None for key, _ in RING):
        health.append('radial_ring_unavailable')
    return result


# Owner, October 11: the poker arm reaches about 2 ft (0.61 m) out from the left side
# sensors and stays at its drive stance while anything is within 3.5 ft of them.
# Owner, November 20: the throttle arm is on his right and reaches straight ahead; only the
# front-right sensors see its space (the right side sensors are flush with it in every pose).
# Segmented, it barely reaches out in its awake and idle poses: something nearer than 0.3 m
# there keeps it parked, and nearer than 0.5 m rules out a fully extended throttle pose. The
# whole-front reading used before kept it in for something ahead of his left side.
# Owner, November 21: 1.07 m kept it in for all but 3 of 25 starts (the left pair are short-range
# sensors, reliable to about 1.2 m), with room enough on his left; anything within 0.7 m then.
# Owner, December 11: a new, shorter poker arm points back-left and reaches only about 1.5 ft
# (0.46 m), nearest the rear-left sensor: only that beam keeps it in now (the left side pair no
# longer counts), and only for something within 0.5 m.
# Owner, December 23 (run 2439f5c1): the arm came out into a trash can and its hand broke. The
# rear-left beam read 0.66 m and the left side 0.12 m. The arm points between the rear-left and
# left-back beams, so their average counts now too. An average alone would call a can at 0.12 m
# clear whenever the other beam sees open floor, so each beam also has its own limit. Left-back's
# is shorter: a wall beside him at 0.36 m may still leave the arm out (December 18), and at about
# 0.3 m the wall would meet its tip.
POKER_KEEP_CLEAR_M = .50
POKER_SIDE_CLEAR_M = .35
THROTTLE_KEEP_CLEAR_M = .30
THROTTLE_EXTEND_CLEAR_M = .50


def throttle_front_m(space: dict) -> float | None:
    """Nearest front-right reading (radial, forward-facing sensor or the depth matrix's right
    band), or None when none reads."""
    values = [space.get(k) for k in ('front_right_m', 'front_radial_right_m')]
    values = [v for v in values if isinstance(v, (int, float))]
    return min(values) if values else None


def throttle_room_m(space: dict) -> float | None:
    """The throttle arm's room: the front-right reading (throttle_front_m), or the depth matrix's
    centre band when that reads within THROTTLE_KEEP_CLEAR_M, or None when nothing reads.

    Owner, November 27 (run 3010103e): the arm came out with a kitchen cabinet about 15 cm ahead
    and swung toward it as he talked. The cabinet read 0.12-0.15 m ahead-left and in the centre band;
    the front-right beam read nothing (4 m) and the matrix's right band 3.5 m, then 0.25 m, at
    the edge of the cabinet. The matrix looks out from the middle of his front across 45 degrees, so
    that close its whole view is a strip a few centimetres either side of his middle, and the
    front-right beam leaves him blind between that strip and itself, in front of his right half
    where the arm reaches. Something that close straight ahead counts as in the arm's way; further
    off the centre band does not count, as before (November 20: a whole-front reading kept the arm
    in for things ahead of his left side)."""
    room = throttle_front_m(space)
    centre = space.get('front_center_m')
    if isinstance(centre, (int, float)) and centre < THROTTLE_KEEP_CLEAR_M:
        room = centre if room is None else min(room, centre)
    return room


def arm_readings(space: dict) -> dict:
    """What the reaching arms' sensors read, for the trace: the rear-left and left-back beams
    (poker), the front right and straight ahead (throttle)."""
    return {'rear_left_m': space.get('rear_left_m'), 'left_back_m': space.get('left_back_m'),
            'front_right_m': throttle_front_m(space),
            'ahead_m': space.get('front_center_m')}


def poker_clearance(space: dict) -> str:
    """The poker arm points between the rear-left and left-back beams: clear only when their
    average and each beam alone leave it room. Either one missing is unknown, not clear."""
    rear, side = space.get('rear_left_m'), space.get('left_back_m')
    if (rear is not None and rear < POKER_KEEP_CLEAR_M) or (side is not None and side < POKER_SIDE_CLEAR_M):
        return 'too_close'
    if rear is None or side is None:
        return 'no_reading'
    return 'clear' if (rear + side) / 2 >= POKER_KEEP_CLEAR_M else 'too_close'


def arms_blocked(space: dict) -> frozenset[str]:
    """The reaching arms that must stay tucked: an obstacle within their keep-clear distance,
    or no reading to show there is none (unknown sensing keeps the arm in)."""
    blocked = set()
    if poker_clearance(space) != 'clear':
        blocked.add('poker')
    ahead = throttle_room_m(space)
    if ahead is None or ahead < THROTTLE_KEEP_CLEAR_M:
        blocked.add('throttle')
    return frozenset(blocked)


def move_allowance(meters: float, space: dict) -> tuple[float, str | None]:
    """Largest same-sign distance the host will request; firmware still gates."""
    if meters > 0:
        if space.get('path_m') is None:
            return 0., 'front_clearance_unknown'
        room = space['path_m'] - FRONT_MARGIN
    else:
        if space['rear_m'] is None:
            return 0., 'rear_clearance_unknown'
        room = space['rear_m'] - REAR_MARGIN
    allowed = max(0., min(abs(meters), room))
    if allowed < .05:
        return 0., 'path_blocked'
    return math.copysign(allowed, meters), None if allowed >= abs(meters) - 1e-6 else 'shortened_by_clearance'


def wall_angle(tof, side):
    """Degrees a wall beside him converges toward his path ahead (negative: it opens away).

    From the two side sensors of that side (+1 left, -1 right) on the ring: the line through
    their two return points is the wall. None when either is missing or beyond WALL_SEEN_M,
    when they may be seeing different things."""
    if not isinstance(tof, dict):
        return None
    front = _meters(tof.get('lf' if side > 0 else 'rf'))
    back = _meters(tof.get('lb' if side > 0 else 'rb'))
    if front is None or back is None or max(front, back) > WALL_SEEN_M:
        return None
    pf = _point(side*67.5, RING_RADIUS + front)
    pb = _point(side*112.5, RING_RADIUS + back)
    along = math.degrees(math.atan2(pf[1] - pb[1], pf[0] - pb[0]))
    return -side * along


def _point(bearing, radius):
    b = math.radians(bearing)
    return radius*math.cos(b), radius*math.sin(b)


# The head camera's view of what stands beside his path (owner, November 24, run d085dc5f: a hallway corner
# between the depth grid's 22 degrees and the side beams' 67 ran into his left side). camera_depth gives
# relative depth per column of the view; here it gets real distances from the depth grid in the middle of
# the same view, frame by frame, and only the parts the grid cannot see are used.
DEPTH_GRID_HALF_DEG = 22.5     # The depth grid sees this far either side; the camera adds what lies beyond.
CAMERA_FIT_MIN = 3             # Grid columns with a return needed to put distances on a camera view...
CAMERA_FIT_SPREAD = .12        # ...at distances different enough (1/m) to fix both scale and offset...
CAMERA_FIT_ERROR = .25         # ...fitting them all within this share of their distance.
CAMERA_NEAR_M = 1.5            # Only things this near the ring's centre matter to the next roll.
CORNER_STOP_M = .12            # A turn toward something beside his front corner keeps his ring this clear of it...
CORNER_HORIZON_M = .8          # ...over this much of the arc ahead.
CORNER_SLOW_M = .45            # The camera sees something this close in a front corner: he slows to a crawl.


def _disparity_at(columns, bearing):
    """The camera view's disparity at a base-relative bearing, between its two nearest columns."""
    ordered = sorted(columns)
    if not ordered or not ordered[0][0] <= bearing <= ordered[-1][0]:
        return None
    for (b0, d0), (b1, d1) in zip(ordered, ordered[1:]):
        if b0 <= bearing <= b1:
            return d0 if b1 == b0 else d0 + (d1 - d0) * (bearing - b0) / (b1 - b0)
    return None


def camera_fit(view, matrix):
    """(a, b): 1/distance from the ring's centre = a*disparity + b, from the depth grid's columns in the same
    view, or None when they cannot fix it (too few returns, all at one distance, or not agreeing)."""
    zones = matrix_zones(matrix)
    if not view or zones is None:
        return None
    columns = [(bearing + view['neck'], disparity) for bearing, disparity in view['columns']]
    pairs = []
    for col in range(8):
        values = [v for i, v in zones.items() if i % 8 == col]
        disparity = _disparity_at(columns, MATRIX_COLUMN_DEG[col])
        if values and disparity is not None:
            distance = min(values) + RING_RADIUS
            if distance < MATRIX_CLEAR:
                pairs.append((disparity, 1. / distance))
    if len(pairs) < CAMERA_FIT_MIN or max(p[1] for p in pairs) - min(p[1] for p in pairs) < CAMERA_FIT_SPREAD:
        return None
    n = len(pairs)
    mx, my = sum(p[0] for p in pairs) / n, sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    if sxx <= 1e-9:
        return None
    a = sum((p[0] - mx) * (p[1] - my) for p in pairs) / sxx
    b = my - a * mx
    if a <= 0:
        return None   # Nearer in the picture must be nearer on the grid.
    for disparity, inverse in pairs:
        fitted = a * disparity + b
        if fitted <= 0 or abs(1. / fitted - 1. / inverse) > CAMERA_FIT_ERROR / inverse:
            return None
    return a, b


def camera_points(view, matrix):
    """Points (x ahead, y left of the ring's centre) the camera sees within CAMERA_NEAR_M where the depth grid
    cannot: beyond DEPTH_GRID_HALF_DEG either side. Empty without a fresh view the grid can put distances on."""
    fit = camera_fit(view, matrix)
    if fit is None:
        return []
    a, b = fit
    points = []
    for bearing, disparity in view['columns']:
        bearing += view['neck']
        if abs(bearing) <= DEPTH_GRID_HALF_DEG or abs(bearing) > 90.:
            continue
        inverse = a * disparity + b
        if inverse <= 1. / CAMERA_NEAR_M:
            continue
        points.append(_point(bearing, max(RING_RADIUS + .02, 1. / inverse)))
    return points


def corner_points(points, tof=None):
    """What stands beside his front corners: camera points and the side beams toward his front (67.5 degrees),
    from beside his middle forward and off the straight path's centre."""
    seen = list(points)
    for key, bearing in (('lf', 67.5), ('rf', -67.5)):   # The front's own stops cover the front beams.
        value = _meters((tof or {}).get(key))
        if value is not None and value < MATRIX_CLEAR:
            seen.append(_point(bearing, RING_RADIUS + value))
    return [(x, y) for x, y in seen if x >= -.05 and abs(y) >= .1]


def corner_gaps(points, tof=None):
    """{+1 left, -1 right: gap between his ring and the nearest thing beside his front corner}; a side with
    nothing seen is missing."""
    gaps = {}
    for x, y in corner_points(points, tof):
        side = 1 if y > 0 else -1
        gaps[side] = min(gaps.get(side, float('inf')), math.hypot(x, y) - RING_RADIUS)
    return gaps


def arc_gap(points, ang, lin, horizon_m=CORNER_HORIZON_M):
    """The least gap between his ring and these points over the next horizon_m of an arc at (lin m/s, ang rad/s)."""
    if not points:
        return float('inf')
    k = ang / max(lin, .05)
    least = float('inf')
    steps = int(horizon_m / .05)
    for i in range(steps + 1):
        s = horizon_m * i / steps
        if abs(k) < 1e-6:
            cx, cy = s, 0.
        else:
            cx, cy = math.sin(k * s) / k, (1. - math.cos(k * s)) / k
        for x, y in points:
            least = min(least, math.hypot(x - cx, y - cy) - RING_RADIUS)
    return least


def corner_steer(ang, lin, points):
    """The steering (rad/s, +left) for the next tick: as much of ang as keeps his ring CORNER_STOP_M clear of
    these points over the arc ahead, or at least as clear as rolling straight would. A turn away from something is
    never cut (it only ever opens the gap)."""
    if not points or abs(ang) < 1e-3:
        return ang
    straight = arc_gap(points, 0., lin)
    need = min(CORNER_STOP_M, straight)
    for share in (1., .75, .5, .25):
        if arc_gap(points, ang * share, lin) >= need:
            return ang * share
    return 0.


# Host steering added to the firmware's own during the slow crawl through tight space
# (rad/s, + = left). The firmware already centres him between the side sensors, leans
# away from a wall its front pair sees coming and pushes hard inside 13 cm (V2 calib.h
# ASSIST_*); the host adds only what the firmware cannot read: which way a wall beside
# him slants (from the two side sensors of that side) and what the depth matrix sees
# crossing the path ahead, such as a door jamb on one side.
STEER_ANGLE_GAIN = 2.5       # rad/s per radian a wall converges toward the path.
STEER_PATH_M = 1.5
STEER_PATH_GAIN = .5         # rad/s per metre the corridor is more open on one side.
STEER_TERM_MAX = .25
STEER_MAX = .4


def _clamp(value, limit):
    return max(-limit, min(limit, value))


def steer(space, tof, surface=None):
    """Host share of the crawl steering from the current readings; 0 when nothing slants
    toward him and the corridor ahead is even.

    surface (front_surface) is a slanted surface ahead with an open end: he turns toward that
    end fast enough to be running along the surface by the time he would reach it at a creep.
    The firmware's centring is off for that stretch (drive.py _crawl), so the host also keeps
    him off what is beside him on the side he is turning to: no turn that way while either
    side sensor there reads inside SURFACE_SIDE_HOLD_M, all of it from SURFACE_SIDE_FREE_M
    (owner, November 17: the side sensors nudge him away, the front array shows the room)."""
    turn = 0.
    for side in (1, -1):
        angle = wall_angle(tof, side)
        if angle is not None and angle > 0:
            turn -= side * STEER_ANGLE_GAIN * math.radians(angle)   # Away from the wall closing in.
    pl, pr = space.get('path_left_m'), space.get('path_right_m')
    if surface is None:
        if pl is not None and pr is not None:
            turn += _clamp(STEER_PATH_GAIN * (min(pl, STEER_PATH_M) - min(pr, STEER_PATH_M)), STEER_TERM_MAX)
        return _clamp(turn, STEER_MAX)
    side = surface['side']
    needed = math.radians(abs(surface['along_deg']))
    turn = _clamp(turn + side * min(SURFACE_STEER_MAX, needed * SURFACE_CREEP_MPS / max(surface['room_m'], .05)), STEER_MAX)
    beside = [v for v in (_meters(tof.get(key)) for key in (('lf', 'lb') if side > 0 else ('rf', 'rb')))
              if v is not None] if isinstance(tof, dict) else []
    if surface.get('beside_m') is not None:
        beside.append(surface['beside_m'])   # What was beside him a moment ago, between the beams now.
    if beside and turn * side > 0:
        turn *= min(1., max(0., (min(beside) - SURFACE_SIDE_HOLD_M) / (SURFACE_SIDE_FREE_M - SURFACE_SIDE_HOLD_M)))
    return turn


def _pivot(bearing, radius):
    b = math.radians(bearing)
    x, y = AXLE_AFT + radius*math.cos(b), radius*math.sin(b)
    return math.hypot(x, y), math.degrees(math.atan2(y, x))


def allowed_turn(degrees: float, telemetry, arms=ARMS, remembered=()) -> tuple[float, str | None]:
    """V2 swing check: largest same-sign spin keeping body and arms clear of returns.

    Firmware does not gate spins, and the base pivots about its rear axle with
    arms proud of the ring. Unknown sensing refuses: the host gate already
    requires a live ring, so no reading here means no evidence of clearance.
    remembered: points seen a moment ago (his frame, from the ring's centre) that count as
    returns too; the eight beams are 45 degrees apart and a corner sits between them unseen.
    """
    if not degrees:
        return 0., None
    tof = (telemetry or {}).get('tof_mm')
    if not isinstance(tof, dict):
        return 0., 'turn_clearance_unknown'
    sign = 1. if degrees > 0 else -1.
    limit, limiter = abs(degrees), None
    extents = [(f'ring@{d}',) + _pivot(float(d), RING_RADIUS) for d in range(0, 360, 45)]
    extents += [(label,) + _pivot(bearing, radius) for label, bearing, radius in arms]
    returns = []
    for key, bearing in RING:
        value = _meters(tof.get(key))
        if value is not None:
            returns.append((key,) + _pivot(bearing, RING_RADIUS + value))
    if not returns:
        return 0., 'turn_clearance_unknown'
    returns += [('remembered', math.hypot(x + AXLE_AFT, y), math.degrees(math.atan2(y, x + AXLE_AFT))) for x, y in remembered]
    for label, reach, extent_bearing in extents:
        for key, distance, bearing in returns:
            if distance > reach + SWING_MARGIN:
                continue
            delta = (sign * (bearing - extent_bearing)) % 360.
            room = delta - SWING_PAD
            if room < 0:
                room = 0. if delta <= 180. else (delta - SWING_PAD) % 360.
            if room < limit:
                limit, limiter = room, f'{label} near {key} return at {distance:.2f} m'
    if limiter is None:
        return degrees, None
    if limit < MIN_TURN:
        return 0., 'turn_path_blocked: ' + limiter
    return sign * limit, 'turn_shortened: ' + limiter


def image_bearing(box, neck_deg: float = 0.) -> float:
    """Base-relative bearing, +left: camera angle plus the neck's current angle."""
    x, _, w, _ = box
    return (.5 - (x + w/2)) * 2 * HALF_FOV + neck_deg


def neck_pulse(degrees: float) -> int:
    """The neck pulse pointing the head this many degrees left of the base, within its travel."""
    return max(LIMITS[0][0], min(LIMITS[0][1], round(NECK_CENTER - degrees * NECK_PULSES_PER_DEG)))


def neck_degrees(pulse) -> float:
    return (NECK_CENTER - pulse) / NECK_PULSES_PER_DEG   # head_left is the low pulse.


def face_range(box) -> float | None:
    """Approximate range from face width; can be wrong by metres (V2 field notes)."""
    try:
        width = float(box[2])
        value = FACE_WIDTH / (2 * math.tan(math.radians(HALF_FOV)) * width)
    except (TypeError, ValueError, ZeroDivisionError, IndexError):
        return None
    return value if 0 < width <= 1 and .2 <= value <= 10. else None


def radar_bodies(frames, *, min_frames=3, cluster_deg=15., min_confidence=.15):
    """Bodies persisting across radar frames; a single-frame return is not a person.

    LD2450 modules track moving targets, so a still person can drop out. The
    result is a bearing prior for where to look, never identity or presence proof.
    """
    clusters = []
    for index, (at, targets) in enumerate(frames):
        for target in targets:
            if target['confidence'] < min_confidence:
                continue
            match = next((c for c in clusters if abs(wrap(target['bearing_deg'] - c['bearing_deg'])) <= cluster_deg), None)
            if match is None:
                match = {'bearing_deg': target['bearing_deg'], 'rows': [], 'frames': set()}
                clusters.append(match)
            match['rows'].append(target)
            match['frames'].add(index)
            weights = [max(r['confidence'], .01) for r in match['rows']]
            match['bearing_deg'] = wrap(math.degrees(math.atan2(
                sum(w*math.sin(math.radians(r['bearing_deg'])) for w, r in zip(weights, match['rows'])),
                sum(w*math.cos(math.radians(r['bearing_deg'])) for w, r in zip(weights, match['rows'])))))
    bodies = []
    for cluster in clusters:
        if len(cluster['frames']) < min_frames:
            continue
        rows = cluster['rows']
        bearing = round(cluster['bearing_deg'])
        bodies.append({'target_id': f'radar:{bearing:+d}', 'bearing_deg': float(bearing),
                       'range_m': round(sorted(r['range_m'] for r in rows)[len(rows)//2], 1),
                       'confidence': round(max(r['confidence'] for r in rows), 2),
                       'moving': any(abs(r['speed_mps']) >= .1 for r in rows),
                       'frames': len(cluster['frames'])})
    return sorted(bodies, key=lambda b: (-b['confidence'], abs(b['bearing_deg'])))[:6]


def describe_bearing(degrees: float) -> str:
    angle = wrap(degrees)
    magnitude = abs(angle)
    side = 'left' if angle > 0 else 'right'
    if magnitude <= 8:
        return 'straight ahead'
    if magnitude >= 165:
        return 'behind'
    if magnitude > 100:
        return f'behind on the {side}'
    return f'{magnitude:.0f} degrees to the {side}'


ALL_ARMS = frozenset({'hero', 'poker', 'throttle'})


def camera_arm_hazards(view, matrix, *, margin=.90):
    """A near return anywhere across the image, including above the front grid."""
    fit = camera_fit(view, matrix)
    if fit is None or abs(view['at'] - matrix['received_at']) > .5:
        return None
    a, b = fit
    blocked = set()
    for bearing, disparity in [*view['columns'], *view.get('edges', ())]:
        bearing += view['neck']
        if a * disparity + b > 1. / (RING_RADIUS + margin):
            if bearing >= -12.:
                blocked.add('hero')
            if bearing <= 12.:
                blocked.add('throttle')
    return frozenset(blocked)


class ExtensionGrid:
    """After a drive, a thin object can fill only one cell. Require a neighbour
    or the same cell at a similar distance on consecutive distinct samples."""

    def __init__(self):
        self.frame = None
        self.previous = {}
        self.confirmed = frozenset()

    def columns(self, matrix, limit_m):
        if matrix is None:
            self.frame = None
            self.previous = {}
            self.confirmed = frozenset()
            return self.confirmed
        # DriveLink publishes a new grid list per frame. Its shallow snapshot
        # preserves that list across polls, even if two frames share a clock tick.
        if matrix['grid'] is not self.frame:
            self.frame = matrix['grid']
            zones = matrix_zones(matrix)
            if zones is None:
                self.previous = {}
                self.confirmed = frozenset(range(8))
                return self.confirmed
            near = {i: mm / 1000. for i, mm in enumerate(matrix['grid'])
                    if 25 <= mm < min(limit_m * 1000, matrix['rej'][i // 8])}
            self.confirmed = frozenset(i % 8 for i, value in near.items()
                                       if i in zones or (i in self.previous and
                                                          abs(value - self.previous[i]) <= ZONE_AGREE_M))
            self.previous = near
        return self.confirmed


def extension_hazards(front_columns, rear_columns):
    blocked = set()
    if any(col <= 4 for col in front_columns):
        blocked.add('hero')
    if any(col >= 3 for col in front_columns):
        blocked.add('throttle')
    # Rear sensor faces backward. Columns 0-2 see Rex's right.
    if any(col >= 5 for col in rear_columns):
        blocked.add('poker')
    return frozenset(blocked)


def arm_sensor_faults(telemetry, space):
    """The ESP32's fused readings can hide a dead beam behind a working grid."""
    tof = (telemetry or {}).get('tof_mm') or {}
    keys = ('lf', 'lb', 'rf', 'rb', 'fl_radial', 'fr_radial', 'rl_radial', 'rr_radial')
    faults = list(space['health'])
    faults.extend(key for key in keys if not isinstance(tof, dict) or not _meters(tof.get(key)))
    faults.extend(key for key in ('front_m', 'path_m', 'rear_m', 'front_center_m') if space.get(key) is None)
    return faults


def stationary_arm_blocks(telemetry, space, remembered, grid, camera, left_baseline):
    """Reasons for holding each arm at rest. Use its reach, not the space needed to spin."""
    faults = arm_sensor_faults(telemetry, space)
    # At rest the rear channels cannot establish front clearance. Keep the
    # poker tucked on a rear fault. During motion proximity_arms still needs
    # every beam. Never infer an open passage from a missing side reading.
    rear_faults = {'rb', 'rl_radial', 'rr_radial', 'rear_m', 'rear_depth_matrix_unavailable'}
    if set(faults) - rear_faults:
        return {'sensor_unavailable': ALL_ARMS}, faults
    tof = telemetry['tof_mm']
    reasons = {'reach': arms_blocked(space), 'camera': camera, 'grid': grid}
    if faults:
        reasons['sensor_unavailable'] = {'poker'}
        if 'rb' in faults and space['left_m'] < .50:
            reasons['passage_clearance_unknown'] = ALL_ARMS
    # A genuinely tight passage still needs all three tucked.
    if max(space['left_m'], space['right_m']) < .50:
        reasons['narrow_passage'] = ALL_ARMS
    # The side beam is low and 67.5 degrees off centre. A steady side
    # reading alone does not put something in the high, forward arm's way.
    side = _meters(tof['lf'])
    if side < .25 or (side < .50 and left_baseline is not None and left_baseline - side >= .12):
        reasons['left_approach'] = {'hero'}
    if (space['front_radial_left_m'] < .50
            or min(space['front_left_m'], space['front_center_m']) < .30):
        reasons['front_left'] = {'hero'}
    # Ignore the lateral beams behind the elbow and on the flush right side.
    # Only retain points in the sectors the arms occupy, even after a turn.
    recent = set()
    for x, y in remembered:
        gap = math.hypot(x, y) - RING_RADIUS
        if x < 0 and 0 < y < -x and gap < POKER_KEEP_CLEAR_M:
            recent.add('poker')
        if x < 0 and y >= -x and gap < POKER_SIDE_CLEAR_M:   # The left-back beam's side of the arm.
            recent.add('poker')
        if x > 0 and 0 <= y < x and gap < .30:
            recent.add('hero')
        if x > 0 and -x < y <= 0 and gap < THROTTLE_KEEP_CLEAR_M:
            recent.add('throttle')
    reasons['recent'] = recent
    return {key: arms for key, arms in reasons.items() if arms}, faults


def proximity_arms(telemetry, space, remembered=(), *, turning=False) -> frozenset[str]:
    """Extra margins while moving, including room for the arm sweep."""
    if arm_sensor_faults(telemetry, space):
        return ALL_ARMS
    gaps = corner_gaps(remembered)
    left = min(space['left_m'], gaps.get(1, math.inf))
    right = min(space['right_m'], gaps.get(-1, math.inf))
    front = min(space['front_m'], space['path_m'])
    rear = space['rear_m']
    # Narrow passage, or a spin sweeping the extended arms past any nearby return.
    if max(left, right) < .80 or (turning and min(left, right, front, rear) < 1.):
        return ALL_ARMS
    blocked = set(arms_blocked(space))
    if min(left, space['front_left_m'], space['front_center_m']) < .85:
        blocked.add('hero')
    # The low, lateral lb beam sees a wall parallel to the forward path.
    # Only returns behind the poker count on a straight roll. Turns tuck it regardless.
    behind = min((math.hypot(x, y) - RING_RADIUS for x, y in remembered if 0 < y < -x),
                 default=math.inf)
    if min(space['rear_left_m'], behind) < .70:
        blocked.add('poker')
    if min(right, space['front_right_m'], space['front_center_m']) < .60:
        blocked.add('throttle')
    return frozenset(blocked)
