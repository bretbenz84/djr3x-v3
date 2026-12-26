"""Rex's own initiative: one persisted goal owned by CoreState, never a second output loop.

October 2 redesign (owner direction after live run f4e2bf97, which made 40 planner calls
for two self-initiated lines): a plan is a GOAL Rex adopts because he noticed something:
a person arriving, something in the room, or a room where nothing is happening. The
stronger planner writes it once, in the background. Conversation steers it instead of
cancelling it. It ends only when its beats are used up, its person has actually left, a
human redirects it, or a person arriving replaces it.
"""
from .director import IGNORED_LINES
from .field_guide import GUIDE
from collections import deque
from copy import deepcopy
import json
import math
from uuid import uuid4

SCHEMA = """CREATE TABLE IF NOT EXISTS agency_plan(
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL,
    body TEXT NOT NULL);"""

FORMAT = 2  # Saved goal format; earlier step scripts are context only and never executed.
GOAL_KINDS = ('catch_up', 'get_to_know', 'investigate', 'entertain', 'explore')
STEP_KINDS = ('contribute', 'inspect', 'look', 'gesture', 'pose', 'drive', 'impression')
# Who is present, and for how long a person goal survives camera dropouts and face-track
# renumbering, is decided by the shared picture of the present (present.py).
# December 23: a plan is a short list of ideas for this visit. WHEN he does something, and whether it is one of
# these or something the moment calls for, is the director's (director.py); a beat carries a wake-up of its own only
# when code put it ahead of the rest (insert_beat) or the performer held it for a better moment (defer):
#   quiet       after `seconds` of nobody talking
#   answered    once someone speaks after the previous beat, then a short pause
#   unanswered  if nobody has spoken `seconds` after the previous beat (dropped if they did)
#   pet_in_view when an animal is in view
# A beat whose moment never comes is let go without a model call ('moment_passed'). One still waiting holds back
# nothing else: in the simulated visits of December 23 a follow-up to an unanswered question silenced him for minutes.
WAKE_KINDS = ('quiet', 'answered', 'unanswered', 'pet_in_view')
WAKE_MIN_SECONDS, WAKE_MAX_SECONDS = 3, 180
GIVE_UP_SECONDS = 240.     # An 'answered' or 'pet_in_view' wake that never fires is let go.
READY = {'when': 'quiet', 'seconds': WAKE_MIN_SECONDS}   # An idea of the plan: the director picks its moment.
# An unheard beat that yielded to a sound is tried again this soon (the lull still applies).
RETRY_SECONDS = 4.
# After a beat nobody heard (a silent glance, or one let go) the next may run this soon, not after
# a whole new lull. October 22 (1072c10a): each such beat restarted the five-second quiet clock, so
# a run of let-go beats cost about ten seconds of silence apiece (39 s and 52 s gaps).
SILENT_BEAT_SECONDS = 3.
# The next plan is written while this many beats are still to run, so it is ready when they are
# done. October 22: writing it only then left 8-13 s of silence after a goal's last beat. Same
# number of planner calls; one is wasted only if the goal ends some other way first.
PREPARE_AT_BEATS_LEFT = 2
# Floor between planner calls, whatever goes wrong; each goal costs a stronger-model call.
PLAN_MIN_INTERVAL_SECONDS = 8.
# An interrupted beat is retried at the next lull, then skipped; the goal continues.
MAX_STEP_ATTEMPTS = 2
# October 22 (owner: "jarring conversation switches that felt random"): beats planned minutes
# earlier kept returning to their subject after the person had moved on (runs 55db1330 and
# 193c8df6: five telescope remarks in five minutes, one after a talk about the dogs; a "new
# guest" beat 50 s after the guest turned out to be the owner's head turn). Once people have
# spoken this many times since the goal's last heard beat (or since its plan was ready, or since
# it last let a beat go), the goal is overtaken: its next spoken beat follows what they are
# talking about now, bridging to the goal where that is natural. The goal itself goes on:
# conversation steers a goal and never ends it (owner, October 1), and plans stay long so the
# planner, the costly call, is not called more often (owner, October 17).
OVERTAKEN_TURNS = 2
# December 23: ideas, not a script. Long scripts went stale minutes before they were used up.
MAX_STEPS = 6
# Once the talk has moved past a plan (overtaken), fresh ideas are written, at most this often.
REFRESH_SECONDS = 60.


# Why a finished goal ended, in words for the reply model (owner, November 28). Restarts and new sessions are
# left out: nothing he chose.
ENDED_WORDS = {
    'beats_used': 'you had done what you set out to do',
    'person_arrived': 'someone arrived and you turned to them',
    'revised': "it turned out not to work, so you dropped it",
    'participant_boundary': 'they asked you to drop it',
    'subject_left': 'the person it was about left',
    'replaced': 'you moved on to something new',
}
NEVER_GOT_ITS_MOMENT = 'it never got its moment, so you let it go'


def plan_schema():
    def obj(properties):
        return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}
    text = {'type': 'string', 'minLength': 1, 'maxLength': 600}
    refs = {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 8}
    return obj({'goal_kind': {'type': 'string', 'enum': list(GOAL_KINDS)},
        'subject': {'type': 'string', 'minLength': 1, 'maxLength': 200},
        'scope': {'type': 'string', 'enum': ['general', 'audience']}, 'narrative': text, 'objective': text,
        'evidence_ids': refs,
        'steps': {'type': 'array', 'minItems': 1, 'maxItems': MAX_STEPS, 'items': obj({
            'kind': {'type': 'string', 'enum': list(STEP_KINDS)},
            'instruction': {'type': 'string', 'minLength': 1, 'maxLength': 240}, 'evidence_ids': refs,
            'follows_previous': {'type': 'boolean'},
            # Owner, November 28: asked why he danced, he had no reason to give. Rex's own reason for the
            # beat, kept with what he did (session.Actions) and shown back in right_now.rex.recent_acts.
            'purpose': {'type': 'string', 'minLength': 1, 'maxLength': 200},
            # Owner, October 24: a beat that asks one of subject.curiosity.still_unknown names its topic
            # id, so a question he was heard asking is not asked again for a while (curiosity.py).
            'curious_about': {'type': ['string', 'null'], 'maxLength': 80}})}})


def wake_schema():
    return {'type': 'object', 'additionalProperties': False, 'required': ['when', 'seconds'], 'properties': {
        'when': {'type': 'string', 'enum': list(WAKE_KINDS)},
        'seconds': {'type': 'integer', 'minimum': WAKE_MIN_SECONDS, 'maximum': WAKE_MAX_SECONDS}}}


def valid_wake(wake):
    return (isinstance(wake, dict) and set(wake) == {'when', 'seconds'} and wake['when'] in WAKE_KINDS and
            type(wake['seconds']) is int and WAKE_MIN_SECONDS <= wake['seconds'] <= WAKE_MAX_SECONDS)


PLANNER_INSTRUCTIONS = """You are Rex's private planner. Decide what he is up to during this stretch of the visit and give him
three to five IDEAS toward it. Nothing you write is spoken. The moment decides when an idea is used and whether it is
used at all: he also answers people, teases, asks and reacts on his own. So each idea must stand by itself, work in any
order, survive the conversation moving on, and cost a silent person nothing.

WHAT HE IS UP TO
One thing he wants out of tonight, in his own terms: to find out how something ended, to win an argument, to be
impressed, to be admired, to get a look at something, to make this particular person laugh, to be trusted with a story.
A want gives him a reason to speak. A subject is only a topic. Start from the person: what they said tonight, what
they are in the middle of, what you know of them, what is odd or new here. The narrative says it the way he would tell
someone who asked "what are you up to?".
- catch_up: someone he knows, and an unfinished piece of their life. get_to_know: someone new; who are they, what is
  their story, how do they know the people here. entertain: play, an opinion worth fighting over, a small performance.
  investigate: something odd or new in sight that has a story. explore: a room he does not know.
- right_now.getting_to_know is someone new who is here: then get_to_know is what he is up to, about them. He is nosy
  and says so: two of the ideas are questions to them by name, each about one thing they said tonight or an ordinary
  part of a life (work, where they grew up, food, how they know the people here), and the others give them something
  to answer back to. Never plan to wait for them to open up, stay put, or leave their story alone; after a short answer,
  try a different subject or give them something of yourself. Only their own no, or a wish for quiet, ends it.
- With someone here, plain furniture, the usual view, pets passing through and the weather are never what he is up to.

IDEAS (steps)
- At least three of every four are spoken: contribute (say something), gesture (an expression that makes a short line),
  impression. The rest may be pose, look, inspect or drive, and a move needs a reason someone would enjoy seeing.
- Make them different from each other in KIND: something he wants to know about them, a claim to argue with, something
  he remembers, a want of his own, a dare, a small physical bit. At most two questions, never two about one thing.
- Each instruction is a short direction in under 25 words: the angle and what it is for, never the words, never a
  quoted line. Ground it in one particular detail; an idea that would suit any person on any evening is not worth
  having. Prefer an unexpected consequence or a comeback they earned over an update on unfinished business.
- For familiar company choose something they would enjoy playing with. A shared joke can pay off in a different
  situation. A volunteered story can open a bigger question. A short answer or complaint is a reason to change
  subjects. Count a project, its parts, logistics and progress as one subject. Leave routine details to them.
- purpose is his own first-person reason, one short sentence, as he would answer if asked why he did it.
- follows_previous: true only when the idea is meaningless unless the one before it was heard. Rarely.
- curious_about: the exact subject.curiosity.still_unknown topic id when the idea asks that question, otherwise null.

JUDGMENT
- Read the conversation and right_now first. Keep a live story or a shared game going. right_now.rex.mood colours
  what he wants. If they are busy, tired or quiet, choose ideas that need no answer: company, not a show.
- Leave alone what is finished, refused or worn out: a topic_avoid, his own slips, his_earlier_lines, recent_goals,
  right_now.familiar's worn_out words, spent_joke_shapes. Never mention an avoided topic, even to say it is avoided.
- lived_lately, for_a_lull, a due memory_opportunity and view.new_here or gone_from_here are good material when one
  fits. Trust the timing words: a date that has passed proves nothing happened. Never re-ask what was answered,
  marked followup or left unanswered.
- Use only what you were given. Opinions, dares and make-believe are his; facts about people, things seen and past
  events come from the evidence, cited by id. An image is context, never an inventory. Never guess what a thing is.
- Vulnerable moments, illness, grief and medical gear are not material. Then the ideas are kind, few and quiet.
- goal_trigger says why you were called. After person_arrived Rex has already said hello. For beats_running_out the
  talk may have moved past the last plan: follow the talk. After participant_boundary or revised, that premise is over.

LIMITS
- Only kinds in capabilities. pose uses the listed commands; already_at is not a movement. look moves his gaze
  silently. inspect is a close look then a comment. drive needs drive in capabilities: approach an offered target, seek
  a described thing when drive.vision_seek is true, or turn and move a little; on the charger he only turns in place.
  When subject.distance.far is true, let the first idea roll over to them (stop_at_m 1.2). Respect held_parts.
- impression: only when a listed voice (voices) fits something just said, at most one, never about health, family,
  religion, politics or money. Name the voice id and the subject.
- scope audience when it uses anyone's saved facts or private talk, or is about the person here; otherwise general. No
  private fact in a general plan.
For a repair, fix the rejected proposal using its validation error and the offered ids and capabilities.
Return only compose_agency_plan.
"""


def evidence_scope(item):
    # News about someone's saved interest reveals that interest: it belongs to their audience.
    if item['kind'] == 'observations' and item.get('data', {}).get('kind') == 'interest_news': return 'audience'
    if item['kind'] in {'observations', 'camera'}: return 'general'
    if item['kind'] == 'current_target' and item.get('data', {}).get('kind') == 'object': return 'general'
    if item['kind'] == 'visual_memory' and item.get('data', {}).get('audience') == 'general': return 'general'
    return 'audience'


def capabilities_for(context):
    result = ['contribute']
    for kind, key in (('inspect', 'inspection_enabled'), ('look', 'attention_enabled'),
                      ('gesture', 'gesture_enabled'), ('pose', 'robot_pose_enabled')):
        if context.get(key): result.append(kind)
    if context.get('drive', {}).get('available'): result.append('drive')
    if context.get('impression_enabled'): result.append('impression')   # The local voice cloner is running.
    return result


def recent_dialogue(messages):
    # Filter BEFORE bounding: camera receipts must not evict the human's feedback.
    rows = [{'role': m['role'], 'content': m['content']} for m in messages
            if m.get('role') in {'user', 'assistant'} and isinstance(m.get('content'), str)]
    return rows[-16:]


def audience_key(context):
    from .conversation_intent import audience
    return json.dumps(sorted({('person:' + identity if identity else 'track:' + track)
                              for track, identity, epoch in audience(context)}))


def evidence_catalog(context):
    """Only source identifiers actually offered, including camera/object references."""
    evidence = {}
    source = context.get('source_turn_id') or context.get('opportunity', {}).get('source_turn_id')
    if source:
        evidence[source] = {'kind': 'conversation', 'meaning': 'Recent trusted human turn; see conversation.'}
    for field, key in (('observations', 'cue_id'), ('visual_memory', 'id'), ('memory_opportunities', 'claim_id')):
        for row in context.get(field, ()):
            if row.get(key): evidence[row[key]] = {'kind': field, 'data': deepcopy(row)}
    memory = context.get('personal_memory') or {}
    for row in memory.get('interests_and_facts', ()):
        if row.get('id'):
            evidence[row['id']] = {'kind': 'personal_fact', 'data': {
                k: row.get(k) for k in ('predicate', 'value', 'kind', 'source_text', 'told', 'planned_time', 'followup') if k in row}}
    for row in memory.get('episodes', ()):
        if row.get('id'):
            evidence[row['id']] = {'kind': 'episode', 'data': {'summary': row.get('summary')}}
    for row in context.get('drive', {}).get('targets', ()):
        key = row.get('target_id')
        if key: evidence[key] = {'kind': 'current_target', 'data': deepcopy(row)}
    scene = context.get('scene_description') or {}
    if scene.get('request_id'): evidence[scene['request_id']] = {'kind': 'camera', 'data': deepcopy(scene)}
    for item in evidence.values():
        item['scope'] = evidence_scope(item)
    return evidence


class AgencyPlan:
    def __init__(self, store, trace, present):
        self.store, self.trace, self.present = store, trace, present
        self.record = None
        self.revision = 0
        self.loaded = False
        self.due_at = float('-inf')
        self.last_planned = float('-inf')
        self.plan_started = float('-inf')
        self.failures = 0
        self.planner_retry_at = float('-inf')
        # Why the current goal no longer runs; None while a goal is live.
        self.ending = 'startup'
        self.pending_subject = None  # Who arrived; the next goal is about them.
        self.speech_at = float('-inf')  # Latest trusted human speech, for talked-over beats.
        self.goals = deque(maxlen=6)  # Finished goals for variety; never executed again.
        self.waiting = None  # Why the current beat is not running yet, for the trace.
        self.spoken = deque(maxlen=16)  # When trusted human turns ended, to tell an overtaken goal.
        self.prepared = None  # The next plan, validated and waiting for this goal's last beat.
        self.prepared_for = None  # The goal the next plan was last written for (one attempt each).
        self.wondered_for = None  # The quiet stretch (its last human speech) that already got a "what if".

    @property
    def unanswered(self):
        """Rex's own heard lines since a human last spoke (kept by the present)."""
        return self.present.unanswered

    def engagement(self):
        """For the planner: how Rex's recent lines landed."""
        ignored = self.unanswered >= IGNORED_LINES
        return {'unanswered_lines': self.unanswered, 'ignored': ignored,
                'meaning': 'Spoken lines since a human last answered. ignored: they let two or more of his lines '
                           'go by. Offer what costs them nothing, or something he does for himself.'}

    def _emit(self, event, **fields):
        self.trace.emit(event, revision=self.revision, **fields)

    def _due_for_trace(self):
        # October 19: an arrival leaves due_at at -inf until a beat runs; the trace is strict
        # JSON, and a beat skipped before then stopped the conversation worker.
        return self.due_at if math.isfinite(self.due_at) else None

    def load(self):
        if self.loaded: return
        self.loaded = True
        rows = self.store.rows('SELECT version,body FROM agency_plan WHERE singleton=1')
        if not rows: return
        try:
            if rows[0]['version'] != FORMAT: raise ValueError('SupersededAgencyFormat')
            record = json.loads(rows[0]['body'])
            if (not isinstance(record, dict) or
                not all(k in record for k in ('id', 'audience', 'cursor', 'steps', 'outcomes', 'narrative',
                                              'objective', 'goal_kind', 'subject')) or
                not isinstance(record['audience'], str) or
                type(record['cursor']) is not int or record['cursor'] < 0 or
                not isinstance(record['steps'], list) or not isinstance(record['outcomes'], list) or
                not isinstance(record.get('previous_outcomes', []), list) or
                not isinstance(record.get('previous_goals', []), list)):
                raise ValueError('MalformedAgencyMemory')
            record['needs_revalidation'] = True
            self.record = record
            # Goals of an earlier run are context for variety only: never what he was "on before this"
            # (review, November 28: yesterday's goal was offered as the one he had just dropped).
            self.goals.extend({**g, 'earlier_run': True} for g in record.get('previous_goals', []) if isinstance(g, dict))
            self._retire('restart')
            self.ending = 'restart'  # Saved work informs the next goal; it never runs unrevalidated.
            self._emit('agency_restored', plan_id=record.get('id'))
        except (TypeError, ValueError):
            self.clear('invalid_saved_plan')

    def save(self):
        if self.store.connection is None: return  # A closed store cannot be mutated by late shutdown.
        with self.store.transaction() as db:
            if self.record is None:
                db.execute('DELETE FROM agency_plan')
            else:
                db.execute('INSERT OR REPLACE INTO agency_plan VALUES(1,?,?)', (FORMAT, json.dumps(self.record)))

    # Presence ------------------------------------------------------------
    def human_spoke(self, person_id, now):
        """Trusted human speech: presence for the picture, and a lively pace again."""
        self.speech_at = max(self.speech_at, now)
        self.spoken.append(now)
        if self.present.unanswered:
            # Someone answered: back to a lively pace (the lull still applies).
            self.due_at = min(self.due_at, now)
        self.present.heard(person_id, now)

    def overtaken(self):
        """People have talked on since this goal last spoke (or since it was planned)."""
        record = self.record
        if not record: return False
        since = max(record.get('basis_at', record.get('created_at', float('-inf'))),
                    record.get('beat_heard_at', float('-inf')), record.get('caught_up_at', float('-inf')))
        return sum(1 for at in self.spoken if at > since) >= OVERTAKEN_TURNS

    def subject_present(self, now):
        record = self.record
        if not record: return True
        # A beat of the moment may be for the person here though the plan is about the room, or the reverse.
        beat = record['steps'][record['cursor']] if record['cursor'] < len(record['steps']) else {}
        of = beat if beat.get('scope') else record
        return of.get('scope') != 'audience' or self.present.here(of.get('subject_person'), now)

    # Lifecycle -----------------------------------------------------------
    def ending_reason(self, now):
        self.load()
        if self.ending: return self.ending
        if not self.record: return 'no_goal'
        if self.record['cursor'] >= len(self.record['steps']):
            return self.record.get('standing_in_for') or 'beats_used'
        if not self.subject_present(now): return 'subject_left'
        return None

    def applicable(self, now):
        return self.ending_reason(now) is None

    def needs_plan(self, now):
        return not self.applicable(now)

    def wants_next_plan(self, now):
        """Time to write the plan that follows this goal's last beats, in the background."""
        record = self.record
        # At least two beats in, so the next plan is written from how this goal went, not before it began.
        return (self.applicable(now) and self.prepared is None and self.prepared_for != record['id']
                and record.get('origin') != 'director'
                and (record['cursor'] >= 2 and len(record['steps']) - record['cursor'] <= PREPARE_AT_BEATS_LEFT
                     or self.overtaken() and now - self.last_planned >= REFRESH_SECONDS)
                and now >= self.planner_retry_at and now - self.plan_started >= PLAN_MIN_INTERVAL_SECONDS)

    def adopt_prepared(self, now):
        """This goal's beats are done and its successor is ready: it starts now, with no planner wait."""
        self.load()
        prepared = self.prepared
        if prepared is None or not self.record or self.ending is not None or self.record['id'] != prepared['for_plan']:
            return False
        unused = self.record['steps'][self.record['cursor']:]
        if (any(s.get('inserted') for s in unused) or self.record.get('wake_override')
                or (unused and not self.overtaken())):
            return False   # Something of the moment, or ideas the talk has not left behind, still come first.
        self.prepared = None
        try:
            self._commit(prepared['value'], prepared['audience'], prepared['subject_person'], now, origin='planner')
        except ValueError as exc:  # Its person left meanwhile: plan afresh.
            self._emit('agency_prepared_plan_dropped', plan_id=prepared['for_plan'], reason=str(exc))
            return False
        return True

    @property
    def dirty(self):
        return self.ending is not None

    def due(self, now):
        return now >= self.due_at

    def _retire(self, reason):
        """Keep a finished goal as context for variety; private text stays with its person."""
        if not self.record or self.record.get('origin') in ('recovery', 'director'): return
        self.goals.append({'goal_kind': self.record.get('goal_kind'), 'subject': self.record.get('subject'),
            'narrative': self.record.get('narrative'),
            'objective': self.record.get('objective'), 'scope': self.record.get('scope'),
            'subject_person': self.record.get('subject_person'), 'ended': reason,
            'beats_done': sum(1 for o in self.record.get('outcomes', []) if o.get('status') == 'completed'),
            'beats': [{'kind': o['kind'], 'status': o['status'], 'heard_text': o['heard_text']}
                      for o in self.record.get('outcomes', [])][-6:]})

    def clear(self, reason):
        """Erase derived notes (stop, quiet, forgetting, corrections)."""
        self.load()
        self.record = None
        self.prepared = None
        self.goals.clear()
        self.pending_subject = None
        self.ending = reason
        self.revision += 1
        self.save()
        self._emit('agency_cleared', reason=reason)

    def replace(self, reason, subject=None):
        """A real ending: the next goal is planned fresh. The old one remains context."""
        self.load()
        self.prepared = None  # Written to follow this goal, which now ends another way.
        if self.ending is None:
            used = bool(self.record) and self.record['cursor'] >= len(self.record['steps'])
            self._retire('beats_used' if used else reason)
        self.ending = reason
        if subject is not None: self.pending_subject = dict(subject)
        if reason == 'person_arrived':
            self.present.unanswered = 0  # New company gets a lively Rex.
            self.due_at = float('-inf')
        self.revision += 1
        self._emit('agency_goal_ending', reason=reason, subject=subject)

    def changed(self, reason):
        self.replace(reason)

    def new_session(self):
        self.load()
        self.due_at = float('-inf')
        if self.record and self.ending is None: self.replace('new_session')

    def context(self, now):
        """The current goal for private planning; withheld once its person has left."""
        self.load()
        if not self.record or not self.subject_present(now): return None
        record = deepcopy(self.record)
        record.pop('previous_goals', None)  # Offered separately as recent_goals.
        return record

    def summary(self, now, audience_person=None, recognized=()):
        """What the reply model sees on a human turn: the goal, never a script.

        A goal about one person is shown only on that person's own turns. Review October 3:
        it was shown on anyone's turn, so a visitor's reply could draw on the owner's facts.
        audience_person is who this reply may use private memory for; recognized are the
        people identified by face or voice on this turn."""
        if not self.applicable(now): return None
        record = self.record
        if record.get('origin') == 'director': return None   # Something of the moment, not a thing he is up to.
        if record['scope'] == 'audience':
            subject = record.get('subject_person')
            if subject and audience_person != subject: return None
            if not subject and (audience_person or any(recognized)): return None
        # No next beat: shown one, the reply model carried it out instead of answering
        # (October 3: "how you doing over there?" was answered by inspecting a clock).
        # The objective of a goal about a thing reads like a script too ("approach the clock,
        # inspect it closely"); only a goal about this person carries its objective.
        # Owner, November 28 (OWN_THREAD_PROPOSAL.md, step 2): what he is up to, in his own words, and what he
        # dropped before it and why, so "what are you up to?" and "why did you stop asking about X?" have an
        # answer. Never the next beat's direction (October 3: shown one, he performed it instead of answering).
        from .present import ago
        summary = {'goal_kind': record['goal_kind'], 'subject': record['subject'],
                   **({'objective': record['objective']} if record['scope'] == 'audience' else {}),
                   'scope': record['scope'],
                   # An improvised stand-in beat's narrative is a placeholder, not something he chose.
                   **({'in_your_words': record['narrative']} if record.get('origin') != 'recovery' else {}),
                   'since': ago(now - record.get('created_at', now)),
                   'beats_left': len(record['steps']) - record['cursor'],
                   'meaning': GUIDE['agency_plan']}
        before = self._before_this(audience_person)
        if before:
            summary['before_this'] = before
        return summary

    def _before_this(self, audience_person):
        """The goal he finished or dropped last and why, in words; one about a person only on that person's turns."""
        for goal in reversed(self.goals):
            why = ENDED_WORDS.get(goal.get('ended'))
            if why is None or goal.get('earlier_run'):
                return None   # A restart, a new session or an earlier run: nothing he was on just before this.
            if goal.get('ended') == 'beats_used' and not goal.get('beats_done'):
                # Review, November 28: every beat skipped or talked over still read "you had done what you set
                # out to do" (100 of 554 planned beats completed in nine days of runs).
                why = NEVER_GOT_ITS_MOMENT
            person = goal.get('subject_person')
            if goal.get('scope') == 'audience' and (not person or person != audience_person):
                return None
            # Run 7813a081 (November 28): the subject of a goal about a person is their name, so this read
            # "Bret Benziger: you had done what you set out to do". What he was up to is in the goal's own words.
            return {'subject': goal.get('subject'), **({'in_your_words': goal['narrative']} if goal.get('narrative') else {}),
                    'why_it_ended': why}
        return None

    def goal_history(self, now):
        """Recent finished goals; private ones only while their person is present."""
        rows = []
        for goal in self.goals:
            person = goal.get('subject_person')
            if goal.get('scope') == 'audience' and person and not self.present.here(person, now):
                rows.append({'goal_kind': goal['goal_kind'], 'scope': 'audience', 'ended': goal['ended'],
                             'note': 'About a person who is not here now; details withheld.'})
            else:
                rows.append(deepcopy(goal))
        return rows

    def install(self, value, audience, evidence, capabilities, revision, now, *, origin='planner', subject_person=None,
                prepare=False):
        if revision != self.revision: raise ValueError('StaleAgencyPlan')
        if not isinstance(value, dict) or set(value) != {'goal_kind', 'subject', 'scope', 'narrative', 'objective',
                                                          'evidence_ids', 'steps'}:
            raise ValueError('MalformedAgencyPlan')
        if value['scope'] not in {'general', 'audience'}: raise ValueError('InvalidAgencyScope')
        if value['goal_kind'] not in GOAL_KINDS: raise ValueError('InvalidAgencyGoal')
        if not isinstance(value['subject'], str) or not 0 < len(value['subject']) <= 200: raise ValueError('InvalidAgencyText')
        for key in ('narrative', 'objective'):
            if not isinstance(value[key], str) or not 0 < len(value[key]) <= 600: raise ValueError('InvalidAgencyText')
        steps = value['steps']
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS: raise ValueError('InvalidAgencySteps')
        for row in [value, *steps]:
            if not isinstance(row, dict): raise ValueError('MalformedAgencyStep')
            refs = row.get('evidence_ids')
            if not isinstance(refs, list) or len(refs) > 8 or any(not isinstance(x, str) or x not in evidence for x in refs):
                raise ValueError('AgencyEvidenceNotOffered')
        for step in steps:
            if isinstance(step, dict): step.setdefault('wake', dict(READY))
            if not {'kind', 'instruction', 'evidence_ids', 'wake'} <= set(step) <= {
                    'kind', 'instruction', 'evidence_ids', 'wake', 'follows_previous', 'curious_about', 'purpose'} or step['kind'] not in capabilities:
                raise ValueError('AgencyCapabilityUnavailable')
            purpose = step.get('purpose')   # Optional for older callers; the planner schema requires it.
            if purpose is not None and (not isinstance(purpose, str) or not 0 < len(purpose.strip()) <= 200):
                raise ValueError('InvalidAgencyPurpose')
            if type(step.get('follows_previous', False)) is not bool:
                raise ValueError('InvalidAgencyStepLink')
            topic = step.get('curious_about')
            if topic is not None and (not isinstance(topic, str) or not 0 < len(topic) <= 80):
                raise ValueError('InvalidAgencyCuriosity')
            if not isinstance(step['instruction'], str) or not 0 < len(step['instruction']) <= 600:
                raise ValueError('InvalidAgencyStepText')
            if not valid_wake(step['wake']):
                raise ValueError('InvalidAgencyWake')
        value = deepcopy(value)
        scoped_refs = sorted({x for row in [value, *steps] for x in row['evidence_ids']
                              if evidence_scope(evidence[x]) != 'general'})
        if value['scope'] == 'general' and scoped_refs:
            value['scope'] = 'audience'
            self._emit('agency_scope_narrowed', evidence_ids=scoped_refs, audience=audience)
        self.load()
        if (prepare or (self.record or {}).get('origin') == 'director') and self.applicable(now):
            # Written ahead: it waits for the current goal's last beat (adopt_prepared).
            self.prepared = {'value': value, 'audience': audience, 'subject_person': subject_person,
                             'for_plan': self.record['id']}
            self._emit('agency_plan_prepared', for_plan=self.record['id'], goal_kind=value['goal_kind'],
                       subject=value['subject'], steps=len(steps))
            return
        self._commit(value, audience, subject_person, now, origin=origin)

    def _commit(self, value, audience, subject_person, now, *, origin):
        if origin == 'planner' and value['scope'] == 'audience' and not self.present.here(subject_person, now):
            # A goal for someone who is not here could never run; replanning it every
            # tick would only spend planner calls.
            raise ValueError('AgencyAudienceNotPresent')
        steps = value['steps']
        self.prepared = None
        if self.ending is None and self.record:
            self._retire('beats_used' if self.record['cursor'] >= len(self.record['steps']) else 'replaced')
        previous = self.record or {}
        self.record = {**value, 'id': uuid4().hex, 'format': FORMAT,
                       'audience': 'general' if value['scope'] == 'general' else audience,
                       'subject_person': subject_person if value['scope'] == 'audience' else None,
                       'cursor': 0, 'attempts': 0, 'outcomes': [],
                       'previous_outcomes': (previous.get('previous_outcomes', []) + previous.get('outcomes', []))[-8:],
                       'previous_goals': list(self.goals), 'needs_revalidation': False, 'origin': origin,
                       'created_at': now, 'beat_since': now,
                       # Counted from when the plan is ready. October 22 (1072c10a): counted from when
                       # planning began, two lines said while it was written made the telescope plan stale
                       # before its first beat, and 7 of its 11 spoken beats were let go in silence.
                       'basis_at': now}
        self.ending = None
        self.pending_subject = None
        self.revision += 1
        if origin == 'planner':
            self.failures = 0
            self.planner_retry_at = float('-inf')
        self.last_planned = now
        self.save()
        self._emit('agency_plan_saved', plan_id=self.record['id'], goal_kind=value['goal_kind'],
                   subject=value['subject'], narrative=value['narrative'], objective=value['objective'],
                   steps=steps, scope=value['scope'], origin=origin, subject_person=self.record['subject_person'])

    def install_recovery_step(self, audience, revision, now, capabilities, subject_person=None):
        """Without a usable plan Rex still does something people notice: one spoken beat."""
        instruction = ('Nothing is planned right now. Do one small, fun thing in character that fits the moment: '
            'follow up on something the humans actually said, tease a real shared moment, or ask one specific, '
            'personable question about something you can actually see, above all anything out of the ordinary '
            'about the people. Never just announce what is visible, repeat rejected material or promise actions. '
            'Do not return to the subject of your own last two lines: find something else. '
            'With nobody to talk to, keep it short and self-contained.')
        # Private only when its audience is actually here; after Rex drives off and loses sight
        # of everyone (hosted probe, October 2) the improvised beat stays general.
        private = audience != '[]' and self.present.here(subject_person, now)
        self.install({'goal_kind': 'entertain', 'subject': 'the current moment',
            'scope': 'audience' if private else 'general',
            'narrative': 'I can keep things lively without forcing an abandoned idea.',
            'objective': 'Do one natural, fun thing that fits the moment.', 'evidence_ids': [],
            'steps': [{'kind': 'contribute', 'instruction': instruction, 'evidence_ids': [],
                       'wake': {'when': 'quiet', 'seconds': 8}}]},
            audience, {}, capabilities, revision, now, origin='recovery', subject_person=subject_person)

    def step(self, now):
        if not self.applicable(now): return None
        record = self.record
        # A missing fixture can wait through one interruption. The room owner
        # checks it is still timely and unmentioned before the retry is offered.
        current = record['steps'][record['cursor']]
        missing = current.get('missing_thing') or current.get('director')
        if not missing and record.get('attempts') and self.speech_at > record.get('interrupted_at', float('inf')):
            # October 13: the camping question, cut off by a request for an impression, came back
            # after the impressions, and its follow-up after that. A beat a person talked over is
            # retried only when no real turn came in between (a noise, a cough).
            self._skip_current('overtaken_by_conversation', now)
            if not self.applicable(now): return None
        overtaken = not record['steps'][record['cursor']].get('inserted') and self.overtaken()
        return {'plan_id': record['id'], 'revision': self.revision, 'index': record['cursor'],
                'scope': record['scope'], 'subject_person': record.get('subject_person'), 'origin': record.get('origin', 'planner'),
                'goal_kind': record['goal_kind'], 'subject': record['subject'],
                'narrative': record['narrative'], 'objective': record['objective'],
                'beats_left': len(record['steps']) - record['cursor'], 'attempt': record.get('attempts', 0) + 1,
                'unanswered_lines': self.unanswered,
                # October 13: beats planned before the latest exchange were recited regardless.
                'people_spoke_since_planned': not record['steps'][record['cursor']].get('inserted')
                    and self.speech_at > record.get('created_at', float('-inf')),
                'overtaken': overtaken,
                **deepcopy(record['steps'][record['cursor']]),
                'wake': deepcopy(record.get('wake_override') or record['steps'][record['cursor']]['wake']),
                'deferred': bool(record.get('wake_override'))}

    def _next_beat(self, now):
        """The next beat's wake-up is measured from now."""
        self.record['beat_since'] = now
        self.record.pop('wake_override', None)

    def _wake(self, now, quiet_seconds):
        """('ready'|'waiting'|'passed', why) for the current beat's wake-up."""
        record = self.record
        step = record['steps'][record['cursor']]
        wake = record.get('wake_override') or step['wake']
        since = record.get('beat_since', record.get('created_at', now))
        human = self.present.last_human['at'] if self.present.last_human else float('-inf')
        answered = human > since
        when, seconds = wake['when'], wake['seconds']
        if when == 'quiet':
            return ('ready', None) if quiet_seconds >= seconds else ('waiting', 'quiet')
        if when == 'answered':
            if answered:
                return ('ready', None) if quiet_seconds >= min(seconds, 5) else ('waiting', 'answer_settling')
            return ('passed', None) if now - since > GIVE_UP_SECONDS else ('waiting', 'answer')
        if when == 'unanswered':
            # Counted from his last heard line, not a silent glance between (October 22, 0421a222: a
            # look beat restarted the wait and left 35 s of silence twice).
            start = since
            if self.present.last_rex:
                start = min(since, max(self.present.last_rex['at'], record.get('created_at', since)))
            if human > start: return ('passed', None)
            return ('ready', None) if now - start >= seconds else ('waiting', 'no_answer_yet')
        seen = self.present.pets.seen_ago(now)
        from .present import PET_GAP_SECONDS
        if seen is not None and seen <= PET_GAP_SECONDS and self.present.pets.last_seen >= since:
            return ('ready', None)
        return ('passed', None) if now - since > GIVE_UP_SECONDS else ('waiting', 'pet')

    def pressing(self, now, quiet_seconds, floor):
        """A beat of the moment, or one held for a better one: True to run it now, False to give it a second
        more, None when there is none and the director decides. A held beat whose moment has not come is no
        reason to do nothing. One whose moment passed is let go before any model call is spent on it."""
        while self.applicable(now):
            step = self.record['steps'][self.record['cursor']]
            held = self.record.get('wake_override')
            if not step.get('inserted') and not held:
                break
            verdict, why = self._wake(now, quiet_seconds)
            if verdict == 'passed':
                self._skip_current('moment_passed', now)
                continue
            why = 'retry_wait' if not self.due(now) else 'lull' if quiet_seconds < floor else why
            if why != self.waiting:
                self.waiting = why
                if why: self._emit('agency_beat_waiting', plan_id=self.record['id'], step=self.record['cursor'], reason=why)
            return True if why is None else None if held and why not in ('retry_wait', 'lull') else False
        self.waiting = None
        return None

    def idea_waiting(self, now):
        """The plan has an idea he could act on now."""
        return (self.applicable(now) and self.record.get('origin') != 'director' and not self.record.get('wake_override')
                and not self.record['steps'][self.record['cursor']].get('inserted'))

    def insert_beat(self, instruction, now, **marks):
        """One spoken beat that comes next, ahead of the plan's own; the goal carries on after it.
        For an event of his own body (October 22: the visor closing over his eyes, marked
        requires_visor_shut), a long quiet stretch (October 23, marked wonder) or what the director
        chose (December 23). Without a plan, one still being written included, it stands on its own."""
        self.load()
        beat = {'kind': 'contribute', 'instruction': instruction, 'evidence_ids': [], 'wake': dict(READY),
                'follows_previous': False, 'inserted': True, **marks}
        if self.applicable(now):
            held = self.record.pop('wake_override', None)
            if held: self.record['steps'][self.record['cursor']]['wake'] = held   # It keeps its moment, behind this one.
            self.record['steps'].insert(self.record['cursor'], beat)
        else:
            reason = self.ending_reason(now)
            if self.ending is None: self._retire(reason)
            self.record = {'id': uuid4().hex, 'format': FORMAT, 'origin': 'director', 'standing_in_for': reason,
                           'goal_kind': 'entertain', 'subject': 'the current moment', 'scope': 'general', 'narrative': '',
                           'objective': 'Do what fits this moment.', 'evidence_ids': [], 'audience': 'general',
                           'subject_person': None, 'steps': [beat], 'cursor': 0, 'outcomes': [], 'created_at': now,
                           'basis_at': now, 'previous_goals': list(self.goals), 'needs_revalidation': False}
            self.ending = None
        record = self.record
        record['attempts'] = 0
        record.pop('interrupted_at', None)
        self._next_beat(now)
        self.due_at = min(self.due_at, now)
        self.save()
        self._emit('agency_beat_inserted', plan_id=record['id'], step=record['cursor'])
        return True

    def long_quiet(self, now):
        """Owner, October 23: the room has been quiet 45 s, nobody talking, Rex included. One
        "Do you ever think..." question comes next, once per quiet stretch: the next only after
        someone has spoken (a stretch is known by the last human speech that began it)."""
        from .hypotheticals import INSTRUCTION
        self.load()
        if self.wondered_for == self.speech_at or not self.applicable(now): return False
        self.wondered_for = self.speech_at
        inserted = self.insert_beat(INSTRUCTION, now, wonder=True)
        if inserted: self._emit('hypothetical_due', plan_id=self.record['id'], step=self.record['cursor'])
        return inserted

    def let_go(self, reason, now):
        """The current beat's moment is gone (its precondition no longer holds)."""
        if self.applicable(now): self._skip_current(reason, now)

    def defer(self, step, wake, now):
        """The performer chose a better moment for this beat (once per beat)."""
        record = self.record
        if not step or not record or step['plan_id'] != record['id'] or step['index'] != record['cursor']:
            raise ValueError('StaleAgencyStep')
        if record.get('wake_override'): raise ValueError('BeatAlreadyDeferred')
        wake = {'when': wake.get('when'), 'seconds': wake.get('seconds')}
        if not valid_wake(wake) or wake['when'] not in WAKE_KINDS: raise ValueError('InvalidAgencyWake')
        record['wake_override'] = wake
        record['beat_since'] = now
        self.save()
        self._emit('agency_beat_deferred', plan_id=record['id'], step=record['cursor'], wake=wake)

    def _drop_orphans(self):
        """Skip the follow-ups of a beat that never landed (October 13: the camping question was
        cut off twice, then "a proper forest trip is a strong argument..." ran out of nowhere)."""
        record, orphans = self.record, []
        if record['cursor'] and record['steps'][record['cursor'] - 1].get('inserted'):
            # An inserted beat has no follow-ups: those after it follow the plan's own beat before it
            # (October 24, b5ef657c: a let-go "what if" took the planned head tilt with it).
            return orphans
        while record['cursor'] < len(record['steps']) and record['steps'][record['cursor']].get('follows_previous'):
            orphans.append({'step': record['cursor'], 'kind': record['steps'][record['cursor']]['kind'],
                            'status': 'skipped', 'revision_reason': 'previous_beat_did_not_land',
                            'delivery_status': 'not_attempted', 'heard_text': '', 'executor': {}, 'gestures': []})
            record['cursor'] += 1
        record['outcomes'].extend(orphans)
        return orphans

    def _skip_current(self, reason, now):
        record = self.record
        row = {'step': record['cursor'], 'kind': record['steps'][record['cursor']]['kind'], 'status': 'skipped',
               'revision_reason': reason, 'delivery_status': 'not_attempted', 'heard_text': '', 'executor': {},
               'gestures': []}
        record['outcomes'].append(row)
        record['cursor'] += 1
        record['attempts'] = 0
        record.pop('interrupted_at', None)
        self._next_beat(now)
        rows = [row, *self._drop_orphans()]
        self.save()
        for item in rows:
            self._emit('agency_step_finished', plan_id=record['id'], **item, due_at=self._due_for_trace(),
                       unanswered=self.unanswered)
        if record['cursor'] >= len(record['steps']):
            self._emit('agency_goal_beats_used', plan_id=record['id'], goal_kind=record['goal_kind'])

    def failed(self, reason, now):
        self.failures = min(4, self.failures + 1)
        self.planner_retry_at = now + min(60, 5 * 2 ** self.failures)
        self._emit('agency_plan_failed', reason=reason, planner_retry_at=self.planner_retry_at)

    def finish(self, step, delivery, action, now, revision_reason=None):
        if not step or not self.record or step['plan_id'] != self.record['id'] or step['index'] != self.record['cursor']:
            return
        heard = bool(delivery.completed_text) and delivery.medium == 'audio' and delivery.status == 'completed'
        gestures = delivery.gestures or []
        executor = ((action or {}).get('motion') or (action or {}).get('executor') or {})
        successful = delivery.status in {'completed', 'suppressed'} and not delivery.error and not revision_reason
        kind = step['kind']
        action_kind = (action or {}).get('kind')
        achieved = successful and {
            'contribute': heard,
            'gesture': heard and any((g.get('medium'), g.get('status')) in {
                ('controller', 'pulses_reached'), ('simulation', 'simulated')} for g in gestures),
            'inspect': (action_kind == 'inspect_view' and executor.get('status') in {'observed', 'simulated'}
                        and executor.get('stage') == 'complete' and executor.get('images_acquired') is True),
            'drive': action_kind == 'drive_base' and executor.get('status') == 'completed',
            'pose': (action_kind in {'set_robot_pose', 'set_robot_joints'} and
                     executor.get('status') == 'pulses_reached' and bool(executor.get('changed_channels'))),
            'look': action_kind == 'shift_attention' and executor.get('outcome') in {'simulated', 'pulses_reached'},
            # Only the cloned voice actually heard counts, not his own setup line.
            'impression': heard and action_kind == 'impersonate' and executor.get('status') == 'performed',
        }[kind]
        if successful and kind == 'pose' and executor.get('status') == 'pulses_reached' and not achieved:
            revision_reason = 'PoseAlreadyReached'
        # A human speaking over an unheard beat is the plan working: answer them, retry later.
        yielded = (delivery.status == 'interrupted' and not revision_reason and not delivery.completed_text
                   and not executor)
        record = self.record
        if achieved:
            status = 'completed'
        elif yielded and record.get('attempts', 0) + 1 < MAX_STEP_ATTEMPTS:
            status = 'interrupted'
        else:
            status = 'skipped'  # Failed, refused or repeatedly interrupted: the goal goes on.
        row = {'step': step['index'], 'kind': kind, 'status': status,
               'revision_reason': revision_reason or delivery.error, 'delivery_status': delivery.status,
               'heard_text': ' '.join(delivery.completed_text), 'executor': deepcopy(executor),
               'gestures': deepcopy(gestures)}
        record['outcomes'].append(row)
        if status == 'interrupted':
            record['attempts'] = record.get('attempts', 0) + 1
        else:
            record['cursor'] += 1
            record['attempts'] = 0
            self._next_beat(now)
        if status == 'interrupted':
            record['interrupted_at'] = now
        orphans = self._drop_orphans() if status == 'skipped' else []
        if heard:
            self.present.beat_heard()
            record['beat_heard_at'] = now
        elif step.get('overtaken') and status == 'skipped':
            # A beat of a goal the talk overtook was let go: the goal has caught up with the talk.
            # October 22 (1072c10a): the count never reset, so every later beat was stale too and
            # was let go in turn, about ten seconds of silence each.
            record['caught_up_at'] = now
        # Live October 3: a noise cancelled an unheard beat and its full breathing room was then
        # waited before the retry. Otherwise the next beat's own wake-up decides when it runs.
        self.due_at = now + (RETRY_SECONDS if status == 'interrupted' else 0. if heard else SILENT_BEAT_SECONDS)
        self.save()
        self._emit('agency_step_finished', plan_id=record['id'], **row, due_at=self._due_for_trace(),
                   unanswered=self.unanswered)
        for orphan in orphans:
            self._emit('agency_step_finished', plan_id=record['id'], **orphan, due_at=self._due_for_trace(),
                       unanswered=self.unanswered)
        if record['cursor'] >= len(record['steps']):
            self._emit('agency_goal_beats_used', plan_id=record['id'], goal_kind=record['goal_kind'])
