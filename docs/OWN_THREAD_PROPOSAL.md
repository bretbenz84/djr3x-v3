# Rex's own thread (proposal)

Status, November 28, 2026: **steps 1-3 are implemented in software**
([step 1](IMPLEMENTATION_STATUS.md#why-he-did-that-a-reason-with-every-move--november-28),
[step 2](IMPLEMENTATION_STATUS.md#what-hes-up-to-his-own-thread-on-every-reply--november-28),
[step 3](IMPLEMENTATION_STATUS.md#one-act-several-parts-moves-with-a-trip--november-28)); step 4 remains a proposal. It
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

Settled: steps 1-3 went ahead in order on November 28. Their paid probes cost about $1.45 together
(figures per probe are in the status document). The first robot run that evening (steps 1 and 2 only; he was on
the charger) and the repairs it led to are in the status document; step 3 has still not run on the robot.
