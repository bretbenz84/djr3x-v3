"""One explicit LED owner; firmware renders patterns, host owns their lifetime.

One ESP32 (firmware/djr3x_leds) drives both strips on one serial port. Every command
names its strip: `H:` for the head (eyes and mouth), `C:` for the chest panels.
"""
from array import array
from collections import deque
from dataclasses import dataclass
import math
import sys
import threading
import time
from typing import Callable, Protocol

from .contracts import ProviderFailure
from .providers import Capability

COLORS = {'neutral':(0,180,255), 'happy':(0,255,100), 'excited':(255,200,0),
          'sad':(0,50,200), 'angry':(255,0,0), 'curious':(180,0,255),
          # Owner, November 15: four more feelings. LED firmware 0.5.0 has their mouth colours and
          # chest patterns (and a chest pattern for curious); these are the eyes.
          'surprised':(255,255,255), 'proud':(255,170,40), 'skeptical':(120,160,0), 'sympathetic':(255,60,110)}
# The feeling the lights take for each expression of his body (owner, November 15: "if we make him mad
# by insulting him his eyes could turn red. If he gets excited or surprised the chest LEDs should
# transition to an excitement/surprise animation"). One feeling, chosen once, shows on both. An
# expression not listed (nod, lift, arm_emphasis) keeps the ordinary speaking lights.
FEELING_LIGHTS = {'tilt':'curious', 'perplexed':'curious', 'wiggle':'excited', 'laugh':'happy',
                  'skeptical':'skeptical', 'proud':'proud', 'deflated':'sad', 'sympathetic':'sympathetic',
                  'surprised':'surprised', 'angry':'angry'}
# sparkle is the chest strip's COMPLIMENT effect. October 22 (1072c10a): named for its purpose, the
# model told the owner it could not make the chest sparkle; it also turned the eyes green and ran the
# mouth, so "he made your mouth sparkle too". It is named for what people see and is the chest's alone.
PATTERNS = (*COLORS, 'sparkle', 'blink')
# Light steps a requested movement sequence may include, e.g. "... and blink your eyes".
LIGHT_STEPS = {'blink': 'blink', **{'lights_'+p: p for p in PATTERNS if p != 'blink'}}
# Sentry mode (owner, October 22): eyes, mouth and chest held red for as long as he guards. The mouth
# glows at this steady level between lines, and speech keeps the same red.
GUARD_LEVEL = 140
AWAKE_EYES = (255,200,0)   # Warm gold, the eyes of an ordinary awake Rex.
# Telepresence (owner, November 16: the lights are the only cue at home that the owner has called in):
# magenta eyes, a colour no feeling uses, for the whole call; the mouth moves with the owner's voice and
# the chest runs its plain speaking pattern.
TELEPRESENCE_EYES = (255,0,255)
FLASH_SECONDS = .25        # The alarm flash: eyes and mouth on and off this often.
# October 23 (1e626e07): the eyes went dark for several seconds between lines with no command sent and no
# board reset in the system log, and stayed dark until his next line set them. Between lines the eye
# colour is sent again this often, so a dropped repaint or power dip heals within seconds.
EYE_REFRESH_SECONDS = 3.
# Pride mode (V2's rainbow overlays, ported October 25): the firmware swirls the mouth and runs a chest
# rainbow while PRIDE:1 is renewed within 10 s; this renews it well inside that.
PRIDE_REFRESH_SECONDS = 3.
# Christmas mode (owner, November 26). November 27, after seeing it (run 3010103e): "never have red eyes. Red
# eyes read as evil for a robot. The eyes should stay yellow like a christmas tree light." So the eyes hold the
# warm yellow of an old tree bulb the whole time, feelings and spoken lines included (any other eye colour is
# sent as this one; sentry mode's red, the alarm's flashing and a telepresence call still win). The chest is the
# firmware's (LED firmware 0.11.0): while XMAS:1 is renewed within 10 s its ordinary panel is Christmas lights,
# multicolour bulbs in the squares and icicles in the bars; it is renewed as often as pride's.
CHRISTMAS_EYE = (255, 180, 30)
# Startup lights paced to his own start (owner, November 21; LED firmware 0.6.0). The board is told how
# long the start is expected to take and, once everything has loaded, that he is ready: the chest's three
# bars rise and struggle through that time and the mouth flickers on, and both lock fully lit at READY.
# He is ready when everything has loaded and the startup sound's build has played out, whichever is
# later. From the lights starting, everything was loaded 13.6 s later in the wake-word run b28d62e8
# (about a second less is expected since the camera-side models load during the servo wake), and the
# build (11.8 s, begun with the servo wake and heard about 1.2 s after) ends about 13.2 s later. In
# the first real start with both (run 0fc38daa) READY went out 13.4 s after the lights began. A
# start that runs long only keeps the bars struggling at the top until READY; one that runs short
# locks them early.
LIVE_STARTUP_SECONDS = 13.4
FIRMWARE = 'djr3x_leds'             # The name the board must give before it is sent a light command.
HELLO_ATTEMPTS = 10                 # About 3 s: each unanswered read waits out the port's 0.1 s timeout.
# November 15 (runs de09e0b3, 7261d8ce): a write to the board failed 30 s and 11 minutes into the run
# and every light stayed dead until shutdown. The level worker now reopens the port this often, a few
# times, and repaints what the lights should be showing.
RECONNECT_SECONDS = 2.
RECONNECT_ATTEMPTS = 5
PREFIX = {'head': 'H:', 'chest': 'C:'}


@dataclass(frozen=True)
class LightRequest:
    request_id: str
    pattern: str
    duration: float
    expires_at: float
    version: int


@dataclass(frozen=True)
class LightPerformance:
    request: LightRequest
    text: str | None
    timing: str
    valid: Callable[[], bool]


class LEDPort(Protocol):
    def write(self, data: bytes) -> int: ...
    def readline(self) -> bytes: ...
    def close(self) -> None: ...


def open_serial(path: str) -> LEDPort:
    import serial
    return serial.Serial(path,115200,timeout=.1,write_timeout=.1,exclusive=True)


class LEDs:
    capability = Capability('robot_leds','ESP32 LED board (firmware/djr3x_leds), head and chest strips',
        'startup, playback amplitude, bounded model-selected light animations and fade',
        dependencies=('pyserial',), resources=('exclusive configured LED serial port',),
        shutdown='latch shutdown, join level worker, fade then close; a failed write reopens the port up to 5 times')

    def __init__(self, port: str, *, opener: Callable[[str], LEDPort] = open_serial,
                 clock=time.monotonic, wait=time.sleep, startup_seconds: float | None = None):
        """startup_seconds: how long the caller expects its start to take, when it will call ready()
        at the end of it; None lets the startup lights time themselves (a telepresence call, a demo)."""
        self.port, self.opener, self.clock, self.wait = port, opener, clock, wait
        self.startup_seconds = startup_seconds
        self._sound = None                # The startup sound the mouth follows: see startup_sound.
        self.device = None                # The open board, from start until close.
        self.firmware = None              # The version it reported at start.
        self.lock = threading.RLock()
        self.state, self.version = 'new', 0
        self.speaking = False
        self.demo = False
        self.sample = (b'',0.)
        # Startup sound is written up to about 1.5 s ahead (BufferedOutput), 46 ms per sample.
        self.samples = deque(maxlen=48)
        self.last_level, self.last_sent = -1, float('-inf')
        self.stop_event = threading.Event()
        self.worker = None
        self.fade_at = None
        self.eye_color = AWAKE_EYES
        self.mouth = 'neutral'            # Emotion of the running mouth animation.
        self.chest_only = False           # The running animation leaves the head as it is.
        self.guarding = False             # Sentry mode's held red (guard).
        self.telepresent = False          # A telepresence call holds the lights until shutdown.
        self.flash_until = float('-inf')  # The alarm's flashing, until then.
        self._flash_on = True
        self._flash_at = float('-inf')
        self.eyes_sent = float('-inf')    # When the eye colour was last sent between lines.
        self.blinking = False             # A requested blink is dark on purpose: no refresh over it.
        self.pride = None                 # callable -> True while pride mode is on (the state owner's voice modes).
        self.charge_meter = None          # callable -> (percent, charging) or None: the drive base's battery reading.
        self.pride_on, self.pride_sent = False, float('-inf')
        self.christmas = None             # callable -> True while Christmas mode is on (the state owner's voice modes).
        self.christmas_eye, self.christmas_sent = None, float('-inf')   # The colour shown, and when.
        self.christmas_chest, self.christmas_chest_sent = False, float('-inf')
        self.trace = None
        self.on_command = []              # Observers (zone, command) of each command written; the dashboard mirror.
        self.heard = b''                  # Bytes the board sent since the last full line (a reboot prints "ready").
        self.reconnects = 0               # Reopen attempts since the last fault.
        self.retry_at = float('-inf')

    def _send(self, zone, command):
        if self.device is None:
            return
        if (zone == 'head' and command.startswith('EYE:') and command != 'EYE:0,0,0' and self.christmas_eye is not None
                and not self.guarding and not self.telepresent and self.clock() >= self.flash_until):
            command = 'EYE:' + ','.join(map(str, CHRISTMAS_EYE))   # Christmas: never red, never any feeling's colour.
        data = (PREFIX[zone]+command+'\n').encode('ascii')
        try:
            if self.device.write(data) != len(data):
                raise OSError('short write')
        except Exception:
            shutting_down = command.startswith('FADEOFF')
            self.state = 'faulted'
            self.version += 1
            # One best-effort stop of both strips and no success claim; the firmware's own watchdog
            # closes the mouth if this does not arrive either. The level worker reopens the port.
            self.speaking = self.demo = False
            if not shutting_down:
                try: self.device.write(b'SPEAK_STOP\nH:ACTIVE\n')
                except Exception: pass
            raise ProviderFailure('LEDWriteFailed') from None
        for hook in self.on_command:
            try:
                hook(zone, command)
            except Exception:
                pass   # A display observer never affects the lights.

    def _both(self, command):
        for zone in PREFIX:
            self._send(zone,command)

    def _identify(self, device=None, attempts=HELLO_ATTEMPTS):
        """The board names its firmware and version; anything else on this port is not ours."""
        device = device or self.device
        for _ in range(attempts):
            device.write(b'HELLO\n')
            for _ in range(3):
                fields = device.readline().decode('ascii','replace').split()
                # "ready" is the same line, printed by a board that has just booted.
                if len(fields) >= 3 and fields[0] in ('hello','ready') and fields[1] == FIRMWARE:
                    return fields[2]
        raise ProviderFailure('LEDBoardNotIdentified')

    def start(self):
        if self.state != 'new':
            raise ProviderFailure('LEDAlreadyStarted')
        self.device = self.opener(self.port)
        try:
            self.firmware = self._identify()
        except BaseException:
            device, self.device = self.device, None
            device.close()   # Never a light command to a board that did not answer as ours.
            raise
        with self.lock:
            self._both('PRIDE:0')  # Clear an inherited firmware overlay.
            self._send('chest', 'XMAS:0')
            startup = 'STARTUP' if self.startup_seconds is None else f'STARTUP:{round(self.startup_seconds*1000)}'
            self._send('head',startup)   # The mouth flickers on; it ends awake, in the idle glow.
            self._send('head','EYE:'+','.join(map(str,AWAKE_EYES)))
            self._send('chest',startup)
            self.state = 'ready'
            if self.trace: self.trace.emit('led_lifecycle',kind='startup',status='commands_sent',
                                           evidence='display_unverified',firmware=self.firmware)
        self.worker = threading.Thread(target=self._levels,name='led-levels',daemon=True)
        self.worker.start()

    def startup_sound(self, heard_at, level_at, wait, grow, end):
        """The startup sound will first be heard at heard_at (this owner's clock). From then the mouth
        follows it (owner, November 21; LED firmware 0.8.0): dark for `wait` seconds, a light or two
        twinkling until `grow`, then lit from the centre outwards, as far as it goes before READY by
        `end`; and all the while it is told how loud the sound is (level_at(seconds into it) -> 0-255,
        or None when it cannot say). Only a start that will call ready() does this."""
        with self.lock:
            if self.startup_seconds is None:
                return
            self._sound = {'at': heard_at, 'level_at': level_at, 'moments': (wait, grow, end),
                           'told': False, 'level': -1, 'sent': float('-inf')}

    def _follow_startup_sound(self, now):
        sound = self._sound
        if sound is None or now < sound['at']:
            return
        if not sound['told']:
            sound['told'] = True
            self._send('head', 'STARTUP_SOUND:' + ','.join(str(round(m * 1000)) for m in sound['moments']))
        level = sound['level_at'](now - sound['at'])
        if level is not None and (abs(level - sound['level']) >= 6 or now - sound['sent'] >= .5):
            self._send('head', f'STARTUP_LEVEL:{level}')
            sound['level'], sound['sent'] = level, now

    def ready(self):
        """Everything has loaded: the chest's bars lock full and the mouth comes fully on, over about a
        second (the visor goes up meanwhile). Only a start given startup_seconds waits for this."""
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            self._sound = None            # The mouth's startup is over: no more of the sound's loudness.
            self._both('READY')
            if self.trace: self.trace.emit('led_lifecycle',kind='ready',status='commands_sent',
                                           evidence='display_unverified')

    def wink(self):
        """One eye dark for a moment (LED firmware 0.7.0's WINK: the board times it and brings the eye
        back as it then is). The other eye, the mouth and the chest are left alone."""
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            self._send('head','WINK')

    def pcm(self, data, at):
        # Called on the audio callback: a bounded timestamped mailbox, no serial,
        # locks, amplitude computation, logging or unbounded queue.
        self.samples.append((bytes(data[:4096]),at))

    def clear_pcm(self):
        with self.lock:
            self.samples.clear()
            self.sample = (b'',0.)

    def tick(self):
        with self.lock:
            if self.state != 'ready':
                return
            now = self.clock()
            self._pride_lease(now)
            festive = self._christmas_eyes(now)
            self._christmas_chest(festive, now)
            self._follow_startup_sound(now)
            if not (self.speaking or self.demo):
                if (not festive and not self.chest_only and not self.blinking
                        and now - self.eyes_sent >= EYE_REFRESH_SECONDS):
                    self._send('head', 'EYE:' + ','.join(map(str, self.eye_color)))
                    self.eyes_sent = now
                return
            if self.telepresent and now - self.eyes_sent >= EYE_REFRESH_SECONDS:
                self._send('head', 'EYE:' + ','.join(map(str, self.eye_color)))   # Heals a dropped repaint.
                self.eyes_sent = now
            while self.samples and self.samples[0][1]<=now:
                self.sample = self.samples.popleft()
            pcm,at = self.sample
            level = (GUARD_LEVEL if self.guarding else 180) if self.demo else 0
            if self.speaking and pcm and 0 <= now-at < .2:
                samples = array('h',pcm[:len(pcm)//2*2])
                if sys.byteorder != 'little': samples.byteswap()
                level = min(255,int(math.sqrt(sum(v*v for v in samples)/len(samples))/32768*800))
            if now < self.flash_until:
                if now-self._flash_at >= FLASH_SECONDS:
                    self._flash_on, self._flash_at = not self._flash_on, now
                    self._send('head','EYE:'+(','.join(map(str,self.eye_color)) if self._flash_on else '0,0,0'))
                if not self.speaking:
                    level = 255 if self._flash_on else 0
            elif not self._flash_on:
                self._flash_on = True   # The flash is over: the eyes come back on.
                self._send('head','EYE:'+','.join(map(str,self.eye_color)))
            if abs(level-self.last_level)>=8 or now-self.last_sent>=.5:
                self._send('head',f'SPEAK_LEVEL:{level}')
                self.last_level,self.last_sent = level,now

    def _christmas_eyes(self, now) -> bool:
        """Tree-bulb yellow eyes while Christmas mode is on, spoken lines included; never over sentry mode's red, a
        blink, the alarm's flashing or a telepresence call. Off again, the ordinary eye colour comes back."""
        on = bool(self.christmas and not self.guarding and not self.telepresent and self.christmas())
        if not on:
            if self.christmas_eye is not None:
                self.christmas_eye = None
                self._send('head', 'EYE:' + ','.join(map(str, self.eye_color)))
                self.eyes_sent = now
                if self.trace:
                    self.trace.emit('led_lifecycle', kind='christmas_off', status='commands_sent',
                                    evidence='display_unverified')
            return False
        if self.blinking or now < self.flash_until:
            return True
        if self.christmas_eye is None or now - self.christmas_sent >= EYE_REFRESH_SECONDS:
            if self.christmas_eye is None and self.trace:
                self.trace.emit('led_lifecycle', kind='christmas_on', status='commands_sent',
                                evidence='display_unverified')
            self.christmas_eye = CHRISTMAS_EYE
            self._send('head', 'EYE:' + ','.join(map(str, self.christmas_eye)))
            self.christmas_sent = self.eyes_sent = now
        return True

    def _christmas_chest(self, on, now):
        """Christmas lights on the chest while the Christmas eyes run (so never over sentry mode's red or
        a telepresence call); XMAS:0 once when they stop. A board that is not renewed drops it within 10 s."""
        if on and now - self.christmas_chest_sent >= PRIDE_REFRESH_SECONDS or on != self.christmas_chest:
            self._send('chest', 'XMAS:1' if on else 'XMAS:0')
            self.christmas_chest, self.christmas_chest_sent = on, now

    def _pride_lease(self, now):
        """Rainbow mouth and chest while pride mode is on; never over sentry mode's red."""
        on = bool(self.pride and not self.guarding and self.pride())
        if on and now - self.pride_sent >= PRIDE_REFRESH_SECONDS or on != self.pride_on:
            self._both('PRIDE:1' if on else 'PRIDE:0')
            if on != self.pride_on and self.trace:
                self.trace.emit('led_lifecycle', kind='pride_on' if on else 'pride_off',
                                status='commands_sent', evidence='display_unverified')
            self.pride_on, self.pride_sent = on, now

    def _levels(self):
        while not self.stop_event.wait(.05):
            try:
                if self.state == 'faulted':
                    self._reconnect()
                    continue
                self._board_news()
                self.tick()
            except Exception as exc:
                if self.trace:
                    self.trace.emit('led_fault',reason=str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
                with self.lock:
                    if self.state not in {'ready', 'faulted'}:
                        return            # Shutting down: no reopen.
                    self.state = 'faulted'
                    self.retry_at = self.clock() + RECONNECT_SECONDS

    def _board_news(self):
        """Read what the board said. It speaks only at boot ("ready ..."): a reboot mid-run (power dip)
        leaves both strips dark and the mouth deaf to levels until it is told what to show again."""
        waiting = getattr(self.device, 'in_waiting', 0) if self.device is not None else 0
        if not waiting:
            return
        with self.lock:
            self.heard += self.device.read(waiting)
            *lines, self.heard = self.heard.split(b'\n')
            if any(line.split()[:2] == [b'ready', FIRMWARE.encode()] for line in lines):
                if self.trace:
                    self.trace.emit('led_board_restarted', speaking=self.speaking, mouth=self.mouth)
                self._repaint()

    def _repaint(self):
        """Send what the lights should be showing now: after a board reboot or a reopened port."""
        if self.state != 'ready':
            return
        self.last_level, self.last_sent, self.eyes_sent, self.pride_sent = -1, float('-inf'), self.clock(), float('-inf')
        self._both('PRIDE:0')
        self.pride_on = False
        self.christmas_eye, self.christmas_sent = None, float('-inf')   # The next tick repaints it.
        self._send('chest', 'XMAS:0')
        self.christmas_chest, self.christmas_chest_sent = False, float('-inf')
        self._send('head', 'ACTIVE')
        self._send('head', 'EYE:' + ','.join(map(str, self.eye_color)))
        if self.speaking or self.demo:
            self._send('head', 'SPEAK:' + self.mouth)
            self._send('chest', 'SPEAK:' + self.mouth)
        elif self.mouth != 'neutral':
            for command in ('SPEAK:' + self.mouth, 'SPEAK_LEVEL:0', 'SPEAK_STOP', 'ACTIVE'):
                self._send('head', command)   # The idle glow's colour, as react() and settle() leave it.
            self._send('chest', 'SPEAK_STOP')
        else:
            self._send('chest', 'SPEAK_STOP')

    def _reconnect(self):
        """A failed write left the board faulted: reopen the port and repaint, a few times. The open and
        the identity check run outside the lock, so a line starting meanwhile is refused at once
        (LEDUnavailable) instead of waiting seconds for the board."""
        with self.lock:
            if self.state != 'faulted' or self.clock() < self.retry_at:
                return
            if self.reconnects >= RECONNECT_ATTEMPTS:
                self.state = 'lost'
                if self.trace:
                    self.trace.emit('led_reconnect_failed', attempts=self.reconnects)
                return
            self.reconnects += 1
            self.retry_at = self.clock() + RECONNECT_SECONDS
            old, self.device = self.device, None
        try:
            if old is not None:
                old.close()
        except Exception:
            pass
        device = None
        try:
            device = self.opener(self.port)
            firmware = self._identify(device, attempts=3)   # About 1 s: shutdown joins this worker within 2.
        except Exception as exc:
            if device is not None:
                try: device.close()
                except Exception: pass
            if self.trace:
                self.trace.emit('led_reconnect', status='failed', attempt=self.reconnects,
                                reason=str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__)
            return
        with self.lock:
            if self.state != 'faulted':        # Shutdown began meanwhile: never repaint over it.
                device.close()
                return
            self.device, self.firmware, self.heard = device, firmware, b''
            self.state = 'ready'
            self._repaint()
            if self.trace:
                self.trace.emit('led_reconnect', status='reconnected', attempt=self.reconnects, firmware=self.firmware)
            self.reconnects = 0

    def blink(self, request, cancel, valid):
        with self.lock:
            if self.state!='ready': raise ProviderFailure('LEDUnavailable')
            if request.pattern!='blink' or request.version!=self.version or self.clock()>=request.expires_at:
                raise ProviderFailure('StaleLEDRequest')
            cancel.check()
            if not valid(): raise ProviderFailure('StaleLEDRequest')
            self.version += 1
            token = self.version
            restore = 'EYE:'+','.join(map(str,self.eye_color))
            self.blinking = True
        try:
            for _ in range(3):
                for command,seconds in (('EYE:0,0,0',.15),(restore,.2)):
                    with self.lock:
                        cancel.check()
                        if not valid() or self.state!='ready' or token!=self.version or self.clock()>=request.expires_at:
                            raise ProviderFailure('StaleLEDRequest')
                        self._send('head',command)
                    deadline=self.clock()+seconds
                    while self.clock()<deadline:
                        cancel.check()
                        self.wait(min(.025,deadline-self.clock()))
            return 'commands_sent'
        finally:
            with self.lock:
                self.blinking = False
                # Restore an interrupted blink, but never override shutdown/new work.
                if self.state=='ready' and token==self.version:
                    self._send('head',restore)
                    self.version += 1

    def guard(self, on):
        """Sentry mode on: eyes, mouth and chest red until it ends (speech stays red). Off: the
        ordinary awake lights. Returns the version, like begin."""
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            self.version += 1
            self.guarding, self.flash_until, self._flash_on = on, float('-inf'), True
            if on:
                self.speaking, self.demo, self.chest_only = False, True, False
                self.last_level, self.last_sent = -1, float('-inf')
                self.eye_color, self.mouth = COLORS['angry'], 'angry'
                self._send('head','EYE:'+','.join(map(str,self.eye_color)))
                self._send('head','SPEAK:angry')
                self._send('chest','SPEAK:angry')
            else:
                self.speaking = self.demo = False
                self.eye_color = AWAKE_EYES
                self._send('head','SPEAK_LEVEL:0')
                self._send('head','SPEAK_STOP')
                self._send('head','ACTIVE')
                self._send('head','EYE:'+','.join(map(str,self.eye_color)))
                self._send('chest','SPEAK_STOP')
            if self.trace: self.trace.emit('led_lifecycle',kind='sentry_on' if on else 'sentry_off',
                                           status='commands_sent',evidence='display_unverified')
            return self.version

    def telepresence(self):
        """A telepresence call: magenta eyes, and the mouth follows the voice played (the owner's) for
        the rest of the run; only shutdown ends it. Returns the version, like begin."""
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            self.version += 1
            self.telepresent = True
            self.speaking, self.demo, self.chest_only = True, False, False
            self.last_level, self.last_sent = -1, float('-inf')
            self.eye_color, self.mouth = TELEPRESENCE_EYES, 'neutral'
            self._send('head','EYE:'+','.join(map(str,self.eye_color)))
            self.eyes_sent = self.clock()
            self._send('head','SPEAK:neutral')
            self._send('chest','SPEAK:neutral')
            if self.trace: self.trace.emit('led_lifecycle',kind='telepresence',status='commands_sent',
                                           evidence='display_unverified')
            return self.version

    def flash(self, seconds):
        """The alarm: while guarding, the red eyes and mouth flash on and off for this long."""
        with self.lock:
            if self.state == 'ready' and self.guarding:
                self.flash_until = self.clock() + seconds

    def begin(self, pattern='neutral', *, speaking=False, request=None):
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            if pattern not in PATTERNS or pattern=='blink': raise ProviderFailure('UnknownLEDPattern')
            if self.guarding:
                pattern = 'angry'   # Sentry mode: every line in red.
            if request and (request.version!=self.version or self.clock()>=request.expires_at):
                raise ProviderFailure('StaleLEDRequest')
            self.version += 1
            self.chest_only = pattern=='sparkle' and not speaking
            if self.chest_only:
                self.speaking = self.demo = False   # No mouth levels: the head is not part of it.
                self._send('chest','COMPLIMENT')
                return self.version
            if pattern=='sparkle':
                # October 22 (0421a222): run before his words, the sparkle added 2.5 s before he spoke.
                # With words, the chest sparkles while the mouth talks as it always does.
                self.speaking,self.demo = True,False
                self.last_level,self.last_sent = -1,float('-inf')
                self.eye_color = COLORS['neutral']
                self._send('head','EYE:'+','.join(map(str,self.eye_color)))
                self._send('head','SPEAK:neutral')
                self.mouth = 'neutral'
                self._send('chest','COMPLIMENT')
                return self.version
            self.speaking,self.demo = speaking,not speaking
            self.last_level,self.last_sent = -1,float('-inf')
            self.eye_color = COLORS[pattern]
            self._send('head','EYE:'+','.join(map(str,self.eye_color)))
            self._send('head','SPEAK:'+pattern)
            self.mouth = pattern
            self._send('chest','SPEAK:'+pattern)
            return self.version

    def feel(self, pattern):
        """Turn the line being spoken to a feeling: the eyes, the mouth's colour and the chest pattern
        change and the line's own finish() still ends it. False when no ordinary line is being
        spoken (nothing is sent); sentry mode's red and a running sparkle are left alone."""
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            if pattern not in COLORS: raise ProviderFailure('UnknownLEDPattern')
            if not self.speaking or self.guarding or self.chest_only: return False
            if pattern == self.mouth and self.eye_color == COLORS[pattern]: return True
            self.eye_color = COLORS[pattern]
            self._send('head','EYE:'+','.join(map(str,self.eye_color)))
            self._send('head','SPEAK:'+pattern)
            self.mouth = pattern
            self.last_level,self.last_sent = -1,float('-inf')   # SPEAK: restarts the mouth from silence.
            self._send('chest','SPEAK:'+pattern)
            return True

    def react(self, pattern):
        """Show a feeling without words (an expression after a line, or before the next): the eyes and
        the mouth's idle glow take its colour and the chest runs its pattern; the mouth does not move.
        Returns the token finish() ends it with, or None in sentry mode, whose red stays."""
        with self.lock:
            if self.state != 'ready': raise ProviderFailure('LEDUnavailable')
            if pattern not in COLORS: raise ProviderFailure('UnknownLEDPattern')
            if self.guarding: return None
            self.version += 1
            self.speaking = self.demo = False
            self.chest_only = True          # finish() then ends the chest pattern and leaves the head as it is.
            self.eye_color = COLORS[pattern]
            self._send('head','EYE:'+','.join(map(str,self.eye_color)))
            self.eyes_sent = self.clock()
            # SPEAK: sets the colour the mouth's idle glow uses; stopping at once leaves only the glow.
            self._send('head','SPEAK:'+pattern)
            self._send('head','SPEAK_LEVEL:0')
            self._send('head','SPEAK_STOP')
            self._send('head','ACTIVE')     # SPEAK_STOP suspends firmware blinking.
            self.mouth = pattern
            self._send('chest','SPEAK:'+pattern)
            return self.version

    def settle(self):
        """A reply that showed a feeling is over: the eyes and the mouth's idle glow go back to the
        colours a plain line leaves them in (owner, November 15: red eyes stayed red until his next
        line). True when commands went out; nothing is sent while a line, a light request or sentry
        mode has the lights, or when they are already plain. The chest is idle by then already."""
        with self.lock:
            if self.state != 'ready' or self.speaking or self.demo or self.guarding or self.chest_only:
                return False
            if self.mouth == 'neutral' and self.eye_color == COLORS['neutral']:
                return False
            self.eye_color = COLORS['neutral']
            self._send('head','EYE:'+','.join(map(str,self.eye_color)))
            self.eyes_sent = self.clock()
            if self.mouth != 'neutral':
                self._send('head','SPEAK:neutral')   # The glow's colour, stopped at once, as in react().
                self._send('head','SPEAK_LEVEL:0')
                self._send('head','SPEAK_STOP')
                self._send('head','ACTIVE')
                self.mouth = 'neutral'
            return True

    def finish(self, token):
        with self.lock:
            if token != self.version or self.state != 'ready':
                return 'failed' if self.state=='faulted' else 'superseded'
            if self.guarding:
                # Back to the held red glow between lines; the chest stays red.
                self.speaking, self.demo = False, True
                self.last_level, self.last_sent = -1, float('-inf')
                self.version += 1
                return 'commands_sent'
            self.speaking = self.demo = False
            if not self.chest_only:
                self._send('head','SPEAK_LEVEL:0')
                self._send('head','SPEAK_STOP')
                self._send('head','ACTIVE')  # SPEAK_STOP suspends firmware blinking.
            self.chest_only = False
            self._send('chest','SPEAK_STOP')
            self.version += 1
            return 'commands_sent'

    def cancel(self):
        # Lifecycle shutdown wins over late speech cleanup and queued tools.
        with self.lock:
            if self.state in {'closing','closed'}: return
            self.stop_event.set()
            self.speaking = self.demo = False
            self.version += 1
            failed = False
            self.state = 'closing'
            try:
                # Owner, November 15: with the battery level known, the chest's fade ends in the charge
                # meter (firmware 0.3.0) instead of going dark until the battery menu paints it.
                meter = self._shutdown_meter() if self.device is not None else None
                for zone in (PREFIX if self.device is not None else ()):
                    command = f'FADEOFF:{meter[0]}:{int(meter[1])}' if zone == 'chest' and meter else 'FADEOFF'
                    try: self._send(zone,command)
                    except ProviderFailure: failed = True
                if failed: raise ProviderFailure('LEDFadeCommandFailed')
                if self.trace: self.trace.emit('led_lifecycle',kind='shutdown',status='commands_sent',evidence='display_unverified',
                                               charge_meter=list(meter) if meter else None)
            finally:
                self.fade_at = self.clock()
                self.state = 'closing'

    def _shutdown_meter(self):
        """(percent, charging) for the chest's shutdown fade to end in, or None for a plain fade."""
        if self.charge_meter is None:
            return None
        try:
            reading = self.charge_meter()
        except Exception:
            return None   # A failed reading costs only the meter; the fade still runs.
        if not isinstance(reading, tuple) or len(reading) != 2:
            return None
        percent, charging = reading
        if type(percent) is not int or not 0 <= percent <= 100:
            return None
        return percent, bool(charging)

    def close(self):
        if self.state=='closed': return
        try:
            self.cancel()
        finally:
            if self.worker:
                self.worker.join(timeout=2.)
                if self.worker.is_alive(): raise ProviderFailure('LEDWorkerDidNotStop')
            if self.device is not None:
                if self.fade_at is not None:
                    self.wait(max(0.,4.-(self.clock()-self.fade_at)))
                device, self.device = self.device, None
                device.close()
            self.state = 'closed'
