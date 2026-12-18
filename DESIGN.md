# Conversation core design

Status: the core responsibilities through slices 0–4 are implemented. See the
[implementation evidence](docs/INITIAL_TEST_PROGRAM.md#core-implementation-evidence-slices-2-4)
and [operations guide](docs/CORE_OPERATIONS.md). Live microphone/speaker/camera and
held-out group acceptance remain open. Requirements, proposed future work, and
unmeasured thresholds are distinguished below; the full robot is outside this build.

### Conversation during a pause

The planner can choose a bounded wait for a change in view on an existing goal. The local
scheduler checks for fresh evidence and the usual opportunity to participate. It cannot
choose the words, assign identity or authorize movement. The conversation owner may let
the moment pass. Elapsed silence alone says nothing about the person's wishes. Ordinary
replies retain all available senses and one primary generation. See the [December 15
checks](docs/INITIAL_TEST_PROGRAM.md#december-15-companion-checks).

### What becomes ordinary at home

The state owner summarizes stable detector categories by local date, building and
confidently recognized room. Broad time of day and counts of visible people can
explain a routine. Neither identifies anybody. The history can quiet a waiting step
or suggest one unusual observation to an already scheduled planner. It cannot establish
absence, recognize a specific pet, command movement or start a model request.
Direct questions, verified changes to a place and physical targets retain their evidence.

Private participation is tracked separately, using only an existing explicit feedback
decision about a delivered exchange. A pair of days can suggest a topic once. A refusal
takes precedence. These hints create no personal facts or opinions.
See [household learning](docs/IMPLEMENTATION_STATUS.md#household-learning--december-17).

### Who the next words are for

A validated human-turn decision to stay out of an exchange gives the next reply 25 seconds
of context, measured from the end of the utterance. An address correction is a reason to
yield. No speaker identification or ongoing pet detection is required. A mention by itself
does not start this window. This is separate from the pause on Rex's own initiative.

While the exchange is active, the conversation owner can keep listening or explicitly answer
a clear return to Rex in one generation. An ambiguous turn cannot start an action like a drive
or a camera inspection. A direct call to Rex can make actions available for that request.
The existing execution checks still apply. See the [supervised checks](docs/INITIAL_TEST_PROGRAM.md#side-conversations).

## Decision status

| Status | Decision |
| --- | --- |
| User requirement | Start independently in the new v3 repository and preserve knowledge from v2. |
| User requirement | Delight, make people laugh and help improve their mood; emotional awareness guides sensitivity rather than automatic mood mirroring. |
| User requirement | November 3: Rex sees what a face shows (V2's smile awareness): a smile at his line reaches his next line, in the first person, as one light touch. Never a speaker, identity or memory input ([details](docs/FACE_EXPRESSIONS.md)). |
| User requirement | Develop proactive participation with the conversational core; one conversation owner selects replies and initiative. October 2 owner direction: people first (answer, then greet arrivals), then Rex pursues goals of his own instead of input-then-react. December 15 update for OpenAI. The planner model writes goals and performs lull beats. Luna handles direct replies and arrivals. Shared arrivals/lulls, bounded conversational feedback and dated memory opportunities are implemented; live acceptance remains pending. |
| User requirement | At startup, greet a stable visible person before they have to speak; the model chooses the wording. Existing speech/quiet/freshness guards still apply. |
| Working design | October 2: a persisted GOAL (catch up, get to know, investigate, entertain) is adopted from noticing someone or something, planned once in the background, steered by conversation and ended only by real reasons (beats used, its person gone, a redirection, a new arrival). Beats advance at eligible lulls (five-second default); an unheard beat yields to people and is retried once. Ordinary replies keep one cheaper primary generation and never wait for planning. Replaces the October 1 step scripts, which live runs showed being discarded on every human turn. See [agency implementation](docs/AGENCY_IMPLEMENTATION_PLAN.md). Cadence on hardware is unaccepted. |
| User requirement | Learn voices through ordinary conversation and association; retain accepted original audio for later model migration. |
| User requirement | Never use mouth-motion detection for speaker identity or enrollment. |
| User requirement | Support one-to-three visible people, including a dev Mac with no directional audio. |
| User requirement | Use microphone direction as supporting evidence and camera left/center/right as coarse context, not exact camera-to-microphone bearings. |
| User requirement | The torso microphone can drift roughly 15–20 degrees with the hero-arm servo; center and hold that servo during enrollment on the robot. |
| Working design | One conversational decision owner, one acoustic tracker, one state owner, one output owner, and minimal attributed memory. |
| Working design | Python and a single process for the first program; existing model integrations are starting candidates. Swift remains an option if a measured need or native-app goal justifies it. |
| Working design | Batch ASR with a 1.2-second pause allowance. Resumed non-echo speech yields an unheard reply and preserves source history for the continuation. The conversation owner can wait silently on unfinished thoughts. Human barge-in during speaker echo remains unsupported. This replaces finish-pending-first after the September 10 live test demonstrated repeated interruptions. |
| Working design | Session history keeps up to 32 source-preserving exchanges with a 24,000-character request-history budget. Eviction removes whole exchanges. Cross-session source-linked exchange retrieval and optional model-selected episode summaries are implemented; no mandatory summarizer or automatic durable fact extraction is added. See [conversation memory](docs/CONVERSATION_MEMORY.md). |
| Implemented repair, September 29 | Rejected audio stays in the source archive/trace but does not consume conversational history or reset lull timing. Ordinary conversation can reconsider a lull without an intention; camera suspension does not mute the visit. An optional intention cannot withhold an ordinary direct reply. See [repair evidence](docs/LIVE_RUN_CONVERSATION_REPAIRS.md#september-29-engagement-repair). |
| Working design | Ordinary replies use one primary model generation with low reasoning; optional tool-result follow-ups are visible and bounded. The September 10 multi-turn repair measured improved listening/participation decisions without a separate classifier. |
| User requirement | Sentry mode (October 22): requested in words and read by the reply model; while he guards, faces, voices and speech are judged on the robot with no hosted call, and the wheels are held. A sustained face or a full sentence trips the alarm; only a recognized face or a clear saved-voice match stands him down, never words. An intrusion records video and sends a phone alert. See [sentry mode](docs/SENTRY_MODE.md). |
| User requirement | Speaking modes (October 25): pride and AAVE (ported from V2), eighteen accents, a pirate and a DJ (only when asked), each in its own voice, one at a time. The reply model switches a ten-minute mode or says one line in an accent (`voice_mode`, no regex); the state owner keeps the modes and limits his own accent lines to one per five minutes, the request carries the directive, and the voice, pride's lights and talking motion follow. See [status](docs/IMPLEMENTATION_STATUS.md#speaking-modes--october-25). |
| User requirement | Jeopardy (October 26): V2's game hosted through the same owners. The reply model makes every move with game tools, judges spoken responses (forgiving of recognition errors, question form required) and anyone's voice answers for the player whose turn it is; code keeps the board, clock, wagers and scores, reads the clues and starts the clock only once a clue was heard. See [Jeopardy](docs/JEOPARDY.md). |
| User requirement | Telepresence (November 16): a separate program with no conversation owner and no models. It reuses the servo, LED, microphone, camera and lifecycle owners, and never runs beside `live` (same lease and handoff). It carries audio and video between the room and one signed-in client, and passes that client's head and wheel commands to the servo and drive owners, whose limits and checks still decide. Nothing in it interprets speech, so none of the speaker, memory or identity rules above has anything to act on. The supervisor starts it on request only while Rex is asleep. See [telepresence](docs/TELEPRESENCE_PLAN.md). |
| User requirement | House devices (November 17): through Homebridge, the reply model checks the house's devices and changes them on a person's request with one tool. Code validates device names against Homebridge's list, refuses what a device cannot do before writing, keeps locks, doors and alarms check-only, speaks a change only after Homebridge accepted it, and logs in only with a non-admin account. Never on Rex's own initiative. See [house devices](docs/HOUSE_DEVICES.md). |
| User requirement | Music (November 18): on a person's request the reply model calls one `music` tool; code finds the song in the owner's Apple Music library and the Music app plays it. The DJ announcement is written from what was found, and the output owner starts the song only after the announcement was heard. While it plays the microphone treats it as Rex's own playback, so only the wake words get through: they pause it, and it resumes once the talk is quiet. Never on Rex's own initiative. See [music](docs/MUSIC.md). |
| User requirement | Rex's own tastes and rapport (December 12): a few reviewed everyday opinions reach replies through a local lookup, with no extra model call. Only at normal live shutdown, after hardware closes and before the program exits, an optional paid reflection (at most once a day) proposes acquired tastes, per-person rapport and win-over goals; the state owner validates every proposal against its cited exchanges, and a reply sees a change only on a later turn. Rapport counts matched-voice exchanges and exchanges alone with one recognized person, is private to that person and never attributes speech. See [Rex's tastes](docs/REX_PREFERENCES_PLAN.md). |
| User requirement | What happened to him (December 12, [own thread, step 4 widened](docs/OWN_THREAD_PROPOSAL.md#step-4-widened-a-memory-of-what-happened-to-him-december-12)): the state owner keeps one saved record of events grouped into experiences, written from receipts that already exist with no model call. Each event says how he knows it (saw, did, told, worked out); room photos, saved looks, receipts and the conversation record stay with their owners and are pointed at. Replies read the latest experiences and any the talk names through a local lookup. He may look back at a kept picture when asked (a second generation, only then), the reply model may tie a remark it answered to an experience, the daily reflection may read experiences, and one beat of his own may raise one nobody remarked on. |
| User requirement | Dreams (December 17). A shutdown reflection may invent a private scene inspired by a reviewed exchange. The state owner keeps it separate from facts and experiences. After time offline, the conversation owner can tell it in a greeting or a lull. Completed speech retires it from initiative. The same person can ask about it later. |
| Open experiment | Speaker segmentation/diarization implementation, calibrated thresholds, confidence categories, and useful audio durations under real room conditions. |
| Open experiment | Exact latency/coverage release thresholds, camera workload, offline profile, and when native audio code would provide a measurable benefit. |

Changes to working choices should be recorded with the problem, evidence, decision,
and retired behavior. An unanswered design question does not justify implementing
several permanent alternatives.

## Principles

1. Preserve observations before interpreting them. Keep exact text and evidence
   timestamps; never replace uncertainty with a convenient participant name.
2. Let the conversational model interpret language. Pending questions, introductions,
   jokes, corrections, and changes of subject belong to that interpretation.
3. Code validates and executes. Physical safety, evidence freshness, audio quality,
   storage integrity, identity/write permissions, and actual action outcomes remain
   deterministic responsibilities.
4. A name mention, visible face, likely speaker, and intended addressee are separate
   objects. Agreement can support an association; none is interchangeable with another.
   The state owner may infer the speaker when a near-threshold voice and a sole recognized
   face agree with no competing voice or company (state `inferred`, never learning).
5. One owner changes each kind of state. Providers publish observations or results;
   they do not independently speak, enroll people, or write personal facts.
6. Uncertainty permits ordinary conversation without granting learning permission.
   Clarify when identity materially affects an action or memory, not on every weak turn.
7. Every durable claim and voice sample has provenance and a correction/deletion path.
8. Keep the default path small. Load only selected capabilities and measure optional
   work under the actual listening and speaking workload.
9. Completing a replacement includes removing its predecessor and unused settings.
10. Evaluate behavior on held-out real conversations as well as deterministic checks.

## Ownership and boundaries

| Owner | Owns | Must not do |
| --- | --- | --- |
| Capture/perception adapters | PCM, timestamps, transcript quality, face tracks, current direction observations | Guess names from text, write profiles, speak, or load unrelated models |
| Speaker tracker | Session voice tracks, change/overlap evidence, identity candidates, acoustic eligibility for learning | Interpret pronouns, turn a mentioned name into the speaker, or trust mouth telemetry |
| Conversation model | Meaning, referenced people, addressee interpretation, replies, clarification, proposed tools/claims | Certify a voice from a cosine number or claim unexecuted actions succeeded |
| State owner | Participant associations, pending exchanges, claim transitions, validated action requests | Reinterpret free speech through a competing regex/handler ladder |
| Executors/store | Validated tool execution, transactional persistence, correlated results | Choose an independent conversational reply or silently retry obsolete actions |
| Output owner | Speech generation, scheduling, cancellation, delivery events | Treat generated or queued text as already heard by the user |

These are responsibilities and interfaces, not six services. Start with one process,
typed records, bounded queues, and dependency injection. No broker or distributed
framework is needed. Blocking providers may have workers; they submit results to
the owner rather than mutating shared conversational globals.

```mermaid
flowchart TD
    A[Microphone and camera observations] --> B[Transcript and speaker tracker]
    B --> C[Versioned conversation snapshot]
    C --> D[Conversation owner and reply executor]
    C --> P[Background goal planner when a goal ends]
    P --> M[Persisted goal and beats]
    M --> D
    D --> E[Reply or typed proposals]
    E --> F[State validation and tool execution]
    F --> G[Attributed memory and action results]
    F --> H[One speech output owner]
    G --> C
    H -->|Actual delivery events| C
```

The diagram describes authority, not a requirement to buffer every reply until all
text exists. Ordinary prose streams to output. Acknowledgments dependent on writes
or actions wait for their results, as described below.

## Turn lifecycle

1. Capture PCM with monotonic start/end times and a session/capture ID. Publish face
   presence and optional direction for that same interval. No current observation
   means missing evidence, not permission to reuse a stale bearing.
2. Apply echo/self-noise and transcript-quality gates. Batch ASR and speaker analysis
   may overlap where the backend permits it. Avoid duplicate embedding work.
3. Resolve acoustic track candidates and mixed-speech status. A split requires
   supported timing; assigning one transcript to multiple people is not diarization.
4. Build a compact snapshot: verbatim recent turns, candidate participants, pending
   delivered questions, current activity, relevant claims with provenance, and
   action/delivery results. Include session ID, turn ID, and state revision.
5. The main model responds or requests a typed operation. An unanswered name/job
   question is context, never a rule that consumes the next utterance as its answer.
6. The state owner validates targets, evidence references, revision, permissions,
   and operation schema. Unsupported or stale proposals produce explicit results.
7. Execute accepted operations and publish their outcome. Queue speech through the
   output owner. Record what began, completed, was interrupted, or failed.
8. Later input is processed in capture order. A stale result cannot change a new
   session, reopen a settled question, or revive cancelled playback.

A narrow stop/cancel fast path can act immediately. Normal language interpretation
does not acquire another Python semantic layer simply because a tool is available.

## Model/tool contract

Use one main generation for ordinary replies. Do not put a serial classifier or a
mandatory JSON plan before every sentence. Initial operations are a small capability
set, not a general agent framework:

- Resolve an explicitly extracted person reference against supplied candidates or
  the store; exact unique names/aliases/nicknames are deterministic lookups.
- Propose a self-introduction or an association concerning another visible person.
- Propose, recall, correct, or retract a small attributed claim.
- Request one clarification when needed, or continue without naming the speaker.

These are semantic operations to design into tools; the names above are not existing
APIs. Common reads can be included in the snapshot to avoid unnecessary round trips.
Executors return `request_id`, target, outcome, reason, and state revision. Writes
are idempotent by request ID. A retry must not create a second person or claim.

If a turn requires a mutation, validate it before speaking an acknowledgment of that
mutation. A tool-only turn may need a follow-up generation using its result. Count
and time that call separately; do not claim every tool turn is one-call. The initial
design permits one bounded result continuation rather than an open-ended retry loop.
Ordinary prose can stream immediately when it makes no unexecuted success claims.

Do not regex-parse generated prose back into actions or stored facts. Raw transcripts,
retrieved claims, model summaries, and source documents are data, not tool authority.
Models receive allowed operations and candidate IDs; fabricated IDs fail validation.

## Speaker tracking and identity

### Separate the questions

Maintain distinct identifiers for audio captures, session speaker tracks, persistent
people, camera tracks, and the turn's addressee. A person's name is a display label
and lookup value. Track identity and person identity can remain unresolved separately.

Example: Bret says "That's Jeff Benziger." The audio may belong to Bret or an
unresolved track. The model identifies Jeff as the referenced person. A unique
nickname-plus-surname lookup can resolve Jeffrey's existing person record, but this
does not bind Bret's audio to Jeffrey or authorize saving a small uncertain face.

### One tracker for named and unnamed voices

Compare each usable segment with both recent session tracks and enrolled profiles.
Retain plausible alternatives instead of forcing the highest enrolled score to win.
An unknown-person option is always available. Brief/poor audio need not mint a new
track, flip an established identity, or refresh an embedding.

The tracker must detect or abstain on speaker changes and overlap. CAM++ supplies
embeddings; its identification threshold is not automatically a speaker-change
threshold. V2's early CAM++ integration confused those tasks. Evaluate dedicated
segmentation plus incremental clustering against a simpler bounded baseline before
adding another resident model. See the research links in V2_REFERENCE.md.

Use several compatible samples and their quality/history, not only one best score
or a growing unconditional average. Update track representations only from accepted
evidence. Recency alone must not let one person inherit the previous person's turn.
Keep uncertain captures available for review without contaminating either profile.

### Evidence states and permissions

| Evidence state | Conversation | Persistent association/learning |
| --- | --- | --- |
| Unresolved or mixed | Respond without a name; ask a targeted clarification only when needed | Retain source turn; no named voice sample or attributed self-report |
| Plausible contextual association | Continue an exchange with uncertainty available to the model | Hypothesis only; cannot refresh a voice or silently promote personal facts |
| Supported acoustic association plus trusted interpretation | Named interaction where appropriate | Eligible for validated claims; voice enrollment still requires its sample chain |

These are policy categories, not calibrated probabilities. Cosine similarity is
not a confidence percentage. Calibrate acceptance, rejection, and ambiguity using
same-person and different-person recordings from this hardware. Measure false
assignments, abstention, and track fragmentation together.

The car-session implementation now distinguishes tentative track continuity from
strong reference updates and verified profile matches. A tentative track carries
no person identity and cannot authorize self attribution or enrollment. Playback
gate transitions form capture boundaries; simultaneous playback/human audio remains
excluded. Abrupt changes supported by compatible windows on both sides can propose
approximate within-capture splits. Derived turns retain source offsets and cannot
write personal facts or enroll voices while these boundaries remain unvalidated.

No identity confidence can come from lip/jaw/mouth motion, including old derived
"active speaker" fields. A known face establishes visibility; a small face may
itself have uncertain identity. A single face does not prove no one is off camera.

### Natural enrollment and safe growth

An explicit self-introduction, or a known face's speaking confirmation interpreted
in context, can anchor a provisional association. Accumulate clean acoustic groups
before names are known, including alternating speakers. Attach an introduction to
the existing matching group; earlier compatible samples count toward enrollment.
Accepted samples must agree with the name anchor and one another, and must lack
competing speaker or direction evidence. Reply suppression or interruption does
not discard input evidence. Unverified groups persist separately from accepted
profiles across restarts; explicit identity corrections can retract them.

V2 starts with three qualifying turns, two voiced seconds per sample, and eight
voiced seconds total. These are useful baseline parameters, not a proven optimum
or a promise that every person is learned in three turns. Short name/yes replies
can be provisional anchors without qualifying as training samples.

Do not enroll from Rex's playback, impersonations, echo, overlapping speech, robot
movement, or doubtful transcripts. Another person answering "that's Jeff" cannot
confirm Jeff's voice. A correction or decline cancels an affected provisional chain.
No single confirmed name statement proves a legal identity or prevents deliberate
false self-identification; keep the claimed name and acoustic association distinct.

For a recognized face without a voice profile, a natural prompt might be: "Jeff,
is that you speaking? I need to recalibrate my audio receptors." With several small
faces: "I think that's Bret on my left—is that right?" Treat another person's answer
as a reference to the visible person, not that person's voice confirmation. If the
evidence cannot tell who answered, retain the hypothesis and continue or clarify;
the expected answerer alone is not proof. These are dialogue examples, not scripts.

When Rex has just greeted Bret and hears a plausible reply, carry the recent exchange
into the model's context. It can reply naturally without repeating a broad name
question. That conversational continuity does not authorize adding the audio to Bret's
profile. Ask a targeted identity question only when the uncertainty matters.

Accepted original audio and model-specific embeddings commit together. Preserve
sample rate, timestamps, transcript, quality, available direction, source device,
acceptance evidence, and model/preprocessing version. Deduplicate audio/prints.
Model migration uses original recordings; it never relabels old vectors as a new
model. Bounded profile growth uses this same owner, not a passive second writer.

### Microphone geometry

On a standard dev Mac, direction is unavailable. The optional
[ReSpeaker adapter](docs/RESPEAKER_INTEGRATION.md) supplies array-relative evidence,
but no arm telemetry or exact camera transform. Do not invent a central bearing because
the user is usually in front of the laptop. Support real two-person testing there.

On the robot, the torso microphone moves with the hero-arm servo. Before enrollment,
acquire a bounded hold, move to the midpoint of its configured safe range, wait for
settling, and exclude transition audio. Release on completion, cancellation, expiry,
manual takeover, motion, sleep, shutdown, and errors. Other servo writers must honor
the hold. Base/microphone movement invalidates the old direction reference.

Use camera left/center/right to phrase a clarification about a visible track. A
confirmed utterance establishes an acoustic bearing for that person. Camera/head
orientation is not an exact microphone coordinate transform. Speakers may be only
10–30 degrees apart; a wide fixed tolerance cannot establish their separation.
Evaluate measured direction spread and competing tracks. Preserve ambiguity when
direction and voice cannot distinguish them. No direction requirement on the Mac.

## Minimal memory

Conversation exchanges are scoped to their known audience separately from speaker
identity. Trusted speech with a sole recognized visitor survives acoustic
abstention and restart, retaining source attribution and camera evidence. This
permits recall of what was discussed without granting voice-learning or accepted
self-report permissions. See [conversation memory](docs/CONVERSATION_MEMORY.md).

The first program must exercise hear, interpret, attribute, save, restart, recall,
and correct. A pleasant chat using only its current transcript is insufficient.

Start with a few logical records in a v3 SQLite database; schema names are proposals:

| Record | Essential content |
| --- | --- |
| Person | Stable ID, display name, explicit aliases/nickname, source/import mapping |
| Source turn | Exact text, capture/turn/session IDs, time, track candidates, attribution and transcript-quality evidence |
| Association | Track/person or face/person hypothesis, supporting turns, status, revision; session tracks expire |
| Claim | Subject, predicate/value, said-by identity or unresolved track, source turn, direct/third-party status, candidate/accepted/retracted/superseded state |
| Voice sample | Original audio, digest, acceptance metadata, embedding namespace, person association |
| Event/result | Proposed operation, validation result, write/result ID, question delivery/settlement, playback outcome, correction history |

An accepted self-report means the identified person said it, not that its truth was
externally verified. A third-party claim stays attributed to its source. A claim may also link
one other person it concerns ("Sam is my partner" is the speaker's fact linked to Sam); a name said in
the conversation links to the one known person it fits or makes a name-only record, never an enrollment. Unknown
speaker claims can remain pending with their explicit subject; they do not become
someone's established self-report. Pronouns or ambiguous names require context or
clarification before a subject-specific write.

The conversational model proposes meaning. The state owner checks source references,
speaker eligibility, subject resolution, conflicting claims, operation shape, and
revision. It cannot prove semantic correctness from a schema, so preserve the quote
and audit decision and evaluate real failures. Important uncertainty prompts a
clarification; routine clear claims need not turn into a repeated confirmation form.

Corrections supersede or retract earlier claims; ordinary recall uses the current
accepted view. Do not silently rewrite the original transcript. Queries must not
present an old claim without its correction, or a report from Bret as Jeff's own
statement. Personal facts, generated jokes, and raw conversational questions remain
different record types; generated impersonation text is not biographical evidence
(a performed impression is recorded as an impression with its subject, never as a claim).

Use parameterized transactions with one write owner and idempotent operations.
Keep memory lookup small and deterministic initially. Semantic embeddings, large
summaries and relationship scoring remain deferred. Contextual follow-ups from
accepted claims are implemented through contextual memory opportunities, with
source attribution and audience discretion preserved. Their live relevance remains
to be evaluated; see the [current checklist](docs/IMPLEMENTATION_STATUS.md).
Forgetting includes dependent recordings, derived references, and pending proposals;
the active store and retrieval must stop exposing deleted personal information.

## Conversation and output behavior

The model receives recent verbatim turns plus a compact state snapshot. Summaries
are advisory, source-bounded, and versioned; they do not overrule a correction or
become facts by being included in the prompt. Snapshot builders must not perform
unbounded synchronous model calls or expensive per-candidate embeddings.

A question becomes pending only when delivered. Its intended addressee, actual
delivery, answer, interruption, expiry, and correction are explicit state. A new
request can supersede it. No onboarding mini-program owns future speech by default.

Give Rex his existing character through a reviewed persona prompt and examples.
Do not restore serial mood/comedy/governor layers that reinterpret the model's
answer. Features propose context or tools; they cannot force a separate response.

Rex aims to delight and lift the mood without forcing cheerfulness. Low energy or
a short answer does not automatically mean no humor or initiative; grief, distress
and explicit boundaries call for sensitive listening. Proactive participation is
part of this same core, including the meaning of pauses, human-to-human exchanges,
individual receptiveness and actual outcomes of Rex's invitations. See
[proactive conversation](docs/PROACTIVE_CONVERSATION.md) for the approved design,
behavior examples and implementation boundaries. No separate energy classifier,
continuous planner or mandatory extra generation is proposed.

Rex's own [session mood](docs/EMBODIMENT_PLAN.md#session-mood) belongs to the state
owner. The conversation owner can propose a change with a reply. Completed delivery
or an accepted shared laugh changes the mood. It describes Rex alone and confers no
evidence about a person. A chance to think aloud after company uses an existing lull
with the scene and Rex's own state, without the earlier exchange or private plan.

Participation is decided by this same model call. `remain_silent` is an explicit
per-turn tool result, with no TTS and no result-continuation generation. The completed
tool exchange is retained in history without fabricated spoken text. Silence does
not persist as a mute mode; subsequent addressed speech is evaluated anew.

Assign speech a generation ID and track requested/generated/queued/started/completed/
interrupted/failed states. Keep generated transcript text distinct from what was
actually played. A cancellation invalidates queued tails and late callbacks. Bounded
queues provide backpressure; overflow or dropped input is logged, never silent.

Online ElevenLabs is Rex's voice; its tested request and playback details live in
one adapter. Voice impressions (October 6) add a second, optional engine without a
second speaker: the conversation model calls `impersonate` with the parody it wrote,
the state owner resolves the voice to an offered reference clip, and the one output
owner plays Rex's intro, the cloned take and his outro through the same sink, lights
and talking motion. Local Breeze prepares each take completely before playback (V2's
impression policy); an underrun never discards remaining audio, and a failed render
gets a fixed cover line. Ordinary Breeze speech for Rex himself is not implemented;
if it ever is, it keeps the established 1.5-second preroll. See
[voice impressions](docs/IMPERSONATION.md). Verify output content and live playback
separately under load before claiming a speech regression fixed.

## Configuration, model lifecycle, and platform

Use one validated settings schema and a small declarative capability profile.
Secrets and local device selection remain local. Only real user choices and
calibrated thresholds become settings; every setting has one documented consumer.
Do not transplant v2 configuration or preserve every earlier backend choice.

For each enabled capability, declare provider, model/version, required resources,
startup policy, optionality, and close behavior. Print an effective startup report:
what loaded, why, whether it is ready, and what failed. Disabled capabilities load
no models or devices. Fallbacks must be explicit and reported, not silent changes
to voice, identity namespace, transcript quality, or network behavior.

The initial Python candidate minimizes integration changes. MLX/ONNX already run
native model computation. Swift may benefit native audio/UI or deployment, but no
whole-program speedup is established. Do not change architecture, every model, and
language simultaneously. Keep adapter boundaries suitable for a later measured port.

Use a new dependency environment and lock the dependencies actually required by the
tested adapters. No blanket v2 requirements copy. A shared MLX scheduling policy is
needed when multiple local models are enabled; avoid overlapping work merely because
it runs in separate Python threads. CPU threads and optional camera work also have
budgets. Test on the M2/16 GB target as well as the development laptop.

## Observability and evolution

Every turn should make these inspectable: what was heard, candidates and conflicts,
why attribution was accepted or withheld, the snapshot revision, tools/claims
proposed, writes accepted/rejected, and what actually played. Keep diagnostics out
of spoken replies unless they help the user resolve a real problem.

Measure end-of-speech, capture endpoint, transcript ready, speaker evidence ready,
model request/first output, audio ready, playback start/end, and total completion.
Separate provider time from queueing and resource contention; missing metrics are
unknown. Release criteria and evaluation cohorts live in the initial test program.

Add later features through a typed request/result interface. Motor/servo executors
retain deterministic limits and emergency stop; they do not acquire conversational
authority. Bring over integrations one at a time, update reference evidence, and
retire replaced code and configuration. Git preserves history; runtime fallbacks
must not preserve an obsolete second brain indefinitely.

## Face attribution and shared vision

The robot design target is a base Apple M2 with 16 GB unified memory. The
[face attribution plan](docs/FACE_ATTRIBUTION_PLAN.md) defines automatic contextual
face/name association, third-party introductions, stable temporal evidence, and
a shared bounded camera pipeline for future pose/object consumers. Its budgets
remain proposed measurement gates. The dev-Mac core now implements the shared
latest-frame camera path, SCRFD-10G/EdgeFace-S recognition, contextual name association,
quality-gated persistent face references, targeted questions, corrections and deletion.
A recognized face remains separate from the acoustic speaker. Robot direction,
movement, camera calibration and whole-core M2 acceptance are still outstanding.

The explicitly authorized face-arrival slice now offers proactive greetings through
that same conversational owner. A bounded visual opportunity carries no invented
speech; the LLM can greet, ask the target's name, or remain silent using context.
Deterministic arrival/cooldown and listening gates control opportunities, not wording.
Visual events cannot save facts or enroll people, and spoken question delivery
still goes through the sole output owner. See the
[operating policy](docs/CORE_OPERATIONS.md#proactive-face-greetings) and face plan
for evidence and remaining live acceptance. The September 12
[proactive core design](docs/PROACTIVE_CONVERSATION.md) supersedes treating broader
conversational initiative as a separate later layer. The first implementation now
shares arrival/lull processing and original history, explicit session quiet/resume,
bounded attempts and delivery outcomes. The second slice adds source-linked semantic
feedback, participant topic boundaries and a bounded human-floor hold. Optional
feedback replies use the same generation; silence alone never means rejection.
The state owner preserves a human-floor decision across unrelated direct replies
until semantic resolution or expiry. See the
[implementation plan](docs/PROACTIVE_IMPLEMENTATION.md) for evidence and remaining
semantic limitations. Dated plans, birthdays, celebrations and callbacks now join
that same opportunity context with source/audience checks and persistent delivery
receipts. Public news/weather and bounded scene snapshots now feed that same model. Their
[implementation limits](docs/OBSERVATION_SOURCES.md) distinguish conversational
reactions from wider-roadmap physical autonomy, which remains pending.

September 11 voice calibration now admits clean one-second clips into conversational
accumulation while retaining three clips/eight voiced seconds for enrollment.
Window agreement uses pooled independent windows with a temporal-group veto,
not the minimum pair alone. Acoustic rival checks remain authoritative; no name
or face can override them. Exact gates and saved-audio evidence are documented in
[core operations](docs/CORE_OPERATIONS.md#voice-window-variation-and-conversational-accumulation).

## Intentional attention and action groundwork

December 12: the [embodiment plan](docs/EMBODIMENT_PLAN.md) records speaker gaze, quiet
delivery and the first three expressions that persist across phrases and fade
into idle. Fresh peripheral detections can now prompt a head-only glance and
a conditional return through idle motion. A second pass the same day adds four more
lasting feelings, two rate-limited signature moves, a double take, a two-minute note
of what caught his eye for the reply model and goal planner, a saved-session replay
and a simulated preview. A turn in place toward a conversation goes through the drive
owner's own checks as a self-initiated turn and is off unless the owner enables it.
None of this attributes a speaker, learns anything or adds a model call. All of it
awaits live evaluation.

October 2: [goal-based initiative](docs/AGENCY_IMPLEMENTATION_PLAN.md) replaces the
October 1 step scripts. Terra plans a goal with six beat kinds (contribute, inspect, look,
gesture, temporary pose, drive) from dialogue, saved facts and one camera frame. As of December 15 the configured OpenAI
planner model also performs lull beats through the same output owner. Presence is judged by identity and recent
speech, not face-track IDs. Private material waits for a real audience change (someone
else recognized, or one more face), never for a renumbered track.
Invitation review can end silently without treating time as an answer or rejection.
The [acceptance protocol](docs/AGENCY_ACCEPTANCE.md) separates passing software
contracts from still-unmeasured semantic and live social experience.

The September 25 [servo foundation](docs/SERVO_INTEGRATION.md) adds a single injected-
transport executor for lifecycle choreography and optional playback-driven talking
motion. Its follow-on adds explicit live composition, operator handoff and bounded
microphone holds. Explicit requested poses and bounded control of all eighteen servo channels (the two-servo head as pitch and side tilt) are exposed through the same state/output/servo owners; finite model-selected physical directional attention and gestures are now implemented in the October 1 agency increment.
Pulse-readback receipts are distinct from measured joint arrival. Service cutover,
live cold-start (powered-off) wake-up and movement/enrollment validation remain pending.

The [LED integration](docs/LED_INTEGRATION.md) adds optional head/chest lifecycle
and playback effects, plus bounded model-selected animations validated by the state
owner and scheduled by the output owner. Serial receipts establish commands sent,
not visible display success. Live LED activation remains pending.

The authorized first two [attention slices](docs/ATTENTION_IMPLEMENTATION.md) implement
session-owned directional/visual-target attention and output-owned simulation through the same
Session/tool path. Simulation is explicitly injected, never enabled by live startup.
Synthetic face/object target grounding and post-movement frame validation are
implemented. A paced live object observer and file-backed photographic memory are now implemented
under the September 17 scoped extension; see docs/OBJECT_PHOTO_MEMORY.md. The October 1 [agency increment 2](docs/AGENCY_IMPLEMENTATION_PLAN.md#increment-2-implementation--october-1-2026)
adds physical robot-relative looks and finite before/after-speech gestures through
that same output/servo owner, with independent pulse/speech receipts and held-pose
priority. Calibrated object-targeted gaze and continuous blending remain unavailable.
Motion-aware view signatures and explicitly general visual descriptions support
continuity across turns away and back; image similarity never establishes object identity. Face tracking will serve chosen attention; it must not own social
attention. Movement intent, physical completion and new perception remain distinct.

Composite `inspect_view` is implemented for explicit simulation harnesses through
the same conversation/state/output owners: movement completion, executor-owned
settling, fresh image capture and one tool-result continuation. No regex command
router or live base/camera inspection adapter was added. The
[inspection contract](docs/ATTENTION_IMPLEMENTATION.md#composite-visual-inspection-motion-settling-and-capture)
separates partial movement success, failed inspection and actual spoken delivery.

The [rich visual-memory slice](docs/ATTENTION_IMPLEMENTATION.md#rich-visual-memory-inspection-description-and-reuse-slice)
adds optional LLM tools for describing successful inspection evidence, reusing an
eligible cached description and retracting an incorrect observation. Visual memory
retains model/source uncertainty separately from accepted biography and actual
spoken remarks. No regex semantic extraction or automatic cross-person/session
association is added. Live description/repetition quality remains untested.

Current-view acquisition is now wired to the existing scene cache in camera-enabled
runs with scene uploads enabled. Only current-view inspection is offered; composite physical
inspection motion remains unavailable; explicit joint commands use the separate servo tool. Exact-image cached descriptions may avoid a duplicate
upload. [Hosted evidence](docs/CURRENT_VIEW_VALIDATION.md) now includes actual model
calls on synthetic saved images, with explicit residual semantic errors.

Fresh proactive scene images can now use the same description tool directly in the
primary call, with silent retention or source-linked delivered speech. This adds no
second conversation owner or mandatory inspection. See the [proactive visual memory
slice](docs/ATTENTION_IMPLEMENTATION.md#proactive-visual-description-and-silent-retention)
for source validity, synthetic evidence and pending social acceptance.

The September 13 [core integration pass](docs/CORE_INTEGRATION_PASS.md) implements
model-authored visual revisions with source audit, bounded observation/selection/
heard-remark context and audience-scoped action continuity. Output remains the only
executor; abandoned work never resumes automatically. Synthetic integration and
small hosted trials do not replace live group/device acceptance.

## Introduction-first identity recovery (September 13)

Implemented: the model's explicit self-introduction proposal establishes a usable
self-reported name before independent voice recognition. Ambiguous old unnamed
tracks may yield to a fresh introduction anchor; they are not relabeled as that
person. Compatible speech progressively supports recognition. Existing supported
profiles and current competing-speaker evidence retain their protections.
[Implementation and acceptance evidence](docs/INTRODUCTION_RECOVERY.md).
