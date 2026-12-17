"""Local habits of a place. Only coarse detector categories, never identities or activities.

A day can vote once per context. The camera missing a thing is never evidence it left.
Changes verified by Places, human requests and safety/attention targets stay independent.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import threading

from .present import PET_LABELS

SCHEMA = """
INSERT OR IGNORE INTO meta VALUES('household_schema','1');
CREATE TABLE IF NOT EXISTS household_days(
 scope TEXT NOT NULL, day INTEGER NOT NULL, building_id TEXT REFERENCES buildings(id) ON DELETE CASCADE,
 room_id TEXT REFERENCES places(id) ON DELETE CASCADE, watched INTEGER NOT NULL,
 sightings TEXT NOT NULL, offered TEXT, PRIMARY KEY(scope,day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS household_responses(
 id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
 source_turn TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
 occasion TEXT NOT NULL REFERENCES conversation_exchanges(id) ON DELETE CASCADE,
 day INTEGER NOT NULL, topic TEXT NOT NULL, response TEXT NOT NULL, offered INTEGER);
CREATE INDEX IF NOT EXISTS household_by_listener ON household_responses(person_id,day);
"""

HORIZON = 28                 # Local dates, including today.
SAMPLE_DAYS = 14             # Most recent adequately sampled dates within that horizon.
MAX_DAYS = 384               # Across all buildings and rooms.
MAX_RESPONSES = 256
FRESH = 4.
# Limit suggestions to ordinary, portable categories the local detector can actually see.
# No people, bodies, medical inferences, screens, printed text or personal identities.
PORTABLE = frozenset('bicycle backpack umbrella suitcase frisbee skateboard kite book vase'.split()) | {
    'sports ball', 'tennis racket', 'baseball glove', 'teddy bear', 'baseball bat'}
TRACKED = PORTABLE | {'pet', 'cup', 'bottle', 'bowl', 'clock', 'remote', 'keyboard', 'mouse', 'tv',
                      'laptop', 'chair', 'potted plant', 'couch', 'dining table', 'toaster', 'cell phone'}


def category(label):
    return 'pet' if label in PET_LABELS else label


def day_and_context(wall: float, faces: int) -> tuple[int, int]:
    local = datetime.fromtimestamp(wall)
    # Four six-hour periods and two positive counts of visible company. An empty
    # view says nothing about who is around. No face data or names are kept.
    return local.date().toordinal(), (1 << (local.hour // 6)) | (0 if not faces else 16 if faces == 1 else 32)


@dataclass(frozen=True)
class Day:
    day: int
    watched: int
    sightings: dict[str, int]
    offered: str | None


def usual(history: list[Day], context: int) -> set[str]:
    """Regular overall, or especially regular at this time or with this much company."""
    normal = set()
    for bit in (0, context & 15, context & 48):
        dates = [d for d in history if not bit or d.watched & bit]
        minimum = 3 if bit else 4
        if len(dates) < minimum:
            continue
        for key in {k for d in dates for k in d.sightings}:
            count = sum(1 for d in dates if key in d.sightings and (not bit or d.sightings[key] & bit))
            if count >= minimum and count * 2 >= len(dates):
                normal.add(key)
    return normal


@dataclass
class Streak:
    first: float
    last: float
    frames: int = 1

    def add(self, at):
        if at - self.last > 5:
            self.first, self.frames = at, 0
        if at > self.last:
            self.last = at
            self.frames += 1

    def steady(self, frames, seconds):
        return self.frames >= frames and self.last - self.first >= seconds


class Household:
    """Owned by CoreState. Cache yesterday's baseline, add only new daily evidence."""

    def __init__(self, store, trace):
        self.store, self.trace = store, trace
        self.lock = threading.RLock()
        self.key = None
        self.last = float('-inf')
        self.streaks = {}
        self.background = self.normal = frozenset()
        self.cues = {}
        self.today = {}
        self.history = {}

    def reset(self):
        with self.lock:
            self.key = None
            self.streaks.clear()
            self.cues.clear()
            self.background = self.normal = frozenset()

    def _load(self, building, room, day):
        self.site = 'b:' + (building or '')
        self.scope = 'r:' + room if room else self.site
        self.today, self.history = {}, {}
        for scope in dict.fromkeys((self.site, self.scope)):
            rows = self.store.rows(
                'SELECT day,watched,sightings,offered FROM household_days WHERE scope=? AND day BETWEEN ? AND ? '
                'ORDER BY day DESC LIMIT ?', (scope, day-HORIZON+1, day, SAMPLE_DAYS+1))
            dates = [Day(r['day'], r['watched'], json.loads(r['sightings']), r['offered']) for r in rows]
            self.today[scope] = dates.pop(0) if dates and dates[0].day == day else Day(day, 0, {}, None)
            self.history[scope] = dates[:SAMPLE_DAYS]

    def _baseline(self, room, context):
        here = self.history[self.scope]
        common = usual(self.history[self.site], context)
        local = usual(here, context) if room else common
        self.cues = {}
        if room and len(here) >= 5:
            for label in PORTABLE:
                seen = [i for i, d in enumerate(here) if label in d.sightings]
                if any(d.offered == label for d in here[:4]):
                    continue
                if len(seen) >= 4 and seen[0] >= 4:
                    self.cues[label] = 'seen before here, with a gap of several observed days'
                elif not seen:
                    self.cues[label] = ('familiar elsewhere, seldom detected in this room' if label in common
                                       else 'not detected in recent samples of this room')
        rested = {d.offered for d in [self.today[self.scope], *here[:4]] if d.offered}
        # Rest a recent suggestion without describing it to a person as a regular sight.
        self.normal = frozenset((local | common) - self.cues.keys())
        self.background = self.normal | rested

    def observe(self, rows, now, wall, building, room, face_count):
        """Sample only distinct, fresh frames. One long afternoon still counts as one day."""
        with self.lock:
            at = max((r['at'] for r in rows if not r.get('recently_seen')), default=None)
            if at is None or at <= self.last or not 0 <= now-at <= FRESH:
                return
            self.last = at
            day, mask = day_and_context(wall, face_count)
            key = (building, room, day, mask)
            if self.key != key:
                if not self.key or self.key[:3] != key[:3]:
                    self._load(building, room, day)
                self._baseline(room, mask)
                # Losing sight of a face shouldn't wipe out the evidence for the room itself.
                if not self.key or self.key[:3] != key[:3] or (self.key[3] & 15) != (mask & 15):
                    self.streaks.clear()
                self.streaks.pop('company', None)
                self.key = key
            fresh = [r for r in rows if r['at'] == at and not r.get('recently_seen')
                     and r.get('samples', 0) >= 2 and r.get('score', 0.) >= .6]
            if not fresh:
                return
            labels = {category(r['label']) for r in fresh
                      if r['label'] in PET_LABELS or r.get('label_samples', r['samples']) >= 2} & TRACKED
            for label in labels | {'*', 'company'}:
                self.streaks.setdefault(label, Streak(at, at)).add(at)
            if not self.streaks['*'].steady(6, 8.):
                return
            if not self.streaks['company'].steady(3, 2.5):
                mask &= 15   # Wait for a stable count before giving this situation credit.
            seen = {k for k, s in self.streaks.items() if k in TRACKED and s.steady(3, 2.5)
                    and at-s.last <= 2.}
            changes = {}
            for scope, old in self.today.items():
                if old.watched & mask == mask and all(old.sightings.get(k, 0) & mask == mask for k in seen):
                    continue
                hits = dict(old.sightings)
                for k in seen:
                    hits[k] = hits.get(k, 0) | mask
                changes[scope] = Day(day, old.watched | mask, hits, old.offered)
            if not changes:
                return
            with self.store.transaction() as conn:
                for scope, row in changes.items():
                    conn.execute('INSERT INTO household_days VALUES(?,?,?,?,?,?,?) ON CONFLICT(scope,day) '
                                 'DO UPDATE SET watched=excluded.watched,sightings=excluded.sightings',
                                 (scope, day, building, room if scope != self.site else None, row.watched,
                                  json.dumps(row.sightings, sort_keys=True, separators=(',', ':')), row.offered))
                if any(not self.today[k].watched for k in changes):
                    conn.execute('DELETE FROM household_days WHERE day<=?', (day-HORIZON,))
                    conn.execute('DELETE FROM household_days WHERE (scope,day) IN (SELECT scope,day FROM household_days '
                                 'ORDER BY day DESC, scope LIMIT -1 OFFSET ?)', (MAX_DAYS,))
                    conn.execute('DELETE FROM household_responses WHERE day<=?', (day-HORIZON,))
            self.today.update(changes)
            self.trace.emit('household_sample', room=bool(room), categories=len(seen),
                            prior_days=len(self.history[self.scope]), routine=len(self.background))

    def in_picture(self, picture, *, initiating, avoid=frozenset()):
        """Quiet the conversation copy only. Perception, movement, direct questions and
        independently verified room changes still have the full evidence."""
        normal = self.background | avoid if initiating else self.normal
        if not normal:
            return
        if initiating:
            for field in ('things_seen', 'newly_in_view'):
                if field in picture:
                    picture[field] = [r for r in picture[field] if r.get('thing', r.get('label')) not in normal]
            if 'pet' in normal:
                picture.pop('pet', None)
        else:
            for item in picture.get('things_seen', ()):
                if item['thing'] in normal:
                    item['usual'] = True
            if 'pet' in normal and picture.get('pet'):
                picture['pet']['usual'] = True

    def suggestion(self, now, wall, avoid):
        """One optional lead per sampled room/day, only on an already scheduled plan.
        Offering it is not hearing it. There is no new observation, action or delivery receipt."""
        with self.lock:
            if not self.key or not self.key[1] or self.key[2] != day_and_context(wall, 0)[0]:
                return None
            today = self.today[self.scope]
            if today.offered or not today.watched:
                return None
            for label in sorted(self.cues, key=lambda k: (self.cues[k], k)):
                sighting = self.streaks.get(label)
                if (label in avoid or label in self.background or not sighting or
                        not sighting.steady(5, 6.) or not 0 <= now-sighting.last <= FRESH):
                    continue
                with self.store.transaction() as conn:
                    changed = conn.execute('UPDATE household_days SET offered=? WHERE scope=? AND day=? '
                                           'AND offered IS NULL', (label, self.scope, today.day)).rowcount
                if not changed:
                    return None
                self.today[self.scope] = Day(today.day, today.watched, today.sightings, label)
                self.background = self.background | {label}
                self.trace.emit('household_offered', category=label)
                return {'possible': label, 'pattern': self.cues[label],
                        'meaning': 'Tentative detector hint. Check if useful. Never assume identity, a move or absence.'}
        return None


def topics(line):
    """Match a coarse category in Rex's own words, never in a raw transcript."""
    import re
    words = ' ' + ' '.join(re.findall('[a-z]+', line.lower())) + ' '
    return {category(label) for label in (TRACKED | PET_LABELS)
            if ' '+label+' ' in words or ' '+label+'s ' in words}


def response(conn, *, person, session, exchange, source, receipt, reaction, wall):
    """Keep the model's explicit response judgment tied to one actual, private line.
    Never turn timing, a look, a sound or a multi-topic line into a preference."""
    previous = conn.execute("SELECT heard_text FROM conversation_exchanges WHERE id=? AND session_id=? "
                            "AND person_id=? AND status='completed' AND heard_text<>'' AND created_at BETWEEN ? AND ?",
                            (exchange, session, person, wall-300, wall)).fetchone()
    if not previous:
        return
    labels = topics(previous[0])
    if len(labels) != 1:
        return
    day = day_and_context(wall, 0)[0]
    conn.execute('INSERT OR IGNORE INTO household_responses VALUES(?,?,?,?,?,?,?,NULL)',
                 (receipt, person, source, exchange, day, labels.pop(), reaction))
    conn.execute('DELETE FROM household_responses WHERE day<=?', (day-HORIZON,))
    conn.execute('DELETE FROM household_responses WHERE rowid IN (SELECT rowid FROM household_responses '
                 'ORDER BY day DESC, rowid DESC LIMIT -1 OFFSET ?)', (MAX_RESPONSES,))


def feedback(store, person, wall):
    """Two separate days of engagement may guide a choice. A recent refusal takes priority."""
    day = day_and_context(wall, 0)[0]
    answered, avoid, resting = {}, set(), set()
    offered_today = False
    for row in store.rows('SELECT topic, day, response, offered FROM household_responses WHERE person_id=? '
                          'AND day BETWEEN ? AND ? ORDER BY day DESC, rowid DESC',
                          (person, day-HORIZON+1, day)):
        label = row['topic']
        if row['response'] in ('asked_to_stop', 'flopped', 'invitation_declined'):
            avoid.add(label)
        elif row['offered'] is not None:
            offered_today |= row['offered'] == day
            if day-row['offered'] <= 4:
                resting.add(label)
        else:
            answered.setdefault(label, set()).add(row['day'])
    if offered_today:
        return [], avoid
    return [k for k, dates in answered.items() if len(dates) >= 2 and k not in (avoid | resting)], avoid


def offer_topic(store, person, topic, wall):
    """Use this pair of days once, even if the planner passes. This never records a delivery."""
    day = day_and_context(wall, 0)[0]
    with store.transaction() as conn:
        return conn.execute('UPDATE household_responses SET offered=? WHERE person_id=? AND topic=? '
                            'AND offered IS NULL AND day BETWEEN ? AND ?',
                            (day, person, topic, day-HORIZON+1, day)).rowcount > 0
