"""Drive-base contracts against a simulated V2 ESP32; no serial port or motor opens."""
from collections import deque
import functools
import json
import math
import threading
import time
from types import SimpleNamespace
import unittest

from r3x.contracts import Cancellation, Capture, ProviderFailure, ToolCall, Transcript
from r3x.drive import (DriveBase, DrivePlan, DriveStep, Flinch, Radar, LIMITS, CONFIG, PERSON_SLOW_WITHIN_M, PERSON_SPEED,
                       SENSOR_GRACE_S, SENSOR_WAIT_S, BLIND_SPEED, charger_turn)
from r3x.drive_space import (allowed_turn, arms_blocked, clearance, face_range, image_bearing, matrix_sectors,
                             move_allowance, open_directions, radar_bodies, FACE_WIDTH, HALF_FOV)
from r3x.adapters.esp32 import seam_merge


class Clock:
    """Fake monotonic time; waits advance it and yield briefly to reader threads."""
    def __init__(self):
        self.now = 100.

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.now += max(0., seconds)
        time.sleep(.0006)
        return False


class FakeBase:
    """V2 protocol v1 subset: hello, acks, telemetry, tofmx, finite turn/move, drive, stop."""
    def __init__(self, clock, caps=('drive', 'turn', 'move', 'stop')):
        self.clock, self.caps = clock, list(caps)
        self.lock = threading.Lock()
        self.out = deque()
        self.commands = []
        self.x = self.y = self.theta = 0.   # metres, degrees (+left)
        self.pending = None
        self.turn_scale = 1.
        self.turn_coast = .11               # Seconds the base keeps turning after the firmware ends a turn.
        self.block_after = None
        self.stuck_turns = None             # Seconds a caught spin pushes before the firmware aborts it.
        self.owner, self.state, self.charging, self.fault = 'auto', 'idle', False, None
        self.batt_mv = 12800
        self.chg_wind = 0                   # Degrees turned since plugged in (firmware 0.2.29).
        self.tof = {'fl': 3000, 'fr': 3000, 'fl_radial': 3000, 'fr_radial': 3000, 'rl': 2000, 'rr': 2000,
                    'lf': 1500, 'lb': 1500, 'rf': 1500, 'rb': 1500}
        self.front = None                   # callable -> metres to a front obstacle, or None
        self.sensors = None                 # callable -> (ToF overrides in mm, 64-zone grid in mm): shaped rooms
        self.imu_drift = 0.                 # degrees added to IMU yaw per completed turn
        self.matrix = True
        self.rear_grid = None               # 64-zone rear matrix grid in mm (sensor frame), when fitted
        self.assist_gain = 2.               # Firmware wall-steering (V2 calib.h ASSIST_GAIN), config can change it.
        self.assist_on = True               # Off for fixtures whose readings are a pose, not a room that answers motion.
        self.setpoint = None                # (lin, ang, set_at) of the last drive command.
        self.drive_mark = None
        self.rolled = 0.                    # Fraction of the pending move already rolled.
        self.closed = False
        self.last_telemetry = 0.
        # x, y is where the sensors are centred (the ring's centre). The real base turns about the
        # middle of its axle, axle_aft metres behind that, so a spin also swings the ring sideways.
        # 0 keeps the older rooms' simpler base that spins about the ring's centre.
        self.axle_aft = 0.

    def __setattr__(self, name, value):
        if name == 'theta' and getattr(self, 'axle_aft', 0.):
            # Turning about the axle carries the ring's centre round it.
            old, new = math.radians(self.theta), math.radians(value)
            object.__setattr__(self, 'x', self.x + self.axle_aft*(math.cos(new) - math.cos(old)))
            object.__setattr__(self, 'y', self.y + self.axle_aft*(math.sin(new) - math.sin(old)))
        object.__setattr__(self, name, value)

    def emit(self, **message):
        self.out.append((json.dumps({'v': 1, **message}) + '\n').encode())

    def write(self, data):
        for line in filter(None, data.decode().splitlines()):   # The firmware skips empty lines too.
            command = json.loads(line)
            with self.lock:
                self.handle(command)
        return len(data)

    def readings(self):
        tof = dict(self.tof)
        front = self.front() if self.front else None
        if front is not None:
            mm = int(max(20, front*1000))
            tof.update(fl=mm, fr=mm, fl_radial=mm, fr_radial=mm)
        grid = None
        if self.sensors:
            overrides, grid = self.sensors()
            tof.update(overrides)
        return tof, grid

    def assist(self, lin):
        """V2 firmware hallway steering (control.cpp hall_assist_correction): centre between
        the side pairs within 450 mm, lean away from what the front pair sees within 900 mm,
        push hard inside 130 mm; capped at 0.6 of max_ang. Forward drive only."""
        if lin <= .02 or not self.assist_on:
            return 0.
        tof, _ = self.readings()
        def nearest(keys, cap):
            return min([tof[k] for k in keys if tof.get(k, -1) >= 0] + [cap])
        turn = self.assist_gain * (nearest(('lf', 'lb'), 450) - nearest(('rf', 'rb'), 450)) / 1000.
        turn += max(-.25, min(.25, self.assist_gain * .7 * (nearest(('fl',), 900) - nearest(('fr',), 900)) / 1000.))
        left, right = nearest(('lf', 'lb'), 32767), nearest(('rf', 'rb'), 32767)
        if left < 130:
            turn -= 12. * (130 - left) / 1000.
        if right < 130:
            turn += 12. * (130 - right) / 1000.
        cap = .6 * math.radians(60)
        return max(-cap, min(cap, turn))

    def _drive_advance(self):
        """Roll the last drive setpoint forward to now; it expires 0.3 s after it was set."""
        if self.setpoint is None:
            return
        lin, ang, set_at = self.setpoint
        until = min(self.clock(), set_at + .3)
        dt = until - self.drive_mark
        if dt > 0:
            self.theta += math.degrees(ang + self.assist(lin)) * dt
            self._roll(lin * dt)
        self.drive_mark = until
        self.linear = lin if self.clock() < set_at + .3 else 0.

    def _finish(self, result, fraction=1.):
        seq, kind, amount = self.pending[:3]
        if kind == 'turn':
            if not self.stuck_turns:
                self.theta += amount * (fraction - self.rolled) * self.turn_scale
            # The real base coasts about 0.11 s past the end of a turn (October logs: 12
            # commanded became 16, 90 became 94-100). Only a full, unstopped turn coasts.
            duration = self.pending[4]
            if fraction >= 1. and duration and abs(amount) >= 5:
                self.theta += math.copysign(abs(amount) / duration * self.turn_coast, amount)
            # Wheel slip: odometry reads more rotation than the base made (October 3 floor logs).
            self.odom_extra = getattr(self, 'odom_extra', 0.) + amount * fraction * getattr(self, 'odom_slip', 0.)
            self.imu_offset = getattr(self, 'imu_offset', 0.) + self.imu_drift
        else:
            self._roll(amount * (fraction - self.rolled))
        self.pending = None
        self.rolled = 0.
        self.state = 'blocked' if result == 'blocked' else 'idle'
        self.emit(type='done', seq=seq, result=result, odom=self.odom())

    def _roll(self, travelled):
        """Move the base in the room, and the wheel odometry in its own (possibly slipped) frame."""
        self.x += travelled * math.cos(math.radians(self.theta))
        self.y += travelled * math.sin(math.radians(self.theta))
        wheel = math.radians(self.theta + getattr(self, 'odom_extra', 0.))
        self.odom_x = getattr(self, 'odom_x', 0.) + travelled * math.cos(wheel)
        self.odom_y = getattr(self, 'odom_y', 0.) + travelled * math.sin(wheel)

    def handle(self, command):
        self.commands.append(command)
        name, seq = command['cmd'], command['seq']
        if name == 'hello':
            self.emit(type='hello', proto=1, fw='test', caps=self.caps, boot_id=7)
        elif name == 'config':
            if isinstance(command.get('assist_gain'), (int, float)):
                self.assist_gain = float(command['assist_gain'])
            # Real firmware echoes every effective parameter: a line well over 512 bytes.
            echo = {key: 0.123456 for key in ('max_lin', 'max_ang', 'slow_zone_m', 'stop_zone_m', 'default_turn_deg',
                'default_turn_rate', 'watchdog_ms', 'drive_expiry_ms', 'manual_idle_return_secs', 'kp', 'ki', 'kd',
                'kff', 'min_duty', 'breakaway_duty', 'accel_lin', 'accel_ang', 'counts_per_meter_l',
                'counts_per_meter_r', 'track_width_m', 'assist_engage_mm', 'assist_gain')}
            self.emit(type='ack', seq=seq, accepted=True, reason=None,
                      config={**echo, 'manual_autoreturn': True, 'assist_enabled': True, 'assist_gain': self.assist_gain})
        elif name in {'turn', 'move'}:
            if self.owner == 'manual':
                self.emit(type='ack', seq=seq, accepted=False, reason='manual_override')
                return
            self.emit(type='ack', seq=seq, accepted=True, reason=None)
            if self.pending:
                self._finish('superseded', self._progress())
            self._drive_advance()
            self.setpoint = None
            amount = command['deg'] if name == 'turn' else command['dist']
            rate = command.get('rate', 45.) if name == 'turn' else command.get('speed', .2)
            duration = abs(amount) / rate
            self.pending = (seq, name, amount, self.clock(), duration)
            self.state = 'moving'
        elif name == 'stop':
            self.emit(type='ack', seq=seq, accepted=True, reason=None)
            if self.pending:
                self._finish('superseded', self._progress())
            self._drive_advance()
            self.setpoint, self.linear = None, 0.
            if self.state == 'moving':
                self.state = 'idle'
        elif name == 'drive':
            self.emit(type='ack', seq=seq, accepted=True, reason=None)
            self._drive_advance()
            self.setpoint, self.drive_mark = (command['lin'], command['ang'], self.clock()), self.clock()
            self.linear = command['lin']
            if command['lin'] or command['ang']:
                self.state = 'moving'
            elif self.state == 'moving':
                self.state = 'idle'

    def _progress(self):
        _, _, _, started, duration = self.pending
        return min(1., (self.clock() - started) / duration) if duration else 1.

    def _advance(self):
        self._drive_advance()
        if not self.pending:
            return
        seq, kind, amount, started, duration = self.pending
        if kind == 'turn' and self.stuck_turns:
            # Caught on something: no headway, until the firmware gives up (October 12: 9 s).
            if self.clock() - started >= self.stuck_turns:
                self._finish('aborted', 0.)
            return
        if kind == 'turn':
            # The IMU sees a spin as it happens, not only when it ends.
            progress = self._progress()
            self.theta += amount * (progress - self.rolled) * self.turn_scale
            self.rolled = progress
        if kind == 'move':
            # Rolled as it goes, steered by the firmware's wall assist like the real base.
            progress = self._progress()
            dt = progress * duration - self.rolled * duration
            if dt > 0:
                self.theta += math.degrees(self.assist(amount / duration if amount > 0 else 0.)) * dt
                self._roll(amount * (progress - self.rolled))
                self.rolled = progress
        if kind == 'move' and self.block_after is not None and abs(amount) > self.block_after:
            if self._progress() >= self.block_after / abs(amount):
                self._finish('blocked', self.block_after / abs(amount))
                return
        if self._progress() >= 1.:
            self._finish('completed')

    def odom(self):
        # Without slip the odometry frame is the room; with slip it is consistent only with itself.
        slipped = bool(getattr(self, 'odom_extra', 0.))
        aft = math.radians(self.theta)   # Odometry is the axle's middle, behind the ring's centre.
        return {'x': round(getattr(self, 'odom_x', 0.) if slipped else self.x - self.axle_aft*math.cos(aft), 3),
                'y': round(getattr(self, 'odom_y', 0.) if slipped else self.y - self.axle_aft*math.sin(aft), 3),
                'theta': math.radians(self.theta + getattr(self, 'odom_extra', 0.)),
                'lin': getattr(self, 'linear', 0.), 'ang': 0.}

    def read(self, size):
        time.sleep(.0005)
        with self.lock:
            self._advance()
            if time.monotonic() - self.last_telemetry > .0005:
                self.last_telemetry = time.monotonic()
                tof, grid = self.readings()
                front = self.front() if self.front else None
                self.emit(type='telemetry', state=self.state, owner=self.owner, fault=self.fault,
                          blocked_dir='front' if self.state == 'blocked' else 'none', odom=self.odom(),
                          tof_mm=tof, batt_mv=self.batt_mv, charging=self.charging,
                          chg_wind=self.chg_wind if self.charging else 0, chg_wind_max=270,
                          imu={'ok': True, 'pitch': 0, 'roll': 0, 'yaw': self.theta + getattr(self, 'imu_offset', 0.)})
                if self.matrix and grid is not None:
                    self.emit(type='tofmx', g=''.join(f'{min(max(25, v), 4095):03x}' for v in grid), rej=[4095]*8)
                elif self.matrix:
                    mm = int(max(25, front*1000)) if front is not None else 3500
                    self.emit(type='tofmx', g=f'{min(mm, 4095):03x}'*64, rej=[4095]*8)
                if self.rear_grid is not None:
                    self.emit(type='tofmx_rear', g=''.join(f'{min(v, 4095):03x}' for v in self.rear_grid),
                              rej=[4095]*8)
            lines, self.out = b''.join(self.out), deque()
        return lines

    def close(self):
        self.closed = True


class World:
    """People and objects at fixed room positions, seen through the head camera."""
    def __init__(self, base):
        self.base, self.people, self.objects = base, [], []
        self.neck = 0.   # Head angle, degrees left of the base: the camera turns with it.

    def relative(self, px, py):
        dx, dy = px - self.base.x, py - self.base.y
        heading = math.radians(self.base.theta)
        forward = dx*math.cos(heading) + dy*math.sin(heading)
        left = -dx*math.sin(heading) + dy*math.cos(heading)
        return math.hypot(forward, left), math.degrees(math.atan2(left, forward)), forward, left

    def faces(self, now):
        rows = []
        for track, identity, px, py in self.people:
            distance, bearing, _, _ = self.relative(px, py)
            bearing -= self.neck   # Camera-relative.
            if abs(bearing) >= HALF_FOV or distance < .3:
                continue
            width = FACE_WIDTH / (2*math.tan(math.radians(HALF_FOV))*distance)
            centre = .5 - bearing/(2*HALF_FOV)
            rows.append({'track_id': track, 'identity': identity, 'face_epoch': 0, 'at': now,
                         'box': [centre - width/2, .3, width, width*1.2]})
        return rows

    def detections(self):
        rows = []
        for target, label, px, py in self.objects:
            distance, bearing, _, _ = self.relative(px, py)
            if abs(bearing) >= HALF_FOV:
                continue
            width = min(.9, .3/max(distance, .2))
            centre = .5 - bearing/(2*HALF_FOV)
            rows.append({'target_id': target, 'label': label, 'box': [centre - width/2, .4, width, width], 'samples': 3})
        return rows

    def front_obstacle(self):
        values = [forward - .27 for _, _, px, py in self.objects
                  for _, _, forward, left in [self.relative(px, py)] if forward > 0 and abs(left) < .35]
        return min(values) if values else None


def base_setup(test, *, caps=None, radar=None, reflex=False):
    clock = Clock()
    fake = FakeBase(clock, caps) if caps else FakeBase(clock)
    drive = DriveBase('fake', open_port=lambda: fake, clock=clock, wait=clock.wait, radar=radar, reflex=reflex)
    # The real board may still be booting when its port opens, so Rex waits 0.3 s first; the fake
    # answers at once, and that wait was a minute of every full run.
    drive.link.open = functools.partial(drive.link.open, settle=0.)
    world = World(fake)
    drive.faces = world.faces
    drive.objects = world.detections
    fake.front = world.front_obstacle
    return clock, fake, drive, world


def settle():
    time.sleep(.03)  # Let the simulated controller publish telemetry for a changed room.


def plan(*steps, origin='requested', targets=None, clock=None):
    return DrivePlan('plan-1', tuple(steps), origin, 'test', targets or {}, (clock() if clock else 100.) + 60)


class DriveOwnerTests(unittest.TestCase):
    def start(self, **kwargs):
        self.clock, self.fake, self.drive, self.world = base_setup(self, **kwargs)
        self.drive.start()
        self.addCleanup(self.close)

    def close(self):
        if self.drive.state != 'closed':
            self.drive.close()

    def test_connect_pushes_owner_limits_heartbeats_and_stops_on_close(self):
        self.start()
        self.assertEqual(self.drive.state, 'ready')
        config_ack = next(a for a in self.drive.link.acks.values() if 'config' in a)
        self.assertGreater(len(json.dumps(config_ack)), 512)
        config = next(c for c in self.fake.commands if c['cmd'] == 'config')
        self.assertEqual(config['max_lin'], LIMITS['requested']['speed_mps'])
        self.assertEqual(config, {**CONFIG, 'v': 1, 'cmd': 'config', 'seq': config['seq']})
        deadline = time.monotonic() + 1.
        while not any(c['cmd'] == 'ping' for c in self.fake.commands) and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(any(c['cmd'] == 'ping' for c in self.fake.commands))
        self.drive.close()
        self.assertEqual(self.fake.commands[-1]['cmd'], 'stop')
        self.assertTrue(self.fake.closed)
        # Connecting never commands motion.
        self.assertFalse(any(c['cmd'] in {'turn', 'move', 'drive'} for c in self.fake.commands))

    def stall_writes(self, lost=lambda command: True):
        """Writes time out as pyserial's do when the Mac is busy: some of the line may have gone out."""
        SerialTimeoutException = type('SerialTimeoutException', (OSError,), {})
        write = self.fake.write
        def stalled(data):
            if lost(json.loads(data.decode().strip())):
                raise SerialTimeoutException('Write timeout')
            return write(data)
        self.fake.write = stalled
        return lambda: setattr(self.fake, 'write', write)

    def wait_until(self, condition):
        deadline = time.monotonic() + 5.
        while not condition() and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertTrue(condition())

    def test_a_stalled_heartbeat_does_not_cost_the_wheels_for_the_run(self):
        # December 23 (ec479ed3): one write timeout during startup, then "My wheels aren't connected"
        # ten minutes later with the controller reporting all along.
        self.start()
        rows = []
        self.drive.trace = SimpleNamespace(emit=lambda event, **row: rows.append((event, row)))
        self.drive.link.clock = lambda: 0.   # The whole stall is brief.
        free = self.stall_writes()
        self.wait_until(lambda: self.drive.link.stalls)
        free()
        self.wait_until(lambda: any(event == 'drive_link' for event, _ in rows))
        self.assertEqual(next(row['status'] for event, row in rows if event == 'drive_link'), 'recovered')
        self.assertEqual((self.drive.state, self.drive.link.failure), ('ready', None))
        self.drive.link.clock = self.clock
        settle()
        self.assertEqual(self.drive.availability(), (True, None))
        self.assertEqual(self.drive.execute(plan(DriveStep('move', meters=.3)), Cancellation()).status, 'completed')

    def test_a_command_lost_in_a_stall_is_followed_by_a_stop(self):
        # It may have arrived all the same, and the heartbeat that goes on would keep it running.
        self.start()
        self.drive.link.clock = lambda: 0.
        free = self.stall_writes(lambda command: command['cmd'] in {'move', 'stop'})
        with self.assertRaisesRegex(ProviderFailure, 'DriveWriteStalled'):
            self.drive.link.send({'cmd': 'move', 'dist': .3, 'speed': .2})
        self.assertFalse(any(c['cmd'] == 'stop' for c in self.fake.commands))
        free()
        self.wait_until(lambda: any(c['cmd'] == 'stop' for c in self.fake.commands))   # The heartbeat sent it.
        self.assertFalse(self.drive.link._stop_owed)

    def test_a_link_that_stays_stalled_fails_and_says_which(self):
        self.start()
        ticks = iter(range(1000))
        self.drive.link.clock = lambda: float(next(ticks))
        self.stall_writes()
        self.wait_until(lambda: self.drive.link.failure and self.drive.state == 'faulted')
        self.assertEqual(self.drive.availability(), (False, 'drive_link_failed'))

    def test_missing_firmware_capability_refuses_start(self):
        clock, fake, drive, _ = base_setup(self, caps=('drive', 'stop'))
        with self.assertRaisesRegex(Exception, 'DriveCapabilitiesMissing'):
            drive.start()
        drive.link.close()

    def test_turn_is_measured_but_never_backtracked(self):
        self.start()
        self.fake.turn_scale = .8   # Sensors disagree with the command; no host correction follows.
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=45.)), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        step = receipt.steps[0]
        self.assertEqual(step['commanded_deg'], 45.)
        self.assertAlmostEqual(step['measured_deg'], 36., delta=2.)
        self.assertAlmostEqual(step['odometry_deg'], 36., delta=2.)
        turns = [c for c in self.fake.commands if c['cmd'] == 'turn']
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]['rate'], 45.)

    def test_pace_slows_turns_and_moves_and_never_exceeds_the_approved_speed(self):
        # Owner, October 3: his moves need not always be the same speed, turns included.
        self.start()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=30., pace='slow'), DriveStep('move', meters=.3, pace='easy'),
                                          DriveStep('turn', degrees=-30.), DriveStep('move', meters=.3, pace='normal')), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        turns = [c['rate'] for c in self.fake.commands if c['cmd'] == 'turn']
        moves = [c['speed'] for c in self.fake.commands if c['cmd'] == 'move']
        self.assertEqual(turns, [27., 45.])
        top = LIMITS['requested']['speed_mps']   # Open floor: the room allows the paced top speed.
        self.assertEqual([round(v, 3) for v in moves], [round(.8*top, 3), top])

    def test_move_is_shortened_to_front_clearance(self):
        self.start()
        self.world.objects.append(('object-a', 'chair', 1.27, 0.))  # 1.0 m of front clearance.
        settle()
        receipt = self.drive.execute(plan(DriveStep('move', meters=1.5)), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        self.assertEqual(receipt.steps[0]['commanded_m'], .65)
        self.assertEqual(receipt.steps[0]['reason'], 'shortened_by_clearance')
        self.assertAlmostEqual(self.fake.x, .65, places=2)
        move = next(c for c in self.fake.commands if c['cmd'] == 'move')
        self.assertLessEqual(move['speed'], LIMITS['requested']['speed_mps'])

    def test_rear_matrix_frames_shorten_a_reverse_through_the_real_link(self):
        self.start()
        grid = [4000]*64
        for row in (3, 4, 5):
            grid[row*8+2] = 700                                     # A chair leg 0.7 m behind.
        self.fake.rear_grid = grid
        settle()
        receipt = self.drive.execute(plan(DriveStep('move', meters=-1.)), Cancellation())
        self.assertEqual(receipt.steps[0]['commanded_m'], -.4)
        self.assertEqual(receipt.steps[0]['reason'], 'shortened_by_clearance')

    def test_blocked_move_ends_the_plan_as_partial(self):
        self.start()
        self.fake.block_after = .3
        receipt = self.drive.execute(plan(DriveStep('move', meters=1.), DriveStep('turn', degrees=90.)), Cancellation())
        self.assertEqual(receipt.status, 'partial')
        self.assertEqual([s['status'] for s in receipt.steps], ['blocked'])
        self.assertAlmostEqual(receipt.travelled_m, .3, places=2)
        self.assertFalse(any(c['cmd'] == 'turn' for c in self.fake.commands))
        # October 10: a move that did not go as asked keeps the clearance that decided it.
        self.assertIn('path_m', receipt.steps[0]['clearance_m'])

    def test_swing_check_refuses_a_turn_that_sweeps_an_arm_into_a_shelf(self):
        self.start()
        self.fake.tof.update(lb=100, rl=300, rr=300)   # Shelf behind-left; no room to back up.
        self.world.objects.append(('wall', 'wall', .7, 0.))   # Nor to pull forward.
        settle()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=90.)), Cancellation())
        self.assertEqual(receipt.status, 'refused')
        self.assertIn('turn_path_blocked', receipt.reason)
        self.assertFalse(any(c['cmd'] == 'turn' for c in self.fake.commands))

    def test_social_turn_refuses_without_banking_or_backing_up_for_room(self):
        from dataclasses import replace
        self.start()
        self.fake.tof['lb'] = 100
        settle()
        request = plan(DriveStep('turn', degrees=55., pace='easy'), origin='self_initiated')
        receipt = self.drive.execute(replace(request, turn_in_place_only=True), Cancellation())
        self.assertEqual(receipt.status, 'refused')
        self.assertIn('turn_path_blocked', receipt.reason)
        self.assertFalse(any(c['cmd'] in ('turn', 'move', 'drive') for c in self.fake.commands))

    def test_blocked_turn_backs_up_to_earn_room_then_turns(self):
        self.start()
        self.fake.tof['lb'] = 100
        self.world.objects.append(('wall', 'wall', .7, 0.))   # No open floor ahead to bank into.
        original = self.fake.handle
        def handle(command):
            if command['cmd'] == 'move':
                self.fake.tof['lb'] = 1500   # Backing away clears the shelf.
            original(command)
        self.fake.handle = handle
        settle()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=90.)), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        self.assertLess(receipt.steps[0]['escape']['commanded_m'], 0)
        self.assertEqual([c['cmd'] for c in self.fake.commands if c['cmd'] in {'move', 'turn'}], ['move', 'turn'])

    def test_approach_banks_forward_off_a_bookshelf_behind_instead_of_spinning(self):
        # October 12: back to a pass-through bookshelf, "come here" spun him into it. The rear
        # sensors read the wall past the shelf; the floor ahead was open.
        self.start()
        self.fake.tof.update(rl=550, rr=550)
        bearing = math.radians(40)
        self.world.people.append(('face-1', 'person-1', 2.5*math.cos(bearing), 2.5*math.sin(bearing)))
        settle()
        targets = {'face-1': {'target_id': 'face-1', 'kind': 'face', 'person_id': 'person-1'}}
        trace = []
        self.drive.trace = type('Trace', (), {'emit': lambda _, event, **row: trace.append(row)})()
        receipt = self.drive.execute(plan(DriveStep('approach', target='face-1'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        wheels = [c for c in self.fake.commands if c['cmd'] in {'turn', 'move', 'drive'} and (c.get('lin') or c['cmd'] != 'drive')]
        self.assertEqual(wheels[0]['cmd'], 'drive')            # Rolled forward first, no spin on the spot.
        self.assertFalse(any(c['cmd'] == 'turn' for c in self.fake.commands))
        self.assertFalse(any(c['cmd'] == 'drive' and c['lin'] < 0 for c in self.fake.commands))
        bank = next(row for row in trace if row.get('banked'))
        self.assertEqual(bank['banked'], 'something_close_behind')
        self.assertEqual(bank['status'], 'completed')
        self.assertGreater(bank['turned_deg'], 30.)
        self.assertLess(bank['travelled_m'], .5)
        self.assertEqual(bank['clearance_m']['rear_m'], .55)   # What the sensors saw is in the log.
        self.assertGreaterEqual(receipt.travelled_m, bank['travelled_m'])
        distance = math.hypot(2.5*math.cos(bearing) - self.fake.x, 2.5*math.sin(bearing) - self.fake.y)
        self.assertLess(distance, 1.35)

    def test_a_turn_with_open_space_behind_still_spins_on_the_spot(self):
        self.start()
        bearing = math.radians(40)
        self.world.people.append(('face-1', 'person-1', 2.5*math.cos(bearing), 2.5*math.sin(bearing)))
        settle()
        targets = {'face-1': {'target_id': 'face-1', 'kind': 'face', 'person_id': 'person-1'}}
        receipt = self.drive.execute(plan(DriveStep('approach', target='face-1'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertEqual(next(c for c in self.fake.commands if c['cmd'] in {'turn', 'move', 'drive'})['cmd'], 'turn')

    def test_a_spin_caught_on_something_stops_within_two_seconds_and_banks_the_rest(self):
        self.start()
        self.fake.stuck_turns = 9.   # The firmware would push this long before aborting.
        sent = {}
        original = self.fake.handle
        def handle(command):
            sent.setdefault(command['cmd'], self.clock())
            if command['cmd'] == 'drive' and command['lin'] > 0:
                self.fake.stuck_turns = None   # Rolling forward frees him.
            original(command)
        self.fake.handle = handle
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=90.)), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertLess(sent['stop'] - sent['turn'], 2.6)
        step = receipt.steps[0]
        self.assertEqual(step['stalled_spin']['reason'], 'turn_stalled')
        self.assertEqual(step['banked'], 'spin_stalled')
        self.assertAlmostEqual(self.fake.theta, 90., delta=8.)
        self.assertGreater(receipt.travelled_m, 0.)

    def test_a_caught_spin_with_no_room_ahead_backs_up_once_then_reports_it(self):
        self.start()
        self.fake.stuck_turns = 9.
        self.world.objects.append(('wall', 'wall', .7, 0.))
        settle()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=90.)), Cancellation())
        self.assertEqual(receipt.status, 'partial', receipt)   # Backed up, but the turn never came free.
        step = receipt.steps[0]
        self.assertEqual(step['status'], 'blocked')
        self.assertEqual(step['reason'], 'turn_stalled')
        self.assertLess(step['escape']['commanded_m'], 0)
        self.assertEqual([c['cmd'] for c in self.fake.commands if c['cmd'] in {'move', 'turn', 'drive'}],
                         ['turn', 'move', 'turn'])

    def test_a_turn_that_got_there_without_its_done_is_completed_not_stalled(self):
        # November 15 (7261d8ce): an 18.9 degree turn measured 24.2, the firmware never reported done,
        # and "slight left, then down the hall" ended as a stalled turn.
        self.start()
        self.fake.turn_scale = 1.25
        fake, real = self.fake, self.fake._finish
        def finish(result, fraction=1.):
            if fake.pending and fake.pending[1] == 'turn' and result == 'completed':
                fake.theta += fake.pending[2] * (fraction - fake.rolled) * fake.turn_scale
                fake.pending, fake.rolled, fake.state = None, 0., 'idle'
                return   # Turned all the way, and the done is lost.
            real(result, fraction)
        fake._finish = finish
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=20.)), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertNotEqual(receipt.steps[0].get('reason'), 'turn_stalled')

    def test_a_turn_stalled_short_of_its_angle_still_stops(self):
        self.start()
        self.fake.turn_scale = .5
        fake, real = self.fake, self.fake._finish
        def finish(result, fraction=1.):
            if fake.pending and fake.pending[1] == 'turn' and result == 'completed':
                fake.theta += fake.pending[2] * (fraction - fake.rolled) * fake.turn_scale
                fake.pending, fake.rolled, fake.state = None, 0., 'idle'
                return
            real(result, fraction)
        fake._finish = finish
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=40.)), Cancellation())
        self.assertIn('turn_stalled', json.dumps(receipt.steps), receipt)

    def test_in_a_doorway_the_straightening_turn_does_not_steer_into_the_other_jamb(self):
        # November 15 (7261d8ce): the right jamb in the path turned him 8 degrees left with the left
        # jamb 0.23 m away; the crawl then stopped 6 cm from it.
        self.start()
        self.fake.tof.update(lf=230, lb=600)            # The left jamb beside his front corner.
        settle()
        doorway = {'path_left_m': 3.5, 'path_center_m': 1.46, 'path_right_m': .56, 'left_m': .23, 'right_m': .3}
        self.assertEqual(self.drive._wall_turn(doorway, .8), 0.)
        self.fake.tof.update(lf=600, lb=230)            # Close only behind: the corner swings clear.
        settle()
        self.assertGreater(self.drive._wall_turn(doorway, .8), 0.)   # Turns away from the right jamb as before.

    def test_imu_drift_without_odometry_agreement_is_not_corrected(self):
        self.start()
        self.fake.imu_drift = 11.   # IMU says the right turn fell 11 degrees short; wheels disagree.
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=-20.)), Cancellation())
        step = receipt.steps[0]
        self.assertNotIn('correction', step)
        self.assertAlmostEqual(step['odometry_deg'], -20., delta=1.)
        self.assertAlmostEqual(step['measured_deg'], -9., delta=1.)
        self.assertEqual(len([c for c in self.fake.commands if c['cmd'] == 'turn']), 1)

    def test_charging_gamepad_and_a_silent_ring_refuse_before_motion(self):
        self.start()
        ring = dict(self.fake.tof)
        for change, reason in ((lambda: setattr(self.fake, 'charging', True), 'charging'),
                               (lambda: setattr(self.fake, 'owner', 'manual'), 'gamepad_in_control'),
                               (lambda: setattr(self.fake, 'tof', {k: -1 for k in ring}), 'radial_ring_unavailable')):
            self.fake.charging, self.fake.owner, self.fake.tof = False, 'auto', dict(ring)
            change()
            self.clock.wait(1.2)
            time.sleep(.02)
            receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
            self.assertEqual((receipt.status, receipt.reason), ('refused', reason))
        self.assertFalse(any(c['cmd'] in {'turn', 'move'} for c in self.fake.commands))

    def test_a_silent_depth_grid_drives_slowly_on_the_ring(self):
        # Owner, November 24: "if the 8x8 arrays are down, he can still drive but at a slower pace."
        self.start()
        self.fake.matrix = False
        self.clock.wait(1.2)
        settle()
        self.assertEqual(self.drive.availability(), (True, None))
        offered = self.drive.context('requested')
        self.assertTrue(offered['available'])
        self.assertIn('chair legs', offered['depth_grid_out'])
        receipt = self.drive.execute(plan(DriveStep('move', meters=.5), clock=self.clock), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        speeds = [c['speed'] for c in self.fake.commands if c['cmd'] == 'move'] + \
                 [c['lin'] for c in self.fake.commands if c['cmd'] == 'drive' and c.get('lin')]
        self.assertTrue(speeds)
        self.assertLessEqual(max(speeds), BLIND_SPEED + 1e-6)
        self.fake.matrix = True      # Back: full speed again.
        self.clock.wait(.2)
        settle()
        self.assertNotIn('depth_grid_out', self.drive.context('requested'))

    def test_a_silent_depth_grid_with_a_front_beam_out_refuses(self):
        self.start()
        self.fake.matrix = False
        self.fake.tof = {**self.fake.tof, 'fr_radial': -1, 'fr': -1}
        self.clock.wait(1.2)
        settle()
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
        self.assertEqual(receipt.steps[0]['reason'], 'front_clearance_unknown')
        self.assertFalse(any(c['cmd'] in {'move', 'drive'} and (c.get('dist') or c.get('lin')) for c in self.fake.commands))

    def dropout(self):
        """Readings were good a moment ago, then the ring goes quiet (owner, November 21)."""
        self.start()
        settle()
        self.assertEqual(self.drive.availability(), (True, None))
        rows = []
        self.drive.trace = type('Trace', (), {'emit': lambda _, event, **row: rows.append((event, row))})()
        self.ring = dict(self.fake.tof)
        self.fake.tof = {k: -1 for k in self.ring}
        self.clock.wait(1.2)
        settle()
        return rows

    def test_a_momentary_sensor_dropout_is_waited_out_then_he_drives(self):
        # Run b9f6091f: sensors stalled half a second before "down the hall"; Rex refused
        # and they were back within 12 s. He now waits for them instead.
        rows = self.dropout()
        offered = self.drive.context('requested')
        self.assertTrue(offered['available'])
        self.assertIn('radial_ring_unavailable', offered['sensor_recovering'])
        back_at, before = self.clock() + 3., []
        def recover():
            while self.clock() < back_at:
                time.sleep(.001)
            before.extend(c['cmd'] for c in self.fake.commands)
            self.fake.tof = dict(self.ring)
        threading.Thread(target=recover, daemon=True).start()
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        waits = [row for event, row in rows if event == 'drive_sensor_wait']
        self.assertEqual(waits[-1]['outcome'], 'recovered')
        self.assertGreaterEqual(waits[-1]['seconds'], 3.)
        self.assertFalse({'turn', 'move', 'drive'} & set(before))   # Nothing moved before the readings were back.

    def test_a_dropout_that_stays_out_is_refused_without_moving(self):
        rows = self.dropout()
        started = self.clock()
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('refused', 'radial_ring_unavailable'))
        self.assertLessEqual(self.clock() - started, SENSOR_WAIT_S + 1.)
        self.assertEqual([row['outcome'] for event, row in rows if event == 'drive_sensor_wait'][-1], 'still_out')
        self.assertFalse(any(c['cmd'] in {'turn', 'move', 'drive'} for c in self.fake.commands))

    def test_an_old_dropout_is_told_as_a_lockout_at_once(self):
        self.dropout()
        self.clock.wait(SENSOR_GRACE_S + 1.)
        settle()
        offered = self.drive.context('requested')
        self.assertEqual((offered['available'], offered['unavailable_reason']), (False, 'radial_ring_unavailable'))
        self.assertNotIn('sensor_recovering', offered)
        self.assertFalse(self.drive.context('self_initiated')['available'])

    def test_unplugged_surface_charge_releases_on_next_telemetry(self):
        self.start()
        self.fake.batt_mv = 13610  # Recorded fresh-pack surface-charge trap.
        self.fake.charging = True
        settle()
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('refused', 'charging'))
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))

        # Firmware has completed discharge proof or accepted an operator assertion.
        # Host must not add voltage-decay time or another release timer.
        self.fake.charging = False
        settle()
        self.assertEqual(self.drive.availability(), (True, None))
        receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
        self.assertEqual(receipt.status, 'completed')

    def test_on_the_charger_his_own_turn_runs_in_place_within_the_cord_limit(self):
        # Owner, December 6: "I'd like the robot to be able to turn 270 degrees max while plugged in" ...
        # "no driving, only in-place turns".
        self.start()
        self.fake.charging = True
        settle()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=60.), clock=self.clock), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        turns = [c for c in self.fake.commands if c['cmd'] == 'turn']
        self.assertGreater(turns[-1]['deg'], 0.)
        self.assertFalse(any(c['cmd'] == 'move' or c['cmd'] == 'drive' and c['lin'] for c in self.fake.commands))
        self.fake.chg_wind = 230   # Left would wind past 270: he goes the other way round to the same heading.
        settle()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=60.), clock=self.clock), Cancellation())
        self.assertLess([c for c in self.fake.commands if c['cmd'] == 'turn'][-1]['deg'], -250.)
        self.assertIn('other way round', receipt.steps[0]['cord_limit'])

    def test_on_the_charger_travel_and_his_own_plans_stay_refused(self):
        self.start()
        self.fake.charging = True
        settle()
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=60.), DriveStep('move', meters=.3),
                                          clock=self.clock), Cancellation())
        self.assertEqual((receipt.status, receipt.reason), ('refused', 'charging'))
        offered = self.drive.context('self_initiated')
        self.assertEqual((offered['available'], offered['unavailable_reason']), (False, 'charging'))
        self.assertFalse(any(c['cmd'] in {'turn', 'move'} for c in self.fake.commands))

    def test_charger_turn_picks_the_way_round_that_keeps_the_cord(self):
        self.assertEqual(charger_turn(90., 0, 270), 90.)
        self.assertEqual(charger_turn(90., 200, 270), -270.)      # Same heading, unwinding.
        self.assertEqual(charger_turn(-90., 268, 270), -90.)
        self.assertEqual(charger_turn(360., 0, 270), 265.)        # A full spin is cut short.
        self.assertIsNone(charger_turn(360., 265, 270))           # Nothing left that way.

    def test_charger_voltage_backstop_refuses_even_before_firmware_latches(self):
        self.start()
        for mv in (14000, 14200):
            with self.subTest(mv=mv):
                self.fake.batt_mv = mv
                settle()
                receipt = self.drive.execute(plan(DriveStep('move', meters=.3), clock=self.clock), Cancellation())
                self.assertEqual((receipt.status, receipt.reason), ('refused', 'charging'))
        self.assertFalse(any(c['cmd'] == 'move' for c in self.fake.commands))

    def test_stop_halts_a_running_plan_and_commands_a_stop(self):
        self.start()
        result = {}
        worker = threading.Thread(target=lambda: result.update(r=self.drive.execute(
            plan(DriveStep('move', meters=1.5)), Cancellation())))
        worker.start()
        deadline = time.monotonic() + 2
        while not any(c['cmd'] == 'move' for c in self.fake.commands) and time.monotonic() < deadline:
            time.sleep(.005)
        self.drive.cancel()
        worker.join(3)
        self.assertEqual(result['r'].status, 'cancelled')
        self.assertIn('stop', [c['cmd'] for c in self.fake.commands[self.fake.commands.index(
            next(c for c in self.fake.commands if c['cmd'] == 'move')):]])
        self.assertLess(self.fake.x, 1.5)

    def test_face_step_turns_to_the_camera_bearing(self):
        self.start()
        self.world.people.append(('face-1', None, 2., math.tan(math.radians(20))*2.))  # ~20 degrees left
        targets = {'face-1': {'target_id': 'face-1', 'kind': 'face', 'person_id': None}}
        receipt = self.drive.execute(plan(DriveStep('face', target='face-1'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        self.assertAlmostEqual(self.fake.theta, 20., delta=6.)
        self.assertEqual(receipt.steps[0]['faces_visible_after'], 1)

    def test_introduction_ignores_a_tiny_picture_but_stops_for_a_second_person(self):
        from r3x.portrait import closer_target
        from tests.test_group_identity import guest
        self.start()
        self.world.people.extend([('face-a', None, 2.6, 0.), ('wall', None, 3., .4)])
        width = 21
        self.drive.faces = lambda now: [dict(f, face_width_px=width if f['track_id']=='wall' else 81)
                                        for f in self.world.faces(now)]
        context = dict(faces=[guest(), dict(guest(), track_id='wall', face_width_px=21)],
                       drive=self.drive.context('requested'))
        target = closer_target(context)
        self.assertIsNotNone(target)
        trip = plan(DriveStep('approach', target='face-a', pace='slow', stop_at_m=1.2),
                    targets={'face-a':dict(target, require_same_track=True)}, origin='self_initiated')
        self.assertIsNotNone(self.drive._resolve('face-a', trip, self.clock()))
        width = 90
        self.assertIsNone(self.drive._resolve('face-a', trip, self.clock()))

    def test_introduction_approach_stops_when_a_different_face_replaces_the_target(self):
        self.start()
        self.world.people.append(('face-1', None, 2.6, 0.))
        handle = self.fake.handle
        def switch(command):
            handle(command)
            if self.fake.x > .15:
                self.world.people[:] = [('face-2', None, 2.6, 0.)]
        self.fake.handle = switch
        targets = {'face-1': {'target_id':'face-1', 'kind':'face', 'bearing_deg':0., 'require_same_track':True}}
        trip = plan(DriveStep('approach', target='face-1', pace='slow', stop_at_m=1.2),
                    targets=targets, origin='self_initiated')
        receipt = self.drive.execute(trip, Cancellation())
        self.assertEqual(receipt.steps[0]['reason'],'introduction_face_lost',receipt)
        self.assertGreater(self.fake.x,.1)
        self.assertLess(self.fake.x,.4)
        self.assertEqual(self.fake.commands[-1]['cmd'],'stop')

    def test_person_approach_stops_near_the_requested_standoff(self):
        self.start()
        self.world.people.append(('face-1', 'person-1', 2.6, 0.))
        targets = {'face-1': {'target_id': 'face-1', 'kind': 'face', 'person_id': 'person-1'}}
        receipt = self.drive.execute(plan(DriveStep('approach', target='face-1'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        distance = math.hypot(2.6 - self.fake.x, self.fake.y)
        self.assertGreater(distance, 1.1)   # About 4 ft (owner, October 25).
        self.assertLess(distance, 1.45)
        self.assertEqual(self.fake.commands[-1]['cmd'], 'stop')
        self.assertTrue(all(c['lin'] <= LIMITS['requested']['speed_mps'] for c in self.fake.commands if c['cmd'] == 'drive'))

    def test_person_approach_speeds_up_gradually_and_slows_early(self):
        # Owner, October 25: one speed and then a late stop looked threatening.
        self.start()
        self.world.people.append(('face-1', 'person-1', 3.5, 0.))
        targets = {'face-1': {'target_id': 'face-1', 'kind': 'face', 'person_id': 'person-1'}}
        rolled, handle = [], self.fake.handle
        def recording(command):
            handle(command)
            if command['cmd'] == 'drive' and command['lin'] > 0:
                rolled.append((self.fake.x, command['lin']))
        self.fake.handle = recording
        receipt = self.drive.execute(plan(DriveStep('approach', target='face-1'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertLessEqual(rolled[0][1], .05)             # Sets off slowly,
        self.assertLess(max(b - a for (_, a), (_, b) in zip(rolled, rolled[1:])), .03)   # never jumps up,
        full = [x for x, lin in rolled if lin >= .24]
        self.assertGreater(full[0], .2)                     # reaches full speed only after rolling a while,
        self.assertGreater(self.fake.x - full[-1], .3)      # and starts slowing well before he stops.

    def recorded_drive(self):
        rolled, handle = [], self.fake.handle
        def recording(command):
            handle(command)
            if command['cmd'] == 'drive' and command['lin'] > 0:
                rolled.append((self.fake.x, command['lin']))
        self.fake.handle = recording
        return rolled

    def test_toward_a_person_he_is_fast_only_while_they_are_well_off(self):
        # Owner, November 24: Jeremy Thomas was startled by Rex rolling 1.35 m at him at about 0.43 m/s
        # (November 15, run f15e7ec1). Fast with room to spare, a little slower heading toward a person.
        self.start()
        self.world.people.append(('face-1', 'person-1', 5.5, 0.))
        targets = {'face-1': {'target_id': 'face-1', 'kind': 'face', 'person_id': 'person-1'}}
        rolled = self.recorded_drive()
        receipt = self.drive.execute(plan(DriveStep('approach', target='face-1'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        stop_x = self.fake.x
        self.assertGreater(max(lin for _, lin in rolled), PERSON_SPEED + .08)       # Far off: full speed.
        near = [lin for x, lin in rolled if stop_x - x <= PERSON_SLOW_WITHIN_M - .3]
        self.assertTrue(near)
        self.assertLessEqual(max(near), PERSON_SPEED + .005)                        # Near them: slower.
        at = [lin for x, lin in rolled if 1.2 <= stop_x - x <= 1.5]                # Where Jeremy's began.
        self.assertTrue(at and max(at) <= PERSON_SPEED + .005, at)
        last = [lin for x, lin in rolled if stop_x - x <= .5]
        self.assertLessEqual(max(last), .22)                                        # And easing out early.

    def test_toward_a_voice_with_no_face_yet_he_rolls_at_the_speed_for_people(self):
        self.start()
        rolled = self.recorded_drive()
        self.drive._origin, self.drive._pace = 'requested', 1.
        moved, outcome = self.drive._toward_voice(plan(DriveStep('move', meters=2.)), Cancellation(), 2.)
        self.assertGreater(moved, 1.5)
        self.assertLessEqual(max(lin for _, lin in rolled), PERSON_SPEED + .005)

    def test_object_approach_arrives_at_the_front_standoff_not_a_collision(self):
        self.start()
        self.world.objects.append(('object-dog', 'dog', 2., 0.))
        targets = {'object-dog': {'target_id': 'object-dog', 'kind': 'object', 'label': 'dog'}}
        receipt = self.drive.execute(plan(DriveStep('approach', target='object-dog'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertGreater(self.world.front_obstacle(), .2)

    def test_find_person_turns_toward_radar_bodies_before_sweeping(self):
        radar = FakeRadar()
        self.start(radar=radar)
        radar.bodies_list = [{'target_id': 'radar:-120', 'bearing_deg': -120., 'range_m': 2., 'confidence': .7,
                              'moving': True, 'frames': 5}]
        self.world.people.append(('face-9', None, -1., -1.73))   # behind on the right, ~-120 degrees
        receipt = self.drive.execute(plan(DriveStep('find_person')), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        first = next(c for c in self.fake.commands if c['cmd'] == 'turn')
        self.assertLess(first['deg'], -100)
        self.assertEqual(receipt.steps[0]['reason'], 'person_in_view')

    def test_radar_approach_turns_then_approaches_the_face_it_finds(self):
        radar = FakeRadar()
        self.start(radar=radar)
        radar.bodies_list = [{'target_id': 'radar:+150', 'bearing_deg': 150., 'range_m': 2.5, 'confidence': .6,
                              'moving': True, 'frames': 4}]
        self.world.people.append(('face-2', None, -2.6, 1.5))
        targets = {'radar:+150': {'target_id': 'radar:+150', 'kind': 'radar_body', 'bearing_deg': 150., 'range_m': 2.5}}
        receipt = self.drive.execute(plan(DriveStep('approach', target='radar:+150'), targets=targets), Cancellation())
        self.assertEqual(receipt.status, 'completed', receipt)
        self.assertLess(math.hypot(-2.6 - self.fake.x, 1.5 - self.fake.y), 1.5)

    def test_flinch_needs_radial_corroboration_and_backs_off_within_rear_room(self):
        self.start()
        flinch = Flinch()
        open_front = {'fl': .9, 'fr': .9, 'fl_radial': .9, 'fr_radial': None}
        self.assertFalse(flinch.observe(open_front, 0.))
        matrix_only = {'fl': .15, 'fr': .9, 'fl_radial': .9, 'fr_radial': None}
        self.assertFalse(any(flinch.observe(matrix_only, t) for t in (1., 2., 3., 4.)))
        self.drive.flinch = Flinch()
        for _ in range(2):
            self.drive.tick_reflex()
        self.fake.tof.update(fl=150, fr=150, fl_radial=150)
        receipts = []
        for _ in range(4):
            self.clock.wait(1.)
            settle()
            receipts.append(self.drive.tick_reflex())
        receipt = next(r for r in receipts if r)
        self.assertEqual(receipt.status, 'completed')
        move = next(c for c in self.fake.commands if c['cmd'] == 'move')
        self.assertAlmostEqual(move['dist'], -.3)


class FakeRadar:
    def __init__(self):
        self.bodies_list = []

    def bodies(self, window=1.5):
        return list(self.bodies_list)


class ArmParkTests(unittest.TestCase):
    def test_arm_parks_and_neck_centers_before_wheels_then_returns_to_rest(self):
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        from r3x.servo_poses import AWAKE_ARMS, DRIVE_ARMS, PARK, POKER, POKER_DRIVE, POKER_UP, REST
        servo_clock, port = ServoClock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=servo_clock, wait=servo_clock.wait)
        robot.owner.wait = servo_clock.wait
        robot.start()
        self.addCleanup(robot.close)
        clock, fake, drive, world = base_setup(self)
        drive.start()
        self.addCleanup(drive.close)
        drive.servos = robot
        seen = {}
        original = fake.handle
        def handle(command):
            if command['cmd'] == 'turn' and 'throttle' not in seen:
                seen['throttle'] = {ch: port.pose[ch] for ch, _ in PARK}
                seen['neck'] = port.pose[0]
                seen['arms'] = {ch: port.pose[ch] for ch, _ in DRIVE_ARMS + POKER_DRIVE}
            original(command)
        fake.handle = handle
        receipt = drive.execute(plan(DriveStep('turn', degrees=30.)), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        self.assertEqual(seen['throttle'], dict(PARK))
        self.assertEqual(seen['neck'], 5472)
        self.assertEqual(seen['arms'], dict(DRIVE_ARMS + POKER_DRIVE))   # The whole stance, before the wheels.
        robot._arm_return.join(5)
        self.assertEqual({ch: port.pose[ch] for ch, _ in REST}, dict(REST))
        # October 10: the poker arm and hero elbow come back to their awake mid points too.
        self.assertEqual({ch: port.pose[ch] for ch in (4, 6)}, dict(AWAKE_ARMS))
        self.assertEqual({ch: port.pose[ch] for ch in POKER}, dict(POKER_UP))
        self.assertFalse(robot.owner.held_channels & {0, 4, 6, 8, 9, 10, 12, 13})


class ArmFixture:
    """Owner, October 11: an arm with something within its reach stays tucked after a drive."""
    guard_at_wake = False

    def setUp(self):
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        servo_clock, self.port = ServoClock(), PulsePort()
        self.robot = RobotServos('fake', open_port=lambda: self.port, clock=servo_clock, wait=servo_clock.wait,
                                  arm_guard=self.guard_at_wake)
        self.robot.owner.wait = servo_clock.wait
        self.robot.start()
        self.addCleanup(self.robot.close)
        self.clock, self.fake, self.drive, self.world = base_setup(self)
        # Each check advances the clearance loop explicitly against its synthetic clock.
        self.drive._arm_clearance_loop = lambda: None
        self.drive.start()
        self.addCleanup(self.drive.close)
        self.drive.servos = self.robot

    def pose(self, channels):
        return {ch: self.port.pose[ch] for ch in channels}


class ArmClearanceTests(ArmFixture, unittest.TestCase):
    def drive_and_return(self):
        receipt = self.drive.execute(plan(DriveStep('turn', degrees=30.)), Cancellation())
        self.assertEqual(receipt.status, 'completed')
        self.robot._arm_return.join(5)

    def test_something_behind_on_the_left_keeps_the_poker_arm_raised_until_it_is_clear(self):
        from r3x.servo_poses import AWAKE_ARMS, DRIVE_ARMS, POKER, POKER_DRIVE, POKER_NEAR_OBSTACLE, POKER_UP, REST, THROTTLE
        self.fake.tof.update(rl=400)   # Owner, December 11: 0.4 m at the rear-left sensor, inside the 0.5 m keep-clear.
        settle()
        self.drive_and_return()
        self.assertEqual(self.pose((6, *POKER)), {6: dict(DRIVE_ARMS)[6], **dict(POKER_DRIVE)})
        self.assertEqual(self.pose(THROTTLE), dict(REST))              # The front is open: the throttle comes out.
        self.assertEqual(self.pose((4,)), {4: dict(AWAKE_ARMS)[4]})    # The hero elbow always returns.
        self.assertEqual(self.robot.kept_arms, {'poker'})
        self.assertEqual(self.drive.tick_arm_clearance(), None)       # Still blocked: nothing moves.
        # Owner, November 24: beside the obstacle the elbow comes out only to 1778 us and the
        # forearm stays within 1508-1668 us; the swing stays put and the arm stays kept.
        out = self.robot.owner.execute(ServoRequestFor(self.robot, 'poker_out'), Cancellation())
        self.assertEqual(out.status, 'pulses_reached')
        self.assertEqual(self.pose((6, *POKER)), {6: dict(DRIVE_ARMS)[6], 12: POKER_NEAR_OBSTACLE[12][1], 13: POKER_NEAR_OBSTACLE[13][0]})
        self.assertEqual(self.robot.kept_arms, {'poker'})
        self.assertTrue({6, *POKER} <= self.robot.owner.held_channels)   # Idle and talking leave it.
        self.drive_and_return()   # A drive still parks it all the way, and it stays there after.
        self.assertEqual(self.pose((6, *POKER)), {6: dict(DRIVE_ARMS)[6], **dict(POKER_DRIVE)})
        self.assertEqual(self.robot.kept_arms, {'poker'})
        self.fake.tof.update(rl=2000)
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())            # Clear, but not yet for long enough.
        self.clock.now += 2.
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'poker'})
        self.robot._arm_return.join(5)
        self.assertEqual(self.pose((6, *POKER)), {6: dict(AWAKE_ARMS)[6], **dict(POKER_UP)})
        self.assertEqual(self.robot.kept_arms, frozenset())
        self.assertFalse(self.robot.owner.held_channels & {6, *POKER})

    def test_something_close_in_front_keeps_the_throttle_parked(self):
        from r3x.servo_poses import AWAKE_ARMS, PARK, POKER, POKER_UP, THROTTLE
        # Owner, November 20: the folded awake throttle needs only 0.3 m at the front right.
        self.fake.front = lambda: .25    # Something 10 in in front of the sensors, wherever he faces.
        settle()
        self.drive_and_return()
        self.assertEqual(self.pose(THROTTLE), dict(PARK))
        self.assertEqual(self.pose((6, *POKER)), {6: dict(AWAKE_ARMS)[6], **dict(POKER_UP)})
        self.assertEqual(self.robot.kept_arms, {'throttle'})
        self.assertTrue(set(THROTTLE) <= self.robot.owner.held_channels)   # Idle and talking leave it.

    def test_a_cabinet_close_ahead_keeps_the_throttle_in_though_its_front_right_reads_open(self):
        # Run 3010103e (owner, November 27): the kitchen look-around ended facing a cabinet 12-15 cm ahead of his
        # left and middle; the front-right beam saw nothing and the depth matrix's right band nothing, so the arm
        # came out beside the cabinet and swung toward it as he spoke.
        from r3x.servo_poses import PARK, THROTTLE
        grid = [3500] * 64
        for row in range(2, 6):
            for col in range(5):
                grid[row * 8 + col] = 140 if col < 3 else 150
        self.fake.sensors = lambda: ({'fl': 150, 'fl_radial': 150, 'fr': 4000, 'fr_radial': 4000}, grid)
        rows = []
        self.drive.trace = type('Trace', (), {'emit': lambda _, event, **row: rows.append((event, row))})()
        settle()
        receipt = self.drive.execute(plan(DriveStep('move', meters=-.1)), Cancellation())   # Backing up: the way is clear.
        self.assertEqual(receipt.status, 'completed', receipt)
        self.robot._arm_return.join(5)
        self.assertEqual(self.pose(THROTTLE), dict(PARK))
        self.assertIn('throttle', self.robot.kept_arms)
        kept = [row for event, row in rows if event == 'arm_clearance']
        self.assertEqual(kept[-1]['status'], 'kept_parked')
        self.assertAlmostEqual(kept[-1]['ahead_m'], .15, places=2)     # What kept it in is in the log.
        self.assertGreater(kept[-1]['front_right_m'], 3.)

    def test_the_wake_leaves_the_arms_in_until_their_space_reads_clear(self):
        # Owner, November 17: at the wake the poker arm came out into something beside him (runs
        # e7d8c980 and ec829d6b moved its elbow and wrist out before the wheels were connected).
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        from r3x.servo_poses import AWAKE_ARMS, PARK, POKER, POKER_PARK, POKER_UP, REST, THROTTLE
        clock, port = ServoClock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait, arm_guard=True)
        robot.owner.wait = clock.wait
        robot.start()
        self.addCleanup(robot.close)
        self.assertEqual(robot.owner.state, 'active')                  # The rest of the wake ran.
        pose = lambda channels: {ch: port.pose[ch] for ch in channels}
        self.assertEqual(pose(THROTTLE), dict(PARK))                   # Both arms where they slept.
        self.assertEqual(pose(POKER), dict(POKER_PARK))
        self.assertEqual(robot.kept_arms, {'poker', 'throttle'})
        self.assertTrue({6, *POKER, *THROTTLE} <= robot.owner.held_channels)   # Idle and talking leave them.
        out = robot.owner.execute(ServoRequestFor(robot, 'throttle_high_five'), Cancellation())
        self.assertEqual(out.status, 'rejected')
        self.drive.servos = robot
        self.fake.tof.update(rl=400, rl_radial=400, rr_radial=2000)   # Something 0.4 m behind his left; the front is open.
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.clock.now += 2.
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'throttle'})
        robot._arm_return.join(5)
        self.assertEqual(pose(THROTTLE), dict(REST))                   # The wake's throttle route, a moment later.
        self.assertEqual(pose(POKER), dict(POKER_PARK))                # The poker arm stays in.
        self.assertEqual(robot.kept_arms, {'poker'})
        self.fake.tof.update(rl=2000, rl_radial=2000)
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())   # The recent rear-left return still counts.
        self.clock.now += 8.1
        settle()
        self.assertIsNone(self.drive.tick_arm_clearance())
        self.clock.now += 2.
        settle()
        self.assertEqual(self.drive.tick_arm_clearance(), {'poker'})
        robot._arm_return.join(5)
        self.assertEqual(pose((6, *POKER)), {6: dict(AWAKE_ARMS)[6], **dict(POKER_UP)})
        self.assertEqual(robot.kept_arms, frozenset())
        self.assertFalse(robot.owner.held_channels & {6, *POKER, *THROTTLE})

    def test_without_range_readings_the_wake_tucks_all_three_arms(self):
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        clock, port = ServoClock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait, arm_guard=True)
        robot.owner.wait = clock.wait
        robot.start()
        self.addCleanup(robot.close)
        self.drive.servos = robot
        self.fake.tof.update(rl=-1)   # The rear-left sensor reports nothing.
        self.fake.front = lambda: .25
        settle()
        for _ in range(3):
            self.assertIsNone(self.drive.tick_arm_clearance())
            self.clock.now += 2.
            settle()
        self.assertEqual(robot.kept_arms, {'hero', 'poker', 'throttle'})

    def test_unreadable_poker_beam_and_near_obstacle_are_distinct_even_when_both_keep_it_in(self):
        from tests.test_voice_core import Trace
        from unittest.mock import patch
        self.robot.owner.kept_arms = frozenset({'poker'})
        self.drive.trace = Trace()
        before = self.pose((6, 12, 13))
        with patch.object(self.drive, 'space', return_value={}) as sensor:
            for distance in (None, None, .4, .37, None):
                sensor.return_value = {'rear_left_m': distance, 'left_back_m': 1.5, 'front_right_m': .8}
                self.assertIsNone(self.drive.tick_arm_clearance())
        records = [row['rear_left_m'] for row in self.drive.trace.rows if row['event'] == 'arm_clearance']
        self.assertEqual(records, [None, .4, None])
        self.assertEqual(before, self.pose((6, 12, 13)))
        self.assertEqual(self.robot.owner.kept_arms, {'poker'})

    def test_a_kept_arm_records_what_keeps_it_in(self):
        # Run 6549d643 (owner, November 21): the poker arm stayed in all run and nothing recorded the reading.
        from tests.test_servos import Clock as ServoClock, PulsePort
        from r3x.robot_servos import RobotServos
        clock, port = ServoClock(), PulsePort()
        robot = RobotServos('fake', open_port=lambda: port, clock=clock, wait=clock.wait, arm_guard=True)
        robot.owner.wait = clock.wait
        robot.start()
        self.addCleanup(robot.close)
        self.drive.servos = robot
        rows = []
        self.drive.trace = type('Trace', (), {'emit': lambda _, event, **row: rows.append((event, row))})()
        self.fake.tof.update(rl=400, rl_radial=400, rr_radial=2000)
        settle()
        for _ in range(3):              # Said once while it stays the same, not every second.
            self.drive.tick_arm_clearance()
        kept = [row for event, row in rows if event == 'arm_clearance' and row['status'] == 'kept_blocked']
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]['arms'], ['poker'])
        self.assertAlmostEqual(kept[0]['rear_left_m'], .4, places=2)

    def test_beyond_reach_both_arms_come_out_as_before(self):
        from r3x.servo_poses import REST, THROTTLE
        self.fake.tof.update(rl=550)   # Owner, December 11: beyond the 0.5 m keep-clear behind his left.
        self.fake.front = lambda: .8     # Beyond 2 ft in front.
        settle()
        self.drive_and_return()
        self.assertEqual(self.robot.kept_arms, frozenset())
        self.assertEqual(self.pose(THROTTLE), dict(REST))


def ServoRequestFor(robot, pose):
    from r3x.servos import ServoRequest
    owner = robot.owner
    return ServoRequest('pose-test', owner.version, 'pose', owner.clock() + 30., pose=pose)


class ChargeReadingTests(unittest.TestCase):
    """Owner, November 15: the battery level the chest's shutdown fade hands over to."""
    def reading(self, age=1., **telemetry):
        clock, _, drive, _ = base_setup(self)
        drive.link.telemetry = {'type': 'telemetry', **telemetry, 'received_at': clock() - age}
        return drive.charge_reading()

    def test_percent_and_charging_as_the_battery_menu_decides_them(self):
        self.assertEqual(self.reading(batt_soc=96.7, batt_mv=13200, charging=False), (96, False))
        self.assertEqual(self.reading(batt_soc=55, batt_mv=13000, charging=True), (55, True))
        self.assertEqual(self.reading(batt_soc=100, batt_mv=14100, charging=False), (100, True))   # full pack

    def test_unknown_or_stale_levels_give_nothing(self):
        self.assertIsNone(self.reading(batt_soc=-1, batt_mv=13200))
        self.assertIsNone(self.reading(batt_mv=13200))
        self.assertIsNone(self.reading(age=31., batt_soc=80, batt_mv=13200))
        clock, _, drive, _ = base_setup(self)
        self.assertIsNone(drive.charge_reading())          # no telemetry yet


class GeometryTests(unittest.TestCase):
    def test_matrix_bands_ignore_floor_and_single_speckles(self):
        grid = [3500]*64
        grid[10] = 400                      # one speckle in the left band
        grid[4*8+3] = grid[5*8+4] = 900     # two centre zones: a real obstacle
        grid[7*8+6] = 300                   # bottom-row floor return beyond its threshold
        rej = [4095]*7 + [250]
        sectors = matrix_sectors({'grid': grid, 'rej': rej})
        self.assertEqual(sectors, {'left': 3.5, 'center': .9, 'right': 3.5})

    def test_lone_zones_scattered_across_a_band_do_not_block_the_path(self):
        # October 10 (run b954c14c): every column read open to the model, yet path_m was
        # 0.16 m from single zones in different columns of one band, and "come here" stalled.
        from r3x.drive_space import matrix_path, open_directions
        grid = [3500]*64
        grid[1*8+5] = grid[4*8+7] = grid[6*8+6] = 160       # Three lone near zones, none touching.
        matrix = {'grid': grid, 'rej': [4095]*8, 'received_at': 0.}
        self.assertEqual(matrix_path(matrix), {'left': 3.5, 'center': 3.5, 'right': 3.5})
        self.assertTrue(all(row['open_m'] >= 3.5 for row in open_directions(None, matrix, 0.)))
        grid[4*8+6] = 170                                   # A neighbour agrees: something is there.
        self.assertAlmostEqual(matrix_path(matrix)['right'], .16)
        self.assertEqual(matrix_sectors(matrix)['right'], .16)

    def test_unknown_rear_or_depth_refuses_instead_of_assuming_clear(self):
        space = {'front_m': None, 'path_m': None, 'rear_m': None, 'health': ['front_depth_matrix_unavailable']}
        self.assertEqual(move_allowance(.5, space), (0., 'front_clearance_unknown'))
        self.assertEqual(move_allowance(-.5, space), (0., 'rear_clearance_unknown'))
        self.assertEqual(allowed_turn(45., {}), (0., 'turn_clearance_unknown'))

    def test_wide_angle_camera_bearing_range_and_neck_offset(self):
        # September 27 calibration: a 20 degree turn moved a face 22.5% of the frame.
        self.assertAlmostEqual(image_bearing([.275, .3, .0, .0]) - image_bearing([.5, .3, .0, .0]), 20.25)
        self.assertAlmostEqual(image_bearing([.4, .3, .2, .2], neck_deg=15.), 15.)
        self.assertAlmostEqual(face_range([.468, .3, .064, .1]), 1.25, places=2)   # The owner's 4-5 ft.
        self.assertIsNone(face_range([.4, .3, 0, .2]))

    def test_radar_bodies_need_persistence_and_merge_seams(self):
        target = {'bearing_deg': 90., 'range_m': 2., 'confidence': .8, 'speed_mps': .3, 'sensors': 1}
        flicker = {'bearing_deg': -40., 'range_m': 1., 'confidence': .9, 'speed_mps': .3, 'sensors': 2}
        frames = [(t, [dict(target)] + ([dict(flicker)] if t == 0 else [])) for t in range(4)]
        bodies = radar_bodies(frames)
        self.assertEqual([b['target_id'] for b in bodies], ['radar:+90'])
        seam = seam_merge([{'bearing_deg': 118., 'range_m': 2., 'confidence': .4, 'speed_mps': 0., 'sensors': 1},
                           {'bearing_deg': 124., 'range_m': 2.2, 'confidence': .4, 'speed_mps': 0., 'sensors': 2}])
        self.assertEqual(len(seam), 1)
        self.assertEqual(seam[0]['sensors'], 3)

    def test_clearance_reports_front_right_sensor_fault(self):
        telemetry = {'received_at': 1., 'tof_mm': {'fl': 900, 'fr': 700, 'fl_radial': 1800, 'fr_radial': -1,
                                                   'rl': 900, 'rr': 1000, 'lf': 500, 'lb': 600, 'rf': 400, 'rb': 450}}
        space = clearance(telemetry, {'grid': [3500]*64, 'rej': [4095]*8, 'received_at': 1.}, 1.)
        self.assertIn('front_right_radial_unavailable', space['health'])
        self.assertEqual(space['front_m'], 1.8)
        self.assertEqual((space['left_m'], space['right_m'], space['rear_m']), (.5, .4, .9))
        self.assertEqual(space['rear_left_m'], .9)

    def test_the_poker_arm_reads_the_rear_left_beam_not_what_the_rear_grid_sees_behind(self):
        # Owner, December 11: the new poker arm reaches back-left, nearest the rear-left sensor. Firmware folds the rear
        # depth grid (straight back) into rl; something right behind him must not keep the arm in.
        tof = {'fl': 3000, 'fr': 3000, 'fl_radial': 3000, 'fr_radial': 3000, 'rl': 300, 'rr': 300,
               'rl_radial': 1800, 'rr_radial': 1800, 'lf': 200, 'lb': 400, 'rf': 1500, 'rb': 1500}
        space = clearance({'received_at': 1., 'tof_mm': tof}, {'grid': [3500]*64, 'rej': [4095]*8, 'received_at': 1.}, 1.)
        self.assertEqual(space['rear_left_m'], 1.8)
        self.assertNotIn('poker', arms_blocked(space))     # Nor a wall beside his left, past arm's length.
        space = clearance({'received_at': 1., 'tof_mm': {**tof, 'rl_radial': 450}},
                          {'grid': [3500]*64, 'rej': [4095]*8, 'received_at': 1.}, 1.)
        self.assertIn('poker', arms_blocked(space))

    # Owner, October 19: an identical 8x8 matrix facing straight back, so he cannot back
    # into bookshelf or chair legs the two narrow rear beams miss. Its grid arrives in its
    # own frame: column 0 is its left, the robot's rear-right.
    REAR_RING = {'fl': 3000, 'fr': 3000, 'fl_radial': 3000, 'fr_radial': 3000, 'rl': 2000, 'rr': 2000,
                 'rl_radial': 2000, 'rr_radial': 2000, 'lf': 1500, 'lb': 1500, 'rf': 1500, 'rb': 1500}

    def rear_frame(self, zones, at=1.):
        grid = [4000]*64
        for (row, col), mm in zones.items():
            grid[row*8+col] = mm
        return {'grid': grid, 'rej': [4095]*8, 'received_at': at}

    def test_rear_matrix_shortens_reversing_for_a_leg_the_rear_beams_miss(self):
        telemetry = {'received_at': 1., 'tof_mm': dict(self.REAR_RING)}
        front = {'grid': [3500]*64, 'rej': [4095]*8, 'received_at': 1.}
        leg = self.rear_frame({(row, 5): 600 for row in (3, 4, 5)})     # Behind him, a little to his left.
        space = clearance(telemetry, front, 1., rear_matrix=leg)
        self.assertEqual(space['rear_m'], .6)
        self.assertEqual(move_allowance(-1., space), (-.3, 'shortened_by_clearance'))
        rows = [r for r in open_directions(telemetry, front, 1., rear_matrix=leg) if r['sensor'] == 'rear matrix']
        self.assertEqual(len(rows), 8)
        self.assertEqual(next(r['bearing_deg'] for r in rows if r['open_m'] == .6), 171.6)   # +: his left.
        self.assertTrue(all(abs(r['bearing_deg']) > 150 and r['image_x'] is None for r in rows))

    def test_rear_matrix_ignores_a_wall_beside_the_reversing_path(self):
        # The firmware folds the matrix into rl/rr for its own reflex; the host uses the radial
        # pair alone plus matrix zones inside the corridor, as it does in front.
        tof = {**self.REAR_RING, 'rr': 1000}
        wall = self.rear_frame({(row, 0): 1000 for row in (3, 4, 5)})   # Off to his right, outside his width.
        space = clearance({'received_at': 1., 'tof_mm': tof}, None, 1., rear_matrix=wall)
        self.assertEqual(space['rear_m'], 2.)
        self.assertEqual(move_allowance(-.5, space), (-.5, None))

    def test_fitted_rear_matrix_going_quiet_backs_on_the_radial_pair(self):
        # Owner, November 24: a grid out means slower, not stuck; both rear beams are needed.
        telemetry = {'received_at': 5., 'tof_mm': dict(self.REAR_RING)}
        space = clearance(telemetry, None, 5., rear_matrix=self.rear_frame({}, at=1.))
        self.assertEqual(space['rear_m'], 2.)
        self.assertIn('rear_depth_matrix_unavailable', space['health'])
        self.assertEqual(move_allowance(-.5, space), (-.5, None))
        one = {'received_at': 5., 'tof_mm': {**self.REAR_RING, 'rr_radial': -1}}
        space = clearance(one, None, 5., rear_matrix=self.rear_frame({}, at=1.))
        self.assertIsNone(space['rear_m'])
        self.assertEqual(move_allowance(-.5, space), (0., 'rear_clearance_unknown'))
        # Never seen (not fitted): the radial pair alone, as before.
        self.assertEqual(clearance(telemetry, None, 5.)['rear_m'], 2.)


if __name__ == '__main__':
    unittest.main()
