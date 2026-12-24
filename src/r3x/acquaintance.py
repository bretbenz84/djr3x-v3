"""Someone new to Rex who is in the room: who they are, and whether the words just said answer him.

Owner, December 23, after run 2439f5c1: "He's had relatively little interaction with JT compared to Bret... I was
hoping he would have at least egged the conversation along more, asked more personal questions of JT... Getting to
know new people is one of the weakest features in this." With two people present every personal move was withheld
(moves.py offered them only to someone alone with him), JT's "I did" got silence, and an unfinished story of his
waited twenty seconds for a line that never asked for the rest.

Read-only over the state owner's records. It never names a speaker, saves anything or offers what is privately
known about anyone: a newcomer's name and the general questions nobody has answered are all it uses.
"""
import json
import re

from . import curiosity
from .field_guide import GUIDE

# Facts someone has told him about themselves before they stop being new to him. A person whose voice is not
# saved is still new, whatever others have said about them.
KNOWN_AFTER = 5
# His line to them this recently, among his last few, makes the next unnamed words likely an answer to it.
ANSWER_SECONDS = 90.
ANSWER_LINES = 3
# Two questions running, then a line that gives them something back. Simulated guest visit, December 23: told only
# to ask, he asked eight in two minutes and it read as an interview.
QUESTIONS_RUNNING = 2


def newcomer(state, now):
    """{'person_id', 'name', 'voice_saved'} for the least-known new person recognized here, or None."""
    present, store = state.present, state.store
    profiles = store.profiles(state.tracker.namespace)
    rows = []
    for person in list(present.recognized):
        row = store.person(person) if present.here(person, now) else None
        if row is None or row['status'] == 'retracted':
            continue
        told = store.rows("SELECT count(*) AS n FROM claims WHERE subject_id=? AND kind='self_report' "
                          "AND status IN ('accepted','candidate')", (person,))[0]['n']
        if person not in profiles or told < KNOWN_AFTER:
            rows.append((person in profiles, told, row['name'], {'person_id': person, 'name': row['name'].split()[0],
                                            'voice_saved': person in profiles}))
    return min(rows, key=lambda r: r[:3])[3] if rows else None


def _general_topics(state, person_id, name):
    # What they are known to care about, or who their partner is, came from somebody: not for company.
    return [r for r in curiosity.still_unknown(state.store, person_id, name, (), state.wall_clock())
            if r['topic'] in curiosity.PERSON_TOPICS and r['topic'] != 'partner_story']


def topic(state, person, rng):
    """Something general to find out about them, fit to ask in front of others; None when all were asked lately."""
    rows = _general_topics(state, person['person_id'], state.store.person(person['person_id'])['name'])
    return rng.choice(rows[:4]) if rows else None


def picture(state, now):
    """For right_now: the person a reply can get to know better."""
    person = newcomer(state, now)
    if not person:
        return None
    last = [l['text'].rstrip().endswith('?') for l in list(state.present.recent_rex)[-QUESTIONS_RUNNING:]]
    row = state.store.person(person['person_id'])
    unknown = [r['want_to_know'] for r in _general_topics(state, person['person_id'], row['name'])][:3]
    return {**person, 'give_something_back': len(last) == QUESTIONS_RUNNING and all(last),
            **({'still_to_find_out': unknown} if unknown else {}), 'meaning': GUIDE['right_now.getting_to_know']}


def answering(state, person, now):
    """The words just said are likely this person's answer to him: he was talking to them, and nothing says
    somebody else spoke. A reading of who he addressed, never of who spoke."""
    if not person or not state.current:
        return False
    attribution = state.current[4]
    who = attribution.speaker_id or (state.likely_asker() or {}).get('person_id')
    if who not in (None, person['person_id']):
        return False
    row = state.store.person(person['person_id'])
    aliases = row['aliases'] if isinstance(row['aliases'], list) else json.loads(row['aliases'] or '[]')
    names = {n.lower() for n in [person['name'], row['name'], *aliases] if n}
    lines = [l for l in list(state.present.recent_rex)[-ANSWER_LINES:] if now - l['at'] <= ANSWER_SECONDS]
    return any(re.search(r'\b' + re.escape(n) + r'\b', l['text'].lower()) for l in lines for n in names)
