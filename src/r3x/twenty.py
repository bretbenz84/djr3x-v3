"""Twenty Questions when the person holds the secret. Only the conversation owner interprets answers."""
import re

SCHEMA = """CREATE TABLE IF NOT EXISTS twenty_questions(
    game_id TEXT NOT NULL REFERENCES rex_games(id) ON DELETE CASCADE,
    number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 20),
    question TEXT NOT NULL, guess INTEGER NOT NULL, asked_turn TEXT NOT NULL UNIQUE, delivered_at REAL NOT NULL,
    answer TEXT, answer_turn TEXT, PRIMARY KEY(game_id, number));"""

MOVE = ('twenty_move', 'You are guessing their object. Use ask for a new clue or guess to name a specific object, including after a no. '
        'In text give ONE new yes/no question or guess ending in ?, without numbering. Use the clues already '
        'on the board. Your last question must be a guess. clarify asks for a repeat without spending a question. '
        'Use aside only for an interruption or unrelated remark. won means they confirmed your actual guess, '
        'lost means they answered your twentieth question without a win. leave only on an explicit request to end '
        'the game, copying their words into exit_quote, otherwise null. Never quit for a negative answer.')


def board(conn, game_id):
    rows = conn.execute('SELECT number,question,guess,answer FROM twenty_questions WHERE game_id=? ORDER BY number',
                        (game_id,)).fetchall()
    return {'questions': [dict(r) for r in rows], 'remaining': 20-len(rows),
            'pending': rows[-1]['number'] if rows and rows[-1]['answer'] is None else None}


def active(context):
    if context.get('trigger') or context.get('agency_step') or context.get('initiative_changed'):
        return None
    return ((context.get('parlor') or {}).get('playing') or {}).get('board')


def review(store, person, capture, transcript):
    """Eligibility for a game-only model decision. No identity, learning or general command authority."""
    from .parlor import playing
    if (not person or capture.echo_risk or capture.truncated or capture.self_noise_risk or capture.wheels_risk
            or capture.overlap or capture.parent_capture_id or transcript.voice_score is None):
        return None
    raw = (transcript.heard_as or transcript.text).strip().casefold().rstrip('.!?').replace(',', '')
    if raw not in ('yes', 'no', 'uh yes', 'uh no', 'yeah', 'nope', 'yep'):
        return None
    game = playing(store, person, capture.session_id)
    if not game or game['game'] != 'twenty_questions' or game['secret']:
        return None
    rows = store.rows('SELECT delivered_at FROM twenty_questions WHERE game_id=? AND answer IS NULL', (game['id'],))
    voiced = sum(b-a for a,b in capture.voiced_intervals)
    if not rows or not .25 <= voiced < 1 or not 0 <= capture.speech_ended_at - rows[0]['delivered_at'] <= 15:
        return None
    confidence = transcript.min_confidence or 0.
    if voiced >= .32 and confidence >= .93 and transcript.voice_score >= .30:
        return 'candidate'
    if confidence >= .88:
        return 'repeat'
    return None


def check(current, args, transcript, review_note):
    """Validate a proposed move without spending a question or interpreting speech."""
    action = args.get('action')
    text = (args.get('text') or '').strip()
    if not text:
        raise ValueError('MissingGameLine')
    if review_note and (action not in ('ask', 'guess', 'clarify') or
                        ((review_note == 'repeat' or not current['remaining']) and action != 'clarify')):
        raise ValueError('UncertainGameReply')
    if action == 'leave':
        quote = (args.get('exit_quote') or '').strip()
        if len(quote.split()) < 2 or quote.casefold() not in transcript.text.casefold():
            raise ValueError('ExplicitExitNeeded')
        return
    if action in ('clarify', 'aside'):
        return
    if action in ('ask', 'guess'):
        if not current['remaining']:
            raise ValueError('TwentyAlreadyAsked')
        if current['remaining'] == 1 and action != 'guess':
            raise ValueError('FinalGuessNeeded')
        if not text.endswith('?') or text.count('?') != 1:
            raise ValueError('NeedOneQuestion')
        if re.match(r'(?i)^question\s+(?:[0-9]+|[a-z-]+)[:., ]', text):
            raise ValueError('DoNotNumberQuestion')
        if any(text.casefold().endswith(q['question'].casefold()) for q in current['questions']):
            raise ValueError('AlreadyAsked')
    elif (not current['pending'] or (action == 'lost' and current['remaining'])
          or (action == 'won' and not current['questions'][-1]['guess'])):
        raise ValueError('GameStillOpen')


def move(conn, game, args, turn, transcript, wall, review_note):
    if not game or game['game'] != 'twenty_questions' or game['secret']:
        raise ValueError('NoGuessingGame')
    key = game['id']
    current = board(conn, key)
    check(current, args, transcript, review_note)
    action = args['action']
    text = args['text'].strip()
    if action == 'leave':
        conn.execute("UPDATE rex_games SET status='dropped',settled_at=? WHERE id=?", (wall,key))
        return {'text': text, 'status': 'dropped'}
    if action in ('clarify', 'aside'):
        return {'text': text, 'status': 'open'}
    if current['pending']:
        conn.execute('UPDATE twenty_questions SET answer=?,answer_turn=? WHERE game_id=? AND number=?',
                     (transcript.text,turn,key,current['pending']))
    if action in ('ask', 'guess'):
        return proposal(key, text, 21-current['remaining'], guess=action == 'guess')
    conn.execute("UPDATE rex_games SET status='settled',winner=?,settled_at=? WHERE id=?",
                 ('rex' if action == 'won' else 'them',wall,key))
    return {'text': text, 'status': 'settled'}


def proposal(key, text, number, *, guess=False):
    return {'status': 'open', 'text': f'Question {number}. {text}', 'question': text,
            'number': number, 'game_id': key, 'guess': guess}


def delivered(store, proposal, turn, delivery, at):
    """Only a completed utterance spends a question. A failed next line leaves the previous answer intact."""
    from .output import plain_text
    if (delivery.status != 'completed' or
            plain_text(proposal['text']) != ' '.join(delivery.completed_text)):
        return False
    key = proposal['game_id']
    with store.transaction() as conn:
        if not conn.execute("SELECT 1 FROM rex_games WHERE id=? AND status='open'", (key,)).fetchone():
            return False
        current = board(conn, key)
        if current['pending'] or 21-current['remaining'] != proposal['number']:
            return False
        conn.execute('INSERT INTO twenty_questions(game_id,number,question,guess,asked_turn,delivered_at) VALUES(?,?,?,?,?,?)',
                     (key,proposal['number'],proposal['question'],proposal['guess'],turn,at))
        store.advance(conn)
        return True
