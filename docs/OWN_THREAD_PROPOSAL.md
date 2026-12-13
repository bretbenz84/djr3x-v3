# Rex's own thread (proposal)

Status, November 28, 2026: **steps 1-3 are implemented in software**
([step 1](IMPLEMENTATION_STATUS.md#why-he-did-that-a-reason-with-every-move--november-28),
[step 2](IMPLEMENTATION_STATUS.md#what-hes-up-to-his-own-thread-on-every-reply--november-28),
[step 3](IMPLEMENTATION_STATUS.md#one-act-several-parts-moves-with-a-trip--november-28)). Step 4 was widened on December 12 into
[a memory of what happened to him](#step-4-widened-a-memory-of-what-happened-to-him-december-12), also implemented in
software; its planner-waking half, as first written below, is only partly built. It
follows the owner's November 28 review request ("a missing intelligence that can tie everything
together ... it's always reacting ... it can't really explain why it did so"). Each step needs
the owner's go-ahead; the open decisions are listed at the end.

## The problem

The October 14 plan gave Rex one shared picture of the present: who is here, what was seen, how
long it has been quiet. It describes the room. It says almost nothing about Rex: only where his
head points, whether the wheels are turning and whether his arms are held.

What the code and logs show (57 robot runs, November 19-28, about 3.3 hours):

| Finding | Evidence |
| --- | --- |
| His reasons are thrown away | The planner writes a goal, a story and a direction for each step. The model that answers people sees only the goal's type and subject (the steps were hidden on October 3 because it performed them instead of answering). After an arm dance, the only trace it has is a controller receipt. Head looks alone keep a "why" (October 14 repair). |
| One kind of act per moment | The model may make one tool call per turn. The wheel tool has no arms; the pose tool never moves the wheels; each planned step has one kind. A roll followed by a reach cannot be written by the model, so the toast, the hand-over and the dance are Python. |
| Initiative is a schedule | A step wakes on quiet, an answer, no answer, or a pet. Every other trigger (the 45-second "do you ever think", holidays, the newcomer question, the sensor notice) is its own Python feature. |
| Little of what he plans happens | 554 steps planned (59% talk only), 100 completed. Wheel moves of his own: 45 planned, 5 completed. People asked for 70. |
| The dancing is a menu item | The arm dance is the only named move on the planner's "entertain" list: 8 arm dances, none with a reason to give. |

## The idea

Give Rex the same thing for himself that October 14 gave him for the room: one short running
record, kept by the state owner and read by every model call (reply, step and planner):

- what he is up to and why he took it up;
- what he just did, why, and how it turned out;
- what he is waiting for;
- what he has noticed and not yet acted on.

It is written in the first person, in words, and lasts for the visit. It is his own account,
not evidence: it never becomes a saved fact, never names a speaker, and a line that leans on one
person's private memory is shown only on that person's turns (the goal's existing rule). Stop,
quiet, forgetting and corrections clear it as they clear the goal.

No model call is added before a reply. Ordinary replies keep one generation.

## Step 1: a reason with every act of his own

- Each move Rex may make unasked carries his reason in his own words, written in the same generation
  as the act. As built: the drive tool's existing `purpose` and the look tool's existing `reason` were
  reworded for this (logs showed them written every time but never shown back), and the pose tool gained
  `purpose`. Lights, impressions and his lines were left out: the line is its own reason.
- Each planned step gains the same field (`purpose`) beside its direction. The direction is for the
  performer; the reason is something he could say aloud. (October 14 probe: the planner's
  direction for a look was "not speakable".)
- The state owner keeps his last few acts: what, when, the reason, and the real outcome from the
  existing receipts (completed, blocked, talked over). They appear in the picture of the present.
- Asked "why did you do that?", he answers from that record. With no reason on record he says so
  lightly, as he already does for an idle glance, and never invents one.

As built, the list is the session's existing action record, extended; no second list was added. The
looks-only "why" stays: it answers why his head points where it does now, and now uses the same reason.

Check: a paid text probe modelled on `tools/check_looking.py` (he acts on his own, then is asked
why, for a pose, a drive, a look and a line). Measure: share of his own acts with a reason on
record (today: looks only), and whether the answer matches it.

## Step 2: the thread itself

- The planner, which already runs every few minutes, writes "what I'm up to and why" with each
  goal. Code fills in "just did" (step 1) and "waiting for" (the step's own wake-up, in words).
- The reply model sees the thread on every turn. It sees what he has in mind as a leaning, never
  the next step's direction: the October 3 failure (a "how are you?" answered by inspecting a
  clock) is the test this must pass before anything else.
- The performer and planner see the same thread, so a step can build on what a reply just said
  and a reply can refer to what a step just did.

Cost: a few hundred characters per request after the cached part; no extra calls. To be measured
with `tools/check_reply_latency.py` against the four-second cutoff before it stays.

As built: the planner already wrote a first-person `narrative` with every goal; it is now asked for as
"what I'm up to and why" and shown to the reply model in `agency_plan.in_your_words`, with `since` and
`before_this` (the goal before and why it ended). The performer and planner already saw the narrative.
"Waiting for" was left out: the picture of the present already says whether his last line is waiting
for an answer. The latency measurement was not made (about 150 tokens are added to a reply request).

## Step 3: one act, several parts

Smallest form: the existing wheel plan accepts pose steps in its ordered list, and a planned step
may be such a combined act. "Roll over to her, then reach out a hand" becomes one thing the model
writes. Every part still goes through the servo and drive owners and their checks; a stop halts
all of it; receipts stay separate for each part.

This does **not** move arms while the wheels turn. The October 24 ruling stands: while he rolls,
the visor and mouth lights move, the head and arms stay still, and the arms are parked first.
Arms in motion during a drive would need a new ruling and clearance work, and is not proposed.

Check: the full action probe (wording changes to the wheel tool have broken turns before), then
a floor run. Measure: combined acts the model composes itself (today: none possible).

As built: rather than pose steps inside the wheel list, the drive tool gained `poses_before` (moves just
before the wheels start) and `poses_after` (moves once every step completed), up to four each. That keeps the
drive plan, its limits, receipts and replans untouched, and matches the ruling exactly: nothing moves an arm
mid-roll. Hand steps, the toast, a dance and the visor over his eyes are not offered in a trip. A move that
cannot run is skipped and the trip goes on; after the trip the arms' return from their drive stance is waited
for first, or an arm move would be refused as busy.

## Step 4: things he noticed

- Events that today are separate features become rows in one "noticed" list in the thread: what,
  when, in words (someone new in view a while, the dog came in, a sound, a holiday is near, the
  room went quiet, a face smiled, something newly in the room).
- The planner and performer choose which matter. A step may wake on "something new was
  noticed"; a weighty new row may bring the next planning call forward, inside the existing
  eight-second floor and a call budget.
- Existing triggers stay until the list is shown to cover each one, then are retired one at a
  time. Safety stays in code: stop words, sensor warnings, obstacle limits.

This is the step most likely to raise cost (more planner calls) and to bring back October's
random subject changes. It should come last and be judged on a live run.

## Step 4, widened: a memory of what happened to him (December 12)

Status: **all five stages are implemented in software** (owner, December 12: "Build all of it without
stopping"; [status](IMPLEMENTATION_STATUS.md#what-happened-to-him-a-memory-of-his-own-experiences--december-12)).
Checked with synthetic data, a replay of the run's own receipt and photos, and on December 13 paid text
probes on OpenAI (results in the status document); not on Claude and no robot run yet. Written after the December 12 Christmas tree run and revised after an
outside review the owner passed on the same day. The design below is as proposed; **[As built](#as-built)**
at its end says where the code differs.

### What happened (session `3725e26f`, December 12)

Asked to find the Christmas tree and go to it, Rex drove from the workshop to the living room, found the
tree, rolled 1.49 m toward it and was stopped. The owner said "You just ran into the Christmas tree"; Rex
answered "I found it, and then the tree found me." About seven minutes later, back in the workshop, he was
asked what he thought of the tree. He took a fresh look, saw a telescope, and said he could not see it.
Asked about "the one you saw earlier", he said he should not pretend to remember what it looked like.

What he had at that moment, and why none of it reached the reply:

| What he had | Where it was | Why it was not used |
| --- | --- | --- |
| Three camera notes from the search ("lit Christmas tree on right side") | The drive receipt | Thrown away after the trip (repaired December 12: kept ten minutes) |
| The trip itself | His record of moves | Nine small turns and back-ups followed; only the last four moves are shown |
| A saved photo of the tree, taken 30 seconds after the stop: "Living room with a decorated Christmas tree, wall art and cat tree, beside a doorway leading to a bedroom" | Room photos (a 39 KB picture on his disk) | Descriptions are offered only for the spot he is standing on |
| Three more photos of a Christmas tree in that room from December 3 | Room photos | Same |
| "You just ran into the Christmas tree" and his answer, credited to the owner | Conversation record | Saved; nothing ties it to the trip |

The object detector could not have helped: it knows a fixed list of everyday categories and a Christmas
tree is not among them, so the tree was never in `right_now.things_seen`.

He had the evidence. He has seven memories that each answer one narrow question (the picture of the
present, his moves, search sightings, his goal, looks he was asked for, room photos, the conversation
record) and nothing that holds "I went there, saw that, this happened, and someone told me so".

### The idea

One saved record of what happened to Rex, kept by the state owner. It holds a line of words and pointers;
the evidence stays with the owner it has today (the drive owner's receipts, the room evidence owner's
photos, the conversation record, saved looks). It is the "noticed" list of step 4 with a past: a row is
something he lived through, whether or not anyone talked about it.

Two units:

- **Event**: one thing that happened. When (wall clock, so it survives a restart), where (building, room,
  spot), what in words, how he knows it, how sure, pointers to its evidence, and whose private company it
  happened in (the goal's existing rule; none when nobody's private memory was in play).
- **Experience**: events that belong together. Code groups them from links that already exist, never from
  meaning: the request that started a trip and everything done under it; one stay in a room from arrival
  to leaving; photos taken at that spot during the stay. An experience has a plain title built by code
  ("looking for the Christmas tree, living room, Saturday evening").

"Episode" is already taken: it is a saved summary of one conversation exchange (`remember_episode`). An
experience may point at an episode; it does not replace it.

How he knows it, stated on every event and shown to the model in words:

| Kind | Meaning | Example from the run |
| --- | --- | --- |
| saw | His own camera, with the note or description it produced | "a lit Christmas tree" |
| did | An executor's receipt | "rolled 1.49 m toward it, stopped by a stop word" |
| told | A person's words, with who said them when the voice was matched, else "someone" | "Bret said: you just ran into the Christmas tree" |
| worked out | Put together by code from other rows, and said to be so | "I was in the living room" from a room guess nobody confirmed |
| knew before | From an earlier day's evidence | "a Christmas tree was in my pictures of this room nine days ago" |

A report is never promoted: "told" stays told however plausible it is. The drive receipt of that trip says
"no visual confirmation", and nothing in the record may say he hit the tree as his own knowledge.

### What is kept and what fades

Code decides by rule, with no model call:

- **Kept**: something he searched for and found; a trip to another room; a trip that ended badly
  (blocked, stopped short, stalled); a look a person asked for; something new or missing in a view he
  knows (`place_changes`); a first visit to a place; waking up somewhere else.
- **Fades within the visit**: small turns and nudges, idle looks, a glance at the edge of his sight.
  They are shown while fresh, as his recent moves are today, and are not saved past the run.
- **Repetition**: the same kept event again in the same place adds to a count on the existing experience
  instead of a new one, so the tenth trip to the kitchen is not the tenth memory.

Kept events and experiences last 14 days by default (owner to decide). Only stage 4 can make one last
longer.

### What reaches a reply

No model call is added before a reply, and ordinary replies keep one generation.

- **Earlier this visit**: a short digest of the latest kept experiences, chosen by the rules above
  rather than "the last four", in the place `earlier_sights` occupies now.
- **What the talk is about**: experiences whose notes, descriptions or titles share words with what the
  person just said are offered too, however old within the 14 days, looked up locally the way his tastes
  already are (`preferences.relevant`). Twenty things may have happened since the tree; asking about the
  tree still brings the tree. This is selection, not interpretation: the model decides whether it fits.
- Each offered experience shows its events with when, where and how he knows each, so the model can tell
  what he sees now from what he saw earlier, did, was told or worked out.
- Private audience: an experience made in one person's private company is offered only with that person,
  as his goals and moves are.

Searching pictures by a phrase is not proposed: the room-photo model on the Mac reads images only, and a
text model would be a new resident model.

### Stages

| Stage | What Rex gains | Model calls, cost, risk |
| --- | --- | --- |
| 1. The record | Events and experiences saved by the state owner; the digest; experiences matched to the talk; existing room photos and saved looks linked by spot and time | None added. One field explanation per provider. Added context to be measured against the four-second cutoff |
| 2. Looking back | The search camera's picture kept for a kept sighting; a tool to look again at a picture of his own from earlier | A second generation only when he uses the tool, as a fresh look costs today. Paid probe |
| 3. What people said about it | The reply model may link a remark it is answering to an offered experience | No call added; one optional field on the reply tool. The whole action probe is rerun |
| 4. Long term | The daily reflection reads experiences; lasting experiences; familiarity with things; tastes grounded in what happened to him | Reflection's allowance. Needs an owner ruling (below) |
| 5. Initiative | A kept event may wake a step or bring planning forward: the original step 4 | More planner calls and the risk of random subject changes; judged on a live run |

**Stage 1** consolidates as it adds. The sightings list from the December 12 repair is retired into the
record. His record of moves stays the source for "why did you do that", and its kept rows become events
instead of a second list. Saved looks (`visual_observations`) and room photos keep their own stores and
rules; the record points at them. Looks are found only within one run today; through the record a look
from earlier in the fortnight can be found again. Sources are added one at a time, each shown to work
before the next: trips and searches first, then looks, then room changes.

**Stage 2**. Today the search camera's frames are not saved. For a kept sighting one picture is written
beside the room photos under `local/` (never committed), and deleted when its event expires. The tool
takes an offered experience and returns its picture or pictures to the model as a past view, labelled
with when and where; it never moves the head. In the run, Rex twice reached for a fresh look because that
was the only way he had to look at anything.

**Stage 3**. Time alone is not a link: the living room minute was full of television speech. Only words
Rex actually answered are candidates, and the reply model names the experience in the same generation as
its reply. Left empty, the remark stays unlinked and remains in the conversation record as it is today.
A linked remark is a "told" event; it is never evidence about the person who said it or about the thing.

**Stage 4**. The reflection may propose that an experience last, with a short summary in his own words,
and may count experiences as evidence for a taste. The state owner checks each proposal against the
events it was given, as it checks exchanges now. Familiarity is stated at the strength the evidence has:
views are already new, seen before or everyday, and things already appear or go missing within a view;
"a Christmas tree was here nine days ago" is supportable, "the same tree" is not, and no object tracking
is proposed.

**Stage 5** is step 4 as first written, reading from the record. Existing triggers stay until the record
is shown to cover each one.

### Boundaries

- The state owner writes the record. Providers supply receipts; the conversation owner reads it and, in
  stage 3, proposes a link. No second loop, no planner call, no classifier before a reply.
- It never names a speaker, never feeds voice or face learning, enrollment, identity or presence, and is
  never a saved fact about a person.
- What a face shows is never written into it (November 3 ruling).
- No code turns a person's words into an event's meaning; a remark enters only through the reply model's
  link.
- Forgetting a person removes the events and experiences they are in, with any kept picture. A
  correction ("that was not a tree") revises or withdraws the event the way saved looks are revised.
- Stop and quiet end what he is doing; they do not erase what happened.
- OpenAI's wording gains only the new field explanations; Claude's copy gets its own.

### The Christmas tree, end to end

1. The search succeeds: a "saw" event, "a lit Christmas tree", living room, opens the experience started
   by the owner's request. Stage 2 keeps the picture.
2. The approach is stopped: a "did" event, rolled 1.49 m toward it, stopped by a stop word.
3. The room photo taken at that spot half a minute later is linked: "saw", a decorated Christmas tree
   beside wall art and a cat tree. The December 3 photos of that room are linked as "knew before".
4. Stage 3: answering "You just ran into the Christmas tree", the reply links it: "told", by the owner.
5. He returns to the workshop: the stay in the living room closes; the trip back is its own experience.
6. "What did you think of the Christmas tree?" The words match the experience, so it is offered whatever
   has happened since, with each event's kind. He answers from what he saw, in his own taste, and may add
   that he is told he got rather close. With stage 2 he can look at the picture again for detail instead
   of looking at the telescope.

### As built

The record is `src/r3x/experience.py`, two tables (`rex_experiences`, `rex_events`) written only through
the state owner. Where it differs from the design above:

- **What is stored.** Only kept events are written. Small moves stay in his in-memory record of recent
  moves, which is unchanged; the search sightings list is gone. "Knew before" is never stored: it is read
  from his older room photos each time an experience is shown.
- **Grouping.** A trip's events share the request that started it. Looks a person asked for share one
  experience per room, day and audience (the six latest). A repeated plain trip to the same room updates
  one experience and counts the times. A general "one stay in a room" group across kinds was not built.
- **Where it sits in a request.** One top-level `experiences` part with `lately` (up to three from the
  last three hours) and `the_talk_brings_up` (up to two older ones sharing words with what was just said,
  or failing that with the last few lines of talk). Not offered during a game or sentry mode.
- **Room photos** are joined at reading time: those taken in the same building from a minute before to
  two minutes after, the ones that name what he was after first. In the tree run the room was not yet
  known where he stopped, so that experience carries no room; the photo's own description says living room.
- **Stage 2.** The search camera's matched picture is held in memory (`experience.Finds`, in front of the
  drive owner's locator, which is otherwise untouched) and written under `local/experience-photos/` when
  the receipt confirms the search. `look_back` is offered only for an experience with a kept picture, shows
  at most two, and never moves his head. Since the December 13 probes the look tool asks first whether the
  thing is in front of him or from an offered experience (`seen_earlier`): an experience there runs as a
  look back, and one with no kept picture is answered from its notes. Wording alone had left three of six
  such questions taking a fresh look.
- **Stage 3.** The field is `about_experience` on the two reply tools. A reply spoken as plain prose, with
  no reply tool, cannot link a remark. His own heard line that names an offered experience marks it as
  talked about.
- **Corrections.** `forget_experience` drops a whole experience and its picture. Revising or withdrawing a
  saved look (`revise_visual`, `retract_visual`) carries through to the event that points at it. Rewording
  a search note was not built.
- **Stage 4.** The reflection reads up to twelve unreviewed experiences made in that person's company or in
  nobody's, beside their exchanges. A taste may cite one; rapport and goals may not. It may propose keeping
  up to three per review, each with a summary; at most 200 are kept for good. Familiarity with a thing goes
  no further than the "knew before" line.
- **Stage 5.** The planner is shown this visit's experiences nobody has talked about (`lived_lately`). One
  beat of his own may raise a weighty one (a search, a trip that went wrong, a new place) between one and
  thirty minutes after it, once each and at most one in ten minutes; the beat may be let go. A planned step
  that wakes on a new event, and bringing a planning call forward, were not built: no planner call was added.
- **First visits and waking elsewhere** are noted once a run from what the room evidence owner reports.

Not done: the same probes on Claude, and any live run. The December 13 probes on OpenAI and their
latency figures are in the status document.

### Checks

- Stage 1: the logged receipts and photo rows of session `3725e26f` replayed through the record, with a
  temporary database and a fake clock: the experience forms, survives a restart, is offered at both
  workshop questions and after twenty later kept events, expires, respects the private audience and is
  removed by forgetting. No paid call. Context size and reply latency measured before it stays.
- Stage 2: a paid probe modelled on `tools/check_looking.py`: asked about something seen earlier, does he
  look back rather than look again; asked what he sees now, does he still take a fresh look.
- Stage 3: the full action probe, plus cases where a remark is and is not about an offered experience,
  including television-style speech he did not answer.
- Stages 4 and 5: on the reflection's and planner's existing probes, and a live run.

Measures: of the questions about something he saw or did earlier in the visit, how many are answered from
the record; how many answers state a report or a guess as his own knowledge (target none).

## What does not change

People are answered first; the lull floor; one generation per reply and no classifier before it;
speaker, identity, enrollment and memory rules; motion limits; the monthly budget. New wording
is added to OpenAI's prompt for these fields only; Claude's copy gets its own.

Separate small item, not part of this: the arm dance could come off the planner's "entertain"
list, or get company there, so it stops being the default physical bit.

## Decisions for the owner

1. Step 3 was built as "one after the other in a single act" (moves before the wheels start or on
   arrival). Arms moving during the roll was not built; it would need a new ruling. The owner has not
   yet said which he meant.
2. Step 4: acceptable that he raises more things unprompted, at some cost in planner calls?

Settled December 12, experience memory: pictures may be kept under `local/` (never committed); he may look
back at his old pictures when asked; the daily reflection may read experiences; all five stages were built.
Ordinary experiences are kept 14 days, the proposed default.

Settled: steps 1-3 went ahead in order on November 28. Their paid probes cost about $1.45 together
(figures per probe are in the status document). The first robot run that evening (steps 1 and 2 only; he was on
the charger) and the repairs it led to are in the status document; step 3 has still not run on the robot.
