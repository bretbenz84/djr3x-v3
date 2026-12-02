"""How hot the Mac is running, as macOS reports it (December 1, 2026).

The robot's Mac has no fan. In every run longer than about eleven minutes since November 17, macOS raised
its thermal pressure to "moderate" and seconds later to "heavy" some 6 to 14 minutes in, and cut the
processor's power: a camera look went from 0.45 s to 2 to 8 s, replies drifted past four seconds and an
on-device voice take ran out its minute (522663b2, 3f8b9c8c). Nothing in the session log said why. The level
is now in the trace, and the camera rests between looks while the Mac is hot (adapters/camera.py). The cure
is airflow over the board; this only makes the heat visible and its effects milder.
"""
import sys

LEVELS = ('nominal', 'moderate', 'heavy', 'trapping', 'sleeping')
_NAME = b'com.apple.system.thermalpressurelevel'


def _macos_reader():
    """A function returning the level, or None where it cannot be read. The system library is opened here,
    on the first reading, never at import."""
    if sys.platform != 'darwin':
        return None
    import ctypes
    library = ctypes.CDLL('/usr/lib/libSystem.dylib')
    token = ctypes.c_int()
    if library.notify_register_check(_NAME, ctypes.byref(token)) != 0:
        return None
    def read():
        state = ctypes.c_uint64()
        return int(state.value) if library.notify_get_state(token, ctypes.byref(state)) == 0 else None
    return read


class ThermalGauge:
    def __init__(self, read=None):
        self.read, self.opened = read, read is not None

    def level(self):
        """0 nominal, 1 moderate, 2 heavy, 3 trapping, 4 sleeping; None when it cannot be read."""
        try:
            if not self.opened:
                self.opened, self.read = True, _macos_reader()
            return self.read() if self.read else None
        except Exception:   # A gauge that cannot be read must never stop the run.
            self.read = None
            return None


def name(level):
    return None if level is None else LEVELS[level] if 0 <= level < len(LEVELS) else str(level)
