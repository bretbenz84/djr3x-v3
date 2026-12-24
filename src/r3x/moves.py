"""What Rex could do right now: the moves on offer to the director, each with only the material it needs.

Read-only over the state owner's records. A move that uses what he knows about someone is offered only while
that person is the only one around, so the words written from it stay with their audience. Offering is not
doing: the director picks one (director.py) and the conversation owner writes it or lets it go.
"""
from . import acquaintance, curiosity, jokes, parlor, preferences, rapport
from .director import DIRECTIONS, IGNORED_LINES, Move

QUESTION = ('You want to know {want}. Ask {name} that one thing, the way it would come up between friends in the same '
            'room, tied to what you already know of them if something fits. End on the question. If their saved facts '
            'already answer it, stay silent.')
CALLBACK = ('Bring back this moment you two share, with a new twist that lands on right now: "{moment}". One or two '
            'sentences. Do not announce it, retell it or explain it. Put the exact moment in used_material.')
GAME = ('You want a game with {name}: {how}. Dare them in one short line, as someone who expects to win, and leave it to them. '
        'It starts only if they say yes, so do not make the first move, pick anything or ask the first question yet. If '
        'they are tired or busy, stay silent.{score}')
GAME_WAITING = ('It is their move in your game ({premise}). Needle them once about how long they are taking. Give nothing '
                'away and take no turn, theirs or yours.')
BET = 'You two have an open bet: {premise}. Bring it up as someone who expects to win, and find out if there is news.'
DREAM = ('Something you dreamed has just come back to you: private_dream. Tell it as a dream, in two or three sentences, '
         'with its short detail word for word and nothing added. If it is not shown, stay silent.')
# Someone new, others around or not (owner, December 23): the one personal move that needs no privacy.
GET_TO_KNOW = ('{name} is new to you and right here, and you are nosy about them. If {name} told you something in the last few '
               'minutes, ask for the one detail of it only they could give. Otherwise find out {want}. Say their name and ask one '
               'short question that takes a story to answer, never yes or no. End on it.')
OPENER = ('You have been saving this for {name} since last time: {idea} Open with it now, in your own words, as if you '
          'have been waiting all day to say it.')


def offered(state, session_id, now, *, human_turns=0, rng):
    """(moves, the person they are private to or None)."""
    present, store, wall = state.present, state.store, state.wall_clock()
    person = next((p for p in list(present.recognized) if present.alone_with(p, now)), None)
    row = store.person(person) if person else None
    if row is None or row['status'] == 'retracted':
        person = None
    moves = [Move(kind, DIRECTIONS[kind], joke=kind == 'bit', question=kind == 'favor',
                  kind_of_beat='gesture' if kind == 'bit' else 'contribute')
             for kind in ('favor', 'confide', 'bit', 'musing')]
    moves.append(Move('company', ''))
    if state.scene_observer is not None and hasattr(state.scene_observer, 'snapshot'):
        moves.append(Move('notice', DIRECTIONS['notice'], marks={'look': True}))
    interests = []
    try:
        interests = [r['topic'] for r in preferences.own_interests(store, wall, limit=4)]
    except Exception:
        pass   # No opinions in this store: he has other things to say.
    about = rng.choice(interests) if interests else 'something the two of you were just talking about'
    if interests or human_turns:
        moves.append(Move('take', DIRECTIONS['take'].format(about=about), joke=True))
    if human_turns >= 3:
        moves.append(Move('follow_up', DIRECTIONS['follow_up'], private=person is not None, question=True))
    new = acquaintance.newcomer(state, now)
    wanted = acquaintance.topic(state, new, rng) if new else None
    if wanted:
        moves.append(Move('get_to_know', GET_TO_KNOW.format(name=new['name'], want=wanted['want_to_know']), question=True,
                          marks={'getting_to_know': new['person_id'], 'wants': wanted}))
    if not person:
        return moves, None
    name = row['name'].split()[0]
    under_way = parlor.playing(store, person, session_id)
    # A game takes two (owner, December 23): he nudges once, and if that goes by too the game is set aside.
    if under_way and present.unanswered < IGNORED_LINES:
        company = [m for m in moves if m.kind == 'company' or m.kind == 'musing' and present.unanswered]
        return company + ([] if present.unanswered else [
            Move('game', GAME_WAITING.format(premise=under_way['premise']), private=True)]), person
    if state.dreams.on_his_mind(now):
        moves.append(Move('dream', DREAM, private=True, marks={'dream': True}))
    waiting = parlor.opener(store, person, wall)
    if waiting:
        moves.append(Move('opener', OPENER.format(name=name, idea=waiting['idea'].rstrip('.') + '.'), private=True,
                          marks={'opener': waiting['id']}))
    kept = parlor.context(store, person, session_id, wall) or {}
    if kept.get('open_bets') and kept['open_bets'][0]['days_ago'] >= 1:
        moves.append(Move('follow_up', BET.format(premise=kept['open_bets'][0]['premise']), private=True, question=True))
    elif human_turns and not under_way and not present.unanswered:
        score = kept.get('score')
        moves.append(Move('game', GAME.format(name=name, how=rng.choice(list(parlor.GAMES.values())), score=(
            f" So far you have won {score['you']} and they have won {score['them']}." if score else '')), private=True, question=True))
    unknown = curiosity.still_unknown(store, person, row['name'], (), wall)
    if unknown:
        topic = unknown[0] if unknown[0].get('soon') else rng.choice(unknown[:4])
        moves.append(Move('question', QUESTION.format(want=topic['want_to_know'], name=name), private=True, question=True,
                          marks={'curious_about': topic['topic']}))
    ready = jokes.callbacks(store, session_id, person, jokes.audience_key(person), wall)
    moments = [*ready.get('earlier_tonight', ()), *(m['moment'] for m in ready.get('last_time', ()))]
    if moments:
        moves.append(Move('callback', CALLBACK.format(moment=rng.choice(moments)), private=True, joke=True))
    if human_turns and rapport.lasting(store, person, wall).get('teasing') not in ('unwelcome', 'careful'):
        moves.append(Move('tease', DIRECTIONS['tease'], private=True, joke=True))
    return moves, person
