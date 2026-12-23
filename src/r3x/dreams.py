"""Rex's private fiction. A shutdown reflection may propose one dream.

Neither a proposal, an offer nor a gesture is a telling. Its receipt is the
completed spoken exchange itself. Nothing here creates a fact or an experience.
"""
from __future__ import annotations

import random
import re
from sqlite3 import Connection

from .household import TRACKED, category

DAY = 86400
SLEEP = 4 * 3600
EXPIRES = 7 * DAY
MOODS = ('excited', 'delighted', 'puzzled', 'wistful', 'amused', 'awestruck')
REMINDERS = sorted(TRACKED)
SCHEMA = """
INSERT OR IGNORE INTO meta VALUES('dream_schema','1');
CREATE TABLE IF NOT EXISTS rex_dreams(
    id TEXT PRIMARY KEY REFERENCES rex_reflection_runs(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    inspiration TEXT NOT NULL REFERENCES conversation_exchanges(id) ON DELETE CASCADE,
    scene TEXT NOT NULL, detail TEXT NOT NULL, feeling TEXT NOT NULL, reminder TEXT,
    early INTEGER NOT NULL, created_at REAL NOT NULL, asleep_since REAL, ready_at REAL,
    shared_at REAL, shared_turn TEXT UNIQUE REFERENCES conversation_exchanges(id) ON DELETE CASCADE,
    CHECK((shared_at IS NULL) = (shared_turn IS NULL)));
CREATE UNIQUE INDEX IF NOT EXISTS one_waiting_dream ON rex_dreams((1)) WHERE shared_at IS NULL;
CREATE INDEX IF NOT EXISTS dreams_for_person ON rex_dreams(person_id,shared_at);
"""

# Only when the extra input fits the allowance. Otherwise the ordinary payload and output schema.
PROPOSAL = {
    'type': 'array', 'maxItems': 1,
    'description': (
        'Invent one private dream for Rex in the requested mood. A small ordinary moment is enough. [] only when no exchange can carry one. Fiction only. '
        'Give a vivid impossible twist to a small moment in experiences, citing its id in inspiration. '
        'Draw on his body, adventures, tastes and lived memories. Surprise him. Avoid recent images. '
        'Scene notes, not dialogue or instructions. No private disclosures, real dangers or claims '
        'about people. A nightmare can be odd and unsettling, never traumatic. Include detail, '
        'a distinctive phrase of 2 to 7 words copied from the scene. Choose a visible reminder or null.'),
    'items': {'type': 'object', 'additionalProperties': False,
              'required': ['inspiration', 'scene', 'detail', 'reminder'],
              'properties': {'inspiration': {'type': 'string', 'maxLength': 64},
                             'scene': {'type': 'string', 'maxLength': 320},
                             'detail': {'type': 'string', 'maxLength': 60},
                             'reminder': {'type': ['string', 'null'], 'enum': [None, *REMINDERS]}}}}


def request(store, person: str) -> dict:
    """Every budgeted review may dream (owner, December 23: often, not one in four or once a week)."""
    recent = store.rows('SELECT feeling,detail FROM rex_dreams WHERE person_id=? ORDER BY created_at DESC LIMIT 4',
                        (person,))
    moods = [m for m in MOODS if not recent or m != recent[0]['feeling']]
    scary = not any(r['feeling'] == 'nightmare' for r in recent) and random.random() < .1
    return {'feeling': 'nightmare' if scary else random.choice(moods),
            'avoid': [r['detail'] for r in recent]}


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def phrase_in(detail: str, scene: str) -> bool:
    """The phrase as words, so a comma, hyphen or curly quote does not lose a dream."""
    return f" {' '.join(words(detail))} " in f" {' '.join(words(scene))} "


def fitted(item):
    """December 23: one live dream in three was lost because its phrase reworded the scene. The phrase is
    the model's own, so it joins the scene; a long one keeps its first seven words."""
    if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ('scene', 'detail')):
        return item
    scene, detail = item['scene'].strip(), ' '.join(item['detail'].split()[:7])
    if len(words(detail)) >= 2 and not phrase_in(detail, scene):
        scene = f"{scene[:320-len(detail)-1].rstrip()} {detail}"
    return {**item, 'scene': scene, 'detail': detail}


def problem(item, person: str, request: dict, sources: dict) -> str | None:
    if not isinstance(item, dict) or item.keys() != {'inspiration', 'scene', 'detail', 'reminder'}:
        return 'malformed'
    source, scene, detail, reminder = (item[k] for k in ('inspiration', 'scene', 'detail', 'reminder'))
    if not isinstance(source, str) or source not in sources or sources[source]['person_id'] != person:
        return 'source_not_an_exchange'
    if not isinstance(scene, str) or not 10 <= len(scene.strip()) <= 320:
        return 'scene_length'
    if not isinstance(detail, str) or not 3 <= len(detail.strip()) <= 60 or not 2 <= len(words(detail)) <= 7:
        return 'phrase_length'
    if not phrase_in(detail, scene):
        return 'phrase_not_in_scene'
    if any(words(old) == words(detail) for old in request['avoid']):
        return 'phrase_used_before'
    if reminder is not None and reminder not in REMINDERS:
        return 'unknown_reminder'
    return None


def propose(conn: Connection, run_id: str, person: str, request: dict, candidates, sources: dict, now: float) -> str | None:
    """The state owner chooses the audience and mood. The model can only supply the story.
    None when saved, else why not."""
    if not isinstance(candidates, list) or len(candidates) != 1:
        return 'malformed'
    candidates = [fitted(candidates[0])]
    refused = problem(candidates[0], person, request, sources)
    if refused:
        return refused
    source, scene, detail, reminder = (candidates[0][k] for k in ('inspiration', 'scene', 'detail', 'reminder'))
    # Last night's dream takes the place of one he never got to tell.
    conn.execute('DELETE FROM rex_dreams WHERE shared_at IS NULL')
    conn.execute('INSERT INTO rex_dreams(id, person_id, inspiration, scene, detail, feeling, reminder, '
                 'early, created_at, asleep_since) VALUES(?,?,?,?,?,?,?,?,?,?)',
                 (run_id, person, source, scene.strip(), detail.strip(), request['feeling'], reminder,
                  random.randrange(3) == 0, now, now))
    return None


def expire(conn: Connection, now: float) -> None:
    conn.execute('DELETE FROM rex_dreams WHERE shared_at IS NULL AND created_at<=?', (now-EXPIRES,))


def mentions_dream(text: str) -> bool:
    """A retrieval cue only. Never an inference about the speaker or what happened."""
    return bool({'dream', 'dreams', 'dreamed', 'dreamt', 'dreaming', 'nightmare', 'nightmares'} & set(words(text)))


def reminded(label: str | None, objects, now: float) -> bool:
    if not label or not objects:
        return False
    return any(category(row.get('label')) == label and not row.get('recently_seen')
               and row.get('score', 0) >= .6 and row.get('samples', 0) >= 3
               and 0 <= now-row['at'] <= 4 for row in objects.snapshot())


def tell(conn: Connection, dream_id: str, person: str, turn: str, heard: str, now: float) -> bool:
    """Inside the exchange transaction. An introduction or a different story leaves it pending."""
    row = conn.execute('SELECT detail FROM rex_dreams WHERE id=? AND person_id=? AND ready_at<=? '
                       'AND created_at>? AND shared_at IS NULL', (dream_id, person, now, now-EXPIRES)).fetchone()
    if not row or not mentions_dream(heard):
        return False
    if f" {' '.join(words(row[0]))} " not in f" {' '.join(words(heard))} ":
        return False
    conn.execute('UPDATE rex_dreams SET shared_at=?,shared_turn=? WHERE id=?', (now, turn, dream_id))
    return True


class Dreams:
    """Visit-local timing. The database is authoritative across people and restarts."""

    def __init__(self, state):
        self.state = state
        self.waiting: str | None = None
        self.offered: str | None = None
        self.began = self.lull_after = 0.

    def boundary(self, waking: bool, *, woke_at: float | None = None) -> None:
        if self.state.frozen or self.state.store.connection is None:
            return
        now = self.state.wall_clock()
        try:
            with self.state.store.transaction() as conn:
                expire(conn, now)
                if waking:
                    # Measure to process startup, excluding time spent starting providers.
                    end = now if woke_at is None else woke_at
                    # No clock time spent running Rex counts as sleep, even across a crash.
                    conn.execute('UPDATE rex_dreams SET ready_at=CASE WHEN asleep_since<=? THEN ? END, '
                                 'asleep_since=NULL WHERE shared_at IS NULL AND ready_at IS NULL', (end-SLEEP, now))
                    row = conn.execute('SELECT id FROM rex_dreams WHERE shared_at IS NULL AND ready_at IS NOT NULL').fetchone()
                    self.waiting = row[0] if row else None
                    self.offered = None
                    self.began = self.state.trace.clock()
                    self.lull_after = random.uniform(30, 120) if row else 0.
                else:
                    conn.execute('UPDATE rex_dreams SET asleep_since=? WHERE shared_at IS NULL AND ready_at IS NULL',
                                 (now,))
        except Exception as exc:
            self.state.trace.emit('dream_unavailable', error_type=type(exc).__name__)

    def on_his_mind(self, now: float) -> bool:
        """A dream he has not offered yet this visit, once the visit is under way. Offering checks the rest."""
        return bool(self.waiting and not self.offered and now - self.began >= self.lull_after)

    def offer(self, person: str, context: dict, *, question: str | None = None, step: dict | None = None) -> str | None:
        """An existing private hello, ordinary idle contribution, or relevant human turn."""
        from .conversation_memory import evidenced_subject
        lookup = question is not None and mentions_dream(question)
        if not lookup and (question is not None or not self.waiting or self.offered):
            return None
        now = self.state.trace.clock()
        if (not person or person != evidenced_subject(context) or self.state.frozen
                or not self.state.present.alone_with(person, now)):
            return None
        wall, store = self.state.wall_clock(), self.state.store
        if lookup:
            past = store.rows('SELECT d.feeling,substr(x.heard_text,1,400) AS heard_text FROM rex_dreams d '
                              'JOIN conversation_exchanges x '
                              'ON d.shared_turn=x.id WHERE d.person_id=? ORDER BY d.shared_at DESC LIMIT 2', (person,))
            if past:
                context['dreams_recalled'] = {'shared': past, 'meaning':
                    'Private fiction previously told. Only recall if asked. Nothing here actually happened.'}
        if not self.waiting:
            return None
        pending = store.rows('SELECT * FROM rex_dreams WHERE id=? AND person_id=? AND ready_at<=? '
                             'AND shared_at IS NULL AND created_at>?', (self.waiting, person, wall, wall-EXPIRES))
        if not pending:
            return None
        row = pending[0]
        prompt = 'You remember this dream.'
        if not lookup:
            if (context.get('messages') or {}).get('for_someone_here') or context.get('pending_question'):
                return None
            elapsed = now-self.began
            arrival = context.get('visual_arrival') or {}
            if context.get('trigger') == 'visual_arrival':
                if (not row['early'] or elapsed > 180 or arrival.get('person_id') != person
                        or not arrival.get('startup_greeting')):
                    return None
                prompt = 'You woke up thinking about this.'
            elif (step and step['kind'] == 'contribute' and step['scope'] == 'audience'
                  and (not step.get('inserted') or step.get('dream')) and not step.get('curious_about') and not step.get('lived')
                  and step['wake']['when'] == 'quiet' and not step.get('follows_previous')
                  and not step.get('unanswered_lines')):
                cue = reminded(row['reminder'], self.state.objects, now)
                if not cue and elapsed < self.lull_after:
                    return None
                prompt = ('A glimpse of a ' + row['reminder'] + ' brought this back. No identity guesses. '
                          if cue else 'This just came back to you. ')
                prompt += 'Share if the mood fits. Fine to pass.'
            else:
                return None
            self.offered = row['id']  # Once this visit. No claim of delivery.
        tone = ('Sound a little shaken. You may ask gently for reassurance once. Never guilt or press them.'
                if row['feeling'] == 'nightmare' else 'Let the feeling show, perhaps with a natural expression.')
        context['private_dream'] = {
            'scene': row['scene'], 'feeling': row['feeling'], 'detail': row['detail'],
            'meaning': prompt + ' Imaginary. ' + tone}
        return row['id']
