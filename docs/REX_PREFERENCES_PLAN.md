# How Rex develops a taste for things

December 12, 2026 · **Proposal** · Baseline `3172859`

**Goal.** Someone who lives with Rex should gradually come to know what he
loves, what he dreads and what he can't resist investigating. His face and
posture can give away his opinion before he explains it. Months later he
should still recognize the subject, have a reason for his view and be able
to change his mind.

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

## Three kinds of state

| Kind | Owner and lifetime | Example |
| --- | --- | --- |
| Character | Reviewed character material in source control. Learning cannot rewrite biography. | Rex defended the red “REMOVE BEFORE FLIGHT” tag as decorative. He might still take pride in it. |
| Acquired preference | V3 state owner, persisted across sessions with evidence and revisions. | A fascination with railway engineering that started during a conversation about steam engines. |
| Current feeling | Conversation and embodiment state, lasting a turn or a few seconds. | Apprehensive about today's repair despite generally enjoying upgrades. |

Keep **liking** separate from **interest**. A strong dislike can coexist with
intense curiosity. Confidence describes the evidence for a preference. It
doesn't determine how far a servo moves.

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

Use the existing [V3 SQLite store](../src/r3x/memory.py). Start with two tables.
Keep reviewed character defaults in code and resolve them by stable topic ID.

| Proposed table | Contents |
| --- | --- |
| `rex_preferences` | Stable ID, topic key, display label, scope, origin, stance, interest, confidence, reason, status, revision, first seen, last reinforced and last expressed. One current row per topic and scope. |
| `rex_preference_events` | Event ID, preference ID, source turn or experience, affected people and audience references, event kind, proposed change, decision, reason, time and resulting revision. Deduplicate retries by source and proposal ID. |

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

## Third milestone · Learn through the existing conversation

Give the model an optional structured proposal on selected reply tools. Start
with `respond_with_gesture` and `respond_with_intent` so `react` stays fast and
small. A proposal can nominate a topic, stance, interest, reason and a reference
to evidence already available this turn. A new topic starts as a candidate.
Keep ordinary prose available without mandatory metadata.

The state owner validates the source, scope and current revision. A proposed
opinion based on what Rex says waits for that phrase to finish. A claim based
on doing something needs the corresponding executor receipt. A topic mentioned
by a person alone supplies no evidence that Rex likes it. Keep the first version
conservative about which turns can teach him. Measure missed opportunities
before extending learning to other reply paths.

**Privacy and correction.** Begin with nonpersonal topics. Exclude opinions
about individual people, identity and sensitive personal traits. Keep private
sources and anything derived from them within their allowed audience. An
uncertain or changed audience loses access. Never turn a private anecdote into
a public reason. When a source is corrected or forgotten, remove dependent
events, reasons, pending proposals and planner context, then rebuild from
remaining evidence. A preference without evidence disappears. Recheck after
restart. Let Rex honestly say he doesn't remember how an interest started.

**Exit test.** Follow one topic across several visits. Verify that someone
else's enthusiasm stays theirs, Rex can disagree, new evidence can persuade
him, and a guest cannot recover the private origin by asking “Why?”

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
playback interruptions and servo refusals. Keep synthetic checks, saved-session
replay, live provider trials and supervised hardware observations separate.
Replay can test retrieval and timing opportunities. It cannot show what Rex
would have chosen with a different prompt or how the performance felt in person.
