"""V2 operator companions copied into operator_tools/: V3 wiring only, no devices."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'operator_tools'
sys.path.insert(0, str(TOOLS))

import v3_settings  # noqa: E402
import rex_supervisor  # noqa: E402


class OperatorToolsTests(unittest.TestCase):
    def test_v3_settings_supply_the_v2_names_each_program_reads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.toml'
            path.write_text('input_device_name = "reSpeaker Flex"\noutput_device_name = "reSpeaker Flex"\n'
                            'microphone_mode = "respeaker-flex"\nservo_port = "/dev/cu.maestro"\n'
                            'led_port = "/dev/cu.leds"\n'
                            'drive_port = "/dev/cu.drive"\nradar_port = "/dev/cu.radar"\n')
            with patch.object(v3_settings, 'SETTINGS', path):
                self.assertEqual(v3_settings.env(), {
                    'AUDIO_DEVICE_NAME': 'reSpeaker Flex', 'AUDIO_OUTPUT_DEVICE_NAME': 'reSpeaker Flex',
                    'AUDIO_AEC_INPUT_CHANNEL': '0', 'MAESTRO_PORT': '/dev/cu.maestro',
                    'LED_PORT': '/dev/cu.leds',
                    'MOTION_ESP32_PORT': '/dev/cu.drive'})
            with patch.object(v3_settings, 'SETTINGS', Path(directory) / 'missing.toml'):
                self.assertEqual(v3_settings.env(), {})

    def test_supervisor_launches_the_v3_controller(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(rex_supervisor, '_CONTROLLER_CONSOLE_LOG', Path(directory) / 'console.log'), \
             patch.object(rex_supervisor.subprocess, 'Popen') as popen:
            rex_supervisor._launch_controller()
        argv, kwargs = popen.call_args.args[0], popen.call_args.kwargs
        self.assertEqual(argv, [str(ROOT / '.venv/bin/python'), '-m', 'r3x', 'live'])
        self.assertEqual(kwargs['cwd'], str(ROOT))

    def test_wedged_microphone_exit_is_relaunched_and_matches_v3(self):
        from r3x.__main__ import MIC_WEDGE_EXIT_CODE
        policy = rex_supervisor.WedgeRelaunchPolicy(enabled=True, max_relaunches=2, window_secs=600)
        self.assertEqual(rex_supervisor.MIC_WEDGE_EXIT_CODE, MIC_WEDGE_EXIT_CODE)
        self.assertFalse(policy.should_relaunch(0, 10.))             # "Shut down": back to listening.
        self.assertFalse(policy.should_relaunch(1, 10.))
        self.assertTrue(policy.should_relaunch(MIC_WEDGE_EXIT_CODE, 10.))
        self.assertTrue(policy.should_relaunch(MIC_WEDGE_EXIT_CODE, 20.))
        self.assertFalse(policy.should_relaunch(MIC_WEDGE_EXIT_CODE, 30.))   # Bounded: no boot loop.

    def test_automatic_updates_target_the_v3_checkout(self):
        from utils import repo_updater
        with patch.object(repo_updater, 'update_repository', return_value='result') as update:
            self.assertEqual(rex_supervisor._check_for_update(apply=False, trigger='test'), 'result')
        self.assertEqual(update.call_args.args[0], ROOT)

    def test_copies_never_reach_back_into_v2(self):
        for path in TOOLS.rglob('*.py'):
            text = path.read_text()
            self.assertNotIn('djr3x-v2', text, path)
            self.assertNotIn('".env"', text, path)
        for name in ('startup_chime', 'droid_gaining_electric', 'droid_losing_electric'):
            self.assertTrue((ROOT / 'assets/audio/operator' / (name + '.wav')).is_file())

    def battery_menu(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('rex_battery_menubar_check',
                                                      TOOLS / 'tools' / 'rex_battery_menubar.py')
        menu = importlib.util.module_from_spec(spec)
        with patch('logging.basicConfig'):
            spec.loader.exec_module(menu)
        return menu

    def test_charger_cues_follow_stable_firmware_changes_only(self):
        import json
        menu = self.battery_menu()
        cues = []
        menu._play_charger_cue = cues.append
        menu._publish_battery = lambda *args: None

        def frame(at, locked, mv=13400):
            with patch.object(menu.time, "monotonic", return_value=at):
                menu._handle_line(json.dumps(dict(type="telemetry", charging=locked,
                                                  batt_mv=mv, batt_ma=10)).encode())

        frame(0, True)
        for n in range(1, 7):
            frame(n / 2, False, 14200 if n % 2 else 13400)
        self.assertTrue(menu._snap["charging"])
        frame(3.5, True)
        self.assertEqual(cues, [])
        for n in range(8, 16):
            frame(n / 2, False)
        self.assertEqual(cues, [False])
        frame(8, False, 14100)
        frame(8.5, False, 13900)
        frame(9, True)
        frame(9.5, True)
        frame(10, False)
        frame(14, False)  # missing frames cannot complete a cue
        menu._charger.reset()
        frame(14.5, True)
        self.assertEqual(cues, [False, True])

    def test_battery_menu_sends_the_mouth_meter_again_when_its_rows_change(self):
        # LED firmware 0.4.0: the charging mouth is a ten-row meter, one row for each 10 %.
        menu = self.battery_menu()
        sent = []
        menu._send_led_command = lambda cmd: sent.append(cmd) or True
        for soc, charging in ((81, True), (85, True), (90, True), (91, True), (91, False)):
            menu._sync_mouth_charge('live', soc, charging)
        self.assertEqual(sent, ['H:CHARGE:81', 'H:CHARGE:91', 'H:OFF'])

    def test_led_console_hands_the_board_back_to_the_battery_meter_when_rex_stops(self):
        # Owner, November 25: an animation click left LED Control holding the board, and the
        # chest showed no charge for a day after Rex shut down.
        import importlib.util
        import threading
        spec = importlib.util.spec_from_file_location('rex_led_menubar_check',
                                                      TOOLS / 'tools' / 'rex_led_menubar.py')
        menu = importlib.util.module_from_spec(spec)
        with patch('logging.basicConfig'):
            spec.loader.exec_module(menu)
        with tempfile.TemporaryDirectory() as directory:
            menu._MODE_STATE_PATH = Path(directory) / 'led_console_mode.json'
            menu.set_battery_mode(False, persist=False)       # an animation click took the board
            running = iter([False, True, True, False])        # Rex off, starts, runs, stops
            stop = threading.Event()
            opened, states = [], []

            def rex_running():
                try:
                    return next(running)
                except StopIteration:
                    stop.set()
                    return False

            class Port:
                def write(self, _data): pass
                def flush(self): pass
                def close(self): opened.append('closed')

            board = menu._Board()
            real_set = board._set
            board._set = lambda mode, detail: states.append(mode) or real_set(mode, detail)
            stop.wait = lambda _secs=None: None
            with patch.object(menu, '_rex_running', rex_running), \
                    patch.object(menu.led_board, 'port', lambda: '/dev/fake'), \
                    patch.object(menu.led_board, 'connect', lambda _p: opened.append('open') or Port()):
                board.worker(stop)
            self.assertTrue(menu.battery_mode())
            self.assertEqual(opened, ['open', 'closed'])      # held while off, released for Rex, not retaken
            self.assertEqual(states[-1], 'battery')
            self.assertIn('"battery_mode": true', menu._MODE_STATE_PATH.read_text())


if __name__ == '__main__':
    unittest.main()
