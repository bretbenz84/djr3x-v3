"""Battery-menu radar scope with synthetic serial frames and temporary hardware leases."""
import json
from pathlib import Path
import queue
import tempfile
import time
import unittest

from r3x.adapters.esp32 import RadarLink
from r3x.gui.diagnostics_radar import RadarMonitor, radar_frame
from r3x.gui.tof_model import TofDiagnostics
from r3x.hardware_ownership import HardwareLocks


HELLO = {'v': 1, 'type': 'hello', 'proto': 1, 'caps': ['radar'],
         'sensors': [{'mount': angle, 'cfg': True} for angle in (180, -60, 60)]}
FRAME = {'v': 1, 'type': 'telemetry',
         'radar': {'ok': True, 'up': 2, 'targets': [
             {'r': 3., 'b': -50., 's': .1, 'm': 2, 'c': .64},
             {'r': 1.25, 'b': 32., 's': -.3, 'm': 6, 'c': .85}]},
         'sens': [{'ok': i > 0, 'frames': 11*i, 'bad': 1, 'drop': 0} for i in range(3)]}


class RadarDisplayTests(unittest.TestCase):
    def test_radar_replay_preserves_drive_feed_and_expires_targets(self):
        model = TofDiagnostics()
        model.feed_line({'type': 'telemetry', 'tof_mm': {'lf': 220}}, 5.)
        model.feed_line(json.dumps({'type': 'radar', 'hello': HELLO, 'telemetry': FRAME}), 5.1)
        _, frame, hello = model.radar
        summary, targets = radar_frame(frame, hello, 5.2)
        self.assertEqual(model.telemetry['tof_mm'], {'lf': 220})
        self.assertIn('2/3', summary)
        self.assertIn('1.25 m at +32°', summary)
        self.assertEqual(targets[0], (1.25, 32., -.3, .85, 6))
        self.assertIsNone(radar_frame(frame, hello, 6.2)[1])

    def test_empty_down_and_invalid_frames_are_distinct(self):
        def show(**changes):
            return radar_frame({**FRAME, 'rx_monotonic': 1., 'radar': {**FRAME['radar'], **changes}}, HELLO, 1.)
        self.assertIn('0 targets', show(targets=[])[0])
        self.assertIn('offline', show(ok=False, up=0)[0])
        self.assertEqual(show(ok=False, up=0)[1], [])
        self.assertIsNone(show(targets=[{'r': float('nan'), 'b': 1, 'c': .2}])[1])


class Board:
    def __init__(self, caps):
        self.caps = caps
        self.commands = []
        self.frames = queue.Queue()
        self.closed = False

    def read(self, size):
        try:
            frame = self.frames.get(timeout=.01)
            if frame is None:
                raise OSError('Disconnected')
            return frame
        except queue.Empty:
            return b''

    def write(self, raw):
        self.commands.append(json.loads(raw)['cmd'])
        for line in ({**HELLO, 'caps': self.caps}, FRAME):
            self.frames.put(json.dumps(line).encode() + b'\n')
        return len(raw)

    def close(self):
        self.closed = True


class RadarHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.locks = HardwareLocks(Path(tmp.name) / 'intent')
        self.boards = []
        self.caps = ['radar']

        def connect():
            board = Board(self.caps)
            self.boards.append(board)
            return board

        self.monitor = RadarMonitor('fake', locks=self.locks, make_link=lambda _: RadarLink(connect))

    def wait_for(self, condition):
        deadline = time.monotonic() + 3
        while not condition() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(condition(), self.monitor.latest)

    def test_handoff_on_wake_and_reconnect_after_release(self):
        controller = self.locks.lease('controller')
        self.addCleanup(controller.close)
        controller.acquire()
        self.monitor.start()
        self.addCleanup(self.monitor.close)
        self.wait_for(lambda: 'Rex' in self.monitor.latest[0])
        self.assertEqual(self.boards, [])
        controller.close()
        self.wait_for(lambda: self.monitor.latest[1] is not None)
        self.assertEqual(self.boards[0].commands, ['hello'])
        self.assertEqual(self.monitor.latest[1]['sens'], FRAME['sens'])
        controller.acquire()
        self.wait_for(lambda: self.boards[0].closed and self.monitor.latest[1] is None)
        controller.close()
        self.wait_for(lambda: len(self.boards) == 2 and self.monitor.latest[1] is not None)
        self.monitor.close()
        self.assertTrue(self.boards[1].closed)
        self.assertFalse(self.monitor.running())

    def test_disconnect_clears_targets_and_releases_board(self):
        self.monitor.start()
        self.addCleanup(self.monitor.close)
        self.wait_for(lambda: self.monitor.latest[1] is not None)
        self.boards[0].frames.put(None)
        self.wait_for(lambda: 'retrying' in self.monitor.latest[0])
        self.assertIsNone(self.monitor.latest[1])
        self.assertTrue(self.boards[0].closed)

    def test_wrong_board_is_closed_and_never_shown(self):
        self.caps = ['drive']
        self.monitor.start()
        self.addCleanup(self.monitor.close)
        self.wait_for(lambda: 'retrying' in self.monitor.latest[0])
        self.assertTrue(self.boards[0].closed)
        self.assertIsNone(self.monitor.latest[1])
        lease = self.locks.lease('radar')
        self.addCleanup(lease.close)
        self.assertTrue(lease.acquire())
