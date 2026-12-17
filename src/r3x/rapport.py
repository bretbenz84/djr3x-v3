"""How things have gone between Rex and each person, and the people he means to win over.

docs/REX_PREFERENCES_PLAN.md, stages 2 and 3 (December 12). Three parts:

- This visit: how his bits have gone since they arrived, read from the joke record the writer's room already
  keeps (jokes.py). Nothing new is judged or saved here, and an unknown visitor's visit leaves nothing
  under anyone's name.
- Lasting rapport (`rex_rapport`): warmth, comfort with teasing and what has worked with one person, proposed
  by the daily reflection and accepted only by the state owner, from direct exchanges with Rex. It changes a
  greeting only after two separate days agree. It is about their history together, never a verdict on the
  person, private to that person's audience, and gone when they are forgotten.
- Social goals (`rex_social_goals`): told that someone is not keen on him, Rex sets out to win them over
  (owner ruling, October 20). The report is never evidence against that person and is never repeated.

Which exchanges count (owner ruling, December 12): the speaker's voice was matched to the person, or that
person was the only one recognized and present, with nobody else seen and no other known voice around. The
second kind says how the visit went; it never says who spoke and feeds no voice or face learning.
"""
from datetime import datetime
import json
from uuid import uuid4

from .field_guide import GUIDE

SCHEMA = """CREATE TABLE IF NOT EXISTS rex_rapport(
    person_id TEXT PRIMARY KEY REFERENCES people(id) ON DELETE CASCADE,
    warmth TEXT NOT NULL, teasing TEXT NOT NULL, what_works TEXT NOT NULL, confidence TEXT NOT NULL,
    status TEXT NOT NULL, revision INTEGER NOT NULL, updated_at REAL NOT NULL, last_visit_day TEXT);
CREATE TABLE IF NOT EXISTS rex_rapport_events(
    id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    source_exchange TEXT NOT NULL, visit_day TEXT NOT NULL, basis TEXT NOT NULL, change TEXT NOT NULL,
    decision TEXT NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL, revision INTEGER NOT NULL, run_id TEXT,
    UNIQUE(person_id, source_exchange));
CREATE TABLE IF NOT EXISTS rex_social_goals(
    id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    reporter_id TEXT REFERENCES people(id) ON DELETE CASCADE, source_exchange TEXT,
    suggestion TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL,
    run_id TEXT);
CREATE INDEX IF NOT EXISTS rex_social_goals_person ON rex_social_goals(person_id, status);"""

WARMTH = ('unknown', 'cool', 'mixed', 'warm')
TEASING = ('unknown', 'unwelcome', 'careful', 'welcome', 'enjoys_it')
DAY = 86400.
SEPARATE_DAYS = 2          # Days of direct exchanges before rapport changes a greeting.
COOL_FADES_DAYS = 60       # An old cool reception fades back to no impression.
GOAL_DAYS = 30             # A win-over goal lasts this long without being renewed.
OTHER_VOICE_SECONDS = 600  # Another known voice this close to an exchange: he was not alone with them.
MATCHED, ALONE = 'matched_voice', 'alone_with_person'


def day_of(wall):
    return datetime.fromtimestamp(wall).date().isoformat()


def _clean(text, limit):
    return ' '.join(str(text or '').split())[:limit]


# ------------------------------------------------------------------ which exchanges count

def basis(store, exchange, evidence=None):
    """How an exchange counts toward its person's rapport: MATCHED, ALONE, or None when it does not.

    `exchange` is a conversation_exchanges row. Only a person's own turn counts (not a line of Rex's own
    in a lull). A carried audience (recognized a moment ago, not now) is not enough."""
    if not exchange.get('source_turn') or not (exchange.get('human_text') or '').strip():
        return None
    if evidence is None:
        rows = store.rows('SELECT evidence FROM conversation_exchange_evidence WHERE exchange_id=?', (exchange['id'],))
        evidence = json.loads(rows[0]['evidence']) if rows else {}
    person = exchange['person_id']
    speaker = evidence.get('speaker') or {}
    seen = [f.get('identity') for f in evidence.get('visible_people') or ()]
    if speaker.get('state') == 'supported' and speaker.get('person_id') == person:
        return MATCHED
    if evidence.get('audience_basis') != 'recognized_visible_person' or seen != [person]:
        return None
    if speaker.get('state') == 'supported' or speaker.get('person_id') not in (None, person):
        return None
    return None if _other_voice_near(store, exchange, person) else ALONE


def _other_voice_near(store, exchange, person):
    """Whether somebody else's known voice was heard in the same run around this exchange. Turn times are
    the run's own clock, so only turns of the same session compare."""
    here = store.rows('SELECT created_at FROM turns WHERE id=?', (exchange['source_turn'],))
    if not here:
        return True     # The source is gone (forgotten): nothing to stand on.
    at = here[0]['created_at']
    for row in store.rows('SELECT evidence FROM turns WHERE session_id=? AND created_at BETWEEN ? AND ?',
                          (exchange['session_id'], at - OTHER_VOICE_SECONDS, at + OTHER_VOICE_SECONDS)):
        try:
            who = json.loads(row['evidence']).get('attribution') or {}
        except ValueError:
            continue
        for other in (who.get('person_id'), who.get('inferred_person_id')):
            if other and other != person:
                return True
    return False


# ------------------------------------------------------------------ what the reply and the planner see

def this_visit(store, session_id, person_id):
    """How his bits have gone this visit, from the joke record: nothing is saved or judged here."""
    rows = store.rows("SELECT premise, reaction FROM joke_record WHERE session_id=? AND reaction!='told' AND "
                      "(person_id IS ? OR (person_id IS NULL AND ? IS NULL)) ORDER BY created_at",
                      (session_id, person_id, person_id))
    part = {}
    for key, reaction in (('landed', 'landed'), ('fell_flat', 'flopped'), ('asked_to_stop', 'asked_to_stop')):
        premises = list(dict.fromkeys(r['premise'] for r in rows if r['reaction'] == reaction))
        if premises:
            part[key] = premises[-4:]
    return part


def lasting(store, person_id, wall_now):
    """The accepted impression of one person as the reply may see it, or {}."""
    rows = store.rows("SELECT * FROM rex_rapport WHERE person_id=? AND status='accepted'", (person_id,)) if person_id else []
    part = {}
    if rows:
        row = rows[0]
        warmth = row['warmth']
        if warmth == 'cool' and row['last_visit_day'] and \
                (datetime.fromtimestamp(wall_now).date() - datetime.fromisoformat(row['last_visit_day']).date()).days > COOL_FADES_DAYS:
            warmth = 'unknown'     # Old caution fades; a good history does not.
        if warmth != 'unknown':
            part['warmth'] = warmth
        if row['teasing'] != 'unknown':
            part['teasing'] = row['teasing']
        if row['what_works']:
            part['what_works'] = row['what_works']
    goal = active_goal(store, person_id, wall_now)
    if goal or part.get('warmth') == 'cool':
        part['win_over'] = True
        if goal and goal['suggestion']:
            part['way_in'] = goal['suggestion']
    return part


def context(store, session_id, person_id, wall_now):
    """The reply context's rapport part for the private audience, or None with nothing to go on.
    With no known person only this visit's part is offered."""
    part = lasting(store, person_id, wall_now) if person_id else {}
    visit = this_visit(store, session_id, person_id)
    if visit:
        part['this_visit'] = visit
    return {**part, 'meaning': GUIDE['rapport']} if part else None


def arrival(store, person_id, wall_now):
    """The small cue for greeting one recognized person who just arrived, or None."""
    part = lasting(store, person_id, wall_now)
    return {**part, 'meaning': GUIDE['rapport']} if part else None


def active_goal(store, person_id, wall_now):
    rows = store.rows("SELECT * FROM rex_social_goals WHERE person_id=? AND status='active' AND expires_at>? "
                      "ORDER BY created_at DESC LIMIT 1", (person_id, wall_now)) if person_id else []
    return rows[0] if rows else None


# ------------------------------------------------------------------ changes (state owner only)

def propose(conn, person_id, change, sources, run_id, wall_now):
    """Apply the reflection's proposal about one person's rapport, or refuse it.

    `sources` maps each exchange id of the reviewed batch to {'day', 'basis'}; only exchanges with a basis
    may be cited. The impression is kept from the first accepted proposal but stays tentative, changing no
    greeting, until its cited exchanges span SEPARATE_DAYS separate days."""
    def refuse(reason):
        return {'decision': 'rejected', 'reason': reason}

    if change.get('change') != 'update':
        return {'decision': 'no_change', 'reason': 'none_proposed'}
    warmth, teasing = change.get('warmth'), change.get('teasing')
    if warmth not in WARMTH or teasing not in TEASING:
        return refuse('UnknownValue')
    cited = list(dict.fromkeys(change.get('sources') or ()))
    if not cited:
        return refuse('NeedsADirectExchange')
    if any(s not in sources or not sources[s].get('basis') for s in cited):
        return refuse('SourceNotEligible')
    if conn.execute("SELECT 1 FROM people WHERE id=? AND status!='retracted'", (person_id,)).fetchone() is None:
        return refuse('UnknownPerson')
    row = conn.execute('SELECT * FROM rex_rapport WHERE person_id=?', (person_id,)).fetchone()
    if row is not None and change.get('read_revision') != row['revision']:
        return refuse('StaleRevision')
    revision = row['revision'] + 1 if row is not None else 1
    record = {'warmth': warmth, 'teasing': teasing, 'what_works': _clean(change.get('what_works'), 300)}
    reason = _clean(change.get('reason'), 240)
    for source in cited:
        conn.execute('INSERT OR IGNORE INTO rex_rapport_events VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                     (uuid4().hex, person_id, source, sources[source]['day'], sources[source]['basis'],
                      json.dumps(record), 'accepted', reason, wall_now, revision, run_id))
    days = sorted(r[0] for r in conn.execute(
        "SELECT DISTINCT visit_day FROM rex_rapport_events WHERE person_id=? AND decision='accepted'", (person_id,)))
    status = 'accepted' if len(days) >= SEPARATE_DAYS else 'tentative'
    confidence = 'high' if len(days) >= 5 else 'medium' if len(days) >= SEPARATE_DAYS else 'low'
    conn.execute('INSERT INTO rex_rapport VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(person_id) DO UPDATE SET '
                 'warmth=excluded.warmth, teasing=excluded.teasing, what_works=excluded.what_works, '
                 'confidence=excluded.confidence, status=excluded.status, revision=excluded.revision, '
                 'updated_at=excluded.updated_at, last_visit_day=excluded.last_visit_day',
                 (person_id, warmth, teasing, record['what_works'], confidence, status, revision, wall_now, days[-1]))
    if status == 'accepted' and warmth == 'warm':
        # Won over: the goal is met by what happened between them, never by the clock.
        conn.execute("UPDATE rex_social_goals SET status='resolved' WHERE person_id=? AND status='active'", (person_id,))
    return {'decision': 'accepted', 'reason': 'direct_exchanges', 'status': status, 'days': len(days)}


def propose_goal(conn, reporter_id, goal, sources, run_id, wall_now):
    """A report that someone is not keen on Rex starts a private goal to win them over. It adds nothing to
    that person's rapport, and the goal keeps neither the words of the report nor who made it in anything
    a reply can see."""
    def refuse(reason):
        return {'decision': 'rejected', 'reason': reason}

    target, source = goal.get('person_id'), goal.get('source')
    if source not in sources:
        return refuse('SourceNotInBatch')
    if not target or target == reporter_id:
        return refuse('GoalNeedsAnotherPerson')     # What they say to Rex themself is rapport, not a report.
    if conn.execute("SELECT 1 FROM people WHERE id=? AND status!='retracted'", (target,)).fetchone() is None:
        return refuse('UnknownPerson')
    suggestion = _clean(goal.get('suggestion'), 160)
    row = conn.execute("SELECT id FROM rex_social_goals WHERE person_id=? AND status='active'", (target,)).fetchone()
    if row is not None:
        conn.execute('UPDATE rex_social_goals SET expires_at=?, suggestion=CASE WHEN ?!=\'\' THEN ? ELSE suggestion END '
                     'WHERE id=?', (wall_now + GOAL_DAYS * DAY, suggestion, suggestion, row['id']))
        return {'decision': 'accepted', 'reason': 'renewed', 'goal_id': row['id']}
    goal_id = uuid4().hex
    conn.execute('INSERT INTO rex_social_goals VALUES(?,?,?,?,?,?,?,?,?)',
                 (goal_id, target, reporter_id, source, suggestion, 'active', wall_now, wall_now + GOAL_DAYS * DAY, run_id))
    return {'decision': 'accepted', 'reason': 'started', 'goal_id': goal_id}


def expire(conn, wall_now):
    conn.execute("UPDATE rex_social_goals SET status='expired' WHERE status='active' AND expires_at<=?", (wall_now,))


# ------------------------------------------------------------------ owner review and the evidence report

def listing(store, wall_now):
    names = {p['id']: p['name'] for p in store.people(include_retired=True)}
    people = []
    for row in store.rows('SELECT * FROM rex_rapport ORDER BY updated_at DESC'):
        events = store.rows('SELECT source_exchange, visit_day, basis, change, reason FROM rex_rapport_events '
                            'WHERE person_id=? ORDER BY created_at', (row['person_id'],))
        people.append({'person_id': row['person_id'], 'name': names.get(row['person_id']), 'status': row['status'],
                       'changes_greetings': row['status'] == 'accepted', 'warmth': row['warmth'],
                       'teasing': row['teasing'], 'what_works': row['what_works'], 'confidence': row['confidence'],
                       'last_visit_day': row['last_visit_day'],
                       'days_of_exchanges': sorted({e['visit_day'] for e in events}),
                       'history': [{'day': e['visit_day'], 'basis': e['basis'], 'source_exchange': e['source_exchange'],
                                    'reason': e['reason'], 'change': json.loads(e['change'])} for e in events]})
    goals = [{'id': g['id'], 'win_over': names.get(g['person_id']), 'person_id': g['person_id'],
              'reported_by': names.get(g['reporter_id']), 'source_exchange': g['source_exchange'],
              'way_in': g['suggestion'], 'status': 'expired' if g['status'] == 'active' and g['expires_at'] <= wall_now
              else g['status'], 'started': day_of(g['created_at']), 'until': day_of(g['expires_at'])}
             for g in store.rows('SELECT * FROM rex_social_goals ORDER BY created_at DESC')]
    return {'rapport': people, 'goals': goals}


def owner_reset(conn, person_id):
    """The owner wipes the impression of one person; the next reflection starts from nothing."""
    conn.execute('DELETE FROM rex_rapport_events WHERE person_id=?', (person_id,))
    cleared = conn.execute('DELETE FROM household_responses WHERE person_id=?', (person_id,)).rowcount
    return conn.execute('DELETE FROM rex_rapport WHERE person_id=?', (person_id,)).rowcount + cleared > 0


def owner_goal(conn, person_id, suggestion, wall_now):
    """The owner tells Rex to work on someone, with an optional way in."""
    if conn.execute("SELECT 1 FROM people WHERE id=? AND status!='retracted'", (person_id,)).fetchone() is None:
        raise ValueError('UnknownPerson')
    conn.execute("UPDATE rex_social_goals SET status='dropped' WHERE person_id=? AND status='active'", (person_id,))
    goal_id = uuid4().hex
    conn.execute('INSERT INTO rex_social_goals VALUES(?,?,?,?,?,?,?,?,?)',
                 (goal_id, person_id, None, None, _clean(suggestion, 160), 'active', wall_now,
                  wall_now + GOAL_DAYS * DAY, None))
    return goal_id


def owner_drop_goal(conn, goal_id):
    return conn.execute("UPDATE rex_social_goals SET status='dropped' WHERE id=? AND status='active'",
                        (goal_id,)).rowcount > 0


def evidence_report(store):
    """How much each known person's saved conversation could support lasting rapport: exchanges whose voice
    was matched, exchanges alone with them, and the separate days of each. Counts only, from what is saved;
    it cannot say whether a match was right."""
    names = {p['id']: p['name'] for p in store.people()}
    people = {}
    for row in store.rows('SELECT x.*, e.evidence FROM conversation_exchanges x LEFT JOIN conversation_exchange_evidence e '
                          'ON e.exchange_id=x.id WHERE x.source_turn IS NOT NULL ORDER BY x.created_at'):
        if row['person_id'] not in names:
            continue
        try:
            evidence = json.loads(row['evidence']) if row['evidence'] else {}
        except ValueError:
            evidence = {}
        kind = basis(store, row, evidence) or 'not_counted'
        entry = people.setdefault(row['person_id'], {'name': names[row['person_id']], 'exchanges': 0,
                                                     MATCHED: 0, ALONE: 0, 'not_counted': 0,
                                                     'days': {MATCHED: set(), ALONE: set()}})
        entry['exchanges'] += 1
        entry[kind] += 1
        if kind != 'not_counted':
            entry['days'][kind].add(day_of(row['created_at']))
    out = []
    for person_id, entry in people.items():
        voice_days, all_days = entry['days'][MATCHED], entry['days'][MATCHED] | entry['days'][ALONE]
        out.append({'person_id': person_id, 'name': entry['name'], 'exchanges': entry['exchanges'],
                    'matched_voice': entry[MATCHED], 'alone_with_person': entry[ALONE],
                    'not_counted': entry['not_counted'], 'days_by_voice': len(voice_days),
                    'days_with_alone_rule': len(all_days),
                    'enough_by_voice': len(voice_days) >= SEPARATE_DAYS,
                    'enough_with_alone_rule': len(all_days) >= SEPARATE_DAYS})
    out.sort(key=lambda r: -r['exchanges'])
    return {'people': out,
            'people_with_enough_by_voice': sum(r['enough_by_voice'] for r in out),
            'people_with_enough_with_alone_rule': sum(r['enough_with_alone_rule'] for r in out),
            'meaning': f'enough = direct exchanges on at least {SEPARATE_DAYS} separate days. Counts of saved '
                       'conversation only: they do not say whether a voice match was right.'}
