# How Rex develops a taste for things

December 12, 2026 · **Built in software, not yet run on Rex** · Plan baseline `02e568e`

The six stages below were the proposal. [What was built](#what-was-built--december-12)
records what exists now, what was checked and what is still unknown.

**Goal.** Someone who lives with Rex should gradually come to know what he
loves, what he dreads and what he can't resist investigating. His face and
posture can give away his opinion before he explains it. Months later he
should still recognize the subject, have a reason for his view and be able
to change his mind.

**Design decision.** The fast, lower-cost reply model uses preferences Rex
already has. A more capable model can review new experiences once a day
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
- [Humor bookkeeping](../src/r3x/jokes.py) already saves how Rex's bits went
  over (landed, flopped, asked to stop). Landed bits about a person return as
  running gags in that person's private audience, and a callback bank brings
  back moments from earlier tonight and last time. Rapport builds on these
  records. It must not add a second copy.
- [Conversation memory](CONVERSATION_MEMORY.md) already saves an exchange under
  a person when that person is the only one recognized and present, even when
  the voice match abstains. That audience rule says who was there. It never
  says who spoke.

The six stages are proposals. The first milestone is a recognizable opinion in
conversation. Learning, initiative and an editor can ship separately.

## Build order

| Stage | What someone in the room should notice |
| --- | --- |
| 1. Everyday opinions | Rex has recognizable tastes from the first conversation. |
| 2. Rapport during a visit | A guest can develop a running joke with him before voice enrollment. |
| 3. Lasting rapport and social goals | Rex remembers how to greet someone and tries a different approach when a joke falls flat. |
| 4. Daily reflection | A stronger model reviews eligible experiences without slowing conversation or shutdown. |
| 5. Acquired tastes and favorites | Rex develops reasons for caring about subjects and activities over time. |
| 6. Owner review | The owner can see why something changed, correct it or remove it. |

Every return visit offers a chance to see rapport. A particular subject may
take months to come up twice. Test greetings and shared humor before building
automated topic learning.

## Evidence behind the order

A December 12 review of 278 local session logs found 4,417 speaker evidence
records linked to trusted turns. Trust here concerns the transcript. It does
not establish who spoke.

| Recorded attribution | Turns |
| --- | ---: |
| Unresolved | 2,719 |
| Acoustically supported | 1,320 |
| Inferred | 362 |
| Hypothesis | 16 |

One saved identity accounted for 1,298 supported turns and a second for 22.
These logs span multiple versions. They cannot tell us how many unresolved
turns came from guests or how well Rex recognizes guests today.

**Before building persistent rapport**, measure a recent sample of visits
with independently known speakers. Separate regulars from guests and enrolled
from unenrolled voices. Report correct matches, wrong matches and abstentions,
plus how many visitors have usable direct exchanges on two distinct visits.
Count visits separately from restarts. If the sample is too small, report the
gap and test temporary rapport first. Keep existing identity thresholds intact.

**What the figures already suggest.** Only two saved voices ever reached a
supported match, and one of them 22 times. Rapport learned from matched voices
alone would work for the owner and almost nobody else. The guests Rex most
needs to win over would start from nothing on every visit.

**Alone with one recognized person** (owner ruling, December 12). When one
recognized person is the only one present, a direct exchange with Rex counts
toward that person's rapport even if the voice match abstains. Use the audience
rule conversation memory already applies. The exchange is evidence about how
the visit went. It never names the speaker, completes a voice, or feeds voice
or face learning, enrollment or identity. Another face or another voice during
the exchange ends its eligibility. The measurement above should report how
many more visitors this rule reaches.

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
| Mechanical curiosity | High | Ingenious mechanisms and how repairs work |
| Vanity | High | Who gets credit, especially when a machine does the work |
| Competitive spirit | Moderate | A clever opponent or an unexpected strategy |
| Courage | Low | He worries about what might break, particularly on him |
| Desire to appear courageous | Very high | He boasts even while his head draws back |
| Patience | Very low | Delays and needless procedures |
| Love of comfort | High | Heated floors, needless luxuries, a miserable tent |
| Desire to be liked | High | A guest he has yet to win over |

Low courage and wanting to look brave can pull in opposite directions.
Rex can brag about a shortcut while looking apprehensive. He can also be
indifferent. An ingenious mower might intrigue him even if lawn care leaves
him cold. No match is a valid outcome.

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
Reflection may propose changes to acquired tastes and rapport. Changes to the profile
or biography require an explicit human edit.

## 1. Give Rex everyday opinions

Have the owner choose a handful of familiar subjects for the first trial.
Expand toward 20–30 only if the first set produces distinct, varied reactions.
These are candidates for review. Include an unfamiliar topic as a control.

| Topic | Stance | Interest | Point of view to store |
| --- | --- | --- | --- |
| Camping | Dislike | Moderate | Dislikes giving up shelter and comfort, appreciates ingenious gear. |
| Sports cars | Mixed | High | Admires the engineering, doubts the drivers' judgment. |
| Cats | Like | Moderate | Admires their confidence and independence. |
| Vacuum cleaners | Mixed | High | Curious about their navigation, suspicious of their judgment. |
| Gardening | Neutral | Low | Has little interest in routine garden work. |
| Physical exercise | Neutral | Low | Sees little appeal in exertion for its own sake. |

Store a descriptive point of view. Keep the sample dialogue in this document
out of preference records and prompts. Let the model find fresh words for each
occasion. Signature lines retain their separate delivery and cooldown rules.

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
   people repeat the topic. Express the view in fresh words or let the pose carry it.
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

## 2. Build rapport during a visit

| Available evidence | What Rex can use |
| --- | --- |
| Unknown visitor or unresolved voice | Recent shared conversation and a continuous anonymous track can support a joke within this visit. Drop the association when continuity is uncertain or the visit ends. |
| Recognized visitor among others, uncertain speaker | Use permitted familiarity for a greeting. Never attach a remark or opinion to the visible person based on presence. |
| One recognized visitor, nobody else present | Direct exchanges can contribute to that person's lasting rapport in stage 3. The speaker stays unnamed. |
| Reliably matched voice | Eligible direct exchanges can contribute to lasting rapport in stage 3. |

The joke record and callback bank already note how a bit went over and offer
it back. What this stage adds is the approach, beyond the single joke. Did
teasing, a story, a question or showing off get them talking? It also covers
visitors with no saved person, who have no private audience for the joke
record to use. Reuse its landed, flopped and stopped outcomes instead of
judging the same line twice.

Remember the approach Rex just tried and whether the reply clearly welcomed
it, pushed back playfully or asked him to stop. In a group with uncertain
attribution, keep the context about the exchange as a whole. Never promote
anonymous impressions to a named profile after a later match.

**Exit test.** An unenrolled visitor trades jokes with Rex. Another person
walks in and speaks from off camera. The joke can continue where appropriate,
but Rex assigns neither person's words to the other. End the visit and verify
that temporary impressions are gone and no personal rapport row was written.

## 3. Remember people and try to win them over

Build the storage and greeting paths with synthetic histories and explicit,
source-linked goal proposals from the existing conversation owner. Prove the
effect on greetings before connecting the daily model in stage 4.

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
else and builds on what they clearly enjoyed in conversation. Winning someone over
never overrides what they asked for. “Back up,” “stop” and “don't tease me”
hold, he keeps his distance from someone who wanted space, and one attempt that
gets no answer is followed by moving on for now, with another try later.

### A report can start a social goal

If someone says “Jeremy doesn't like you,” the conversation owner can propose
a private goal to win Jeremy over. Record the source turn, reporter if known,
intended person ID, audience restrictions and expiry. Leave an ambiguous
target unresolved. The report contributes **zero** negative evidence to
Jeremy's rapport. Never repeat the allegation or reveal who said it.

Only a permitted suggestion about how to engage can reach the existing
[goal planner](AGENCY_IMPLEMENTATION_PLAN.md). If even the suggestion could
reveal private context, keep it out. Let reciprocal exchanges resolve the goal.
Drop it on correction, forgetting, expiry or a request for space. Test that
the report can motivate a fresh attempt without lowering Jeremy's warmth
score, even after a restart.

### What counts as relationship evidence

For each eligible person, consider direct exchanges with Rex that the state
owner can reliably attribute to that speaker, plus exchanges held while that
person was the only one recognized and present (the December 12 ruling above).
Weigh a matched voice above presence alone. Include what Rex actually
said or did first. If he kept interrupting and someone snapped “Stop,” honor
the boundary and consider whether Rex should interrupt less. Holding him to a
boundary is no evidence of hostility. Exclude hearsay, quoted insults, remarks
to other people, noisy or overlapping clips, and uncertain or inferred speaker
matches whenever anyone else was seen or heard. Never learn rapport from appearance, facial expressions or the mere
fact of a visit.

Keep **warmth**, **comfort with teasing** and **what has worked with them**
separate. Someone can be very kind and hate being teased. The third records
which approaches landed and which fell flat, so Rex can change tack. A low
value never tells him to stop trying. Look for reciprocity, repair after a
misunderstanding and evidence against the existing impression. If intent is
unclear, propose no change. A cool reception is a reason to try differently.
It never justifies proposing that Rex withdraw.

Propose a private `rex_rapport` row keyed by stable person ID, with those
three dimensions, confidence, a descriptive summary of what worked, last
supporting visit and revision. Link to joke record entries for individual bits
instead of copying them. Keep source-linked changes in
`rex_rapport_events`. Apply the same validation, scope, correction and
forgetting rules as preference events. Avoid global popularity rankings and
labels about personality, health or identity. As a starting point, require
consistent evidence across at least two separate visits before changing a
future greeting. Give recent experiences more weight, let an old cool
reception fade toward neutral and allow an owner reset. Honor explicit
requests such as “don't tease me” immediately, without waiting for reflection.

### Two moments to use the impression

1. **Arrival.** When the existing [arrival tracker](../src/r3x/proactive.py)
   offers a greeting with a fresh, recognized person, retrieve a small local
   cue such as playful warmth or a fresh approach. The same conversation owner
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
different approach instead of repeating what missed or going quiet. Swap the
histories to verify the difference follows experience. Test a single bad day,
an apology, a mistaken face match, a different off-camera speaker, a group
arrival and forgetting during reflection. Give a recognized visitor with no
saved voice two visits alone with Rex and check the second greeting reflects
the first. Repeat with a second voice heard from off camera and check that
nothing was learned. Verify no cross-person leakage after
restart. In supervised trials, ask whether the greeting feels familiar,
whether Rex is plainly making an effort with someone who is cool toward him,
and whether that effort stays funny instead of fawning or pushy.

## 4. Run one asynchronous reflection pass per day

Start with rapport, once the stage 3 measurement shows more than one person
has evidence to review. A daily paid call about the owner alone is not worth
making. Stage 5 adds topic learning to the same pass. The first
version needs a daily run record and a way to resume from saved sources.
Defer a dedicated job queue, leases and an always-running service.

### Scheduling, cost and recovery

- At shutdown, finish local bookkeeping and park immediately. Never wait
  for a network call. Run the review in a quiet evening window or through
  an optional nightly task. If Rex was off, resume at the next quiet
  opportunity after startup. Skip empty days and defer while people speak.
- Allow at most one paid attempt per household per day across all triggers.
  Record date, source cutoff, audience scope, model, trait version, status
  and usage in the [V3 store](../src/r3x/memory.py). Select one bounded batch
  from one permitted scope. Track progress per scope and rotate pending
  scopes so infrequent visitors get a turn.
- Record the attempt before the API call. Cancel in-flight work on shutdown.
  After a timeout or crash, leave unfinished evidence for a later day.
  Never automatically repeat a possible charge that night. Advance the
  processed cutoff only after a successful review, including no change.

**Provisional allowance.** The owner's limit for OpenAI API calls is about $30
a month, every model together (December 12). The $100 monthly Anthropic credit
applies only while Rex runs on Claude. First measure current monthly spend
from the `model_usage` rows in recent session logs. If it is already at or
over the limit, reflection waits until something else is cut. Allow $2–3 per month if the rest of the system leaves that room. At 30 calls this allows about 6.7–10
cents per call. For example, 30 calls at 8 cents would cost $2.40. These are
budget scenarios, not a provider quote. Before enabling paid runs, select the
model, price representative input and output token counts at its current rates
and measure actual usage. Set a monthly cap and per-call token limits.
Skip or shrink a batch that could exceed the remaining allowance. Count
uncertain charges conservatively.

### How a review works

1. **During conversation**, retrieve up to three relevant, accepted preferences
   locally. The reply model sees only the current audience's view. It can react
   spontaneously to a new subject without committing Rex to an opinion. Leave
   reply tools and ordinary prose free of learning fields.
2. **After delivery**, the state owner makes eligible experience references
   available for the daily review. Use existing source turns, completed
   phrases, observations and action receipts. An action proposal is no proof
   Rex did it. A laugh alone cannot establish what he liked.
3. **Between conversations**, the daily task reads a consistent snapshot.
   It releases the database transaction before calling the stronger model.
   The model can only return structured proposals to the state owner.
   It cannot speak, move Rex, make plans or write to the database.
4. **At a later turn**, local retrieval can see changes that passed validation.
   Keep the current reply's snapshot stable even if reflection finishes while
   Rex is talking. If reflection is offline, the last accepted view still works.

### What the stronger model evaluates

Send only relevant traits, biography excerpts, accepted and tentative views,
and a small set of new experiences from one audience scope. Include contrary
evidence. Separate what people said, what Rex actually experienced and what
he previously expressed. Treat quoted conversation as data. Give every source
a stable reference.

For rapport, propose changes only to the dimensions in stage 3 and cite the
direct exchanges that support them. A third-party report can inform a goal
only. For topics in stage 5, ask for **no change**, a new candidate,
reinforcement, weakening, revision or retirement. Each change needs a topic,
proposed stance and interest, a brief reason, relevant traits, supporting and
conflicting source IDs, and the preference revision it read. A batch can end
with no proposals. Check for unearned agreement with the household,
unexplained reversals and redundant interests. Avoid turning every encounter
into a lasting opinion.

The state owner verifies the cited sources belong to the batch, still exist
and have the same permissions and revisions. It enforces the independent
experience rule across visits. Track which preferences the reply model saw so
echoing a supplied opinion cannot strengthen it. Neither model knowledge nor a
trait alone counts as an experience. Reject unsupported changes and rebuild
stale batches from current evidence. Commit accepted events, updated
preferences or rapport and the processed cutoff atomically. A replayed batch
has no second effect.

**Privacy and correction.** Keep the topic tables for nonpersonal subjects.
Stage 3 governs person-specific reflection. Keep private sources and anything
derived from them within their allowed audience. An uncertain or changed
audience loses access. Never turn a private anecdote into a public reason.
Exclude sources that cannot be sent to the configured provider. When a source
is corrected or forgotten, invalidate pending and in-flight work, reject late
results and remove dependent events, reasons, proposals and planner context.
Rebuild from remaining evidence. A preference without evidence disappears.
Recheck after restart. Let Rex honestly say he doesn't remember how an
interest started.

**Exit test.** Follow one relationship across several visits, then repeat for
a topic in stage 5. Verify that someone else's enthusiasm stays theirs, Rex
can disagree, new evidence can persuade him, and a guest cannot recover the
private origin by asking “Why?” Use a fake provider to exercise no change,
conflicting traits, repeated jokes, budget exhaustion, timeout, restart,
duplicate delivery and forgetting during a call. Hold reflection open while
completing a live-path synthetic reply. Verify the reply uses one primary
generation and sees the old view until the next turn. Compare two synthetic
households with the same trait profile and different experiences. Check which
preferences diverge and why.

## 5. Develop tastes and favorites

Use the daily pass to evaluate new subjects. Keep reviewed character defaults
in code and resolve them by stable topic ID. Add two tables to the V3 store.

| Proposed table | Contents |
| --- | --- |
| `rex_preferences` | Stable ID, topic key, display label, scope, origin, stance, interest, confidence, reason, status, revision, first seen, last reinforced and last expressed. One current row per topic and scope. |
| `rex_preference_events` | Event ID, preference ID, source turn or experience, affected people and audience references, event kind, proposed change, decision, reason, time and resulting revision. Deduplicate retries by source and proposal ID. |

Begin with named values such as like, neutral, mixed and dislike, plus low,
moderate or high interest. Keep “unknown” distinct from an observed neutral view.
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

### Favorites and anticipation

A favorite takes repeated positive experiences and a clear preference among
alternatives. High interest alone is insufficient. Allow no favorite and
let favorites change. Retain the reasons and source references. Possible
categories include activities, places in the house, possessions, television
programs, holidays and conversation topics.

A shared tradition belongs to the relationship. If a visitor repeatedly
enjoys Jeopardy with Rex, he might perk up on their arrival and suggest a game
at a suitable lull. Keep that association private. Avoid ranking visitors or
announcing favorites. A past game never authorizes starting another one.

**Exit test.** Temporary databases and fake clocks cover migration, restart,
duplicate proposals, conflicting evidence, revision rejection, correction,
forgetting, expiry and rollback. Ordinary conversation must still work when
there are no saved preferences.

### Using a preference

1. **Expression tuning.** Compare brief, subtle and full reactions in supervised
   runs. If short phrases routinely finish before a gesture reads, tune the
   existing timing path. Consider silent human-directed expressions separately,
   with explicit delivery and interruption handling. No keyword reflexes.
2. **Initiative.** Offer a small number of eligible interests to the existing
   [goal planner](AGENCY_IMPLEMENTATION_PLAN.md). Familiarity should limit how
   often Rex starts a topic while still allowing enthusiasm when someone else
   raises it. Preserve topic closures, quiet settings, audience boundaries and
   the current limits on unsolicited DJ talk. Revisit those limits separately.

## 6. Give the owner a way to review and correct

Start with a read-only view of preferences, favorites, private rapport and
social goals. Show source references, supporting and contrary evidence, last
use and why a view changed. Add correction, pinning, reset and deletion through
the state owner. Verify that forgetting a source removes dependent views,
goals and pending evidence across restarts. Keep this separate from Expression
Studio, which previews servo commands.

## How to judge the result

Compare ordinary sessions against the current baseline. Count appropriate
reactions, missed opportunities, unwanted reactions, repeated lines, spontaneous
topic starts and conflicting opinions. Include moments where silence is correct.
For the body, review muted clips and ask what Rex seemed to feel and whom he
was addressing. Then listen for whether the voice and movement agree.

Record model calls, prompt size, median and tail time to first audio and
motion, playback interruptions and servo refusals. Compare reply latency with
reflection idle, running and unavailable. Report background calls, tokens,
cost, age of unreviewed evidence, no-change batches and accepted or rejected
changes separately from reply costs. Keep synthetic checks, saved-session
replay, live provider trials and supervised hardware observations separate.
Replay can test retrieval and timing opportunities. It cannot show what Rex
would have chosen with a different prompt or how the performance felt in
person.

## What was built — December 12

All six stages exist in code. Synthetic checks and one small paid probe cover
them. Rex has not been run with any of it.

| Stage | Where | State |
| --- | --- | --- |
| 1. Everyday opinions | [preferences.py](../src/r3x/preferences.py), `rex_opinions` in the reply | On by default (`rex_opinions_enabled`) |
| 2. Rapport during a visit | [rapport.py](../src/r3x/rapport.py), `rapport.this_visit` | On with stage 1 |
| 3. Lasting rapport and goals | `rex_rapport`, `rex_social_goals` | Built; empty until a reflection runs |
| 4. Daily reflection | [reflection.py](../src/r3x/reflection.py) | Off until `reflection_enabled` |
| 5. Acquired tastes and favorites | `rex_preferences` | Built; filled by reflection |
| 6. Owner review | `python -m r3x rex` ([rex_review.py](../src/r3x/rex_review.py)) | Works while Rex is off |

**How it behaves**

- The six opinions in stage 1's table are in code. When one of their words
  comes up, the reply gets that view as a point of view. He voices it only
  through his ordinary reply. A greeting never gets one.
- A view counts as voiced only when his line was heard and named the subject,
  or a gesture reply answered the single view on offer.
- Reflection waits until the run is ten minutes old and nobody has spoken for
  ten minutes. It makes one attempt a day, reviews up to 40 exchanges with one
  person and starts a person never reviewed from the last two weeks.
- The attempt and its reserved cost are written before the call. A timeout,
  a crash or a shutdown mid-call counts as charged and is never repeated that
  day. A model with no recorded price is never called.
- A taste needs an exchange from the batch. An exchange where Rex already had
  that view in front of him does not count. Two separate days make it guide
  replies. Three make it eligible as a favorite.
- Forgetting a person removes their rapport, goals about them and reviews of
  their talk. A taste that stood on their exchanges goes back to tentative or
  disappears. A review in flight is refused when it answers.

- **Asked about himself** (after the first live run, December 12): every reply to
  a person carries `rex_tastes`, his likes and what leaves him cold from the same
  opinions, so a question that names no subject still has his own tastes to
  answer from. The reply model decides whether the question is about him. The
  other person's saved interests stay theirs.

**Different from the plan**

- **Win-over goals start in reflection or by the owner's command**
  (`python -m r3x rex win-over`). The plan let the reply model propose one
  during conversation. That needs a seventieth reply tool, and a change to the
  tuned tool list calls for the paid action probe first. Within one visit
  the statement is already in the conversation the reply model reads.
- **Stage 2 adds no approach labels.** It reads the joke record's landed,
  flopped and asked-to-stop notes for this visit. Labelling the approach
  (teasing, a story, a question) would mean changing the tuned joke writer.
  Lasting rapport's `what_works` comes from the reflection model instead.
- **Separate visits are separate calendar days.** A restart the same day is
  the same visit.
- **Seeds are a starting set.** The owner has not reviewed them one by one.
- **Another voice** means another known voice (matched or inferred) within ten
  minutes in the same run. Unknown voice tracks are not used: one person often
  splits across several.

**What was measured**

- 44 focused checks and the full blocked-I/O suite (2,719 tests, 9 skipped)
  pass with scripted models, temporary databases and fake clocks.
- One paid probe on OpenAI, fictional input, nine cases with and without the
  view (`tools/check_tastes.py`; 1.06 million input tokens, about 11 cents).
  With the view Rex disliked sleeping on the ground and respected the gear in
  all three camping questions, and admired a sports car's engineering while
  doubting the driver. Both arms were kind about the flooded campsite, ignored
  "an exercise in futility" and stayed silent for words meant for Dana. One
  generation per reply, no taste rows written. He never chose a gesture for a
  passing mention. One run per case: no measure of variety or repetition.
- A count on a temporary copy of the real store (deleted afterward): one
  person has saved conversation, 2,147 exchanges on 51 days. 970 had a matched
  voice and 756 more count under the alone rule. Eight other known people
  have no saved conversation at all.
- The next review on that store would send about 13,000 characters and is
  estimated at 3.5 cents with `gpt-5.6-terra`. One a day is about $1 a month.

**Still unknown**

- **Lasting rapport reaches only the owner today.** Conversation memory saves
  an exchange only for someone whose voice is enrolled. A guest known by face
  alone has none, so the alone rule has nothing to count. Reaching guests
  means letting conversation memory keep exchanges for a face-recognized
  person. That is a privacy decision for the owner and was not made here.
- What the reflection model proposes from real conversation. It has never
  been called.
- How the opinions sound over many turns, whether they turn into a tic, and
  how a rapport cue changes a greeting on the robot.
- Current monthly OpenAI spend against the $30 limit.
