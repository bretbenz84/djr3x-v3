"""Small games that need no wheels, and the one thing he saves for next time.

Owner, December 23: "I spin Rex up about once a day but usually get bored with him right off the bat." He is on
the charger in most runs, so what makes a visit fun has to work parked.

- Games (`rex_games`): a bet, twenty questions, two truths and a lie, or "convince me". The conversation owner
  plays them in ordinary replies; this record holds what talk alone loses: the thing he secretly picked, an
  open bet that outlives the visit, and the running score. A person's words start and settle a game: he may dare
  someone who is talking with him, and never plays on alone (owner, December 23).
- The opener (`rex_openers`): the shutdown review may leave one thing to begin the next visit with, from that
  visit's own exchanges. It is his idea of how to begin, never a fact about anyone, offered to that person
  alone, once, and gone after ten days or when they are forgotten.
"""
from uuid import uuid4

from . import twenty

SCHEMA = """CREATE TABLE IF NOT EXISTS rex_games(
    id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE, session_id TEXT NOT NULL,
    game TEXT NOT NULL, premise TEXT NOT NULL, secret TEXT, status TEXT NOT NULL, winner TEXT,
    created_at REAL NOT NULL, settled_at REAL);
CREATE INDEX IF NOT EXISTS rex_games_person ON rex_games(person_id, status);
CREATE TABLE IF NOT EXISTS rex_openers(
    id TEXT PRIMARY KEY REFERENCES rex_reflection_runs(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    inspiration TEXT NOT NULL REFERENCES conversation_exchanges(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, idea TEXT NOT NULL, created_at REAL NOT NULL, used_at REAL);""" + twenty.SCHEMA

GAMES = {'bet': 'a prediction about something they will both find out, with a silly stake',
         'twenty_questions': 'one of you picks a thing and the other gets twenty yes-or-no questions',
         'two_truths': 'two truths and a lie, told by either of you',
         'convince_me': 'you hold a ridiculous position and they have a minute to talk you out of it'}
WINNERS = ('rex', 'them', 'nobody')
DAY = 86400.
BET_DAYS = 30.
OPENER_DAYS = 10.
OPENERS = ('bet', 'question', 'grudge', 'story', 'challenge')

GAME_MEANING = ('A game between you two. playing is under way now: stay in it, keep turns short, never reveal secret '
                'until it is guessed or they give up, and settle it with parlor_game when it is decided. open_bets '
                'wait for real life to answer: settle one when they tell you how it came out. score is your running '
                'tally, worth gloating or sulking about now and then.')

TOOL = ('parlor_game', 'Keep a small game with the person talking: bet, twenty_questions, two_truths or convince_me. '
        'start only once they have agreed or asked: premise is what is at stake or the subject, secret is the thing '
        'you picked or which statement is your lie (null when they hold the secret). settle when it is decided, with '
        'the winner. drop if they lose interest. When they pick the object, start with a statement or your first unnumbered yes/no question. Use twenty_move thereafter. Other games use ordinary replies. Put your '
        'whole spoken reply in text; never say the secret.')

OPENER_PROPOSAL = {
    'type': 'array', 'maxItems': 1,
    'description': (
        'The one thing Rex will open with next time he sees this person, so the visit starts somewhere instead of with '
        'a greeting. Take it from something in experiences that is still alive between them, citing its id in '
        'inspiration: a prediction to bet on, a question he has been turning over since, a petty grudge from a joke at '
        'his expense, the next part of a story he began, a challenge. idea is a private stage note in one sentence, '
        'never the line itself. It must still make sense days later. No reminder of chores, health, money or '
        'anything sad, nothing about his own faults or fixes, and nothing they asked him to drop. [] when nothing qualifies.'),
    'items': {'type': 'object', 'additionalProperties': False, 'required': ['kind', 'idea', 'inspiration'],
              'properties': {'kind': {'type': 'string', 'enum': list(OPENERS)}, 'idea': {'type': 'string', 'maxLength': 240},
                             'inspiration': {'type': 'string', 'maxLength': 64}}}}


# ------------------------------------------------------------------ games (state owner only)

def playing(store, person, session_id):
    """The game under way with this person this visit, or None. A bet waits; it is not played."""
    rows = store.rows("SELECT * FROM rex_games WHERE person_id=? AND session_id=? AND status='open' AND game!='bet' "
                      'ORDER BY created_at DESC LIMIT 1', (person, session_id)) if person else []
    return rows[0] if rows else None


def on(store, session_id):
    """A game is under way this visit, with anyone."""
    return bool(store.rows("SELECT 1 FROM rex_games WHERE session_id=? AND status='open' AND game!='bet' LIMIT 1", (session_id,)))


def context(store, person, session_id, wall):
    """What the reply needs to keep a game going with this private audience, or None."""
    if not person:
        return None
    result = {}
    now = playing(store, person, session_id)
    if now:
        result['playing'] = {'game': now['game'], 'how': GAMES[now['game']], 'premise': now['premise'],
                             **({'secret': now['secret']} if now['secret'] else {})}
        if now['game'] == 'twenty_questions' and not now['secret']:
            with store.lock:
                result['playing']['board'] = twenty.board(store.connection, now['id'])
    bets = store.rows("SELECT id,premise,created_at FROM rex_games WHERE person_id=? AND game='bet' AND status='open' "
                      'AND created_at>? ORDER BY created_at DESC LIMIT 3', (person, wall - BET_DAYS * DAY))
    if bets:
        result['open_bets'] = [{'premise': r['premise'], 'days_ago': int((wall - r['created_at']) // DAY)} for r in bets]
    tally = {r['winner']: r['n'] for r in store.rows(
        "SELECT winner, count(*) AS n FROM rex_games WHERE person_id=? AND status='settled' GROUP BY winner", (person,))}
    if tally:
        result['score'] = {'you': tally.get('rex', 0), 'them': tally.get('them', 0)}
    return {**result, 'meaning': GAME_MEANING} if result else None


def apply(conn, args, person, session_id, wall):
    """Start, settle or drop a game. Raises ValueError with a reason the model can act on."""
    action, game = args['action'], args['game']
    premise = ' '.join((args['premise'] or '').split())[:200]
    if not person:
        raise ValueError('GameNeedsSomeoneYouKnow')
    guessing = conn.execute("SELECT id FROM rex_games WHERE person_id=? AND session_id=? AND status='open' "
                            "AND game='twenty_questions' AND secret IS NULL", (person, session_id)).fetchone()
    if guessing and game != 'bet':
        raise ValueError('UseTwentyMove')
    if action == 'start':
        if not premise:
            raise ValueError('GameNeedsAPremise')
        under_way = conn.execute("SELECT secret FROM rex_games WHERE person_id=? AND session_id=? AND game=? AND status='open' "
                                 "AND game!='bet'", (person, session_id, game)).fetchone()
        if under_way and not args['secret']:
            return {'game': game, 'status': 'open'}   # Said again mid-game (simulated visit, December 23): it goes on.
        if game != 'bet':
            conn.execute("UPDATE rex_games SET status='dropped', settled_at=? WHERE person_id=? AND status='open' "
                         "AND game!='bet'", (wall, person))
        key = uuid4().hex
        conn.execute('INSERT INTO rex_games VALUES(?,?,?,?,?,?,?,?,?,?)',
                     (key, person, session_id, game, premise, (args['secret'] or '')[:200] or None, 'open', None, wall, None))
        line = (args.get('text') or '').strip()
        if game == 'twenty_questions' and not args['secret'] and '?' in line:
            if line.count('?') != 1 or not line.endswith('?'):
                raise ValueError('NeedOneQuestion')
            return {'game': game, **twenty.proposal(key, line, 1)}
        return {'game': game, 'status': 'open'}
    row = conn.execute("SELECT id FROM rex_games WHERE person_id=? AND game=? AND status='open' AND (game='bet' OR session_id=?) "
                       'ORDER BY premise=? DESC, created_at DESC LIMIT 1', (person, game, session_id, premise)).fetchone()
    if row is None:
        return {'game': game, 'status': 'nothing_open'}   # Nothing to close; what he says about it still stands.
    winner = args['winner'] if args['winner'] in WINNERS else 'nobody'
    conn.execute('UPDATE rex_games SET status=?, winner=?, settled_at=? WHERE id=?',
                 ('settled' if action == 'settle' else 'dropped', winner if action == 'settle' else None, wall, row[0]))
    return {'game': game, 'status': 'settled' if action == 'settle' else 'dropped'}


# ------------------------------------------------------------------ the opener

def propose_opener(conn, run_id, person, candidates, sources, wall):
    """The review's one idea for beginning the next visit. None when saved, else why not."""
    if not isinstance(candidates, list) or len(candidates) != 1 or not isinstance(candidates[0], dict):
        return 'malformed'
    item = candidates[0]
    idea = ' '.join(str(item.get('idea') or '').split())
    if item.get('kind') not in OPENERS or not 12 <= len(idea) <= 240:
        return 'malformed'
    if sources.get(item.get('inspiration'), {}).get('person_id') != person:
        return 'source_not_an_exchange'
    conn.execute('DELETE FROM rex_openers WHERE person_id=? AND used_at IS NULL', (person,))
    conn.execute('INSERT INTO rex_openers VALUES(?,?,?,?,?,?,NULL)', (run_id, person, item['inspiration'], item['kind'], idea, wall))
    return None


def opener(store, person, wall):
    """The idea waiting for this person, or None."""
    rows = store.rows('SELECT id,kind,idea,created_at FROM rex_openers WHERE person_id=? AND used_at IS NULL AND created_at>? '
                      'ORDER BY created_at DESC LIMIT 1', (person, wall - OPENER_DAYS * DAY)) if person else []
    return rows[0] if rows else None


def opener_used(conn, opener_id, wall):
    conn.execute('UPDATE rex_openers SET used_at=? WHERE id=?', (wall, opener_id))
