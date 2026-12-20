"""What happened to Rex: one saved record of events, grouped into experiences.

docs/OWN_THREAD_PROPOSAL.md, step 4 widened (owner, December 12). Session 3725e26f: asked to find the
Christmas tree and go to it, he found it, rolled 1.49 m toward it and was stopped; seven minutes later, back
in the workshop, he could not say what he thought of it. He held the search camera's notes, a saved room
photo of the tree, three older photos of it and the owner's remark, in four places that each answered a
different question, and nothing that said "I went there, saw that, and this happened".

Two units, both written only by the state owner:

- An event is one thing that happened, with how he knows it: saw (his camera), did (an executor's receipt),
  told (a person's words, never promoted), worked out (put together by code, and said to be so). A fifth
  kind, knew before, is never stored: it is read from his earlier room photos when an experience is shown.
- An experience is events that belong together, grouped by links that already exist (the request that
  started a trip, a stay in one room on one day), never by meaning.

The record holds a line of words and pointers. The evidence stays with its owner: receipts with the drive
owner, room photos with the room evidence owner (places.py), saved looks in visual_observations, what
people said in the conversation record. Nothing here names a speaker, feeds voice or face learning, or is a
fact about a person. What a face shows is never written here. Times are the wall clock, so a restart keeps
them.

No model call is made here. A reply reads at most LATELY recent experiences and MATCHED that share words
with what is being talked about, looked up locally the way his tastes are (preferences.relevant).
"""
import base64
import json
from pathlib import Path
from uuid import uuid4

from .field_guide import GUIDE

SCHEMA = """CREATE TABLE IF NOT EXISTS rex_experiences(
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL, session_id TEXT NOT NULL, request_id TEXT,
    title TEXT NOT NULL, subject TEXT, words TEXT NOT NULL,
    building_id TEXT, room_id TEXT, room TEXT, room_sure INTEGER NOT NULL DEFAULT 0, spot_id TEXT,
    person_id TEXT REFERENCES people(id) ON DELETE CASCADE, own INTEGER NOT NULL DEFAULT 0, why TEXT, asked TEXT,
    started_at REAL NOT NULL, last_at REAL NOT NULL, times INTEGER NOT NULL DEFAULT 1, weight INTEGER NOT NULL,
    aired_at REAL, reviewed_at REAL, lasting INTEGER NOT NULL DEFAULT 0, summary TEXT);
CREATE INDEX IF NOT EXISTS rex_experiences_last ON rex_experiences(last_at);
CREATE INDEX IF NOT EXISTS rex_experiences_key ON rex_experiences(key);
CREATE TABLE IF NOT EXISTS rex_events(
    id TEXT PRIMARY KEY, experience_id TEXT NOT NULL REFERENCES rex_experiences(id) ON DELETE CASCADE,
    at REAL NOT NULL, how TEXT NOT NULL, what TEXT NOT NULL, sure TEXT,
    person_id TEXT REFERENCES people(id) ON DELETE CASCADE, told_by TEXT REFERENCES people(id) ON DELETE CASCADE,
    source TEXT NOT NULL, picture TEXT);
CREATE INDEX IF NOT EXISTS rex_events_experience ON rex_events(experience_id, at);"""

DAY = 86400.
KEPT_DAYS = 14               # Owner, December 12: an ordinary experience is kept a fortnight.
LATELY_SECONDS = 3 * 3600.   # "Earlier this visit".
LATELY = 3                   # Recent experiences shown with a request.
MATCHED = 2                  # Older ones shown because the talk names them.
EVENTS_SHOWN = 7
LOOKS_KEPT = 6               # Looks kept in one room's experience of one day.
PHOTO_BEFORE_S, PHOTO_AFTER_S = 60., 120.   # A room photo this close to an experience belongs to it.
KNEW_BEFORE_S = 12 * 3600.   # An older photo is "before" only from an earlier stretch of the day.
PICTURES_SHOWN = 2           # The reply adapters take two pictures with a request.
LASTING_MAX = 200            # Experiences the reflection has kept for good.
REVIEWED_AT_ONCE = 12        # Experiences one reflection reads.
MENTION_AFTER_S, MENTION_WITHIN_S = 60., 30 * 60.
HOWS = ('saw', 'did', 'told', 'worked out')
# Words of a title or note that say nothing about its subject.
GENERIC = frozenset({'looking', 'look', 'looks', 'took', 'going', 'trip', 'room', 'side', 'right', 'left',
                     'center', 'centre', 'near', 'earlier', 'picture', 'pictures', 'view', 'something', 'someone',
                     'somewhere', 'person', 'there', 'here', 'visible', 'around', 'close', 'noticed', 'gone'})


def keys(text):
    """The counted words of a line (familiarity.words), without the ones every title shares."""
    from .familiarity import words
    return set(words(text)) - GENERIC


def _clean(text, limit):
    return ' '.join(str(text or '').split())[:limit]


def _id():
    return uuid4().hex[:12]


def _ending(status, reason):
    """How a trip or one of its steps ended, in words; never a reason code."""
    from .actions import WHY_NOT
    reason = str(reason or '')
    if reason.startswith('stop_requested') or status == 'cancelled':
        return 'stopped when told to stop' if reason.startswith('stop_requested') else 'stopped before it finished'
    why = next((words for starts, words in WHY_NOT if reason.startswith(starts)), None)
    if status == 'partial':
        return 'stopped part of the way' + (f' ({why})' if why else '')
    return 'it did not happen' + (f' ({why})' if why else '')


# ------------------------------------------------------------------ writing (the state owner calls these)

def _insert(conn, *, kind, key, session_id, request_id, title, subject, place, person, own, why, asked, wall, weight):
    experience_id = _id()
    place = place or {}
    conn.execute('INSERT INTO rex_experiences(id,kind,key,session_id,request_id,title,subject,words,building_id,room_id,'
                 'room,room_sure,spot_id,person_id,own,why,asked,started_at,last_at,times,weight) '
                 'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)',
                 (experience_id, kind, key, session_id, request_id, _clean(title, 120), _clean(subject, 80) or None,
                  '[]', place.get('building_id'), place.get('room_id'), place.get('room'), int(bool(place.get('sure'))),
                  place.get('spot_id'), person, int(bool(own)), _clean(why, 200) or None, _clean(asked, 160) or None,
                  wall, wall, weight))
    return experience_id


def _add(conn, experience_id, wall, how, what, *, sure=None, person=None, told_by=None, source=None, picture=None):
    """One event, once: the same thing learned the same way is not a second event."""
    what = _clean(what, 240)
    if not what or how not in HOWS:
        return None
    if conn.execute('SELECT 1 FROM rex_events WHERE experience_id=? AND how=? AND what=?',
                    (experience_id, how, what)).fetchone() is not None:
        return None
    event_id = _id()
    conn.execute('INSERT INTO rex_events VALUES(?,?,?,?,?,?,?,?,?,?)',
                 (event_id, experience_id, wall, how, what, _clean(sure, 160) or None, person, told_by,
                  json.dumps(source or {}), picture))
    return event_id


def _reword(conn, experience_id):
    """The words an experience can be found by: its title, subject and what he saw and did. A person's
    words never widen it."""
    row = conn.execute('SELECT title, subject FROM rex_experiences WHERE id=?', (experience_id,)).fetchone()
    text = ' '.join([row['title'], row['subject'] or '',
                     *(r['what'] for r in conn.execute(
                         "SELECT what FROM rex_events WHERE experience_id=? AND how!='told'", (experience_id,)))])
    conn.execute('UPDATE rex_experiences SET words=? WHERE id=?', (json.dumps(sorted(keys(text))[:60]), experience_id))


def trip(conn, *, session_id, request_id, receipt, why=None, asked=None, own=False, person=None, place=None,
         wall, picture=None):
    """A drive receipt, kept when it was a trip toward something: a search that found its target, a trip to
    another room, or going after something that ended badly. Small turns and nudges are not kept; they
    stay in his record of recent moves. picture(note) returns a saved file name for a found sighting.

    Returns the experience id, or None when nothing was kept."""
    from .actions import room_stop, target_words
    steps = [s for s in receipt.get('steps') or () if isinstance(s, dict)]
    found = [s for s in steps if (s.get('action'), s.get('status'), s.get('reason')) == ('seek', 'completed', 'found')
             and (s.get('note') or '').strip()]
    went = [s for s in steps if s.get('action') == 'go_to']
    toward = [s for s in steps if s.get('action') in {'seek', 'approach', 'find_person', 'go_to'}]
    badly = receipt.get('status') != 'completed' and bool(toward)
    if not (found or went or badly):
        return None
    sought = next((s for s in steps if s.get('action') == 'seek'), None)
    if sought is not None:
        subject = _clean(sought.get('description'), 80)
        kind, title = 'search', 'looking for ' + (subject or 'something')
    elif went:
        subject = _clean(went[-1].get('room') or went[-1].get('description'), 80)
        kind, title = 'trip', 'going to ' + (subject or 'another room')
    else:
        subject = None
        kind, title = 'trip', 'going over to ' + (target_words(toward[0]) or 'someone')
    plain = kind == 'trip' and bool(went) and not badly
    building = (place or {}).get('building_id') or ''
    key = f'trip:{building}:{title.lower()}' if plain else f'{kind}:{request_id}'
    existing = conn.execute('SELECT * FROM rex_experiences WHERE key=? AND lasting=0 AND last_at>=? '
                            'ORDER BY last_at DESC LIMIT 1', (key, wall - KEPT_DAYS * DAY)).fetchone()
    if existing is not None and plain and existing['request_id'] != request_id:
        # The tenth trip to the kitchen is not a tenth memory: the latest stands for them all.
        experience_id = existing['id']
        conn.execute('DELETE FROM rex_events WHERE experience_id=?', (experience_id,))
        conn.execute('UPDATE rex_experiences SET times=times+1, last_at=?, session_id=?, request_id=?, person_id=?, '
                     'own=?, why=?, asked=?, aired_at=NULL WHERE id=?',
                     (wall, session_id, request_id, person, int(bool(own)), _clean(why, 200) or None,
                      _clean(asked, 160) or None, experience_id))
    elif existing is not None:
        experience_id = existing['id']
        conn.execute('UPDATE rex_experiences SET last_at=? WHERE id=?', (wall, experience_id))
    else:
        experience_id = _insert(conn, kind=kind, key=key, session_id=session_id, request_id=request_id, title=title,
                                subject=subject, place=place, person=person, own=own, why=why, asked=asked, wall=wall,
                                weight=2 if (found or badly) else 1)
    source = {'request_id': receipt.get('request_id') or request_id}
    seen = False
    for step in steps:
        action, status, reason = step.get('action'), step.get('status'), step.get('reason')
        target = 'it' if step.get('target') == 'sought' and seen else (target_words(step) or 'it')
        if action == 'seek':
            note = _clean(step.get('note'), 160)
            if (status, reason) == ('completed', 'found') and note:
                seen = True
                _add(conn, experience_id, wall, 'did', f'looked for {subject or "it"} and found it', source=source)
                _add(conn, experience_id, wall, 'saw', note, sure='a note from your search camera; it can be wrong',
                     source=source, picture=picture(note) if picture else None)
            else:
                _add(conn, experience_id, wall, 'did', f'looked for {subject or "it"} and did not find it', source=source)
        elif action == 'go_to':
            place_name = _clean(step.get('room') or step.get('description'), 80) or 'the room'
            stop = room_stop(step)
            if stop:
                event = f'destination {place_name}, {stop}'
            elif status == 'completed':
                event = f'got to {place_name}'
            elif reason == 'room_not_seen_from_hall':
                event = f'followed the hall but could not see {place_name} from there'
            else:
                event = f'set out for {place_name}: {_ending(status, reason)}'
            _add(conn, experience_id, wall, 'did', event, source=source)
        elif action == 'approach':
            travelled = step.get('travelled_m')
            rolled = f'rolled {travelled:.1f} m toward {target}' if isinstance(travelled, (int, float)) and travelled > .05 \
                else f'started toward {target}'
            _add(conn, experience_id, wall, 'did', f'rolled over to {target}' if status == 'completed' else
                 f'{rolled}: {_ending(status, reason)}', source=source)
        elif action == 'find_person' and status != 'completed':
            _add(conn, experience_id, wall, 'did', f'turned looking for someone: {_ending(status, reason)}', source=source)
    _reword(conn, experience_id)
    return experience_id


def look(conn, *, session_id, observation_id, description, uncertainty=None, question=None, person=None, place=None,
         wall):
    """A look a person asked for, kept with the other looks of that room and day. The description stays in
    visual_observations; this points at it."""
    from .preferences import day_of
    place = place or {}
    where = place.get('room_id') or place.get('spot_id') or ''
    key = f"looks:{place.get('building_id') or ''}:{where}:{day_of(wall)}:{person or ''}"
    row = conn.execute('SELECT id FROM rex_experiences WHERE key=? ORDER BY last_at DESC LIMIT 1', (key,)).fetchone()
    if row is None:
        experience_id = _insert(conn, kind='looks', key=key, session_id=session_id, request_id=None,
                                title='looks you took' + (f" in the {place['room']}" if place.get('room') else ''),
                                subject=None, place=place, person=person, own=False, why=None, asked=None, wall=wall,
                                weight=1)
    else:
        experience_id = row['id']
        conn.execute('UPDATE rex_experiences SET last_at=?, session_id=? WHERE id=?', (wall, session_id, experience_id))
    _add(conn, experience_id, wall, 'saw', description, sure=uncertainty,
         source={'observation_id': observation_id, 'question': _clean(question, 160)})
    extra = [r['id'] for r in conn.execute('SELECT id FROM rex_events WHERE experience_id=? ORDER BY at DESC, rowid DESC',
                                           (experience_id,))][LOOKS_KEPT:]
    conn.executemany('DELETE FROM rex_events WHERE id=?', [(e,) for e in extra])
    _reword(conn, experience_id)
    return experience_id


def change(conn, *, session_id, new=(), gone=(), place=None, wall):
    """Something new in, or gone from, a view he has photos of (places.place_changes). His own pictures
    say so; nobody's private memory is in it."""
    new, gone = [_clean(t, 60) for t in new if t], [_clean(t, 60) for t in gone if t]
    if not new and not gone:
        return None
    place = place or {}
    things = ', '.join(new + gone)
    key = f"change:{place.get('building_id') or ''}:{place.get('room_id') or ''}:{things.lower()}"
    if conn.execute('SELECT 1 FROM rex_experiences WHERE key=? AND last_at>=?',
                    (key, wall - KEPT_DAYS * DAY)).fetchone() is not None:
        return None
    where = f" in the {place['room']}" if place.get('room') else ''
    title = (f'something new{where}: {", ".join(new)}' if new else f'something gone{where}: {", ".join(gone)}')
    experience_id = _insert(conn, kind='change', key=key, session_id=session_id, request_id=None, title=title,
                            subject=things, place=place, person=None, own=True, why=None, asked=None, wall=wall, weight=3)
    for thing in new:
        _add(conn, experience_id, wall, 'saw', f'{thing}, which your earlier pictures of this view do not show',
             source={'from': 'place_changes'})
    for thing in gone:
        _add(conn, experience_id, wall, 'worked out',
             f'{thing} is in your earlier pictures of this view and was not there this time',
             source={'from': 'place_changes'})
    _reword(conn, experience_id)
    return experience_id


def place_event(conn, *, session_id, what, title, place=None, wall):
    """A first visit to a place, or waking up somewhere else: worked out from his photos and wheels."""
    key = f'place:{title}:{session_id}'
    if conn.execute('SELECT 1 FROM rex_experiences WHERE key=?', (key,)).fetchone() is not None:
        return None
    experience_id = _insert(conn, kind='place', key=key, session_id=session_id, request_id=None, title=title,
                            subject=None, place=place, person=None, own=True, why=None, asked=None, wall=wall, weight=2)
    _add(conn, experience_id, wall, 'worked out', what, source={'from': 'places'})
    _reword(conn, experience_id)
    return experience_id


def told(conn, experience_id, *, text, told_by=None, person=None, turn_id=None, wall):
    """A person's words about an experience, linked by the reply model in the generation that answered
    them. A report stays a report: it is never evidence about the thing or about the person."""
    if conn.execute('SELECT 1 FROM rex_experiences WHERE id=?', (experience_id,)).fetchone() is None:
        return None
    event_id = _add(conn, experience_id, wall, 'told', text, sure='their words, not something you saw',
                    person=person, told_by=told_by, source={'turn_id': turn_id})
    conn.execute('UPDATE rex_experiences SET aired_at=? WHERE id=?', (wall, experience_id))
    return event_id


def aired(conn, experience_ids, heard, wall):
    """A heard line of his own that names an offered experience: it has been talked about."""
    said = keys(heard)
    done = []
    for experience_id in experience_ids:
        row = conn.execute('SELECT words FROM rex_experiences WHERE id=? AND aired_at IS NULL', (experience_id,)).fetchone()
        if row is not None and said & set(json.loads(row['words'])):
            conn.execute('UPDATE rex_experiences SET aired_at=? WHERE id=?', (wall, experience_id))
            done.append(experience_id)
    return done


def withdraw(conn, experience_id, person=None):
    """Remove an experience someone says did not happen or asks him to drop. Returns whether it existed."""
    return bool(conn.execute('DELETE FROM rex_experiences WHERE id=? AND (person_id IS NULL OR person_id=?)',
                             (experience_id, person)).rowcount)


def look_corrected(conn, observation_id, description=None, uncertainty=None):
    """A saved look was revised or withdrawn (visual_observations): the event that points at it follows.
    With no description the event goes, and an experience left with nothing goes with it."""
    rows = conn.execute("SELECT id, experience_id FROM rex_events WHERE how='saw' AND "
                        "json_extract(source, '$.observation_id')=?", (observation_id,)).fetchall()
    for row in rows:
        if description:
            conn.execute('UPDATE rex_events SET what=?, sure=? WHERE id=?',
                         (_clean(description, 240), _clean(uncertainty, 160) or None, row['id']))
            _reword(conn, row['experience_id'])
        else:
            conn.execute('DELETE FROM rex_events WHERE id=?', (row['id'],))
            if conn.execute('SELECT 1 FROM rex_events WHERE experience_id=?', (row['experience_id'],)).fetchone() is None:
                conn.execute('DELETE FROM rex_experiences WHERE id=?', (row['experience_id'],))
            else:
                _reword(conn, row['experience_id'])
    return len(rows)


def forget_person(conn, person_id, names=()):
    """Before a person's row goes: experiences that name them. Those made in their company, and what they
    said about any, go with the row itself (cascade)."""
    names = [n.casefold() for n in names if n and len(n) > 1]
    gone = [r['id'] for r in conn.execute('SELECT id FROM rex_experiences WHERE person_id=?', (person_id,)).fetchall()]
    for row in conn.execute('SELECT id, title, subject, why, asked, summary FROM rex_experiences').fetchall():
        text = ' '.join(str(row[k] or '') for k in ('title', 'subject', 'why', 'asked', 'summary'))
        text += ' ' + ' '.join(r['what'] for r in conn.execute('SELECT what FROM rex_events WHERE experience_id=?', (row['id'],)))
        if names and any(name in text.casefold() for name in names):
            gone.append(row['id'])
    for experience_id in dict.fromkeys(gone):
        conn.execute('DELETE FROM rex_experiences WHERE id=?', (experience_id,))
        # A taste of his that leaned on it stands on what evidence is left (preferences.reconcile, after).
        conn.execute('DELETE FROM rex_preference_events WHERE source_exchange=?', ('lived:' + experience_id,))


def expire(conn, wall):
    conn.execute('DELETE FROM rex_experiences WHERE lasting=0 AND last_at<?', (wall - KEPT_DAYS * DAY,))


def save_picture(directory, image):
    """Write a camera picture (a data URL) beside his other kept pictures; the file name, or None."""
    url = getattr(image, 'data_url', None)
    if directory is None or not isinstance(url, str) or ';base64,' not in url:
        return None
    head, body = url.split(';base64,', 1)
    suffix = '.jpg' if 'jpeg' in head else '.png' if 'png' in head else None
    try:
        data = base64.b64decode(body, validate=True)
    except ValueError:
        return None
    if suffix is None or not data or len(data) > 2_000_000:
        return None
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex + suffix
    (directory / name).write_bytes(data)
    return name


def sweep(store, directory):
    """Delete kept pictures no event points at any more (expired, withdrawn or forgotten)."""
    if directory is None or not Path(directory).is_dir():
        return 0
    used = {r['picture'] for r in store.rows('SELECT picture FROM rex_events WHERE picture IS NOT NULL')}
    gone = 0
    for path in Path(directory).iterdir():
        if path.is_file() and path.suffix in {'.png', '.jpg'} and path.name not in used:
            path.unlink()
            gone += 1
    return gone


class Finds:
    """The last few pictures his search camera matched, held in memory until the trip's receipt says which
    search succeeded. Stands in front of the drive owner's locator and changes nothing it returns."""

    def __init__(self, clock, keep=6):
        self.clock, self.keep, self.found = clock, keep, []

    def watching(self, locate):
        def located(description, image, cancel, **more):
            result = locate(description, image, cancel, **more)
            if isinstance(result, dict) and result.get('found') and result.get('confidence') != 'low':
                self.found = [*self.found, {'description': description, 'note': _clean(result.get('note'), 160),
                                            'image': image, 'at': self.clock()}][-self.keep:]
            return result
        return located

    def take(self, note, within=120.):
        """The picture a note was written about, if it was matched in the last couple of minutes."""
        now = self.clock()
        return next((f['image'] for f in reversed(self.found) if f['note'] == note and now - f['at'] <= within), None)


# ------------------------------------------------------------------ reading

def _visible(store, person, wall):
    return store.rows("SELECT * FROM rex_experiences WHERE (person_id IS NULL OR person_id=?) "
                      "AND (lasting=1 OR last_at>=?) ORDER BY last_at DESC", (person, wall - KEPT_DAYS * DAY))


def _photos(store, row):
    """His room photos that belong with an experience: taken there around then, and older ones of the
    same building whose description names what he was after. Read where they live; nothing is copied."""
    if not row['building_id']:
        return [], []
    photos = store.rows("SELECT id, description, captured_at, file FROM room_photos WHERE building_id=? "
                        "AND description IS NOT NULL AND description!='' ORDER BY captured_at", (row['building_id'],))
    subject = keys(row['subject'] or '') if row['kind'] in {'search', 'change'} else set()
    then = [p for p in photos if row['started_at'] - PHOTO_BEFORE_S <= p['captured_at'] <= row['last_at'] + PHOTO_AFTER_S]
    # Those that show what he was after come first, then the nearest in time.
    then.sort(key=lambda p: (not (subject and subject <= keys(p['description'])), abs(p['captured_at'] - row['last_at'])))
    before = [p for p in photos if subject and p['captured_at'] < row['started_at'] - KNEW_BEFORE_S
              and subject <= keys(p['description'])]
    return then, before


def render(store, row, person, wall, names=None):
    """One experience for a reply, with how he knows each part."""
    from .conversation_memory import gap
    names = names or {}
    out = {'experience_id': row['id'], 'what': row['title'], 'when': gap(wall - row['last_at'])}
    if row['room']:
        out['where'] = row['room'] if row['room_sure'] else row['room'] + ' (your guess; nobody confirmed the room)'
    if row['times'] > 1:
        out['times_lately'] = row['times']
    if row['kind'] in {'search', 'trip'}:
        out['whose_idea'] = 'yours' if row['own'] else 'someone asked'
        if row['asked'] and not row['own']:
            out['their_words'] = row['asked']
        if row['why']:
            out['why'] = row['why']
    if row['summary']:
        out['looking_back'] = row['summary']
    events = []
    for event in store.rows('SELECT * FROM rex_events WHERE experience_id=? AND (person_id IS NULL OR person_id=?) '
                            'ORDER BY at, rowid', (row['id'], person)):
        shown = {'how': event['how'], 'what': event['what']}
        if event['how'] == 'told':
            shown['who'] = names.get(event['told_by']) or 'someone'
        if event['sure'] and event['how'] in {'saw', 'worked out'}:
            shown['sure'] = event['sure']
        if event['picture']:
            shown['picture'] = 'kept'
        events.append(shown)
    then, before = _photos(store, row)
    for photo in then[:2]:
        events.append({'how': 'saw', 'what': 'a picture you took there then shows: ' + _clean(photo['description'], 200),
                       **({'picture': 'kept'} if photo['file'] else {})})
    if before:
        latest = before[-1]
        events.append({'how': 'knew before',
                       'what': (f"{len(before)} of your earlier pictures of this building show something like it; "
                                f"the latest, {gap(row['started_at'] - latest['captured_at'])[:-4]} before: "
                                + _clean(latest['description'], 200))})
    out['events'] = events[-EVENTS_SHOWN:]
    return out


def pictures(store, row, person, experience_dir, photos_dir):
    """Up to PICTURES_SHOWN kept pictures of an experience, newest of his own first: [(label, path)]."""
    from .conversation_memory import gap
    found = []
    for event in store.rows('SELECT at, what, picture FROM rex_events WHERE experience_id=? AND picture IS NOT NULL '
                            'AND (person_id IS NULL OR person_id=?) ORDER BY at DESC, rowid DESC', (row['id'], person)):
        if experience_dir is not None:
            found.append(({'from': 'your search camera', 'note': event['what'], 'taken_at': event['at']},
                          Path(experience_dir) / event['picture']))
    then, _ = _photos(store, row)
    for photo in then:
        if photos_dir is not None and photo['file']:
            found.append(({'from': 'a picture you took there', 'note': photo['description'],
                           'taken_at': photo['captured_at']}, Path(photos_dir) / photo['file']))
    return [(label, path) for label, path in found if path.is_file()][:PICTURES_SHOWN]


def context(store, said, recent, person, wall, names=None):
    """The reply context's experiences part and whether it holds anything from a private audience:
    (None, False) when nothing has happened lately and the talk names nothing he lived through."""
    rows = _visible(store, person, wall)
    if not rows:
        return None, False
    lately = [r for r in rows if wall - r['last_at'] <= LATELY_SECONDS][:LATELY]
    shown = {r['id'] for r in lately}
    matched = []
    for text in (said, recent):
        talk = keys(text)
        if not talk or matched:
            continue
        scored = [(len(talk & set(json.loads(r['words']))), r['last_at'], r) for r in rows if r['id'] not in shown]
        matched = [r for score, _, r in sorted(scored, key=lambda item: (-item[0], -item[1])) if score][:MATCHED]
    if not lately and not matched:
        return None, False
    out = {'meaning': GUIDE['experiences']}
    if lately:
        out['lately'] = [render(store, r, person, wall, names) for r in lately]
    if matched:
        out['the_talk_brings_up'] = [render(store, r, person, wall, names) for r in matched]
    return out, any(r['person_id'] is not None for r in (*lately, *matched))


def offered_ids(part):
    return [e['experience_id'] for group in ('lately', 'the_talk_brings_up') for e in (part or {}).get(group, ())]


def unaired(store, person, wall, limit=3):
    """This visit's experiences nobody has talked about yet, for his planner."""
    rows = [r for r in _visible(store, person, wall)
            if r['aired_at'] is None and wall - r['last_at'] <= LATELY_SECONDS][:limit]
    return [render(store, r, person, wall) for r in rows]


def to_mention(store, person, wall):
    """One weighty experience of this visit that nobody, he included, has said a word about, old enough
    that the moment itself has passed and young enough to still be worth a line. A new thing in a known
    view has its own beat already (session.NEW_THING_BEAT)."""
    for row in _visible(store, person, wall):
        if (row['aired_at'] is None and row['weight'] >= 2 and row['kind'] in {'search', 'trip', 'place'}
                and MENTION_AFTER_S <= wall - row['last_at'] <= MENTION_WITHIN_S):
            return row
    return None


# ------------------------------------------------------------------ the daily reflection

def for_reflection(store, person_id, wall):
    """Experiences nothing has reviewed yet, made in this person's company or in nobody's: what the
    reflection reads beside their exchanges, and the sources a proposal may cite ('lived:<id>')."""
    from .preferences import day_of
    rows = store.rows("SELECT * FROM rex_experiences WHERE reviewed_at IS NULL AND lasting=0 "
                      "AND (person_id IS NULL OR person_id=?) AND last_at>=? ORDER BY last_at DESC LIMIT ?",
                      (person_id, wall - KEPT_DAYS * DAY, REVIEWED_AT_ONCE))
    lived, sources = [], {}
    for row in reversed(rows):
        shown = render(store, row, person_id, wall)
        key = 'lived:' + row['id']
        lived.append({'id': key, 'day': day_of(row['last_at']), **{k: v for k, v in shown.items()
                                                                   if k not in {'experience_id', 'when'}}})
        sources[key] = {'person_id': row['person_id'], 'day': day_of(row['last_at']), 'basis': None, 'shown': []}
    return lived, sources


def alive(conn, source_keys):
    """Which 'lived:<id>' sources still exist (not expired, withdrawn or forgotten since they were read)."""
    ids = [k[6:] for k in source_keys if k.startswith('lived:')]
    if not ids:
        return set()
    return {'lived:' + r[0] for r in conn.execute(
        'SELECT id FROM rex_experiences WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}


def propose_keep(conn, item, sources, wall):
    """The reflection asks that an experience last. Accepted only for an experience it was given that
    still exists, with a summary; the events stay as they were, so the summary can be checked against them."""
    key = str(item.get('experience_id') or '')
    summary = _clean(item.get('summary'), 240)

    def refuse(reason):
        return {'decision': 'rejected', 'reason': reason, 'experience_id': key}

    if key not in sources or not key.startswith('lived:'):
        return refuse('SourceNotInBatch')
    if not summary:
        return refuse('NeedsASummary')
    row = conn.execute('SELECT lasting FROM rex_experiences WHERE id=?', (key[6:],)).fetchone()
    if row is None:
        return refuse('ExperienceGone')
    if not row['lasting'] and conn.execute('SELECT count(*) FROM rex_experiences WHERE lasting=1').fetchone()[0] >= LASTING_MAX:
        return refuse('LastingFull')
    conn.execute('UPDATE rex_experiences SET lasting=1, summary=? WHERE id=?', (summary, key[6:]))
    return {'decision': 'accepted', 'reason': _clean(item.get('reason'), 240), 'experience_id': key}


def reviewed(conn, source_keys, wall):
    for key in source_keys:
        if key.startswith('lived:'):
            conn.execute('UPDATE rex_experiences SET reviewed_at=? WHERE id=?', (wall, key[6:]))
