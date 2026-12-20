"""Radar for the battery menu's ToF window. No Qt or device access at import."""
from __future__ import annotations

import math
from pathlib import Path
import threading
import time

from ..adapters.esp32 import RadarLink, open_serial
from ..hardware_ownership import HardwareLocks
from ..settings import Settings

STALE_S = 1.0
RECONNECT_S = 3.0


def radar_frame(telemetry, hello, now):
    """Validate the display fields together so malformed or stale frames clear both views."""
    if not telemetry:
        return 'Waiting for radar telemetry', None
    age = now - telemetry['rx_monotonic']
    if age > STALE_S:
        return f'Radar stale · last frame {age:.1f} s ago', None
    try:
        ring = telemetry['radar']
        up = int(ring['up'])
        sensors = telemetry.get('sens') or []
        mounts = hello.get('sensors') or []
        if not isinstance(sensors, list) or not isinstance(mounts, list) or not isinstance(ring['targets'], list):
            raise ValueError
        if not isinstance(ring['ok'], (bool, int)) or not 0 <= up <= 3:
            raise ValueError
        for sensor in sensors:
            for key in ('frames', 'bad', 'drop'):
                int(sensor.get(key, 0))
        for sensor in mounts:
            if not -360 <= float(sensor['mount']) <= 360:
                raise ValueError
        int(telemetry.get('errs', 0))
        targets = []
        for row in ring.get('targets') or []:
            bearing, distance, confidence = float(row['b']), float(row['r']), float(row['c'])
            speed, mask = float(row.get('s', 0)), int(row.get('m', 0))
            if not (-360 <= bearing <= 360 and 0 <= distance < 1e6 and 0 <= confidence <= 1
                    and math.isfinite(speed) and 0 <= mask <= 7):
                raise ValueError
            targets.append((distance, bearing, speed, confidence, mask))
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return 'Invalid radar frame', None
    if not ring['ok'] or not up:
        return 'Radar offline · no modules reporting', []
    count = len(targets)
    summary = f'Radar {up}/3  ·  {count} target{"s" if count != 1 else ""}'
    targets.sort()
    if targets:
        distance, bearing = targets[0][:2]
        summary += f'  ·  nearest {distance:.2f} m at {bearing:+.0f}°'
    return summary, targets


class RadarMonitor:
    """Own only the radar port while the menu is feeding the window and Rex is off."""

    def __init__(self, port, *, locks=None, make_link=RadarLink):
        self.port = port
        self.locks = locks or HardwareLocks()
        self.make_link = make_link
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run, name='diagnostics-radar', daemon=True)
        self.latest = ('Connecting to radar…', None, {})

    def start(self):
        self._worker.start()

    def cancel(self):
        self._stop.set()

    def running(self):
        return self._worker.is_alive()

    def close(self):
        self.cancel()
        self._worker.join()

    def _allowed(self):
        return not self._stop.is_set() and not self.locks.controller_running()

    def _run(self):
        while not self._stop.is_set():
            try:
                if not self._allowed():
                    self.latest = ('Rex has the radar', None, {})
                    self._stop.wait(.25)
                    continue
                self._session()
            except InterruptedError:
                continue
            except Exception as exc:
                self.latest = (f'Radar unavailable · {type(exc).__name__} · retrying', None, {})
                self._stop.wait(RECONNECT_S)

    def _session(self):
        lease = self.locks.lease('radar')
        if not lease.acquire():
            self.latest = ('Radar port in use', None, {})
            self._stop.wait(.5)
            return
        link = None
        try:
            link = self.make_link(lambda: open_serial(self.port))
            if not self._allowed():
                return
            self.latest = ('Connecting to radar…', None, {})
            def wait(seconds):
                if self._stop.wait(seconds) or not self._allowed():
                    raise InterruptedError
            hello = link.open({}, wait=wait)
            if 'radar' not in (hello.get('caps') or ()):
                raise ValueError('RadarCapabilityMissing')
            started = time.monotonic()
            while self._allowed():
                if link.failure:
                    raise ConnectionError(link.failure)
                with link._state:
                    frame = link.telemetry
                self.latest = ('', frame, hello)
                last = frame['rx_monotonic'] if frame else started
                if time.monotonic() - last > RECONNECT_S:
                    raise TimeoutError('RadarSilent')
                self._stop.wait(.1)
        finally:
            self.latest = ('Radar paused', None, {})
            try:
                if link is not None:
                    link.close()
            finally:
                lease.close()


def configured_monitor():
    # The menu starts its child in the V3 project root.
    port = Settings.load(Path('local/settings.toml')).radar_port
    return RadarMonitor(port) if port else None
