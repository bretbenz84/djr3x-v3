"""A dark room he could light: when to offer (owner, December 4).

Owner: "Rex has control of the lights for certain rooms that have IoT controls. Could he notice that a room is
dark and offer to turn the light on in that room?" Agreed with him: an offer only, never switching on his own
(November 17: lights change when a person asks); quiet when a TV is on; no hour of the night excluded.

The room evidence owner says the room he was told he is in has looked dark for a while (places.dark_room).
The house says which lights carry that room's name and that they read off (house.lights_off_in), read on a
thread of its own because Homebridge can take seconds. The initiative loop asks poll() and makes the offer
his next beat. One offer a room every six hours whatever the answer, kept across restarts, so a no is never
asked twice in an evening and nothing has to interpret the answer; a yes is a person asking, and the
house_devices tool on their turn does the rest.
"""
import json
from threading import Lock, Thread

OFFER_REST_S = 6 * 3600.   # One offer a room in this long.
RECHECK_S = 600.           # After the house said no (a light on, a TV on, no answer): ask it again this much later.
KEY = 'dark_room_offers'


class DarkRoomOffer:
    def __init__(self, places, house, store, clock, wall_clock, trace=None):
        self.places, self.house, self.store, self.clock, self.wall_clock, self.trace = places, house, store, clock, wall_clock, trace
        self.lock = Lock()
        self.checking = None       # room_id being read from the house
        self.found = None          # (room_id, answer) from the last read
        self.recheck = {}          # room_id -> clock time the house may be asked again
        rows = store.rows('SELECT value FROM meta WHERE key=?', (KEY,))
        self.offered = json.loads(rows[0]['value']) if rows else {}   # room_id -> wall time of the last offer

    def poll(self):
        """{'room_id','room','lights'} when an offer is due now, else None. Never waits on the house."""
        dark = self.places.dark_room()
        if dark is None:
            return None
        room = dark['room_id']
        if self.wall_clock() - self.offered.get(room, float('-inf')) < OFFER_REST_S:
            return None
        with self.lock:
            if self.found and self.found[0] == room:
                answer, self.found = self.found[1], None
                if self.trace: self.trace.emit('dark_room_checked', room=dark['room'], **answer)
                if answer['lights']:
                    return {**dark, 'lights': answer['lights']}
                self.recheck[room] = self.clock() + RECHECK_S
                return None
            if self.checking is None and self.clock() >= self.recheck.get(room, float('-inf')):
                self.checking = room
                Thread(target=self._check, args=(room, dark['room']), name='r3x-dark-room', daemon=True).start()
        return None

    def _check(self, room_id, name):
        try:
            answer = self.house.lights_off_in(name, self.places.room_names())
        except Exception as exc:
            answer = {'lights': [], 'why': type(exc).__name__}
        with self.lock:
            self.found, self.checking = (room_id, answer), None

    def made(self, room_id):
        """The offer became his next beat: this room rests."""
        wall = self.wall_clock()
        self.offered = {k: v for k, v in self.offered.items() if wall - v < OFFER_REST_S}
        self.offered[room_id] = wall
        with self.store.transaction() as conn:
            conn.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                         (KEY, json.dumps(self.offered)))
