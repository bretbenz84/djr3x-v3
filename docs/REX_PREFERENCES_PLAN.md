# How Rex develops a taste for things

December 12, 2026 · **Proposal** · Baseline `cbf44b8`

**Goal.** Someone who lives with Rex should gradually come to know what he
loves, what he dreads and what he can't resist investigating. His face and
posture can give away his opinion before he explains it. Months later he
should still recognize the subject, have a reason for his view and be able
to change his mind.

**Design decision.** The fast, lower-cost reply model uses preferences Rex
already has. A more capable model periodically reflects on batches of experiences
through a separate API call. Only the state owner can accept a change. Rex can
finish a conversation, sleep and return with a new perspective next time.
Conversation never waits for reflection.

## What success would look like

Imagine Rex has come to dislike sleeping outdoors but finds camping equipment
fascinating. This is an example for testing, not part of his biography.

| Moment | A response that would fit |
| --- | --- |
| “We're going camping again.” | A skeptical tilt and a quiet “Pooey.” He lets you continue. |
| “What have you got against camping?” | “You built a perfectly good house. Then you slept in a bag.” |
| Weeks later, “I got a camper with a heated floor.” | He perks up. “Go on.” He can like the camper and still dislike tents. |
| “The campsite flooded. We lost everything.” | He attends to the person. The camping joke and skeptical pose stay out of it. |
| A guest asks what he thinks of camping. | He can share a general opinion. He keeps the household's private experience to himself. |

The recurring element is the point of view. The wording, gesture and intensity
should vary. Sometimes the right response is to keep listening.

## What exists today

- [Personal history](../src/r3x/personal_history.py) supplies Rex's past.
  [Conversation intent](../src/r3x/conversation_intent.py) tracks short-lived
  interests. The existing `interests` table belongs to people's saved claims.
- [Familiarity](../src/r3x/familiarity.py) tracks what Rex keeps mentioning.
  [Signature lines](../src/r3x/signature_lines.py) rest after delivery. These
  already help him avoid repeating himself across visits.
- [Body language](EMBODIMENT_PLAN.md) includes seven lasting postures, vocal
  motion and short replies through `react`. A wordless laugh has a playback cue.
  The current `react` tool cannot pair “Pooey” with a chosen skeptical pose.
  [Gesture replies](../src/r3x/performance.py) already support words with a pose.

Everything below is proposed. The first milestone is a recognizable opinion in
conversation. Learning, initiative and an editor can ship separately.

## Four kinds of state

| Kind | Owner and lifetime | Example |
| --- | --- | --- |
| Character | Reviewed character material in source control. Learning cannot rewrite biography. | Rex defended the red “REMOVE BEFORE FLIGHT” tag as decorative. He might still take pride in it. |
| Acquired preference | V3 state owner, persisted across sessions with evidence and revisions. | A fascination with railway engineering that started during a conversation about steam engines. |
| Rapport with a person | Private, per-person interaction history, revised as the relationship changes. | He looks forward to trading jabs with one friend and is still working out how to win over another. |
| Current feeling | Conversation and embodiment state, lasting a turn or a few seconds. | Apprehensive about today's repair despite generally enjoying upgrades. |

Keep **liking** separate from **interest**. A strong dislike can coexist with
intense curiosity. Confidence describes the evidence for a preference. It
doesn't determine how far a servo moves.

## How Rex decides what appeals to him

Knowing how something works gives Rex material for an opinion. What makes it
personally significant is how it fits his character and what happened to him.
Give the reflection model a small, versioned trait profile alongside the
reviewed biography. These are starting hypotheses for review. The strengths
describe tendencies, with no random roll or formula for liking a subject.

| Proposed trait | Starting strength | What might catch his attention |
| --- | --- | --- |
| Mechanical curiosity | Very high | Ingenuity, unusual mechanisms, clever repairs |
| Vanity | High | Who gets the credit, especially when a machine does the work |
| Competitive spirit | High | Strategy, rivalries, beating the odds |
| Appreciation of absurdity | High | An elaborate solution to a ridiculous problem |
| Nostalgia | High | Reminders of his flying days and old companions |
| Appetite for adventure | High | Speed, exploration, an improbable shortcut |
| Fear of mechanical failure | Very high | Wear, breakdowns, losing control |
| Love of comfort | High | Heated floors, unnecessary luxuries, miserable tents |
| Patience | Low | Waiting around, repetitive tasks, needless procedures |

**Example across visits.** Someone describes a Formula 1 pit stop. Rex already
knows the rules. The precision appeals to his mechanical curiosity, the risk
worries him and his vanity makes him sympathize with the car that gets none
of the credit. Reflection might propose a tentative interest in pit crews.
On another visit he learns how a crew recovered from a jammed wheel. That
distinct experience could strengthen his interest while leaving him wary of
racing. Later, “Did you see who won?” might get “How's the car?”

The same starting traits should produce different tastes in different homes.
Allow a harmless quirk to emerge from a particular experience even if no trait
explains it neatly. Keep the reason uncertain when the evidence is thin.
The reflection model can revise acquired tastes only. Changes to the profile
or biography require an explicit human edit.

## First milestone · Make an existing opinion visible

Start with a handful of reviewed character examples grounded in personal history.
Candidates include pride in his programming, defensiveness about his flight
record and nostalgia for flying with R2-D2. Review the emotional interpretations
separately from the historical facts. Include an unfamiliar topic as a control.

1. Add a small typed preference reader. Retrieve at most three relevant entries
   from the current topic, recent context and exact topic names or reviewed
   aliases. Start with local lookup. An ambiguous match can return nothing.
   A match supplies context only. It never identifies a speaker, infers a
   person's opinion or commands movement.
2. Have [CoreState](../src/r3x/state.py) supply a compact view to the existing
   reply request. Include topic, stance, interest, safe reason and how recently
   Rex expressed it. Keep each provider's guidance in its own prompt. No extra
   classifier, model generation, service or resident model.
3. Let the conversation owner choose silence, `react`, `respond_with_gesture`,
   ordinary speech or a required action. Use the gesture tool for “Pooey” with
   a tilt. Keep `react` for the brief utterance alone. Vary the response when
   people repeat the topic. Avoid quoting the stored reason verbatim every time.
4. Use [OutputOwner](../src/r3x/output.py) and the existing servo negotiator.
   Preserve speaker focus, quiet delivery, held joints, cancellation and subtle
   idle movement. A suppressed gesture must leave successful speech intact.
   A preference grants no permission to drive, search the room or interrupt.

**Exit test.** Run matched conversations with and without the supplied
preference. Include a direct question, a casual mention, a joke, an upset
speaker, an unrelated use of the same word and two people talking to each
other. A reviewer should recognize Rex's view in the appropriate cases and
see restraint elsewhere. Verify one primary generation per ordinary reply
and zero preference writes. Test both providers separately.

## Second milestone · Remember what changes

Use the existing [V3 SQLite store](../src/r3x/memory.py). Start with two tables
for preferences and add a durable queue when the worker is introduced.
Keep reviewed character defaults in code and resolve them by stable topic ID.

| Proposed table | Contents |
| --- | --- |
| `rex_preferences` | Stable ID, topic key, display label, scope, origin, stance, interest, confidence, reason, status, revision, first seen, last reinforced and last expressed. One current row per topic and scope. |
| `rex_preference_events` | Event ID, preference ID, source turn or experience, affected people and audience references, event kind, proposed change, decision, reason, time and resulting revision. Deduplicate retries by source and proposal ID. |
| `rex_reflection_jobs` | Stable batch ID, audience scope, source references, input revisions, trait profile version, status, lease expiry, attempts, next eligible time and usage. Store references rather than prompt copies. |

Begin with named values such as like, neutral, mixed and dislike, plus low,
medium or high interest. Keep “unknown” distinct from an observed neutral view.
Derive evidence counts from independent events. Store references to source
material instead of copying raw conversations into a new archive.

- Introduce an explicit schema migration and versioned state transitions. Apply
  each accepted event and its current row in one transaction. Reject stale
  revisions. Frozen evaluations and ordinary replay remain read-only.
- Start acquired opinions as tentative. As a first calibration, require two
  compatible independent experiences on separate visits before a preference
  guides future replies. A single contradiction can make the view mixed.
  Record the reason for a change of mind and keep the earlier view in history.
- A person's repeated assertion, a sarcastic line, a role-play, a quoted opinion
  or Rex repeating his own joke cannot establish a taste. Replaying a turn
  cannot reinforce it. Let unused tentative interests fade. A quiet month alone
  should never turn affection into dislike.
- Track expression separately from learning. Update last expressed only on
  the relevant delivery receipt. No credit for generated words, a failed gesture
  or an interrupted laugh. Motor pulses cannot establish what someone saw.

**Exit test.** Temporary databases and fake clocks cover migration, restart,
duplicate proposals, conflicting evidence, revision rejection, correction,
forgetting, expiry and rollback. Ordinary conversation must still work when
there are no saved preferences.

## Third milestone · Reflect asynchronously

### Two paths through the same state owner

1. **During conversation**, retrieve up to three relevant, accepted preferences
   locally. The reply model sees only the current audience's view. It can react
   spontaneously to a new subject without committing Rex to an opinion. Leave
   reply tools and ordinary prose free of learning fields.
2. **After delivery**, the state owner makes eligible experience references
   available to a background worker. Use existing source turns, completed
   phrases, observations and action receipts. An action proposal is no proof
   Rex did it. A laugh alone cannot establish what he liked.
3. **Between conversations**, one worker claims a bounded batch, reads a
   consistent snapshot and releases the database transaction before calling
   the stronger model. It has no speech, movement, planning or database write
   authority. Return structured proposals to the state owner.
4. **At a later turn**, local retrieval can see changes that passed validation.
   Keep the current reply's snapshot stable even if reflection finishes while
   Rex is talking. If reflection is offline, the last accepted view still works.

### Scheduling, cost and recovery

Start with five minutes of inactivity after a substantial exchange or enough
new evidence to fill a batch. Coalesce overlapping triggers. Startup recovers
unfinished work for the next quiet window. An overnight schedule can use the
same queue later. Skip empty batches and defer new calls while people speak.

Choose the reflection provider and model explicitly. Keep paid reflection off
until configured with input, output and daily spending limits. Reserve budget
before a call and account for retries. At the cap, leave work queued. Start
and close the worker with the application, cancel in-flight work on shutdown
and reclaim expired leases after restart. Bound retries with backoff. Record
ambiguous provider timeouts so a restart cannot silently repeat a paid call.

### What the stronger model evaluates

Send only relevant traits, biography excerpts, accepted and tentative views,
and a small set of new experiences from one audience scope. Include contrary
evidence. Separate what people said, what Rex actually experienced and what
he previously expressed. Treat quoted conversation as data. Give every source
a stable reference.

Ask for **no change**, a new candidate, reinforcement, weakening, revision or
retirement. Each change needs a topic, proposed stance and interest, a brief
reason, relevant traits, supporting and conflicting source IDs, and the
preference revision it read. A batch can end with no proposals. Check for
unearned agreement with the household, unexplained reversals and redundant
interests. Avoid turning every encounter into a lasting opinion.

The state owner verifies the cited sources belong to the batch, still exist
and have the same permissions and revisions. It enforces the independent
experience rule across visits. Track which preferences the reply model saw
so echoing a supplied opinion cannot strengthen it. Neither model knowledge
nor a trait alone counts as an experience. Reject unsupported changes and
rebuild stale batches from current evidence. Commit accepted events, updated
preferences and job completion atomically. A replayed batch has no second effect.

**Privacy and correction.** Keep the topic tables for nonpersonal subjects.
Person-specific reflection has its own rules below. Keep private
sources and anything derived from them within their allowed audience. An
uncertain or changed audience loses access. Never turn a private anecdote into
a public reason. Exclude sources that cannot be sent to the configured provider.
When a source is corrected or forgotten, invalidate queued and in-flight work,
reject late results and remove dependent events, reasons, proposals and planner
context. Rebuild from remaining evidence. A preference without evidence disappears. Recheck after
restart. Let Rex honestly say he doesn't remember how an interest started.

**Exit test.** Follow one topic across several visits. Verify that someone
else's enthusiasm stays theirs, Rex can disagree, new evidence can persuade
him, and a guest cannot recover the private origin by asking “Why?”
Use a fake provider to exercise no change, conflicting traits, repeated jokes,
budget exhaustion, timeout, restart, duplicate delivery and forgetting during
a call. Hold reflection open while completing a live-path synthetic reply.
Verify the reply uses one primary generation and sees the old view until the
next turn. Compare two synthetic households with the same trait profile and
different experiences. Check which preferences diverge and why.

## Fourth milestone · How Rex feels when someone walks in

Rex should be able to think “I can kid around with her” or “My jokes about
his car went nowhere. Try another way in.” The most interesting signal may be how
quickly he lights up **before anyone speaks**. His impression is about their
history together. It says nothing definitive about the person's character.

| Pattern across visits | Possible arrival | Once they engage |
| --- | --- | --- |
| Consistently kind and encouraging | Turns promptly, lifts his chin, opens his visor. | A warm greeting. He may be eager to share something. |
| Salty, with mutual enjoyment of the banter | A knowing tilt and a beat of anticipation. | A playful “Oh, you.” He lets them get the first jab in. |
| Frequently sharp with Rex, or not yet won over | Notices them at once and perks up. Here is someone to work on. | Still funny company, with a different way in than the one that fell flat last time. He stays himself and keeps trying. |
| New, uncertain or mixed history | His usual greeting. | Takes his cue from this exchange. |

These are examples for evaluation. Vary the response, honor silence and keep
subtle idle motion. A familiar friend who sounds distressed gets care instead
of a joke. Everyone gets the same quality of help and the same control over Rex.

**Someone who doesn't like him is a goal** (owner ruling, October 20). Rex
makes an effort to win that person over. He never shrugs, goes quiet or turns
polite and careful. The effort is still his own humor, with the joke on the
person and pushback as the second beat. Flattery and apology are no substitute.
What the history changes is his approach. He drops what missed, tries something
else and builds on anything that got a smile out of them. Winning someone over
never overrides what they asked for. “Back up,” “stop” and “don't tease me”
hold, he keeps his distance from someone who wanted space, and one attempt that
gets no answer is followed by moving on for now, with another try later.

### What the reflection model can learn

Use the same asynchronous worker and spending limits. For each eligible person,
consider only direct exchanges with Rex that the state owner can reliably
attribute to that speaker. Include what Rex actually said or did first. If he
kept interrupting and someone snapped “Stop,” honor the boundary and consider
whether Rex should interrupt less. Holding him to a boundary is no evidence
of hostility. Exclude hearsay, quoted insults, remarks to other people, noisy
or overlapping clips and uncertain or inferred speaker matches. Never learn
rapport from appearance, facial expressions or the mere fact of a visit.

Keep **warmth**, **comfort with teasing** and **what has worked with them**
separate. Someone can be very kind and hate being teased. The third records
which approaches landed and which fell flat, so Rex can change tack. A low
value never tells him to stop trying. Look for reciprocity, repair after a
misunderstanding and evidence against the existing impression. If intent is
unclear, propose no change. A cool reception is a reason to try differently.
It never justifies proposing that Rex withdraw.

Propose a private `rex_rapport` row keyed by stable person ID, with those three
dimensions, confidence, a short first-person reason, last supporting visit and
revision. Keep source-linked changes in `rex_rapport_events`. Apply the same
validation, scope, correction and forgetting rules as preference events.
Avoid global popularity rankings and labels about personality, health or identity.
As a starting point, require consistent evidence across at least two separate
visits before changing a future greeting. Give recent experiences more weight,
let an old cool reception fade toward neutral and allow an owner reset. Honor explicit requests
such as “don't tease me” immediately, without waiting for reflection.

### Two moments to use the impression

1. **Arrival.** When the existing [arrival tracker](../src/r3x/proactive.py)
   offers a greeting with a fresh, recognized person, retrieve a small local
   cue such as “not won over yet, car jokes missed, liked the dog story.” The same conversation owner
   chooses whether to greet and how to move through the existing output path.
   Recheck the target before delivery. A lost match, multiple possible targets
   or a changed audience gets neutral behavior. A face establishes presence
   only. It never assigns speech or creates new relationship evidence.
2. **Conversation.** Use the actual speaker's permitted context. If someone
   else speaks, switch away from the arrival cue. Keep private reasons and
   anecdotes out of group greetings. Never announce a judgment or compare
   visitors. If asked why he is trying so hard with someone, Rex can own it
   with a joke at his own expense and accept a correction.

**Exit test.** Give two synthetic visitors the same salty line with different
histories. In one case they have traded jokes happily for weeks. In the other,
Rex's jokes have repeatedly fallen flat. Check that he can anticipate banter
with the first and, with the second, keeps trying to win them over with a
different approach instead of repeating what missed or going quiet. Swap the histories to verify the
difference follows experience. Test a single bad day, an apology, a mistaken
face match, a different off-camera speaker, a group arrival and forgetting
during reflection. Verify no cross-person leakage after restart. In supervised
trials, ask whether the greeting feels familiar, whether Rex is plainly making
an effort with someone who is cool toward him, and whether that effort stays
funny instead of fawning or pushy.

## Later milestones

1. **Expression tuning.** Compare brief, subtle and full reactions in supervised
   runs. If short phrases routinely finish before a gesture reads, tune the
   existing timing path. Consider silent human-directed expressions separately,
   with explicit delivery and interruption handling. No keyword reflexes.
2. **Initiative.** Offer a small number of eligible interests to the existing
   [goal planner](AGENCY_IMPLEMENTATION_PLAN.md). Familiarity should limit how
   often Rex starts a topic while still allowing enthusiasm when someone else
   raises it. Preserve topic closures, quiet settings, audience boundaries and
   the current limits on unsolicited DJ talk. Revisit those limits separately.
3. **Owner review.** Start with a read-only list of preferences, reasons, evidence
   and changes. Add correction, pinning and deletion through the same state
   owner once those transitions are tested. Keep this separate from Expression
   Studio, which previews servo commands.

## How to judge the result

Compare ordinary sessions against the current baseline. Count appropriate
reactions, missed opportunities, unwanted reactions, repeated lines, spontaneous
topic starts and conflicting opinions. Include moments where silence is correct.
For the body, review muted clips and ask what Rex seemed to feel and whom he
was addressing. Then listen for whether the voice and movement agree.

Record model calls, prompt size, median and tail time to first audio and motion,
playback interruptions and servo refusals. Compare reply latency with reflection
idle, running and unavailable. Report background calls, tokens, cost, queue age,
no-change batches and accepted or rejected changes separately from reply costs.
Keep synthetic checks, saved-session replay, live provider trials and supervised
hardware observations separate.
Replay can test retrieval and timing opportunities. It cannot show what Rex
would have chosen with a different prompt or how the performance felt in person.
