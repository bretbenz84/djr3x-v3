"""What Rex feels like doing, and when: the fast, local part of his initiative.

Owner, December 23: sitting quiet on purpose, he "barely interacted with me"; a joke that gets no response
should be followed by one at his own expense; the prompt should change so he is "more dynamic"; and his fast
"nervous system" "doesn't do much outwardly". The same day: "I don't want him to just sit and yap at me
either, it needs to feel real."

Before this, a larger model wrote up to ten timed beats and code recited them minutes later. In run b0d0a3e0
one such plan lasted seven minutes past the talk it was written for, and a beat waiting for an answer nobody
gave held everything behind it for up to four minutes (simulated visits, December 23).

Now a few feelings rise and fall here by the second (boredom, curiosity, mischief, affection, embarrassment).
They decide WHEN he does something and WHAT KIND of thing it is; the one conversation owner still writes the
words, in the same single generation as before, from a short direction for this moment. Nothing here reads
meaning from what a person said, names a speaker, or speaks: only clocks, delivered lines, laughs, smiles and
whether anyone answered. No model, device or thread.
"""
from collections import deque
from dataclasses import dataclass, field
import random

from .embodiment import Feeling

SCHEMA = """CREATE TABLE IF NOT EXISTS move_outcomes(
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE, move TEXT NOT NULL,
    tries INTEGER NOT NULL, answered INTEGER NOT NULL, laughed INTEGER NOT NULL,
    PRIMARY KEY(person_id, move));"""

# Seconds of quiet before his next line, by how many of his own lines in a row nobody has answered. Company
# that wants to talk gets a lively Rex; company that lets him go by gets someone pottering about nearby. The first
# was 8-14 s, heard after about 15: "a long time for silence". "Faster at first then slower" (owner, December 23).
PATIENCE = ((3.5, 6.), (7., 11.), (13., 20.), (24., 36.), (40., 60.))
ACT_AGAIN = (5., 9.)           # After a wordless act of his own, or an idea he let go.
JOKE_LANDS_WITHIN = 5.5        # A joke with no laugh, smile or word by now is dead (the laugh window is 4.4 s).
DUD_REST = 100.                # Seconds before he owns up to another dead joke; between them he only winces.
ANSWERED_WITHIN = 14.          # Words this soon after a line of his count as a response to it.
IGNORED_LINES = 2              # Unanswered lines in a row that count as being ignored (owner, October 17).
CUE_FROM = 12.                 # A wait at least this long shows on him partway through...
CUE_AGAIN = (10., 16.)         # ...and again this often, so a long quiet is never a switched-off Rex.
THINKING = 2.5                 # Their move in a game: people think before they answer.
PICK_UP_AFTER = 5.             # A thought someone left hanging: he asks for the rest once this quiet has passed.
PICK_UP_WITHIN = 30.           # Later than this it is stale.
FRET_REST = 90.                # Seconds before he fidgets with boredom again; other feelings may still show.
HALF_LIFE = {'curiosity': 150., 'mischief': 120., 'affection': 240., 'embarrassment': 60.}


@dataclass(frozen=True)
class Move:
    """One thing he could do now. `about` is the material it needs, already checked by the state owner."""
    kind: str
    direction: str
    private: bool = False      # Uses what he knows about the person he is with: their audience only.
    question: bool = False
    joke: bool = False         # Meant to get a laugh, so silence means something.
    kind_of_beat: str = 'contribute'
    marks: dict = field(default_factory=dict)


# kind -> (weight, {feeling: pull}). Weights are relative; a feeling at full strength adds its pull.
APPETITE = {
    'opener': (52., {}),       # Saved since last time: nearly always how he starts.
    'dream': (5., {}),
    'aim': (3., {'curiosity': 1.}),
    'get_to_know': (12., {'curiosity': 3.}),   # Someone new comes before most things he could do.
    'question': (1.2, {'curiosity': 2., 'affection': .5}),
    'follow_up': (2.4, {'affection': 1.5, 'curiosity': 1.}),
    'callback': (4., {'affection': 2., 'mischief': 3.}),
    'imagine': (2.4, {'curiosity': 1., 'mischief': 1.5}),
    'tease': (1.5, {'mischief': 3.}),
    'take': (1.8, {'boredom': 1.}),
    'sound': (32., {'curiosity': 4.}),
    'notice': (1., {'curiosity': 1.5}),
    'game': (.6, {'mischief': 4.}),            # For company that is already playing, not someone unwinding.
    'favor': (1., {'boredom': 1., 'affection': 1.}),
    'confide': (1.2, {'affection': 2., 'embarrassment': .5}),
    'bit': (1.2, {'mischief': 2., 'boredom': 1.}),
    'musing': (.5, {'boredom': .5}),
    'company': (.7, {}),
}
# Things said to someone. Once ignored he mostly stops addressing them and gets on with his own evening.
ADDRESSED = frozenset(APPETITE) - {'musing', 'company', 'notice', 'confide', 'dream'}

DIRECTIONS = {
    'callback': 'Choose the best setup for THIS moment from callbacks or the conversation. Prefer their comeback '
                'or a bit you built together. Skip corrections and complaints even if saved. If using a saved bit, put '
                'its exact moment in used_material. Let something DIFFERENT happening now supply the punchline. Borrow just enough of '
                'the old wording for them to make the connection. Best if the laugh is on you. Never revive a dead '
                'subject or repeat a joke. If nothing connects, surprise them with a fresh absurd thought of your own. '
                'One line, no question.',
    'imagine': 'Start something entirely new. Imagine a ridiculous possibility arising from life here or a secret '
               'ambition of yours. Skip straight to the unexpected consequence you personally care about. Make the '
               'fantasy clear. Give them a side to take without asking a question.',
    'tease': 'One small, affectionate jab about something they said or did in the last few minutes, true of nobody '
             'but them. One line, then let them swing back.',
    'take': 'About {about}, take a surprising side and give the selfish or ridiculous reason you would defend it. '
            'One or two sentences, no question.',
    'notice': 'Something in front of you has your attention right now. Find the oddity or an absurd implication for you. '
              'Skip descriptions, compliments and practical questions. If nothing is worth a word, stay silent.',
    'favor': 'You want something small from them and it matters to you far more than it should: their eye on some '
             'part of you that you cannot see, their ruling on an argument you are having with yourself, what '
             'something smells or tastes like. Ask for it as yourself.',
    'confide': 'Tell them one small true thing about being you: a vanity, a petty grudge, something you dread or '
               'look forward to in this house. Say it as if it slipped out. No question and no moral.',
    'bit': 'Let your face and body get there first: pick the expression, then a few words that only make sense '
           'with it. Small and quick.',
    'musing': 'Talk to yourself, not to them, while you look about: the plain tail of a thought about something real to you '
              'right now. Under ten words, half finished is fine. Not a joke, no name, no question, nothing that wants an answer.',
    'dud': 'Your last line was a joke and it died: no laugh, no smile, nothing. It was: "{line}" Do what anyone does when '
           'their own joke dies in the air: a few plain words at your own expense. {how} Under ten '
           'words. Do not quote, name or explain the joke or its subject, make a new joke of it, or bring them into it.',
    'pick_up': 'Someone was telling you something and stopped partway: "{text}" It has been quiet since, so they are waiting to '
               'see whether you care. React to the part you did hear, in a few words, and ask for the rest of it. If a word '
               'sounds misheard, ask about that instead of guessing. One short line.',
    'ignored': 'Your last few lines went by and that is fine. One short, wry line at your own expense about how you are '
               'coming across tonight, then you let them be. Nothing about them, their silence or being ignored.',
}
# Simulated visits, December 23: left to itself the line came out as "should've stopped one sentence sooner" every time.
RUEFUL = ('You are honestly surprised it did not work.', 'You blame your timing.', 'You are deadpan about it, like reading a score.',
          'You are a little hurt and hiding it badly.', 'You liked it, and you stand by it.', 'You promise yourself better material.',
          'You groan at yourself.', 'You act as if that was the plan.')
CUES = {'restless': ('deflated', 'subtle', '[sighs]'), 'settled': ('nod', 'subtle', ''), 'mischief': ('wiggle', 'subtle', ''),
        'curiosity': ('tilt', 'normal', ''), 'affection': ('tilt', 'subtle', ''), 'wince': ('deflated', 'normal', '')}


class Director:
    """Owned by CoreState, which serializes it. `now` is the session clock."""

    def __init__(self, trace, present, rng=None):
        self.trace, self.present = trace, present
        self.rng = rng or random.Random()
        self.outcomes = {}             # person -> {move: [tries, answered, laughed]}, loaded once a visit.
        self.settled = []              # Responses not yet saved: (person, move, answered, laughed).
        self.reset()

    def reset(self):
        self.levels = {}               # feeling -> (strength when it last changed, then).
        self.wait = None               # Quiet seconds before he does something; None: draw a new one.
        self.cue_at = None             # Quiet seconds at which the wait shows on him.
        self.recent = deque(maxlen=8)  # Kinds of thing he did, newest last.
        self.owed = None               # His last own line, until someone responds or its time passes.
        self.joke = None               # A delivered joke still waiting for its laugh.
        self.hanging = None            # Words left unfinished, for him to pick up: {'text', 'at'}.
        self.told = None               # The same, once more words came: joined if those trail off too.
        self.dud_at = float('-inf')
        self.fretted_at = float('-inf')
        self.owned_up = False          # This silence already had its line at his own expense.
        self.boredom = 0.
        self.speaking_to = None

    # Feelings ------------------------------------------------------------------
    def feel(self, name, amount, now):
        self.levels[name] = (max(0., min(1., self.level(name, now) + amount)), now)

    def level(self, name, now):
        if name == 'boredom':
            return self.boredom
        strength, at = self.levels.get(name, (0., now))
        return strength * .5 ** (max(0., now - at) / HALF_LIFE[name])

    def strongest(self, now):
        """The feeling that shows, or None when nothing much is going on in him."""
        name = max((*HALF_LIFE, 'boredom'), key=lambda n: self.level(n, now))
        return name if self.level(name, now) >= .45 else None

    def posture(self, now):
        """What it leaves on his body between lines. Idle movement reads it beside his session mood."""
        name = self.strongest(now)
        if name == 'boredom' and self.present.unanswered >= IGNORED_LINES:
            return None
        shown = {'mischief': 'amused', 'affection': 'warm', 'embarrassment': 'deflated', 'boredom': 'deflated',
                 'curiosity': 'amused'}.get(name)
        return Feeling(shown, self.level(name, now) * (.4 if name == 'boredom' else .6)) if shown else None

    def describe(self, now):
        """For the reply model, in words: what he is feeling besides his mood, or None."""
        words = {'boredom': 'restless; you want something to happen', 'curiosity': 'curious; something has caught your interest',
                 'mischief': 'in the mood for mischief', 'affection': 'fond of the company',
                 'embarrassment': 'a little embarrassed; your last joke died'}
        return words.get(self.strongest(now))

    # What happens to him --------------------------------------------------------
    def person_spoke(self, now):
        if self.owed:
            if now - self.owed['at'] <= ANSWERED_WITHIN:
                self._settle(answered=True)
                self.feel('affection', .15, now)
            else:
                self._settle()
        self.joke = None
        self.told, self.hanging = self.hanging or self.told, None
        self.owned_up = False
        self.boredom = 0.
        self.wait = self.cue_at = None

    def left_hanging(self, text, now):
        """They stopped partway and he kept quiet for them. Fragments close together are one thread."""
        before = self.told if self.told and now - self.told['at'] <= PICK_UP_WITHIN else None
        said = ' '.join(t for t in (before and before['text'], (text or '').strip()) if t)
        self.hanging, self.told = {'text': said[-400:], 'at': now}, None

    def amused(self, now):
        """A laugh or a smile at his line."""
        self.feel('mischief', .4, now)
        self.feel('affection', .15, now)
        self.levels.pop('embarrassment', None)
        self.joke = None
        if self.owed:
            self._settle(laughed=True)

    def noticed(self, now):
        self.feel('curiosity', .5, now)

    def arrived(self, now):
        self.feel('affection', .5, now)
        self.feel('curiosity', .2, now)

    def said(self, text, now, *, joke=False, own=None, person=None):
        """A line of his that was heard to its end. `own` is the move when nobody asked for it."""
        self.joke = {'line': text[:300], 'at': now} if joke else None
        self.hanging = self.told = None
        self.wait = self.cue_at = None
        self.boredom = 0.
        if own:
            self.recent.append(own)
            self._settle()
            self.owed = {'move': own, 'at': now, 'person': person}
            if own in ('dud', 'ignored'):
                self.owned_up = True
                self.levels.pop('embarrassment', None)

    def acted(self, kind, quiet):
        """A wordless act of his own, or an idea he let go: the quiet goes on, and so does he."""
        self.recent.append(kind)
        self.wait, self.cue_at = quiet + self.rng.uniform(*ACT_AGAIN), None

    def _settle(self, answered=False, laughed=False):
        owed, self.owed = self.owed, None
        if owed and owed['person'] and owed['move'] in APPETITE:
            row = self.outcomes.setdefault(owed['person'], {}).setdefault(owed['move'], [0, 0, 0])
            row[0] += 1
            row[1] += answered
            row[2] += laughed
            self.settled.append((owed['person'], owed['move'], int(answered), int(laughed)))

    # When -----------------------------------------------------------------------
    def _draw(self, now, *, company=False, uncertain=False, question=False, playing=False):
        low, high = PATIENCE[min(self.present.unanswered, len(PATIENCE) - 1)]
        scale = ((1.5 if company else 1.) * (1.8 if uncertain else 1.) * (THINKING if playing else 1.6 if question else 1.)
                 * (1. - .3 * self.level('mischief', now)) * (1. + .3 * self.level('embarrassment', now)))
        self.wait = self.rng.uniform(low, high) * scale
        self.cue_at = self.wait * self.rng.uniform(.45, .65) if self.wait >= CUE_FROM else None

    def tick(self, now, quiet, **scene):
        """None while he waits; 'dud' for a joke that just died; 'cue' for a flicker of feeling; 'act'."""
        if self.owed and now - self.owed['at'] > ANSWERED_WITHIN:
            self._settle()
        if self.hanging and now - self.hanging['at'] > PICK_UP_WITHIN:
            self.hanging = None
        if self.hanging:
            return 'pick_up' if quiet >= PICK_UP_AFTER else None
        if self.joke and now - self.joke['at'] > JOKE_LANDS_WITHIN + 10:
            self.joke = None   # Something else had the floor meanwhile (a song, a game): too late to mind.
        if self.joke and now - self.joke['at'] >= JOKE_LANDS_WITHIN and quiet >= JOKE_LANDS_WITHIN - .5:
            self.feel('embarrassment', .6, now)
            self.feel('mischief', -.3, now)
            if now - self.dud_at >= DUD_REST and not self.owned_up:
                return 'dud'
            self.joke = None
            self.wait, self.cue_at = quiet + self.rng.uniform(*PATIENCE[0]), None
            return 'wince'
        if self.joke:
            return None        # Give it its moment before he moves on.
        if self.wait is None:
            self._draw(now, **scene)
        self.boredom = min(1., quiet / max(self.wait, 1.)) if self.wait else 0.
        if self.cue_at is not None and quiet >= self.cue_at:
            again = quiet + self.rng.uniform(*CUE_AGAIN)
            self.cue_at = again if again < self.wait - 3. else None
            return 'cue'
        return 'act' if quiet >= self.wait else None

    # What ------------------------------------------------------------------------
    def dud(self, now):
        joke, self.joke, self.dud_at = self.joke, None, now
        return Move('dud', DIRECTIONS['dud'].format(line=joke['line'], how=self.rng.choice(RUEFUL)), kind_of_beat='gesture')

    def pick_up(self, now):
        hanging, self.hanging = self.hanging, None
        return Move('pick_up', DIRECTIONS['pick_up'].format(text=hanging['text']), question=True)

    def cue(self, now, reason='cue'):
        """(name, expression, size, sound) for a flicker of feeling that needs no words."""
        name = 'wince' if reason == 'wince' else self.strongest(now)
        if self.present.unanswered >= IGNORED_LINES and name in (None, 'boredom'):
            name = self.rng.choice(('settled', 'curiosity', 'affection'))   # At ease in quiet company, not fretting.
        name = name if name in CUES else 'restless'
        if name == 'restless':
            if now - self.fretted_at < FRET_REST:
                name = 'curiosity'     # Looks about instead: the same fidget twice is a tic.
            else:
                self.fretted_at = now
        expression, size, sound = CUES[name]
        # The same audible sigh every time would be a tic.
        return name, expression, size, sound if sound and self.rng.random() < .35 else ''

    def choose(self, moves, now):
        """One of the offered moves, by what he feels, what he just did and what has worked with this person."""
        ignored = self.present.unanswered
        if ignored >= IGNORED_LINES and not self.owned_up:
            self.owned_up = True
            return Move('ignored', DIRECTIONS['ignored'])
        offered = [m for m in moves if m.kind in APPETITE
                   and not (ignored and (m.question or m.kind == 'callback'))]
        if not offered:
            return None
        weights = []
        done = list(self.recent)
        # A shared joke needs fresh intervening material. A saved bit and an improvised
        # callback share this rest even when the listener laughs every time.
        if 'callback' in done[-3:] and any(m.kind != 'callback' for m in offered):
            offered = [m for m in offered if m.kind != 'callback']
        for move in offered:
            base, pulls = APPETITE[move.kind]
            weight = base + sum(self.level(name, now) * pull for name, pull in pulls.items())
            tries, answered, laughed = self.outcomes.get(self.speaking_to, {}).get(move.kind, (0, 0, 0))
            # Any words can be a correction or a complaint. Give a reply less
            # influence than amusement, especially for moves that solicit one.
            weight *= (2. + .5 * answered + 1.5 * laughed) / (3. + .5 * tries) * 1.5
            if ignored >= IGNORED_LINES:
                weight *= .05 if move.kind in ADDRESSED else 3.
            if move.kind == 'get_to_know':
                # Getting to know someone is one question after another, as long as they answer; less each time.
                weights.append(weight * .8 ** done.count(move.kind))
                continue
            if done[-1:] == [move.kind]:
                weight *= .02
            elif move.kind in done[-3:]:
                weight *= .25
            elif move.kind in done:
                weight *= .6
            weights.append(weight)
        return self.rng.choices(offered, weights)[0]


def load(store, person_id):
    return {r['move']: [r['tries'], r['answered'], r['laughed']] for r in
            store.rows('SELECT move,tries,answered,laughed FROM move_outcomes WHERE person_id=?', (person_id,))}


def save(conn, rows):
    """What each of his moves got from each person. Counts only: no words, no facts."""
    for person, move, answered, laughed in rows:
        conn.execute('INSERT INTO move_outcomes SELECT ?,?,1,?,? WHERE EXISTS(SELECT 1 FROM people WHERE id=?) '
                     'ON CONFLICT(person_id,move) DO UPDATE SET tries=tries+1, answered=answered+excluded.answered, '
                     'laughed=laughed+excluded.laughed', (person, move, answered, laughed, person))
