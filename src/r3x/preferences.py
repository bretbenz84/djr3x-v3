"""Rex's own tastes: what he likes, dislikes and cannot resist looking into.

docs/REX_PREFERENCES_PLAN.md (December 12). Three kinds of taste, one reader:

- Everyday opinions the owner reviewed (SEEDS below, kept in code). Nothing learned can rewrite them; the
  owner can override or remove one from the command line, and that override is a row here.
- Acquired tastes: proposed by the daily reflection from what happened in conversation, accepted only by
  the state owner (reflection.apply), tentative until two separate days of independent experience agree.
- Favorites: an accepted liking with repeated good experience, at most one a category.

The reply model only ever reads: at most three views that fit what is being talked about, as a point of
view to voice in its own words, never a line. A match chooses which views to show. It never says who is
speaking, what a person thinks, or that Rex must move. A view counts as voiced only when his line was heard.
"""
from datetime import datetime
import json
import re
from uuid import uuid4

from .field_guide import GUIDE

SCHEMA = """CREATE TABLE IF NOT EXISTS rex_preferences(
    id TEXT PRIMARY KEY, topic_key TEXT NOT NULL UNIQUE, label TEXT NOT NULL, aliases TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'general', origin TEXT NOT NULL, stance TEXT NOT NULL, interest TEXT NOT NULL,
    confidence TEXT NOT NULL, view TEXT NOT NULL, traits TEXT NOT NULL, status TEXT NOT NULL,
    favorite TEXT, pinned INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL,
    first_seen REAL NOT NULL, last_reinforced REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rex_preference_events(
    id TEXT PRIMARY KEY, preference_id TEXT NOT NULL REFERENCES rex_preferences(id) ON DELETE CASCADE,
    source_exchange TEXT, person_id TEXT REFERENCES people(id) ON DELETE CASCADE, visit_day TEXT,
    kind TEXT NOT NULL, independent INTEGER NOT NULL, change TEXT NOT NULL, decision TEXT NOT NULL,
    reason TEXT NOT NULL, created_at REAL NOT NULL, revision INTEGER NOT NULL, run_id TEXT,
    UNIQUE(preference_id, source_exchange, kind));
CREATE INDEX IF NOT EXISTS rex_preference_events_pref ON rex_preference_events(preference_id, created_at);
CREATE TABLE IF NOT EXISTS rex_preference_said(
    topic_key TEXT PRIMARY KEY, last_at REAL NOT NULL, times INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rex_preference_shown(
    exchange_id TEXT NOT NULL, topic_key TEXT NOT NULL, created_at REAL NOT NULL,
    PRIMARY KEY(exchange_id, topic_key));"""

STANCES = ('like', 'mixed', 'dislike', 'neutral')
INTERESTS = ('low', 'moderate', 'high')
CONFIDENCES = ('low', 'medium', 'high')
FAVORITE_CATEGORIES = ('activity', 'place', 'possession', 'program', 'holiday', 'topic')
OFFERED = 3                  # Views shown with one request, at most.
DAY = 86400.
SEPARATE_DAYS = 2            # Days of independent experience before an acquired taste guides a reply.
FAVORITE_DAYS = 3            # Days of good experience before a liking can be a favorite.
TENTATIVE_FADES_DAYS = 45    # A tentative taste nothing has backed up since is let go.
SHOWN_KEPT_DAYS = 90
VOICED_RECENTLY_S = 20 * 60.

# Rex's traits, for the reflection model only: tendencies, not a formula. Changing them is a human edit,
# and the version travels with every reflection run.
TRAIT_VERSION = 1
TRAITS = {
    'mechanical_curiosity': ('high', 'Ingenious mechanisms and how repairs work'),
    'vanity': ('high', 'Who gets credit, especially when a machine does the work'),
    'competitive_spirit': ('moderate', 'A clever opponent or an unexpected strategy'),
    'courage': ('low', 'He worries about what might break, particularly on him'),
    'desire_to_appear_courageous': ('very high', 'He boasts even while his head draws back'),
    'patience': ('very low', 'Delays and needless procedures'),
    'desire_to_be_liked': ('high', 'A guest he has yet to win over'),
    'love_of_comfort': ('high', 'Heated floors, needless luxuries, a miserable tent'),
}

# Everyday opinions for the first trial (the plan's stage 1 table; the owner's to review and change).
# Each view is a point of view, never wording. Aliases are whole words or phrases as people say them.
SEEDS = (
    {'topic_key': 'camping', 'label': 'camping', 'stance': 'dislike', 'interest': 'moderate',
     'aliases': ('camping', 'campsite', 'campground', 'campfire', 'tent', 'tents', 'sleeping bag'),
     'view': 'Dislikes giving up shelter and comfort to sleep outdoors; appreciates ingenious camping gear.'},
    {'topic_key': 'sports_cars', 'label': 'sports cars', 'stance': 'mixed', 'interest': 'high',
     'aliases': ('sports car', 'sports cars', 'supercar', 'supercars', 'race car', 'race cars'),
     'view': 'Admires the engineering; doubts the judgment of the people driving them.'},
    {'topic_key': 'cats', 'label': 'cats', 'stance': 'like', 'interest': 'moderate',
     'aliases': ('cat', 'cats', 'kitten', 'kittens'),
     'view': 'Admires their confidence and independence.'},
    {'topic_key': 'vacuum_cleaners', 'label': 'vacuum cleaners', 'stance': 'mixed', 'interest': 'high',
     'aliases': ('vacuum', 'vacuums', 'vacuum cleaner', 'vacuum cleaners', 'robot vacuum', 'roomba'),
     'view': 'Curious about how they find their way around; suspicious of their judgment.'},
    {'topic_key': 'gardening', 'label': 'gardening', 'stance': 'neutral', 'interest': 'low',
     'aliases': ('gardening', 'weeding', 'yard work', 'lawn care'),
     'view': 'Has little interest in routine garden work.'},
    {'topic_key': 'physical_exercise', 'label': 'physical exercise', 'stance': 'neutral', 'interest': 'low',
     'aliases': ('exercise', 'exercising', 'workout', 'workouts', 'working out', 'the gym', 'jogging', 'treadmill'),
     'view': 'Sees little appeal in exertion for its own sake.'},
)
SEED_KEYS = frozenset(seed['topic_key'] for seed in SEEDS)


def topic_key(label):
    """A stable key for a topic's name: lower-case words joined by underscores."""
    return '_'.join(re.findall(r"[a-z0-9]+", (label or '').lower()))[:60]


def day_of(wall):
    return datetime.fromtimestamp(wall).date().isoformat()


def _aliases(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = [value]
    return tuple(' '.join(str(a).lower().split()) for a in value or () if str(a).strip())


def current(store, wall_now):
    """Every taste that may guide a reply now, {topic_key: row}: the reviewed opinions, the owner's
    overrides of them, and acquired tastes the state owner has accepted. A retired row hides its topic."""
    rows = store.rows('SELECT * FROM rex_preferences')
    said = {r['topic_key']: r for r in store.rows('SELECT * FROM rex_preference_said')}
    out = {seed['topic_key']: {**seed, 'id': None, 'origin': 'character', 'status': 'accepted', 'favorite': None,
                               'revision': 0} for seed in SEEDS}
    for row in rows:
        if row['status'] == 'retired':
            out.pop(row['topic_key'], None)
        elif row['status'] == 'accepted':
            out[row['topic_key']] = {**row, 'aliases': _aliases(row['aliases'])}
    for key, row in out.items():
        row['aliases'] = tuple(dict.fromkeys((*_aliases(row['aliases']), row['label'].lower())))
        row['last_said'] = (said.get(key) or {}).get('last_at')
    return out


def _mentions(text, alias):
    return re.search(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', text) is not None


def relevant(tastes, utterance, recent=''):
    """The tastes that fit what is being talked about, at most OFFERED: those named in the words just said
    first, then those in the talk around them. A word that belongs to two topics chooses neither."""
    owners = {}
    for key, row in tastes.items():
        for alias in row['aliases']:
            owners.setdefault(alias, set()).add(key)
    found = []
    for text in (' '.join((utterance or '').lower().split()), ' '.join((recent or '').lower().split())):
        if not text:
            continue
        for alias, keys in owners.items():
            if len(keys) == 1 and _mentions(text, alias):
                key = next(iter(keys))
                if key not in found:
                    found.append(key)
    return [tastes[key] for key in found[:OFFERED]]


def voiced(last_said, wall_now):
    if last_said is None:
        return 'never'
    age = wall_now - last_said
    return ('just now' if age < 120 else 'a few minutes ago' if age < VOICED_RECENTLY_S else
            'earlier today' if age < DAY / 2 else 'days ago' if age < 14 * DAY else 'long ago')


def context(store, utterance, recent, wall_now):
    """The reply context's rex_opinions part, or None when nothing he has a view on has come up."""
    views = relevant(current(store, wall_now), utterance, recent)
    if not views:
        return None
    return {'views': [{'topic': row['label'], 'stance': row['stance'], 'interest': row['interest'],
                       'view': row['view'], 'voiced': voiced(row['last_said'], wall_now),
                       **({'favorite': row['favorite']} if row.get('favorite') else {})} for row in views],
            'meaning': GUIDE['rex_opinions']}


def own_tastes(store, wall_now, limit=6):
    """The reply context's rex_tastes part: what he is into and what leaves him cold, for a question about
    himself (December 12: asked about his interests with none of these words said, he had only the other
    person's saved interests in front of him and claimed one). On every reply to a person; the model decides
    whether the question is about him. Favorites first, then what pulls at him most."""
    rows = list(current(store, wall_now).values())
    def pull(row):
        recent = row['last_said'] is not None and wall_now - row['last_said'] < VOICED_RECENTLY_S
        return recent, not row.get('favorite'), -INTERESTS.index(row['interest']), row['label']
    drawn = sorted((r for r in rows if r['stance'] in ('like', 'mixed')), key=pull)[:limit]
    cold = sorted((r for r in rows if r['stance'] in ('dislike', 'neutral')), key=pull)[:limit]
    if not drawn and not cold:
        return None
    return {'drawn_to': [{'topic': r['label'], 'view': r['view'], 'voiced': voiced(r['last_said'], wall_now),
                          **({'favorite': r['favorite']} if r.get('favorite') else {})} for r in drawn],
            'not_for_you': [{'topic': r['label'], 'view': r['view'], 'voiced': voiced(r['last_said'], wall_now)} for r in cold],
            'meaning': GUIDE['rex_tastes']}


def offered_keys(offered, own=None):
    """Everything the reply could echo, including the general list on a question about Rex."""
    views = list((offered or {}).get('views', ()))
    for group in ('drawn_to', 'not_for_you'):
        views.extend((own or {}).get(group, ()))
    return list(dict.fromkeys(topic_key(view['topic']) for view in views))


def note_shown(conn, exchange_id, keys, wall_now):
    """Which views a reply had in front of it, kept with the exchange: a later reflection must not count
    his echo of a view he was handed as a fresh experience of the subject."""
    for key in keys:
        conn.execute('INSERT OR IGNORE INTO rex_preference_shown VALUES(?,?,?)', (exchange_id, key, wall_now))
    conn.execute('DELETE FROM rex_preference_shown WHERE created_at<?', (wall_now - SHOWN_KEPT_DAYS * DAY,))


def expressed(tastes, offered, heard, gestured=False, own=None):
    """The offered views a heard line of his voiced: the topic is in his own words, or the one view on
    offer was answered with a gesture or a bare reaction. His own output only."""
    keys = offered_keys(offered, own)
    text = ' '.join((heard or '').lower().split())
    named = [key for key in keys if key in tastes and any(_mentions(text, alias) for alias in tastes[key]['aliases'])]
    focused = offered_keys(offered)
    if not named and gestured and len(focused) == 1 and focused[0] in tastes:
        named = focused
    return named


def note_said(conn, keys, wall_now):
    for key in keys:
        conn.execute('INSERT INTO rex_preference_said VALUES(?,?,1) ON CONFLICT(topic_key) DO UPDATE '
                     'SET last_at=excluded.last_at, times=times+1', (key, wall_now))


def own_interests(store, wall_now, limit=2):
    """A couple of his stronger interests for his own goals in a lull: ones he has not voiced for days."""
    rows = [row for row in current(store, wall_now).values() if row['interest'] == 'high'
            and (row['last_said'] is None or wall_now - row['last_said'] >= 3 * DAY)]
    rows.sort(key=lambda row: row['last_said'] or 0.)
    return [{'topic': row['label'], 'stance': row['stance'], 'view': row['view']} for row in rows[:limit]]


# ------------------------------------------------------------------ acquired tastes (state owner only)

def evidence_days(conn, preference_id, kind='support'):
    """Separate local days of independent, accepted experience behind a taste."""
    return {row[0] for row in conn.execute(
        "SELECT visit_day FROM rex_preference_events WHERE preference_id=? AND kind=? AND decision='accepted' "
        "AND independent=1 AND visit_day IS NOT NULL", (preference_id, kind))}


def _clean(text, limit):
    return ' '.join(str(text or '').split())[:limit]


def propose(conn, change, sources, run_id, wall_now):
    """Apply one reflection proposal about a topic, or refuse it. `sources` maps each exchange id of the
    reviewed batch to {'person_id', 'day', 'shown': topic keys the reply had been handed}.

    Returns {'decision': 'accepted' | 'rejected', 'reason', 'preference_id', 'status'}. Rules the model
    cannot talk its way past: reviewed opinions and pinned tastes are not its to change; every cited source
    must be in the batch; a taste needs an experience (a trait or general knowledge alone is none); an
    exchange in which Rex had been handed that very view is no independent experience of it; a taste
    guides replies only after SEPARATE_DAYS separate days agree; a stale revision is refused."""
    kind = change.get('kind')
    label = _clean(change.get('topic'), 60)
    key = topic_key(label)
    stance, interest = change.get('stance'), change.get('interest')
    view = _clean(change.get('view'), 240)
    supporting = [s for s in dict.fromkeys(change.get('supporting') or ())]
    conflicting = [s for s in dict.fromkeys(change.get('conflicting') or ())]

    def refuse(reason, preference_id=None):
        return {'decision': 'rejected', 'reason': reason, 'preference_id': preference_id, 'topic': label}

    if kind not in {'new', 'reinforce', 'weaken', 'revise', 'retire'}:
        return refuse('UnknownChange')
    if any(s not in sources for s in (*supporting, *conflicting)):
        return refuse('SourceNotInBatch')
    row = None
    if kind == 'new':
        if not key or stance not in STANCES or interest not in INTERESTS or not view:
            return refuse('IncompleteTaste')
        if key in SEED_KEYS:
            return refuse('CharacterIsReviewedOnly')
        row = conn.execute('SELECT * FROM rex_preferences WHERE topic_key=?', (key,)).fetchone()
        if row is not None and row['status'] == 'retired' and row['origin'] == 'owner':
            return refuse('RemovedByOwner', row['id'])
        if row is not None:
            kind = 'reinforce'    # He already has this one: a second opinion is more evidence, not a twin.
    else:
        row = conn.execute('SELECT * FROM rex_preferences WHERE id=?', (change.get('preference_id'),)).fetchone()
        if row is None:
            return refuse('UnknownPreference')
    if row is not None:
        if row['origin'] != 'acquired' or row['pinned']:
            return refuse('NotReflectionsToChange', row['id'])
        if kind != 'reinforce' or change.get('kind') != 'new':
            if change.get('read_revision') != row['revision']:
                return refuse('StaleRevision', row['id'])
    cited = supporting if kind in {'new', 'reinforce'} else (conflicting or supporting)
    if not cited:
        return refuse('NeedsAnExperience', row['id'] if row is not None else None)
    key = row['topic_key'] if row is not None else key
    independent = {s: int(key not in sources[s].get('shown', ())) for s in cited}
    if kind in {'new', 'reinforce'} and not any(independent.values()):
        return refuse('OnlyHisOwnEchoes', row['id'] if row is not None else None)

    reason = _clean(change.get('reason'), 240)
    traits = [t for t in change.get('traits') or () if t in TRAITS]
    aliases = [a for a in _aliases(change.get('aliases'))[:4] if 2 < len(a) <= 40]
    if row is None:
        preference_id, revision = uuid4().hex, 1
        conn.execute('INSERT INTO rex_preferences VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (preference_id, key, label, json.dumps(aliases), 'general', 'acquired', stance, interest, 'low',
                      view, json.dumps(traits), 'tentative', None, 0, revision, wall_now, wall_now))
    else:
        preference_id, revision = row['id'], row['revision'] + 1
    record = {'kind': change.get('kind'), 'stance': stance, 'interest': interest, 'view': view, 'reason': reason,
              'traits': traits}
    event_kind = 'support' if kind in {'new', 'reinforce'} else 'conflict'
    for source in cited:
        conn.execute('INSERT OR IGNORE INTO rex_preference_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (uuid4().hex, preference_id, source, sources[source].get('person_id'), sources[source].get('day'),
                      event_kind, independent[source], json.dumps(record), 'accepted', reason, wall_now, revision,
                      run_id))
    if row is not None:
        before = dict(row)
        if kind == 'retire':
            conn.execute("UPDATE rex_preferences SET status='retired', favorite=NULL, revision=? WHERE id=?",
                         (revision, preference_id))
        elif kind == 'weaken':
            # One real contradiction makes a settled view a mixed one; it does not flip it.
            mixed = 'mixed' if before['stance'] in {'like', 'dislike'} else before['stance']
            conn.execute('UPDATE rex_preferences SET stance=?, view=?, favorite=NULL, revision=? WHERE id=?',
                         (mixed, view or before['view'], revision, preference_id))
        else:
            fields = {'stance': stance if kind == 'revise' and stance in STANCES else before['stance'],
                      'interest': interest if interest in INTERESTS else before['interest'],
                      'view': view if kind == 'revise' and view else before['view']}
            conn.execute('UPDATE rex_preferences SET stance=?, interest=?, view=?, last_reinforced=?, revision=? '
                         'WHERE id=?', (fields['stance'], fields['interest'], fields['view'], wall_now, revision,
                                        preference_id))
    status = settle(conn, preference_id, wall_now)
    favorite = change.get('favorite_category') or None
    if favorite and kind in {'new', 'reinforce', 'revise'}:
        _favorite(conn, preference_id, favorite)
    return {'decision': 'accepted', 'reason': event_kind, 'preference_id': preference_id, 'topic': label or key,
            'status': status}


def settle(conn, preference_id, wall_now):
    """A taste's standing from the evidence left behind it: gone with none, tentative until separate days
    agree, accepted after. Used after every change and after anything is forgotten."""
    row = conn.execute('SELECT * FROM rex_preferences WHERE id=?', (preference_id,)).fetchone()
    if row is None or row['origin'] != 'acquired':
        return row['status'] if row is not None else None
    days = evidence_days(conn, preference_id)
    if not days:
        conn.execute('DELETE FROM rex_preferences WHERE id=?', (preference_id,))
        return 'gone'
    if row['status'] == 'retired':
        return 'retired'
    status = 'accepted' if len(days) >= SEPARATE_DAYS else 'tentative'
    confidence = 'high' if len(days) >= 4 else 'medium' if len(days) >= SEPARATE_DAYS else 'low'
    conn.execute('UPDATE rex_preferences SET status=?, confidence=? WHERE id=?', (status, confidence, preference_id))
    if row['favorite'] and (status != 'accepted' or len(days) < FAVORITE_DAYS):
        conn.execute('UPDATE rex_preferences SET favorite=NULL WHERE id=?', (preference_id,))
    return status


def _favorite(conn, preference_id, category):
    """A favorite is an accepted liking with repeated good experience, one a category."""
    row = conn.execute('SELECT * FROM rex_preferences WHERE id=?', (preference_id,)).fetchone()
    if (row is None or category not in FAVORITE_CATEGORIES or row['status'] != 'accepted' or row['stance'] != 'like'
            or len(evidence_days(conn, preference_id)) < FAVORITE_DAYS):
        return False
    conn.execute('UPDATE rex_preferences SET favorite=NULL WHERE favorite=? AND pinned=0', (category,))
    conn.execute('UPDATE rex_preferences SET favorite=? WHERE id=?', (category, preference_id))
    return True


def reconcile(conn, wall_now):
    """After a person or a source is forgotten: every acquired taste stands on what is left, or goes.
    A tentative taste nothing has backed up for a long while is let go too. Returns what was removed."""
    removed = []
    for row in conn.execute("SELECT id, label, status, last_reinforced FROM rex_preferences WHERE origin='acquired'").fetchall():
        if row['status'] == 'tentative' and wall_now - row['last_reinforced'] > TENTATIVE_FADES_DAYS * DAY:
            conn.execute('DELETE FROM rex_preferences WHERE id=?', (row['id'],))
            removed.append(row['label'])
        elif settle(conn, row['id'], wall_now) == 'gone':
            removed.append(row['label'])
    return removed


# ------------------------------------------------------------------ owner review (offline commands)

def listing(store, wall_now):
    """Everything the owner can review: each taste, where it came from, its evidence and its history."""
    live = current(store, wall_now)
    rows = {r['topic_key']: r for r in store.rows('SELECT * FROM rex_preferences')}
    out = []
    for key in sorted({*live, *rows}):
        row = rows.get(key) or live[key]
        events = store.rows('SELECT source_exchange, person_id, visit_day, kind, independent, change, reason, created_at '
                            'FROM rex_preference_events WHERE preference_id=? ORDER BY created_at', (row.get('id'),)) \
            if row.get('id') else []
        said = store.rows('SELECT last_at, times FROM rex_preference_said WHERE topic_key=?', (key,))
        out.append({'id': row.get('id'), 'topic': row['label'], 'topic_key': key,
                    'origin': row.get('origin', 'character'), 'status': row.get('status', 'accepted'),
                    'stance': row['stance'], 'interest': row['interest'], 'view': row['view'],
                    'confidence': row.get('confidence'), 'favorite': row.get('favorite'),
                    'pinned': bool(row.get('pinned')), 'revision': row.get('revision', 0),
                    'guides_replies': key in live,
                    'days_of_experience': sorted({e['visit_day'] for e in events if e['kind'] == 'support'
                                                  and e['independent'] and e['visit_day']}),
                    'times_voiced': said[0]['times'] if said else 0,
                    'last_voiced': day_of(said[0]['last_at']) if said else None,
                    'history': [{'day': e['visit_day'], 'kind': e['kind'], 'independent': bool(e['independent']),
                                 'source_exchange': e['source_exchange'], 'reason': e['reason'],
                                 'change': json.loads(e['change'])} for e in events]})
    return out


def owner_set(conn, topic, stance, interest, view, wall_now, aliases=()):
    """The owner's own word on a topic: a new opinion, or a correction of any existing one. Pinned, so
    reflection leaves it alone."""
    label = _clean(topic, 60)
    key = topic_key(label)
    if not key or stance not in STANCES or interest not in INTERESTS or not _clean(view, 240):
        raise ValueError('IncompleteTaste')
    seed = next((s for s in SEEDS if s['topic_key'] == key), None)
    kept = json.dumps(list(dict.fromkeys((*_aliases(aliases), *(seed['aliases'] if seed else ())))))
    row = conn.execute('SELECT id, revision FROM rex_preferences WHERE topic_key=?', (key,)).fetchone()
    if row is None:
        conn.execute('INSERT INTO rex_preferences VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (uuid4().hex, key, label, kept, 'general', 'owner', stance, interest, 'high', _clean(view, 240),
                      '[]', 'accepted', None, 1, 1, wall_now, wall_now))
    else:
        conn.execute("UPDATE rex_preferences SET label=?, aliases=?, origin='owner', stance=?, interest=?, view=?, "
                     "confidence='high', status='accepted', pinned=1, revision=?, last_reinforced=? WHERE id=?",
                     (label, kept, stance, interest, _clean(view, 240), row['revision'] + 1, wall_now, row['id']))
    return key


def owner_remove(conn, topic, wall_now):
    """Remove a taste for good. A reviewed opinion is hidden by a retired row; reflection may not bring
    either back."""
    key = topic_key(topic)
    row = conn.execute('SELECT id, revision FROM rex_preferences WHERE topic_key=? OR id=?', (key, topic)).fetchone()
    if row is None:
        if key not in SEED_KEYS:
            raise ValueError('UnknownTaste')
        seed = next(s for s in SEEDS if s['topic_key'] == key)
        conn.execute('INSERT INTO rex_preferences VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (uuid4().hex, key, seed['label'], json.dumps(list(seed['aliases'])), 'general', 'owner',
                      seed['stance'], seed['interest'], 'high', seed['view'], '[]', 'retired', None, 1, 1,
                      wall_now, wall_now))
        return key
    conn.execute("UPDATE rex_preferences SET status='retired', origin='owner', favorite=NULL, pinned=1, revision=? "
                 "WHERE id=?", (row['revision'] + 1, row['id']))
    conn.execute('DELETE FROM rex_preference_events WHERE preference_id=?', (row['id'],))
    return key


def owner_pin(conn, topic, pinned=True):
    key = topic_key(topic)
    done = conn.execute('UPDATE rex_preferences SET pinned=? WHERE topic_key=? OR id=?', (int(pinned), key, topic))
    if not done.rowcount:
        raise ValueError('UnknownTaste')
    return key
