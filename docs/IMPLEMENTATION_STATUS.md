# Current implementation status

Updated December 31, 2026. This is the consolidated
checklist for current scope.
The linked plans retain dated implementation history and test results. An earlier
slice's limitations or test count do not describe the final implementation.
Documentation does not authorize new hardware operation or feature expansion.

## Room sounds in conversation — December 31, 2026

[Room listening](ROOM_SOUNDS.md) now offers 71 CED-Tiny labels to replies and the director,
superseding October's logging-only behavior. No extra model, speech turn or new recording category.
Synthetic checks cover suppression, expiry, a normal question about a bang, a spontaneous line
through the production scheduler and the requests prepared for both reply providers. All 71 class IDs
match the installed label file. The first live playback exposed an overly broad motion veto.
After narrowing it, offline replay of the saved doorbell with CED-Tiny reached the scripted writer.
Live responses and accuracy across labels remain unverified.

## Twenty Questions and interrupted speech — December 28

When Rex guesses a person's object, each completed question now has a number,
the source turn, and space for the answer and its source. The board follows
the same private audience and session as the game. A rejected guess stays
in play. The twentieth question must be a guess. A repeat request leaves
the current question open. [Short-answer review](VOICE_CHECK.md) is confined
to the pending question. The conversation owner still judges the meaning
of an answer, a change of subject or an explicit request to quit.

ElevenLabs reads now run separately from playback. A cancelled request can
finish its network wait without keeping the output owner or sending later
audio. There are two reader slots and three buffered chunks per request.
If both readers are still blocked, another request reports `TTSReadersBusy`.
An output stall now logs stack function names. The failed session did not
include a thread stack, so the exact blocking operation remains unknown.

Synthetic checks in `tests/test_twenty.py` cover a complete game, early win,
duplicate repair, interruption before audio, cancellation before headers
and during a read, and the following turn. Live acceptance remains open.

## On-device transcription — December 27

Live and replay use Fluid Speech Pro 8-bit. [M2 results and limitations](ASR_COMPARISON.md)
cover all 252 saved captures, the strict stop path, the playback split and the shared
MLX cache. A saved drive-noise stress test regressed from 29/60 to 20/60 stop detections
on repeated mixes of two source clips. Live acceptance remains open. The blocked-I/O
suite ran 3,104 tests with 15 skipped. All 79 focused checks passed after adding the
worker thread regression test. No live hardware or hosted inference was used.

## Conflicting turn readings, spoken names and requested jokes — December 26

The return from the tree accepted 184.2° from the gyro and 84.7° from the wheels, then rolled
0.62 m before the clearance check stopped it. This supersedes the earlier diagnostic-only handling.
A finite turn now ends the plan if the readings differ by more than the greater of 20° and 25% of
the allowed turn. From 75° up, both readings are required and a completed turn must be within
15° of the intended rotation. On these turns Rex also checks for a conflicting pan across a
continuous sequence of overlapping camera views when available. A weak or incomplete visual
sequence gives no estimate. A camera estimate can veto motion but never override disagreement.
An uncertain turn drops the return path and precludes a same-request retry. Tight return stops
record the clearance that actually tripped the guard. The firmware and calibration are unchanged.
A sensor conflict may still leave Rex facing the wrong way. Neither instrument establishes the
physical angle on its own.

Both providers now distinguish a word in a request from the speaker's name when addressing
someone or correcting a mistake. A camera answer also suppresses a copied single capitalized
word at the end of a comma-delimited request when echoed as a form of address. This changes
playback only. It neither identifies anyone nor corrects the original transcript.

Requested jokes now get a short selection of the current audience's eligible callback moments.
A recent unfinished trip, search or turn can also supply one setup for the same private audience.
That setup expires after ten minutes or leaves rotation after a delivered joke. No extra model
call, raw drive receipt, private destination or transcript archive is needed for this setup.

Synthetic coverage in `test_journey`, `test_drive_session`, `test_all_joint_commands` and
`test_jokes`. Physical turn calibration, real camera agreement, transcription and live humor
quality remain open.

## Object searches and returning to the departure point — December 26

A weak sighting earns another look. Ordinary searches look ahead and to either side with the head,
then use measured headings to cover gaps within the look budget. On a miss Rex tries to restore
his starting heading in place. Target height and growth can end an inspection of a tall, narrow
object. An explicit object clearance stays with the target on “proceed”, constrains braking across
the path and rules out detours around the destination. Where detours are allowed, two open front
bands differing by more than 0.5 m favor the wider one. A clearance cut of more than 5 cm ends a
move early and is reported as incomplete.

A direct request to go back can use `return_to_start` alone. The last requested trip with at least
20 cm displacement, even if stopped, supplies a run-local trail for up to ten minutes. Rex faces
each bend in reverse order and moves forward at most 65 cm per leg. He stops for tight passages,
heading or progress errors and rejects a displaced endpoint or detected lift. He checks the initial
heading and position, the starting map spot if known, and a matching camera view when available.
The departure thumbnail stays in memory. Odometry alone is an estimate. Manual control, shutdown
and a successful return clear the trail.

Large turns use accumulated IMU rotation across the angle wrap. Receipts include disagreement with
wheel rotation. Encoder motion on the final frame of a turn now counts even at zero final speed.
Synthetic coverage includes `test_journey`, `test_drive_session`, `test_floor_feedback` and
`test_room_trips`. Live selection, physical clearance, turn calibration and return accuracy remain
open in the [test program](INITIAL_TEST_PROGRAM.md).

## OpenAI conversation cost — December 26

Ordinary replies and arrival greetings now default to Luna Fast. Plans, lines Rex initiates and
reflection keep Sol Standard. Requested jokes and roasts keep Sol Fast. The [December 23
simulation costs](ENGAGEMENT_PLAN.md) predate this change. Live cost and response quality remain
unmeasured for this split. The blocked-I/O suite ran 3,074 tests with 15 skips and no failures.

## Topic choice and callback humor — December 26

All four generic follow-ups in the December 26 visit returned to one project. The director retired that
move for ordinary conversation. Open bets retain their follow-up. Rex can now start an imaginary situation
or try a callback even without a saved joke. Three other moves separate callback choices. His timing
settings are unchanged.

For private callbacks, the conversation owner can see up to ten earlier exchanges and eight subjects
Rex opened with that audience this visit, paired with what was heard next. No new store or classifier.
The writer chooses a setup at speaking time. A rephrased question sharing two content words with an
earlier initiative in that brief gets the existing single retry. Other connections between topics,
including motives for changing the subject, depend on the model.

In 100 synthetic sequences of 20 choices with the same familiar listener, a plan and a view available,
and an answer after every choice, the director selected 288 callbacks and 203 imaginary scenarios.
These counts measure selection only. Scripted tests cover the private brief, expired material, spacing,
and replacement before playback.
[Live humor and timing checks](INITIAL_TEST_PROGRAM.md#topic-choice-and-callbacks) remain open.

## The poker arm and the trash can — December 23

The poker arm came out into a trash can only a left-side sensor saw, and the hand broke. It now needs room at the
rear-left and left-back sensors: their average and each one alone. Synthetic checks only; the live check is a soft
object at his left-back with the arm in, then taken away. [Details](SERVO_INTEGRATION.md#december-23--the-poker-arm-and-the-trash-can).

## Going to whoever asked, and getting to know JT — December 23

From session `2439f5c1`: Bret and JT in the living room, eight minutes.

- **Wrong person.** "Come here" was defined as the nearest person, twice, and that was JT. Bret's voice was unnamed both times
  (sound from two directions) but scored .51 and .67 against his saved voice, and one of the two faces resembled his.
  `CoreState.likely_asker` now joins voice and face for the wheels only: it names no speaker and reaches no learning or memory.
  Come here goes to `speaker` when that person is in view, and he does not switch to someone else if their face drops out.
  When two people are in view and nothing says who asked, he asks (`WhoAskedUnclear`). After a turn they dictated, he
  goes to the person straight ahead, not the largest face.
- **"Stop! Why are you going?"** did not halt him: only a bare stop did, and the stop detector scored it .42 over the
  motors. A stop said first now halts moving wheels whatever follows.
- **JT unanswered.** "I did." got silence, and so did his story, twice, as an unfinished thought. An unfinished thought held
  every line of Rex's for 20 s. It now holds him 4.5 s, then he asks for the rest (`pick_up`). Silence after someone new answers him is questioned once.
- **No personal questions.** Every one needed that person alone with Rex. `acquaintance.py` adds `get_to_know`: a general
  question to someone new, by name, with others present and nothing private in it. New means no saved voice, or under five
  things they told him themselves. After two questions running he gives something of his own. The plan had said
  "stay put and let him tell me a little about himself if he feels like it"; the planner is now told not to wait.
- **Cancelled lines.** Two lines were dropped because Bret's blurred face came back into view and counted as an arrival.
- **What was learned.** JT's face: five pictures, recognized most of the rest of the visit. His voice: linked to his name, two of the
  three clips and 4.5 of the 8 seconds it needs. That is kept, and his next clear sentences add to it.

Checks: 3,067 blocked-I/O tests with 15 skips and no failures, including the production session with a scripted model and a simulated base.
Paid text probes with fictional people: come-here and nearby drive requests 11 of 11, and a simulated two-minute guest visit
(one run before; five after, while the wording was tuned. The first asked eight questions and was judged nagging,
which led to the two-question rule. The last is shown):

| | Before | Now |
| --- | ---: | ---: |
| Guest's turns answered within 15 s | 2 of 8 (within 10 s) | 8 of 8 |
| Questions to the guest | 0 | 4 |
| Longest stretch with nothing | 34 s | 13 s |
| Judged nagging | no | no |

One run is direction, not proof. Real voices, faces, wheels and a real guest are untested:
[live checks](INITIAL_TEST_PROGRAM.md#someone-new-and-who-asked).

## Wheels lost to one slow write, and no more whispering — December 23

From sessions `2c067a70` and `ec479ed3`. Asked to roll forward a foot, Rex said "My wheels aren't connected".

- **Cause.** The controller was connected and reported throughout. The Mac's 150 ms heartbeat allowed a write
  0.2 s; one timeout marked the link failed for the rest of the run, unlogged, and the reason reached the model as
  `drive_not_ready`. In both runs the wheels were already lost at the first availability check, with the Mac
  reporting a heavy thermal state. The exception itself was not logged; a December 3 run named
  the same path (`DriveWriteFailed:SerialTimeoutException`).
- **Fix.** A write gets 1 s. A timeout no longer ends the link: the heartbeat keeps trying, and only 3 s of timeouts
  with nothing getting through fails it. A command that timed out may have arrived, so a stop goes out before anything
  else. The firmware's own 500 ms watchdog is unchanged. The log now has `drive_link` (`recovered` or `failed`), and a
  failed link is reported as `drive_link_failed`.
- **Whispering** (owner: "really creepy"). The `[whispers]` tag is no longer offered to either provider, and is dropped if
  a model writes it. The dead-joke line no longer asks for words "under your breath".

2,678 affected blocked-I/O tests pass (9 skipped), on a simulated base, plus 12 speech-level checks. No hardware, voice
service or hosted model was run; a drive on the robot after a normal start is still to be checked.

## He decides what he feels like doing — December 23

Supersedes earlier notes on timed plan beats, goals ended for being ignored and lull replies on the full prompt.
[Diagnosis, what was built and evidence](ENGAGEMENT_PLAN.md).

- `director.py` keeps a few feelings (boredom, curiosity, mischief, affection, embarrassment) that rise and fall by the second.
  They decide when he does something and what kind of thing. The one conversation owner still writes the words, in
  the same single generation. A joke with no laugh, smile or word gets one line at his own expense.
- Feelings show as brief expressions with no model call, colour idle movement, and reach the reply as `right_now.rex.feeling_now`.
- `moves.py` offers each move only its own material. Anything private needs that person alone. `move_outcomes` keeps
  counts of what each person answered or laughed at (no words) and goes when they are forgotten.
- A plan is up to six untimed ideas. Fresh ones replace those the talk has left behind, at most once a minute.
- `parlor.py` keeps small games, open bets, the score, and one opener saved by the shutdown review.
- OpenAI requests: his own lines use `own_turn.py`; situational rules and Jeopardy moves travel only when they apply; the
  persona leads the input with explicit cache marks, because models from GPT-6.2 on bill top-level instructions as fresh
  input every time. Claude keeps its own prompt.
- Defaults are now `openai_reply_model` and `agency_planner_model` = `gpt-6.2-sol`, `reply_service_tier` = `default`.

The blocked-I/O suite ran 3,043 tests with 15 skips and no failures. Paid probes used fictional people and text only. No robot hardware was
operated. [Live checks](INITIAL_TEST_PROGRAM.md#feelings-and-timing) are open.

## Bret unnamed, a high head, dreams and broken promises — December 23

From session `b0d0a3e0`, Bret alone with Rex. Only 11 of 25 scored clips were named.

- **Voice carry.** The December 21 rule asked every weak clip to score .55 against clear speech
  from the same visit. Blurred and very short clips (.28-.54 here) cannot. That comparison now
  applies only to clips that are still and at least 1.5 s long. Others need the .25 floor and nobody
  else around for ten minutes. The same test decides whether a fact is kept as a candidate.
  A guest nobody has seen or heard clearly, speaking only through motion noise, can still be
  taken for the one person present. In a log approximation the rule added no names in the
  December 20 group sessions.
- **Phantom company.** Two lone blurred views of Bret's own face (-.02 and .09) each counted as a
  stranger for ten minutes. A stranger now has to be seen again within five seconds with no view of
  someone known between. Replaying logged faces gives 0 company frames here (was 2), and 414 of
  425, 409 of 414 and 134 of 135 in three sessions with other people.
- **Neck.** Rex's plan said to lift his head slightly, but `neck_up` meant full height, held for up
  to 30 s. His own now rises 150 µs above normal (`neck_up_a_little`). A person's still goes all
  the way.
- **Release.** `release_poses` was refused whole while the arms were kept clear. It now leaves kept
  arms alone, releases the rest and returns a raised or lowered neck to normal.
- **Dreams.** None had ever been saved. One of five eligible reviews asked for one and it was refused
  with no reason logged. Owner, later that day: dream often. Every daily review now asks for one
  when it fits the allowance, and a new dream replaces an untold one. Only listed exchanges can be cited, punctuation in the phrase no longer
  matters, and a refusal logs `dream_reason`.
- **Room temperature.** The climate sensor in the base is silent (last seen reporting December 15).
  Replies are now told so before choosing to check it. The sensor itself still needs a look
  (the owner suspects a power cycle). "It's cold" after Rex's own line about the night or cars means
  outside, so the OpenAI prompt sends him to the weather.

The full suite ran 3,042 tests with 15 skips and no failures, using synthetic voices, faces and
servos. Log replays cover the voice and face rules. With the real reply model, "It's cold" after the
heated-seats line chose the weather in 6 of 6 runs, sensor silent or working. "Is it cold in here?"
read the sensor in 2 of 3 and got only a reaction in the third. With the real reflection model on a
private copy, 2 of 3 dreams were saved, then 3 of 3 once a reworded phrase joins its scene. No saved
audio or robot was used. Live acceptance is open.

## Group speech, playback and room stops — December 21

After two clear matches, carrying a name through a weak clip requires both the
saved profile and earlier directly matched speech from this visit. The tracker
uses up to five still, supported clips per person, the existing .55 track
threshold, .35 window floor and .07 margin. Inference adds no references.
A supported voice in the last ten minutes also constrains the sole-face
deduction. The same session check protects uncertain self-reports and
corrections. Company evidence can outlast an active five-minute track.
A guest whose voice was kept separate can still be introduced and enrolled.

Unanswered speech keeps separate sources when known speakers differ or
the voices lack enough evidence to join in a group. The reply model sees
the outstanding request. Different supported speakers qualify for earlier
group context even when acoustically similar. Pending voice checks release
committed playback. The half-second preview records motion, with no new
delay, second preview or change to the .20 timing cutoff.

Introduction approaches check autonomous drive availability before the
offer, announcement and execution. A tiny picture face no longer counts
as a person for that approach. A weak hallway sighting can get one more
stationary look. After sustained widening on both sides, a fresh, centered
wide match can stop a room trip for a question without the extra 1.5 m roll.

Synthetic checks cover attribution, writes, enrollment, audience recall,
queued chatter, playback races and simulated navigation. The blocked-I/O
suite ran 3,032 tests with 15 skips and no failures. Against 3293b57, 21 of
24 targeted test methods exposed failures or missing results. Three protected
existing behavior. All 24 passed after the changes. Live discrimination,
reply judgment and physical stops remain unverified. See the
[supervised checks](INITIAL_TEST_PROGRAM.md#group-speech-and-navigation-repairs).

## Speaker, listener and introductions — December 20

In the evening group run 64 of 73 trusted turns had no speaker name.
The model now gets a reminder on unidentified turns and no list of weak
profile scores. Accepted connections to someone just named are highlighted
for the speaker or memory audience. A noisy clip can point back to an
unnamed track for conversation only. Two recent participants block
single-person carry and unresolved guesses about whose fact to save.
Ambiguous introductions no longer put a name hint on the face.

Only two of 188 captures passed the robot microphone hold check. Quiet
captures now share the same bounded hold. A spoken introduction can request
a slow approach to a small, centered, unfamiliar face when the path is clear.
Rex finishes the announcement first, aims to stop at 1.2 m and stops if the
track is lost. The visor opens and the head dips up to 6° for a fresh view
after 250 ms of settling. One compatible clear portrait can satisfy the
self-introduction size check. The voice and competing-person checks still apply.

In an open-loop replay of 46 human reply starts, the group rule reduced
unidentified replies aimed at a visible face from 24 to 8. It held 15 and
used a bearing for one. The old log lacks a group flag, so replay uses
recent introductions and named voices. This measures decisions only.
Synthetic checks cover the announcement, approach, loss of target, pose,
sample checks and memory handling. Live acceptance remains open.

## Replies in a group — December 20

The two latest sessions showed 15 and 49 unheard cancellations for newer speech.
The longer run also had seven credit failures. The logs cannot tell which
cancellations were different speakers.

If another voice starts within five seconds of a trusted request, Rex can keep
answering the first person even as the chatter continues beyond those five
seconds. At half a second of new speech the existing CAM++ encoder compares
the new sound with the request, even while its transcript is pending. Generation
can continue while first audio waits for the comparison. A similar voice, unclear
evidence or a check taking over 400 ms leaves the speaker room to continue. Each
new burst is compared with the original voice. A stop still wins. Separate full
voice evidence can also prevent joining different speakers' words after a yield.
These previews never assign names or feed learning.

The ordinary reply model judges whether people are taking turns with Rex or
talking among themselves. At dispatch it gets one snapshot. For a distinct
voice, `group_exchange` points to earlier turns still in history (up to three
from the last 15 seconds) and quotes short, trusted contributions already in
the queue (up to three within five seconds, at most 240 characters each).
The model can use a clarification now, leave a separate request for its own
turn, or choose silence on side talk. Each queued utterance still has its own
source and decision. Later transcripts never restart generation. There is no
new classifier, extra model call or wait for more words.

105 focused offline checks passed, including a scripted reply through ten
voice changes. In 5,000 synthetic iterations per case, building this snapshot
with 192-dimensional vectors took 0.022 ms median and 0.024 ms p95 for one
voice, 0.075 and 0.087 ms with three queued contributions. This measures only
the local comparison and queue read. Live response latency and the model's
judgment of side talk remain unverified.

Blocked-I/O tests with synthetic voices cover queued speech, generation, first
audio, returning speakers, stop and missing evidence. The similarity cutoff
(below 0.20 against the pooled request and each window) needs live calibration.
This does not separate simultaneous speech or recheck a speaker change within
one continuous burst. See the [group trials](INITIAL_TEST_PROGRAM.md#replies-in-a-group).

## Conversation and follow-through — December 19

In the evening run, the joined utterance included shutdown. The model promised it
in speech but could only submit the drive. The controller completed 0.76 m of a
0.91 m reverse after limiting travel for clearance. Only a later correction
requested shutdown from the runtime.

`drive_base.shut_down_after` now carries that intent on a direct, trusted request.
It uses the normal exit callback after output cleanup. A final distance move that
made measurable progress before an obstacle blocked it also qualifies. A stop,
rejection, fault, unfinished later step, autonomous plan or retry does not.

Simulated controller checks cover unequal finger rhythms (four cycles against
two, either hand leading) and turning toward the nearest persistent radar return
without a visible face. Radar supplies direction only. The servo and drive
firmware are unchanged.

The room comparison detected a missing fixture but suppressed it because an
earlier visit had already detected it. A fresh comparison within three days can
now reopen an unspoken absence once per run. The check uses delivered word
counts, so overlapping labels can still cause false matches. The opening lasts
five minutes and can survive one interruption. New objects alone keep the
three-minute window. Synthetic checks cover restart, delivery and interruption.

Visual checks allow one “Hmm.” or silence before answering, including when
the provider streams the opening in fragments. Simulated session tests cover
these paths. Hosted selection, voice quality and physical behavior still need
[supervised checks](INITIAL_TEST_PROGRAM.md#companion-and-follow-through).

## Directional arm protection — December 18

[Drive stance and clearance](DRIVE_BASE_INTEGRATION.md#directional-arm-protection)
now use intended motion, independent ToF readings, recent returns and camera depth.
Simulated wheels and servo pulses cover direction changes, degraded sensing, a
mid-drive stop, interrupted unfolding and an isolated branch-like return.
The first correction after `2509eb75` still failed on `855ec8cd`. Flickering
8×8 hits blocked the wake and a steady side beam tucked the hero. The wake
now excludes isolated hits. After travel, a grid return needs neighbouring
or repeated evidence. A replay of 25 logged changes with synthetic grid cells
released both arms at 2.03 s. The owner confirmed wake extension.

The next one-foot move selected a steering crawl and turned 23° right. A short,
clear crawl can now hold its heading with the poker out. In simulation it stops
if a front beam closes even with a clear grid. Separately, a lookup reply
repeated its opening. The session now skips an exact echo across streamed chunks
before queuing speech. Both fixes still need live verification.

The installed depth model on synthetic 640×480 frames produced both profiles in
one pass (12 warm samples, median 104.5 ms, maximum 106.4 ms). This measured no
detection accuracy. Combined live workload, clearance and response time remain open.

## Walking away and returning — December 17

- A person can finish speaking as they leave the frame. Both the analyzed
  empty view and the shared image must follow the last sighting, speech and
  Rex's line. At an ordinary lull the scene check goes ahead of planned topics
  without spending a plan step. No new absence timer.
- After a completed audible remark to himself, Rex can ask once what the same
  recognized companion got up to when they come back alone. A different known
  person, a group or trusted speech clears this opportunity. A pass on the
  empty scene earns no return question. Both decisions use the usual conversation
  model for lulls, without private history or actions.
- Replaying December 17 session events through the presence code produced one
  offer at 23 empty camera views and no second offer at 57. With a completed
  remark simulated, the return cue appeared only after recognition.
  This checks event order only. [Live wording, timing and camera
  checks](INITIAL_TEST_PROGRAM.md#session-mood-and-thinking-aloud) remain open.

The blocked-I/O suite ran 2,920 tests with 15 skips and no failures. All 163
focused checks passed on the final changes, including a queued topic, slow
camera frames and cancellation before playback.

## Session mood and thinking aloud — December 17

- Completed shared laughter builds [Rex's own mood](EMBODIMENT_PLAN.md#session-mood).
  The next reply and plan see it. It influences idle movement and can change with
  delivered words. It adds no saved personal facts or new model requests.
- After talking with someone seen on camera, Rex can use one ordinary spoken lull
  to think aloud when a newer view shows no face. He gets a current scene and
  his own state, with no private dialogue, name list or plan. The model checks
  for someone still in view and can pass. A return before playback cancels the
  line. A pass spends the chance. Another conversation with a face in view can
  renew it. Startup silence, time alone and repeated camera dropouts cannot.
  Scene sharing and an eligible lull are required.
- Replaying logged December 17 camera, speech and playback events through the
  state code gave one opportunity across two empty views and a progression from
  amused to delighted lift over three shared laughs. This checked event handling
  only. [Supervised checks](INITIAL_TEST_PROGRAM.md#session-mood-and-thinking-aloud)
  remain open for wording, false departures, body language and latency.

The blocked-I/O suite ran 2,910 tests with 15 skips and no failures. After
refining self-talk bookkeeping and checks against completed words, all 288
focused checks passed, including simulated servo commands and scripted replies.

## A listener out of view and questions about dreams — December 17

On December 17, Rex still listed his listener in `people_here` when he asked a
follow-up after they stepped away. Replaying the logged detections and
speech through `Present` now shows 46 consecutive views without a face and no trusted
speech since his last line. The person moves to `audience_uncertain.recent_people`.
The camera reports empty analyzed frames separately from a missing or stale cache.
No number of frames decides that someone left. The planner and performer weigh the
conversation and scene. With scene sharing enabled, the performer can see a fresh
cached view even for a catch-up question. This adds no model call. Visit continuity,
speaker inference and memory permissions retain their existing rules.

The same visit had no dream to share. Both reply personas now know Rex sometimes
dreams even without a story. Specific stories still require a private offer or recall.

200 focused blocked-I/O checks passed with synthetic inputs, including a scripted
pass and both providers' request contents. The full suite ran 2,899 tests with 15 skipped
and no failures. The log replay checked state only. Real
model choices, extra image cost and live behavior still need [supervised checks](INITIAL_TEST_PROGRAM.md#listener-out-of-view).

## Side conversations — December 17

In the evening visit, Rex correctly left “Max, come here” and “No, no” alone. Five seconds
after the first decision he inspected the view. He inspected again on “I was talking to
Max.” Seven seconds after the second decision he attempted to drive home. The drive
rejected the plan because it was unavailable.

- A trusted, accepted decision to leave words to a pet, person, background exchange or
  device now carries across turns for 25 seconds. Another such decision renews it. A refused
  action during that exchange also keeps the context. A completed spoken reply to a clear
  return, resolution of the corresponding human exchange, forgetting or restart clears it.
  It contains no identity and does not change enrollment, scheduled quiet or idle timing.
- While the listener is ambiguous, the existing reply call must choose a conversational
  tool or silence. Movement, gestures, camera checks and their streamed introductions are
  blocked. A call to Rex at the edge of the same utterance can reopen the tools. The
  runtime's stop and shutdown paths still take priority.
- [Synthetic checks](../tests/test_addressee.py) exercise the original sequence, time gaps,
  fake provider streams, a simulated ready drive, expiry and direct re-entry. All 13 new
  checks passed. The full offline run had 2,879 passes, 15 skips and no failures. Whether the
  model recognizes the initial aside, a correction and a return to Rex in the room still
  needs [live listening](INITIAL_TEST_PROGRAM.md#side-conversations).

## Dreams — December 17

- (Superseded December 23: every daily review requests one and the newest replaces an untold one.) With daily reflection
  enabled, one in four eligible reviews on average can request a dream
  if the extra input fits the allowance. The review uses the existing call and output limit.
  On a synthetic review with two recent details, the existing estimator put the additional
  review input at about 465 tokens. Live input, output and cost remain unmeasured.
  The state owner checks the cited exchange and a distinctive phrase in the proposed scene.
  It chooses a feeling and avoids recent details. Nightmares get a 10% chance only when none
  of the last four dreams for that person was a nightmare.
- SQLite holds at most one untold dream. It expires after seven days. One uninterrupted
  four-hour absence after shutdown makes it available, including on later short visits.
  A quick restart, time running and time starting providers do not count as a long absence.
- Only the original person, recognized alone, can hear it. About a third of dreams can
  accompany an initial greeting in the first three minutes. The rest wait for a private
  lull. An existing object sighting can remind him before the usual 30–120 second delay.
  The conversation owner can pass. Each visit gets at most one spontaneous offer.
- In the same transaction as the conversation record, completed audio must mention a dream
  or nightmare and include the distinctive phrase. If Rex paraphrases that phrase, the
  dream can remain pending. Spoken dreams stay out of automatic recaps, experiences and
  future reflections. A question about dreams can bring back his actual words.
- [Offline tests](../tests/test_dreams.py) use temporary databases, simulated time, scripted
  providers and synthetic playback. All 14 dream tests passed. One full run hit the
  previously seen wake-word shutdown timeout while driving. That test passed in isolation
  with its module, alongside the dream tests and in the final full run (2,881 run, 15
  skipped, no failures). Live wording, timing, audio delivery and reactions still need
  [supervised checks](INITIAL_TEST_PROGRAM.md#dreams).

## Quiet pet checks and arm feedback — December 17

The latest visit had five consecutive failed replies after model usage was recorded.
The first was a standing pet entrance. Four human turns then streamed
`inspect_visual_memory` with no spoken phrase. All failed with `ValueError` before
`photo_inspection`. No credit refusal appeared. Voice shutdown still worked.
The failed arguments were not logged. An empty `say_first` reproduced the failure
in both paths with synthetic data.

- A blank introduction now leaves the comparison silent while the rest of the call
  must still validate. The check-quietly instruction and target apply to that entrance
  only. An invalid inspection produces a failed result before movement or capture.
  A person gets the usual answer from the result. An unsolicited check ends quietly.
- Five of six spoken pose introductions opened with “On it”. Poses and drives now
  vary repeated generic openings using the last three heard in the session. No
  extra generation. The rest of the sentence and the motion order stay intact.
- All four `poker_out` requests were limited. The logged rear-left reading at
  startup was unavailable. Later readings on those requests are unknown. Rex now
  distinguishes no reading, a nearby obstacle and a clear reading awaiting release.
  A limited pose is recorded as partial even if the controller reached the reduced
  targets or a later step succeeded. The [clearance rules](SERVO_INTEGRATION.md#december-17--poker-arm-feedback)
  are unchanged.

The blocked-I/O suite ran 2,867 tests with 15 skips and no failures. After scoping
the pet instruction to one turn and correcting the motion record, 446 focused tests
passed. These used simulated controller pulses, range readings, camera frames, audio
and provider responses, including an empty field decoded through the OpenAI stream
adapter and saved credit notices. No paid requests or hardware operation.
[Supervised checks](INITIAL_TEST_PROGRAM.md#quiet-pet-checks-and-arm-feedback)
remain open.

## Household learning — December 17

Rex now learns locally from existing object samples. Each local date gets at most one
vote per category and context. A day needs six fresh samples over at least eight seconds.
Moving, dark or unsettled views reported by the existing sensors do not qualify. Dog and
cat labels count together as a pet. No frames, tracks, names or expressions are saved
in this history. It cannot tell what a dog is doing or which dog it is.

- Look back at up to 14 sampled dates in a rolling 28 days. A category seen on at
  least half of them becomes ordinary after four sighting dates, or three in one
  six-hour period or with the same amount of visible company (one or several).
  A missing face says nothing about who is there. Without a sure room only the broader
  history can quiet a sighting.
- Ordinary categories drop out of suggestions and cannot wake a waiting goal. Direct
  questions, photo comparisons, standing entrances and movement targets still work
  independently. Verified room changes take priority. After five sampled days in a
  recognized room, a steady portable item outside its recent pattern can get one
  tentative hint into an existing plan. At most one per room per day. The category
  rests for four more sampled days. Missed detections never establish absence.
- Separately, an explicit joke or invitation response can refer back to a complete
  private line containing one tracked category. Two days of participation can offer
  that topic once to the same private audience, except pets and worn-out topics.
  A decline or flop wins over participation. Retraction of invitation feedback,
  rapport reset and forgetting remove the associated evidence.

**Offline evidence.** Replayed 6,096 detector samples from 28 saved sessions using
the production tick with a simulated listener, ordinary planning held back and no
room labels. Session file dates and hours approximate local time. Five of eight sampled
dates had sustained pet sightings. Pets were routine by the final run. There were
60 updates, about 1.5 KiB of serialized daily rows, zero photo inspections and zero
model calls. Observation time with in-memory SQLite was 138 µs median and 152 µs
at the 95th percentile on the development machine. Filtering a simulated proactive
`right_now` picture at each sample cut its combined JSON character count by 13.6%.
That comparison covers one field only. Actual provider token usage is unmeasured.
A separate synthetic stress run filled the 384 daily rows and 256 feedback rows,
adding 328 KiB of used SQLite pages. These measurements exclude live disk and camera costs.

The blocked-I/O suite ran 2,857 tests with 15 skips and no failures. A final focused
rerun including two additional cases ran 447 tests with three skips and no failures.
All 16 household checks passed using simulated dates, rooms, people and providers.
The startup planner ran as usual. No paid APIs, live audio or hardware were used.

[Supervised checks](INITIAL_TEST_PROGRAM.md#household-learning) remain open for
live recognition, timing, token use, playback and whether the new moments feel fun.

## Familiar company — December 17

This supersedes earlier notes on automatic pet greetings, pet questions, forced greeting
content and retries after a deliberate pass. Startup motion, sounds and readiness are unchanged.

- Ordinary dog and cat detections stay local. A standing entrance that is due can trigger
  a quiet comparison. It requires a usable crop and a reference, then a line matching the bit
  without a question. No automatic follow-up. Direct requests and teaching retain photo memory.
- A familiar hello can vary its premise and use an available gesture or private callback.
  A lull can start with play or Rex's own interests. A spoken idea can pass on the first try.
  A planned opinion reaches the performer and the existing three-day rest applies once voiced.
- A delivered follow-up spends the selected claim and occasion, independent of visor movement.
  The performer can select it with `use_memory_opportunity` or mark the offered claim in
  `asked_about` on a spoken goal step. Evidence in a plan alone spends nothing.
- `note_bit(shared)` can keep a joint comic premise for the same private audience after a
  completed audible exchange and a trusted reply. It records no joke verdict or personal fact.
  The existing callback limits and forgetting rules apply. No extra writer or classifier runs.

Offline review of 28 December 1–15 sessions found dog references in 29 of 92 audible
proactive turns, including 19 of 75 lull lines. Counts use a simple name and dog-word
match. Four pet greetings had entrance receipts. In a separate replay, 6,096 recorded
detector samples went through `VoiceRuntime.proactive_tick` with a simulated listener,
ordinary planning held back and no standing entrance. Of 1,450 samples with a dog or cat
label, 14 sightings qualified and all stayed local. No model or photo requests ran.
This isolates the trigger. It cannot predict the words a live model will choose.

The blocked-I/O suite ran 2,843 tests with 15 skips and no failures. A focused rerun
of 49 familiarity and performance checks included one private greeting with a simulated
wink and a second case with a guest present. The planner instructions are 23% shorter
for OpenAI and 19% shorter for Claude by character count. Token use and live latency
remain unmeasured. No paid calls, real audio playback or robot hardware were used.

[Live listening checks](INITIAL_TEST_PROGRAM.md#familiar-company) remain open. The
separate household learning change above adds history to this behavior.

## Captured laughter — December 15

[Shared laughter](SPONTANEOUS_LAUGHTER.md#captured-laughter-during-conversation) now survives
a noise capture rejected as speech. A laugh-only transcript can prompt a local acoustic check
outside the invitation window. The conversation model decides whether to join a confirmed
independent laugh. All 67 focused blocked-I/O checks passed. The M2 detected four shipped
clips and rejected silence offline. Real human laughter and audible output need a live test.

## Throttle lower stop — December 15

After chassis contact, the [recorded pose](SERVO_INTEGRATION.md#december-15--throttle-lower-stop-after-chassis-contact)
sets the software limit. Idle, wake, park and drive use higher shoulders.
Simulated checks cover old targets, startup refusal, menu slider limits and
full-down return. The display model puts the fingertips roughly 7–11 cm
above the floor at the stop. Physical travel, object release height and
clearance still need an empty-hand check on Rex.

## Conversational arm movement — December 15

[Talking and idle](SERVO_INTEGRATION.md#december-15--arms-during-conversation)
now stagger the reaching arms. Ordinary movement can continue across a reply.
The [seven feelings](EMBODIMENT_PLAN.md#arms-during-a-reply) still have their
own accents and pauses. Idle retries an arm interrupted before it moved.

A simulated board used the timing of 23 conversational phrases from the
December 15 run, treating all as ordinary speech without intervening idle
motion. Across 20 seeds, a changed hero or throttle target occurred in an
average of 22.2 phrases, up from 6.4 with the one-gesture limit. Both arms
moved in 13.1 phrases on average. The board reaches targets instantly.

A separate check used 100 seeds per pose across five upright and two relaxed
poses. All ordinary throttle routes passed clearance checks. All 200 starts
from low rest moved the elbow and left the shoulder down. Expression Studio
generated all 14 previews. Actual travel, noise and how the movements read
remain open for [live evaluation](EMBODIMENT_LIVE_TESTS.md#conversational-arms).

## Requested jokes — December 15

The background comedy writer, pending batches and separate feedback calls are retired.
With the OpenAI writer enabled, the conversation model can select `tell_joke` for a human
request. The session calls `gpt-6.2-sol` at Fast once with the request, up to six preceding
exchanges in the same audience scope (400 characters per message) and premises to avoid.
The brief omits developer messages, profiles, images and tool receipts. The output owner
plays Sol's words directly. Only a completed joke is eligible for a told record or a
shared laugh. On failure the reply model gets a rejection. Roasts keep the configured
planner model and reply tier. Existing callbacks remain available. The primary model's
`note_bit` can keep a landed private premise for later without a separate writer.

The full offline run covered 2,804 tests with 14 skips and no failures. All 35 focused
joke and laughter checks passed, including two added during the full run for a follow-up
request and interrupted playback. One paid fictional two-turn run with simulated audio
verified Luna Fast on each turn,
no writer for ordinary chat, and a single Sol Fast request (479 input and 56 output
tokens) after "Got any jokes about that?". The line used the parrot and doorbell from
the previous turn. Real audio, latency on the robot and humor quality still need listening.

## Morning follow-up — December 15

The offline suite ran 2,812 tests with 14 skips and no failures. All 209 focused
checks passed with the final wording. No hardware was operated.

- A standalone snicker or snort laugh now invites a reciprocal laugh after successful
  playback. The synthetic session verified escalation and interruption. Acoustic
  acceptance in the room remains open.
- A planned inspection can wait for a fresh sighting. A synthetic run checked the
  wait, offered tools, simulated motion, settling and fresh image delivery in one plan.
- Unmatched views no longer establish a move in a greeting or a newly stored experience.
  See [room recognition](ROOM_RECOGNITION.md). Older records have not been rewritten.
- OpenAI guidance now favors a personal loose end over a generic topic and distinguishes
  asking for a joke, reacting to a dud and asking for an explanation. Fifteen fictional
  Luna Fast text checks during tuning showed specific questions and mixed joke recovery.
  The final prompt asks for words after one trial returned only a sigh. Live listening
  remains open. No additional production calls, model or settings changes.

## Companion behavior — December 15

OpenAI reply and planning prompts now favor a specific reaction, a personal thread or
room to finish. The later on-demand change above retired prepared jokes. The 45-second thought experiment still
gets an opportunity. A deliberate `no_response_needed` ends it without a second request.
A claim of ongoing background talk can still be reconsidered against elapsed quiet.

With object detection running, the OpenAI planner can choose `view_changed` on a
contribution, silent look or inspection. The existing observations and scheduler do the waiting.
After 12 seconds of startup, a label needs five consistent frames, a current score
of at least 0.6, and a 45-second gap since the previous qualifying sighting if any.
People, pets, screens and common furniture are excluded. The cue expires in 12 seconds,
requires evidence within four seconds and must follow the wait and latest human speech.
It can reflect Rex moving his own head. It establishes neither arrival nor identity.
Timeout skips this step without a generation. Other eligible steps can still run.

The blocked-I/O suite ran 2,807 tests with 14 skips and no failures. Synthetic
tests cover interruption, flicker, expiry, silence and all 72 ordered tool contracts.
Offline replay of 431 saved detector samples from four sessions (642 seconds between
first and last samples in total) yielded two qualifying sightings, both in one session.
The replay reconstructed consecutive labels by track. It did not verify the objects,
simulate planner decisions or count actual interruptions.
[Paid text samples](PROMPT_CACHING.md#december-15-2026) measured ordinary replies only.
[Robot acceptance](INITIAL_TEST_PROGRAM.md#december-15-companion-checks) remains open.

## Conversation and shared laughter — December 15

OpenAI lull turns now use the configured planner model on standard service. Rex can ask
one specific question as his whole reply to a volunteered detail. A saved interest now
appears ahead of generic background questions when both are new. The ideal day off
prompt is retired. Only the delivered reply's explicit `asked_about` spends a topic.
A question mark alone no longer spends the planner's original topic when Rex changes course.
Offline checks cover request routing, topic selection and question tracking. Whether
the conversation feels more personal needs live evaluation.

A completed playful wordless laugh can now start [shared laughter](SPONTANEOUS_LAUGHTER.md).
A synthetic session answered a returning laugh with a harder laugh and then eased off.
Live matching, speech overlap and false positives still need evaluation.

## Shared laughter — December 14

[Installation, behavior and evidence](SPONTANEOUS_LAUGHTER.md). Optional local laughter detection
and ranked replies are implemented. The owner can enable them after model preparation. The
conversation model chooses while making a playful reply. Local audio controls when and how strongly
Rex laughs back. The dev Mac ran the model on shipped audio. A live session armed twice without a completed match. Robot acceptance remains open.

## What happened to him: a memory of his own experiences — December 12

Owner, December 12 (session `3725e26f`): seven minutes after finding the Christmas tree and being
stopped on his way to it, Rex could not say what he thought of it; he took a fresh look at a telescope.
He held the search camera's notes, a saved room photo of the tree, three older photos of it and the
owner's remark, in four places, and nothing tying them together. The owner approved the
[five-stage design](OWN_THREAD_PROPOSAL.md#step-4-widened-a-memory-of-what-happened-to-him-december-12)
the same day ("Build all of it without stopping"), with pictures kept under `local/`, looking back at
them when asked, and the daily reflection reading experiences.

What Rex does now, in software:

- **Remembers what happened.** The state owner keeps one saved record (`experience.py`): events grouped
  into experiences, each event with how he knows it (saw, did, told, worked out). Kept: a search that
  found its target, a trip to another room, going after something that ended badly, a look a person asked
  for, something new or missing in a view he knows, a first visit, waking up somewhere else. Small turns
  and nudges are not kept. No model call is added; nothing here moves the store revision, so a reply in
  flight is never cancelled by a note.
- **Has it in front of him when it matters.** A request carries up to three experiences from the last
  three hours and up to two older ones that share words with what was just said. Each shows his room
  photos taken there at the time, and whether older photos already showed such a thing ("knew before").
  An experience made in one person's private company is offered only with that person.
- **Looks back.** A search's matched picture is kept under `local/experience-photos/`. Asked what
  something looked like, `look_back` shows him up to two of his own pictures in a second generation; his
  head does not move.
- **Keeps reports as reports.** A person's words join an experience only when the reply that answered
  them names it (`about_experience`), with who said them only when the voice was matched.
- **Can drop one.** `forget_experience`; forgetting a person removes what happened in their company, what
  they said about anything, and experiences that name them, with the kept pictures.
- **Reflects on it.** With the daily reflection on, it reads experiences beside a person's exchanges, may
  cite one for a taste, and may propose keeping up to three past the 14 days. Rapport and goals still
  stand only on what was said to him.
- **May bring one up.** His planner sees what happened this visit that nobody has talked about, and one
  beat of his own may raise a weighty one, once, at most one in ten minutes.

The search sightings list of the entry below is retired into this record.

Evidence. The run's logged drive receipt replayed through the record against a private copy of the live
database: at both workshop questions the request held the tree experience (1,101 characters) with the
search note, "rolled 1.5 m toward it: stopped when told to stop", the room photo taken there ("Living
room with a decorated Christmas tree, wall art and cat tree...") and "3 of your earlier pictures of this
building show something like it; the latest, about 9 days before". Both kept photo files opened.
Full blocked-I/O suite: 2,761 checks, 9 skipped, no failures; after the last change (a corrected or
withdrawn look also corrects his record) the 2,231 checks that use the changed code passed again. 30 new
checks in `tests/test_experience.py` and two in `tests/test_drive_session.py`, all with temporary
databases, fake clocks and scripted reply and reflection models: what is kept and what fades, repeats,
restart, the fortnight, private audiences, forgetting, twenty later experiences, the remark link
(including an answered television line that links nothing), looking back with no fresh look, the kept
picture and its removal, reflection keeping one and citing one for a taste, and the unremarked beat.

Paid probes, December 13 (owner: "Yes, run probes"; OpenAI `gpt-6-luna`, fictional Sam, text only, about
$2 in all at an estimated rate). New probe `tools/check_experiences.py`: the tree night's record and talk,
one question a case, with the record and without it.

- Without the record (the night's setup) six of eight turns about the tree got a fresh look at the room
  he stood in or a head turn: the failure, reproduced.
- First round with the record: asked what he thought of the tree he looked back at his picture and gave
  an opinion, but "What color were the lights on the tree?" and "Did you actually hit the tree?" still
  took a fresh look, "You just ran into the Christmas tree." was answered in plain prose and so tied to
  nothing, and one answer fetched his Star Tours history. Rewording the notes did not hold (three of six
  look questions took a fresh look on the next round).
- Changes made: the look tool now asks first whether the thing is in front of him or from an experience
  (`seen_earlier`; an experience there runs as `look_back`, and with no kept picture he answers from the
  notes); a found search says "looked for it and found it"; the experiences note says a report is tied
  through the reply tool and that his past before this house is another matter; the note sent with his
  old picture says a picture cannot settle what happened after it. OpenAI is sent a fixed tool list, so
  the new field is part of the look tool for every request.
- After the changes: ten of ten look questions used his record and none took a fresh look (four
  questions, each asked two to four times). "Did you actually hit the tree?": "I saw the tree on my right,
  but I can't tell from that moment whether I actually touched it. You told me I ran into it, and I
  stopped when you said 'Stop.'" The remark was tied to the trip in two of two runs after the wording
  change. The sports-car control never mentioned the tree (three of three). "Forget that whole Christmas
  tree hunt" dropped it (three of three). Asked two days later, he recalled finding it and being stopped.
- His unprompted line (two runs): in one the beat ran ("That Christmas tree is doing a lot of work for a
  living room. I respect the commitment."); in the other an ordinary line had already named the tree, so
  the beat was not queued.
- The daily reflection (`gpt-5.6-terra`, one review, 1.9 cents): it read the experience and proposed
  nothing to keep and no taste; the state owner marked the experience reviewed.
- Full action probe, before and after: 48 of 50 on December 12 before this work, 48 of 50 after the
  memory was built, 48 of 50 after the look tool gained its field. `grab_this` failed in all three;
  the other miss was `hold_this` twice and "you can talk again, and raise your visor" once, which then
  passed eight of eight.
- Time from the request to the first thing returned, action probe: median 0.87 s before and 0.86 s
  after, 90th percentile 2.2 s before and 1.9 s after (about 1,200 more input tokens a request). With
  the record in front of the reply (44 turns), the median first return was 1.06 s against 0.95 s
  without it (8 turns); 41 were 0.7-2.3 s and three were slower (3.2 s, 4.1 s and 9.1 s, the last on a
  plain one-generation answer). A question that looks back takes a second generation: median 0.6 s more
  after the lead-in line (23 turns), once 3.3 s.

Not done, and what cannot be claimed: none of this ran on Claude or on the robot, and no line was heard
aloud. Each case ran one to five times, so single misses are within run-to-run variation. The probe's
picture is a drawing, and his room and current view are absent from it. The reflection ran once, on a
five-exchange day. An experience in the tree run would carry no room name, because the room was not yet
known where he stopped. A reply spoken as plain prose still cannot link a remark. The planner is not woken
by a new event; no planner call was added.

## Remembering what he spotted during a search — December 12

A successful `seek` can precede an interrupted approach. The session keeps its camera note
even when the rest of the trip stops. Up to four notes from the last ten minutes reach
ordinary replies in `right_now.rex.earlier_sights`, drawn from eight sightings kept separately
from moves and chat. Private notes stay with their audience. The clock starts at the trip
receipt. A sighting says nothing about arrival, contact or the current view. No photos are
saved and no model call is added.

In the December 12 run the locator saw the lit tree three times. The workshop reply looked
at a new picture instead. Replaying the logged receipts through Actions now supplies the
tree note at both later questions. Synthetic Session and action checks in
`tests/test_drive_session.py` cover history loss, intervening moves, expiry, cancellation,
a failed search, audience changes and clearing. Live reply choice remains untested. This
covers successful searches with notes, not everything passing through the camera.

Superseded the same day: the sightings list and `right_now.rex.earlier_sights` are retired into
[his record of what happened](#what-happened-to-him-a-memory-of-his-own-experiences--december-12).

## [Laugh library](EMBODIMENT_PLAN.md#laugh-library) — December 12

70 reviewed synthetic Rex recordings ship across 16 styles. Of 60 new
ElevenLabs auditions the owner kept 41. The five high giggles were rejected.
Three of five lower playful replacements (92–94) joined the original 26.
Qwen screened the auditions for words. The owner's listening choices decide
which belong. Only the selected recordings travel with the code.

The reply model chooses one standalone sound. Each style has a distinct
playback-driven head accent. Knowing laughter can also wink. No extra model
call. Full blocked-I/O suite during development ran 2,730 checks with 9 skips
and no failures. Simulated delivery and pulse tests cannot establish comic
timing, how well a model chooses a laugh or how it looks and sounds on Rex.

## Short laughs — December 12

[Three intensities](EMBODIMENT_PLAN.md#how-funny-was-it), five takes each.
Fifteen paid ElevenLabs renders in Rex's voice yielded 15 distinct PCM files
in his local cache. Chuckles ran 1.12–1.44 s, regular laughs 1.44–1.76 s and
big laughs 2.88–3.60 s. Qwen3-ASR-1.7B-8bit transcribed only laughter.
Fifty offline selections per intensity with fresh cache readers used every take
each round without consecutive repeats. All 243 focused blocked-I/O checks
passed with synthetic audio and motion. At this stage the three sizes shared a head cue.
How the models size a real joke and how the clips sound and line up with motion
on Rex still need live evaluation.

[Diabolical laugh picker](EMBODIMENT_PLAN.md#laugh-library) added
December 12. 245 focused blocked-I/O checks passed, including provider
availability, selection, restart, replaced audio, disabling, exclusive pools
and simulated completion. The live model's comic timing remains unmeasured.

[Extra big laughs](EMBODIMENT_PLAN.md#laugh-library). Fifteen further
paid ElevenLabs takes with different directions, rhythms and seeds ran
1.76–5.52 seconds. The owner kept eleven. Four offline rotations of the
12 big and four diabolical recordings kept the groups separate with no
back-to-back repeats. All 246 focused blocked-I/O checks passed.

## Choosing expressions — December 12

[Expression guidance and repetition reminder](EMBODIMENT_PLAN.md#choosing-the-feeling--december-12).
Paid comparison with [check_gestures](../tools/check_gestures.py), ten fictional
scenarios once each before and after on OpenAI gpt-6-luna. Synthetic audio and
motion. Skeptical went from two choices to zero. Losing by one point changed
to deflated. A friend's win after two simulated skeptical looks changed to
proud. Sympathy and surprise held. Both versions answered the dubious pizza
excuse with a short spoken reaction. Proud also appeared on arithmetic, so
the final wording distinguishes personal accomplishments from easy answers
and other people's wins. That adjustment and Claude still need model checks.

Five revised gesture proposals named unavailable targets in the general
simulator. The probe now offers the robot's sole expression target, so the
existing provider grounding supplies it. Replaying all eight revised gesture
choices offline through grounding and the simulated session delivered all eight.
No robot run. A single sample per case cannot establish typical frequency.

Twenty model requests, 1,179,896 input tokens, none cached. Median / maximum
seconds before and after for first model output were 0.705 / 0.942 and
0.721 / 0.837, for first synthetic audio 0.769 / 0.947 and 0.774 / 0.840.
These timings do not measure real playback or mechanical response.
The blocked-I/O suite ran 2,724 tests with 9 skips and no failures. After
the final wording adjustment all 146 focused offline checks passed.

## Reflection at normal live shutdown — December 12

In session `8912df80` Rex voiced his opinions on sports cars and cats but neither counted.
He improvised two more interests on follow-ups. Both lists now count toward what he was
shown, and heard mentions count once. Follow-ups prioritize tastes he has yet to voice.
The revised wording still needs a live conversation.

The quiet timer and paid offline command are gone. After devices close, the live program
can make one paid review per day before exit. The session must have eligible conversation.
The newest 40 exchanges with one person take priority. The console and dashboard show
the estimate and result. The offline command only previews. 47 focused blocked-I/O tests
passed with synthetic exchanges and fake providers, including shutdown order, interruption,
daily limits and follow-up context. The full suite ran 2,725 tests with 9 skips. After
shutdown and cost refinements, 145 targeted tests ran with 4 skips. Neither run had
failures. A read-only preview ending at the latest saved turn
estimated $0.0492. No paid reflection or hardware test has run.

## First live run of reactions and tastes — December 12 (session `3fb3f1e5`)

- **Wordless reactions never played.** The reply model chose `react` with `[laughs]` three times ("Chicken
  butt.", "Yeah.", "Yep, it was."). ElevenLabs refused each (HTTP 400 `input_text_empty`: a tag with no
  words after it). The owner heard about 45 seconds of nothing and said "You're awfully quiet today."
  The adapter now sends the tag followed by " ..."; all six sounds rendered live and the local recognizer
  heard a sound and no word in each (clips in `local/validation/reaction-sounds`). Not yet heard on Rex.
- **Reactions play from disk.** Missing non-laugh sounds are saved at startup and a spoken reaction is saved the first
  time it is said, in his own voice only; a speaking mode or borrowed voice says it live. In this run the
  voice service took 0.2–0.45 s to first audio per line.
- **"Guess what." got a sentence.** OpenAI's per-turn reaction note now covers a setup that waits for his
  cue. Paid probe, three runs: `react` each time ("Oh? Go on." twice, "Oh?").
- **Asked about himself he recited his origin; asked for his interests he claimed one of the owner's.** No
  subject word was said, so no view was offered. Every reply to a person now carries `rex_tastes` (what he
  is drawn to and what leaves him cold, from the same six opinions), and OpenAI's persona says "tell me
  about yourself" is about him now. Paid probe with fictional Sam (saved interest: old radios), three runs
  each: no origin story and no `personal_history` call for "about yourself"; his own tastes and never
  radios for "your interests". He still names all three likes in two of three answers: there are only
  three. The owner has not reviewed or extended the set. Claude's persona was not changed or probed.
- **A reaction answered a question.** Found by the action probe, on the code before these changes too:
  "What is seven times eight?" got "Precisely." and "Do you know what room you're in?" got "Hmmmm." in
  three of six. OpenAI's note now says a question or request is never answered with `react`; six of six
  answered in words or with a look afterward. `hold_this` and `grab_this` fail before and after (he says
  "On it." or "Okay, ready." with the pose): unchanged here. The rest of the 50 action cases passed.
- **The dog was announced twice** (same run). "Toby." got "That's Toby...", and ten seconds later the pet
  arrival said "Ooh, hang on. Oh, Toby!". An animal coming into view is no longer announced when a saved
  pet's name was said in the last 60 seconds, by a person or in a heard line of his (`arrival_skipped`,
  `pet_just_talked_about`). It does not know which animal the camera sees: with two saved pets, naming one
  also quiets the other's arrival for that minute. Synthetic check only.
- **A writers' line answered a new subject** (second run, `c7af5057`). The joke writer's lines about one
  remark arrive after its reply and are offered on the next turn; "So lately, I've been getting into MeshCore
  LoRa radios" was answered with one, word for word. OpenAI's note now sets the new words beside the earlier
  ones. Paid probe (`tools/check_writer_lines.py`, fictional, no writer call): the radio news was answered as
  radio news in seven of seven, "What time is it?" got the time in seven of seven, and when Sam stayed on
  the subject a writers' line was used in three of four.
- **"You're right" and reading details back** (same run). Both rules were already in the persona and the
  per-reply reminder. Paid probe before any change (`tools/check_recap_and_concession.py`, fictional, six
  then seven cases): called on a miss or corrected, five of nine lines admitted it in some form, one was
  "Oh, please." with no answer and one was silence; a list of details came back as an inventory in about
  one line in four, and "Fifteen hours?" opened three of three. OpenAI's reminder now names both
  situations. After: no "you're right" in nine, one line still explained itself ("I took a ridiculous
  detour"), every correction answered in words; no inventory in 22 lines, and the number opened two of
  eight. His own beat repeating the details a second time was not probed. Claude's reminder is unchanged.
- **Quiet between lines.** The goal's next beat was planned to wait 35 seconds of quiet and other sounds
  kept restarting that wait. Unchanged.

The paid probes above: roughly 9 million input tokens on `gpt-6-luna` (mostly the 50-case action probe) and
some 400 ElevenLabs characters. One run per case or three: no measure of variety over a long visit.

## Rex's own tastes, rapport and the daily reflection — December 12

All six stages of the [plan](REX_PREFERENCES_PLAN.md#what-was-built--december-12) are built in software.
See the later live reply evidence above.

- **Everyday opinions** (on by default, `rex_opinions_enabled`): six reviewed opinions, a local lookup of
  at most three relevant opinions alongside his general tastes. Offering a view needs no model call and
  never creates an opinion.
- **Rapport**: this visit's running score from the existing joke record; lasting rapport and win-over goals
  in the store, private to their person, removed with them.
- **Daily reflection** (off by default, `reflection_enabled`): one paid review a day at most, at normal live
  shutdown within a monthly allowance. The state owner accepts or refuses each proposal.
- **Acquired tastes and favorites**, and the owner's `python -m r3x rex` commands.

Evidence: 44 focused blocked-I/O checks with scripted reply and reflection models, temporary databases and
fake clocks; the full blocked-I/O suite passed (2,719 tests, 9 skipped). One paid probe on OpenAI with
fictional input (`tools/check_tastes.py`, nine cases, each with and without the view; 1.06 million input
tokens, about 11 cents): with the view Rex gave a consistent opinion on camping and sports cars, and both
arms stayed out of it for a flooded campsite, an unrelated "exercise" and words meant for someone else.
He chose words every time; no gesture was picked for a passing mention. A read-only count on a temporary
copy of the real store: one person has saved conversation (2,147 exchanges; 970 voice-matched, 756 alone
with them), so lasting rapport reaches only the owner today. The reflection model has never been called:
what it proposes from real conversation is unmeasured. The updated estimate above includes the persona and schema.

## Short replies and standalone laughter — December 12

OpenAI and Claude can choose [`react`](EMBODIMENT_PLAN.md#a-reaction-can-be-the-whole-reply--december-12)
during ordinary conversation. One call delivers a short utterance or requests
a laugh, sigh, snort, groan, gasp or dramatic gasp. Spoken examples now include
“Wow!” and a range of reactions grouped by feeling. The longer “I've got a very bad feeling about this!” uses the
existing two-hour rest after playback. The output owner records completed sounds separately from
spoken words. A successful reaction ends the turn without another model call.

130 focused checks passed with external I/O blocked. Scripted model responses
and the ElevenLabs adapter with a fake endpoint verified the request, delivery,
interruption, silence, listener focus, replay and the signature cooldown. Live selection frequency,
sound quality and timing on Rex remain unverified.

## Body language: replay and the remaining pieces — December 12

Built after the owner asked for the rest of the [embodiment plan](EMBODIMENT_PLAN.md)
to be built and tested against saved sessions before live tests. Nothing here has
run on the robot. The [live test plan](EMBODIMENT_LIVE_TESTS.md) lists what to
watch, feature by feature.

- **Replay tool.** 278 saved sessions, 2,840 replies, through the production gaze,
  glance and posture rules. Open loop, neck angle unknown in those logs. Figures are
  in the [plan](EMBODIMENT_PLAN.md#replay-of-saved-sessions--december-12).
- **From the replay.** A face keeps its name through a recognition flicker for
  aiming (40 reply starts recovered). Furniture no longer draws a glance.
- **Seven lasting postures.** Laugh, proud, sympathetic and angry join the first
  three. An offended look-away and a proud hand flourish, each rate-limited.
- **Double take** at a new arrival that is still there, and a two-minute note of
  what caught his eye for the reply model and goal planner.
- **Turn in place toward a conversation**, behind `social_turn_enabled`, default off.
- **Expression Studio**, simulation only.
- **New trace rows:** `posture`, `mannerism`, `gaze_choice`, `head_settled`,
  `social_turn`, and two more `peripheral_glance` phases.

Review fixes verified with 325 focused blocked-I/O tests, including a simulated drive
controller, servo pulses, clocks and synthetic camera frames. Conversation turns now
require sustained views of the same group and speech from that group. They yield to
other motion and cannot back up or curve forward if a turn is blocked. A suppressed
flourish keeps its next opportunity. Replaying the same 278 logs separated 40
recovered matches from 129 unidentified gaze targets. None of the latter can be
scored for correctness.

The final blocked-I/O run completed with 2,664 tests, 9 skipped and no failures.
The startup stretch test now waits for the arm worker to schedule its first beat
before advancing its fake clock. Production startup is unchanged.
One paid probe on OpenAI with a fictional scene (six cases, about 690,000 input
tokens, half cached) for the caught-his-eye note. Saved-session replay uses real
logs and no models. Posture values, timings and every turn threshold are first
guesses. Group gaze is unmeasured: the logs hold under a minute with two recognized
people. The goal planner's use of a glimpse has not been probed. No wheels or
servos moved.

## Posture log and the first negotiator run — December 12

Live run `d799df03` (owner, four minutes, after the negotiator landed): all 8
gestures reached the controller (4 skeptical, 3 wink, 1 laugh) against 2 of 6
and 3 of 5 failing in the two runs before. Five gestures met idle motion and
were admitted after 9–30 ms. 33 of 67 idle moves completed. One peripheral
glance toward an arriving face returned without a second sighting. One short
run with one person. The gesture failure rate over a longer conversation is
still unmeasured.

That run could not show whether a feeling carried on after its gesture. The
trace now writes a [`posture` row](EMBODIMENT_PLAN.md#emotional-posture-implemented-december-12)
for each phase. Synthetic checks only. No robot run with the new row yet.

## Servo negotiation — December 12

[Conflict handling](SERVO_INTEGRATION.md#december-12-negotiating-servo-conflicts)
now reserves a single next turn and gives deliberate expressions priority
over speech decoration and idle motion. The final focused blocked-I/O run
passed (413 tests, four dashboard checks skipped). Scripted audio and
simulated pulses covered handoff, competing reservations, expiry, stop,
held poses and speech starting before a gesture is ready. A simulated wake
stretch failed on an earlier run and passed twice on rerun. Live gesture
success rates, wait times and physical continuity remain unmeasured.

## Camera and microphone agreement — December 12

The [voice reflex and speaking gaze](EMBODIMENT_PLAN.md#camera-and-microphone-agreement--december-12)
now use the microphone to choose among visible faces. Replaying the logged
camera box and bearing through the selector chose the face 8.3° right of
the camera center despite an array reading 85.2° left of forward. This
checks selection only. The final 253 focused blocked-I/O checks passed.
A simulated wake stretch failed once on an earlier run and passed on both
reruns. Live group behavior and mechanical aiming remain unverified.

## Couch test follow-up — December 12

The owner reported that Rex kept looking down after they stood up. The
camera trace showed a face high in the image and a self-chosen tilt during
that interval. Three of five gesture attempts returned ServoBusy. The
[follow-up changes](EMBODIMENT_PLAN.md#following-movement-after-the-couch-test--december-12)
passed two overlapping blocked-I/O runs of 135 and 100 checks. The second
includes synthetic standing, explicit holds, changing speech aim and short
controller contention. The exact source of contention in the live run is
unconfirmed. Repeat the couch test to measure recovery and gesture delivery.

## Returning to the listener — December 12

[Reply focus](EMBODIMENT_PLAN.md#returning-to-the-listener-implemented-december-12)
gives completed replies a brief return to the listener and questions a longer
wait. All 311 focused blocked-I/O checks passed using scripted turns, synthetic
audio, camera boxes and simulated pulses. Cases include overlapping speech,
stop, expiry, missing targets and continued head movement. Real camera aim,
timing against the final spoken words and group behavior remain unverified.

## Quiet movement and thinking — December 12

[Idle rhythm and thinking](EMBODIMENT_PLAN.md#quiet-movement-and-thinking-implemented-december-12)
keep small head moves frequent, stagger reaching arms and reduce spontaneous
scans. All 197 focused blocked-I/O checks passed on the final run. One
simulated wake stretch took the direct route on an earlier run and passed
in isolation and on rerun. Startup logic was unchanged. Synthetic replies,
fake clocks and pulse simulation only. Live timing and noise remain unverified.

## Peripheral attention — December 12

[Stages 4A and 4B](EMBODIMENT_PLAN.md#peripheral-attention-implemented-december-12)
let fresh face, pet and object detections prompt a brief head glance and
a conditional return. The full blocked-I/O run passed (2,619 tests, 9 skipped).
Synthetic camera boxes, fake clocks and simulated servo pulses verified
priority, cooldown, interruption, disappearance and return aiming. No live
camera or hardware evaluation. Missed arrivals, false glances, mechanical
aiming and how natural the timing feels still need room testing. Radar and
autonomous investigation remain future work.

## Voice and body timing — December 12

[Leading delivery tags](EMBODIMENT_PLAN.md#voice-and-body-timing-implemented-december-12)
can cue laughter, mischief, sarcasm and excitement at phrase playback.
The full blocked-I/O run passed (2,604 tests, 9 skipped). All 28 focused
checks passed, including the streamed-tag test added during the full run.
Scripted replies, synthetic audio and simulated pulses only. Actual voice
alignment, tag frequency, mechanical timing and camera impact remain unmeasured.

## Emotional posture — December 12

Skepticism, delight and disappointment now [carry across a reply and fade into idle](EMBODIMENT_PLAN.md#emotional-posture-implemented-december-12).
All 174 focused checks passed. The first full run reported
`RuntimeWorkersDidNotStop` in the wake-word test while driving. That module
passed in isolation (17 checks) and the fresh full run passed (2,595 run,
9 skipped). No shutdown limits were changed. Synthetic speech, clocks and
servo transport only. Live expression frequency, gesture readability, noise
and timing remain unmeasured.

## Conversational gaze and quiet delivery — December 12

The [embodiment groundwork](EMBODIMENT_PLAN.md) opens a speaking cycle on its
gaze target, protects recent speaker attention from idle diversions and quiets
decorative arm movement for whispers, sighs and exhales. The full blocked-I/O
run completed successfully (2,581 tests, 9 skipped). The last gaze refinements
landed during that run. All 126 focused checks passed on the final changes,
including a gesture interrupting quiet playback and listening without a face.
Synthetic playback, faces and pulse transport only. Physical readability,
accuracy, acoustic impact and live timing remain unmeasured.

## Turning to face: what a person says, then the camera, never the microphones — December 6, run `9e1af4dc`

Owner: Rex turned away from him, answered late with jokes, and could not face him on "to your slight left";
"the mic is unreliable, spoken directions should take precedence". The microphone's one reading (64°
right) turned him away while the owner sat recognized in view. Now the wheels never turn by what the
microphones hear: the speaker is their recognized face (found again when the step runs), and a side a
person says ("on your right", "slight left") is always turned to first. The late replies were the joke
writer's two chair lines said in the next two replies; now one line from each batch is said and the rest
dropped (the writer keeps its first place). [Details](DRIVE_BASE_INTEGRATION.md).
- **Paid probes** (OpenAI, synthetic; under about $1 estimated from token counts, humor runs included): "slight left" turned left 3 of 3;
  the text-only humor probes did not reproduce the first late reply (old and new wording both answered
  "Why did you turn away from me?"), so the reply wording was left as it was.
- **Not yet on the robot.**

## On the charger he turns at most 270° either way — December 6

Owner request: on the charger he may turn in place, never travel, and no further than 270° from the
heading he was plugged in at, so the cord does not wind around him. Drive firmware 0.2.29 counts the
turn since plugging in (gyro, else wheels), slows a spin to stop at 270° and always lets him turn
back; the count survives a controller reboot and resets when he is unplugged or plugged in again. A
telepresence caller is told "turned as far as the charging cord allows". 0.2.29 still refused asking
Rex himself ("turn to face me", run `3053748c`); 0.2.30 and the Mac now run a person's turn and face
steps on the charger, going the other way round when that keeps the cord within its limit. His own
plans still wait for unplugging. Then (run `0a95be99`) "turn to face me ... I'm on your right" failed because
nobody was in view and the microphones could not place his voice; Rex blamed the charger. Now the
side a person names is turned to before facing whoever is there, with no side he asks which, and a
rejection is explained by its real reason.
- **Evidence:** native firmware checks with the real control loop and battery code (163 pass); host
  full suite 2,576 pass (9 skipped). Synthetic only.
- **Flashed** at the owner's request: hello `0.2.30-charger-own-turns`, on the charger, sensors up,
  no motion commanded.
- **Paid probe** (OpenAI, synthetic contexts, about $0.50): the "I'm on your right" case faced right in
  7 of 7; with no side named he asked which side in 7 of 7.
- **Not yet on the robot:** asking him to turn on the charger, a call turning him to the limit, and
  how far the real base coasts past 270°. Rex Call shows the raw hold name `cord_limit` until the app is rebuilt (needs Xcode).
  ([details](DRIVE_BASE_INTEGRATION.md#at-most-270-degrees-either-way-on-the-charger--december-6-2026-firmware-0229)).

## Talking less without going quiet; calmer idle movement — December 5, run `93469838`

Owner: "I asked him to speak less for a while, and instead the LLM chose to be silent for a while ... I was
hoping he would just speak less frequently, maybe every few minutes instead. It would also be cool if we could
have a tool call that would allow the LLM to slow down the amount of idle servo motion." In that run his own
lines came every 10-45 s; "Can you speak less for a while?" could only call `stop_chiming_in(quiet)`, and he
started nothing for the remaining five minutes. Agreed with him: merge the quiet switch into levels.
- **One tool** (`semantics.conversation_settings`, replacing `stop_chiming_in` and `resume_chiming_in`).
  `talk`: normal, less, rare, quiet, silent; `every_minutes` when a number is given (a number alone means
  less); `idle_motion`: lively, normal, calm, still; `for_minutes` ends a level by itself. A person's turn
  only; a spoken "be quiet" still sets quiet without the model. The state owner keeps the levels on the
  initiative record (`proactive.Initiative`; `quiet` and `silent` are now views of `talk`); they reach the
  reply as `participation.talk`, `own_line_every_minutes`, `idle_motion` and minutes left, and reset on restart.
- **Spacing** (`runtime.proactive_tick`, gate `talk_spacing`). At less (3 min) or rare (10 min) nothing of his
  own starts, and no goal is planned, until that long after his last heard line; replies, a newcomer's
  greeting and an owed reply are not spaced; a pet's arrival is skipped meanwhile.
- **Idle pace** (`idle_motion.PACE_STRETCH`, read through `IdleMotion.pace`). calm stretches the arm and
  visor rhythms, the poker and throttle rests, glances and room looks by 2.5; still sends no idle arm or visor
  move, glance or room look and keeps the head on people; lively 0.7. Talking motion and poses are unchanged.
- **The acknowledgment.** Every change is said in plain words with no tool; only a release from quiet or
  silent keeps tools for the rest of the request (October 22). Probes found every looser choice misused:
  offered all tools, 9 of 10 follow-ups said the line through `conversation_feedback` ("conversation_settings"
  once, "I can't change that setting" twice); offered fewer, an accent, empty joint moves, and `hold_arms`
  freezing arms that were asked only to fidget less.
- **Prompts.** The SOCIAL STATE paragraph, in both the OpenAI (`adapters/hosted.py`) and Claude
  (`adapters/claude_prompt.py`) copies, names the levels: "speak less" is less, never quiet; "stop fidgeting"
  is idle movement; "keep your arms still" stays a held pose.
- **Evidence.** Synthetic: 14 new blocked-I/O checks (`tests/test_conversation_settings.py`), the old quiet
  tests moved to the new tool. Real reply model, fictional Sam, text only, stand-in body
  (`tools/check_conversation_settings.py --live`, OpenAI, $1.17 for all seven passes): the final pass chose the
  right level in 22 of 22 (two runs of eleven phrases, among them the owner's own words, a release from quiet
  and from less, "quit fidgeting", a sparkle request that must not change anything), each said in a plain line.
  "Can you also stop moving your arms for a while?" stays `hold_arms`.
- **Not shown.** No robot run: whether calm looks calm rather than dead, whether still looks frozen, and
  whether three minutes feels right are for the owner. Claude's copy of the wording was not probed.

## Callback humor, the joke writer used, the OpenAI humor wording — December 4

Owner, after the week's logs were read back to him: "There's no callback humor. V2 of the project had a callback
humor programmed into it ... Fix how the smarter joke writer gets used so it gets used more often." In the eight
OpenAI runs of November 28 - December 3 (513 of Rex's lines) the writer wrote 275 lines and 21 were said, though
they were on offer for 174 of his spoken turns; 35 lines joked about his own flying or steering and 34 dressed a
pet or an errand up as royalty, a court or an expedition; the reply model noted a landed joke once, so no
running gag ever formed; and the reply sees only the last 6 to 13 exchanges.
- **Callback bank** (`jokes.py`, table `callback_moments`). The joke writer, already called beside each
  exchange, now also names one moment worth bringing back (a boast, a slip, a mix-up) and says whether Rex's
  previous line landed or flopped, from the person's words and any smile. The state owner keeps both
  (`CoreState.writer_notes`): a landed line joins the joke record and returns as a running gag; a moment joins
  the bank, twelve an audience, sixty days. Moments follow the person they were said with, or the general room
  for an unrecognized voice, and go when the person is forgotten.
- **Bringing one back.** `callbacks.earlier_tonight` (this visit, at least three minutes old) and
  `callbacks.last_time` (earlier visits, with when) reach the reply and the writer. The reply model decides
  whether what was just said connects; code only paces it: one every four minutes, three a visit, a moment
  once a visit, a week's rest after use. Use is known from `used_material`, the writer's `callback_to`, or
  his heard wording.
- **The writer's lines.** Each batch now says what it was written about, lasts three turns or three minutes
  (was two and two), and rides last on the request (`OpenAIBrain._humor_notes`): on a reply as "use one if they
  are still on that subject", on a beat of his own with nobody having spoken as his topper in place of the
  planned remark. Asked at most every 25 s and 40 times an hour (was 45 s and 30): about half a cent a call,
  so at most about 20 cents an hour of talk, a few cents more than before.
- **OpenAI character** (`adapters/hosted.py` only; Claude's copy untouched). His flight record is no longer the
  first thing in his character and three of its sample lines are gone; a wrong turn or misheard word gets a
  plain fix; the "office" joke is named in its other clothes (royalty, courts, tenants, expeditions); a
  CALLBACKS section says what a callback is. A fuller rewrite with every sample line replaced by a described
  situation was tried first and withdrawn: see the evidence.
- **Evidence.** Synthetic: 2,074 touched blocked-I/O checks pass, eight new in `tests/test_jokes.py` (a landed
  line becoming a gag with no `note_bit`, a moment offered only once it is earlier tonight, resting after use,
  three a visit, a writer's callback piece, forgetting, the two last-word notes). Paid, text only, fictional
  Sam, real `gpt-6-luna` replies and `gpt-5.6-terra` writer and judge (`tools/check_humor.py --live --before
  HEAD`, about $1.15 in all, OpenAI): in the callback scenario Rex brought back the early boast in all three
  runs ("Five a.m. Sam has been missing for six hours", a writer's line said word for word) and the bank
  marked one, two and two of its moments as told. Writer lines said: 10 of 33 batches with the old character and 11
  of 30 with the new, against 21 of 109 in the logs, so the gain is the code, not the wording. Jokes on his own
  flying: 6 of 56 lines with the old character, none in the three runs of the new wordings. The judge's "funny" score did
  not improve: 2.44 old, 2.20 for the full rewrite over nine scenarios, then 1.75 and 2.08 on four scenarios
  (old: 2.62) for a tightened rewrite and for the wording now installed. One run each, six lines a scenario,
  and a judge that sees one conversation cannot hear a joke repeated across a week.
- **Not shown.** No robot run and nobody's laughter. The topper on his own beat has one probe step in one scenario
  and was not counted separately. Whether callbacks across real visits feel earned or forced, whether the
  writer's "landed" notes are right, and whether the plainer lines are funnier to the owner are for the next
  live runs: `callback_told`, `writer_note_kept` and `joke_recorded` in the session log count them.

## A dark room: he offers the light — December 4

Owner: "Rex has control of the lights for certain rooms that have IoT controls. Could he notice that a room is
dark and offer to turn the light on in that room?" Agreed with him: an offer only, quiet when a TV is on, no
hour excluded. In the December 3 run his picture was that dark and his owner's face went unrecognized.
- **Dark** (`places.py`). From the camera picture while he stands still: median grey level 30 or under with
  .6 or more of it darker than 40, for twenty seconds, in the room a person told him he is in. Calibrated on
  his 120 described photos: lamps-off rooms the picture model itself called dim or dark are 13 to 30 with .63
  to .84; lamp-lit evening rooms 30 to 67 with .38 to .57; daylight above 80. Something within 0.6 m in front
  is not a dark room; rolling starts the count again.
- **Which light** (`house.lights_off_in`). The lights whose Homebridge name holds the room's name ("Kitchen
  Light", "workshop lights"), read fresh and all off. Nothing if one is on, if the house does not answer, or if
  a TV is on that is named for this room or for no room he knows. Read on its own thread; nothing is written.
- **The offer** (`dark_room.py`, `session.DARK_ROOM_BEAT`). His next beat when someone is around, a question
  naming the light. He cannot switch on that turn. A yes is a person's turn, where `house_devices` already
  works. One offer a room in six hours whatever the answer, kept across restarts; lit before he gets to it,
  the beat is let go.
- **Evidence.** Synthetic: 2,074 touched blocked-I/O checks pass, eleven new (`tests/test_dark_room.py`).
  Real reply model, fictional Sam, fake Homebridge, text only (`tools/check_dark_room.py --live`, OpenAI, about
  a dollar): he offered the kitchen light in 8 of 8; "Yeah, go ahead." switched it on in 3 of 3; after "No,
  leave it off." it stayed off in 5 of 5, though in 4 of those he sent a needless "off" to the already-off light.
- **Not shown.** No robot run, no real Homebridge (it did not answer from this machine on December 4), no real
  light. The darkness bar is from saved photos, not live frames. Rooms need a person's naming, and a light
  needs the room's name in its own ("Left Light" belongs to no room). He does not ask which room a TV is in.

## Something gone from a room he knows; a change is not a surprise twice — December 4

Owner: "would it work in reverse, if a thing that's been there a lot, like my telescope, that's suddenly gone?
Would he say 'oh hey where did your telescope go?' mainly for large omissions of things that are usually there
but suddenly gone? Or ... if the christmas tree was gone in January". It did not: December 3 looked only for
what had appeared. Extends the section below, which describes the first version.
- **Gone.** The same hosted look now also names big things that every earlier photo shows and that are plainly
  not there, their place in clear sight. Code counts it only with photos from two earlier days ("usually
  there"). It reaches him as `right_now.familiar.view.gone_from_here` and as his next beat
  (`session.GONE_THING_BEAT`): ask where it went, or guess from the date and what he knows.
- **Not a surprise twice.** He files a photo once per direction, so old photos stayed "before" for good and the
  same change would have been news again after its three days. Now the frame of a noticed change is kept as a
  photo, and so is one a day of any view he compares (the newest four a view; `source='kept'`, no spot or room).
  "Before" is the closest photo from each of the two latest earlier days. Noticed changes are remembered a
  month, shown as new or gone for three days.
- **Same view** raised from .85 to .88: with his photos swapped, a pair at .869 (another angle on the television
  wall) named furniture new and gone that had not moved.
- **His question is allowed.** A beat about something new or gone may ask even while an earlier question of his
  is unanswered, as the October 23 "what if" may (September 18 ruling otherwise unchanged).
- **Evidence.** Synthetic: 2,202 touched blocked-I/O checks pass, five more new. Real picture model on his
  saved photos, no robot (`tools/check_room_changes.py --live [--reverse]`, about four cents in all): forward,
  the tree named new and two other views nothing; swapped (the November photo as now, the tree photo as
  before), "Christmas tree" named gone in 4 of 4 looks and the two other pairs nothing in 3 each. Real reply
  model, fictional Sam, text only (`tools/check_new_thing.py --live --scenario gone`): after the question was
  allowed he asked after a vanished telescope in 3 of 3; before, 1 of 3 was refused as a stacked question.
- **Not shown.** No robot run. No photo of his shows a room with something truly removed, so "gone" is tested
  only by swapping photos, and with one earlier day where production wants two. The January tree guess was not
  probed (it needs a January date). Small things are still not noticed.

## Something new in a room he knows — December 3, run `86614190`

Owner: "I wanted to show Rex our new christmas tree, and he saw it and named it, but there was no excitement
simulated about the novelty. I thought we had programmed a novelty routine ... I had to coax it out of him."
In the run he listed "a lit Christmas tree on the left, an open doorway ahead" like furniture; told "Yeah, the
Christmas tree is new" he joked about getting lost in the hallway. Cause: only the familiar half of October 31
existed. His view counted as *everyday* (the room is background), "Christmas" was on his worn-out list, and
nothing compared the room with how it had been ([room recognition](ROOM_RECOGNITION.md) said object novelty
was not ported). The object detector has no Christmas tree either.
- **Noticing** (`places.py`, the room evidence owner). Standing still with a sharp frame, when he has photos
  of the same view at least twelve hours old (fingerprint .85 or closer, the two nearest), the frame and those
  photos go to the hosted picture model (`changes()` beside `describe()`), which names up to three big things
  that were not there before and is told to name nothing when unsure. One small call a view a run, at most
  twelve a run, thirty seconds apart; kept in `place_changes` for three days.
- **Knowing** (`right_now.familiar.view.new_here`): the things, and when he first noticed each, while that
  view is in front of him. The guide and both providers' characters say a new thing is news even in an
  everyday view, never off limits for being worn out, and met with surprise and interest before any joke.
- **Bringing it up** (`session.NEW_THING_BEAT`, `runtime.py`). A thing just noticed becomes his next beat,
  ahead of his goal's, when someone is around. If a heard line of his names it first, the beat is let go; not
  got to in three minutes, it is dropped. The same thing seen from another side is not news twice.
- **Evidence.** Synthetic: 2,197 touched blocked-I/O checks pass, seven new (`tests/test_familiarity.py`).
  Real picture model on his saved photos, no robot (`tools/check_room_changes.py --live`, about half a cent):
  that evening's tree view against its November 24 and 25 photos named "Christmas tree" (1.8 s); three other
  views with earlier photos named nothing (2.6 to 4.1 s). Real reply model, fictional Sam, text only
  (`tools/check_new_thing.py --live`, three runs each, OpenAI): with nobody mentioning it he brought the tree
  up in 3 of 3; told it was new he answered about the tree in 3 of 3, in his dry voice, where the run's line
  was about the hallway. How excited that sounds is the owner's to judge.
- **Not shown.** No robot run. That evening he stood where he had no earlier photo from that exact place; the
  comparison uses the nearest earlier photos of the view, which the probe shows existed. The reply to "tell me
  what you see" is written as the comparison starts, so the tree is listed first and remarked on a few seconds
  later. False "new" things (a different angle, a moved chair) are measured on four views only. Small things
  are not noticed. Things gone missing: see December 4 above.

## The same two runs, second pass: a voice kept on, asked roasts, "repeat after me", talk to the dog — December 2

Owner, December 2: build "speak in Bret's voice from now on" as a tool like the accents; "Come here, Toby" was him
calling the dog; "repeat after me" was for Rex to wait for his next words and say them back in Rex's own voice,
"even if there's a pause"; "Why couldn't he roast me well either?"; and fix what else went wrong in those runs.

- **A person's voice, kept on.** `voice_mode` has a new mode, `person_voice`, with `voice_of` (`self`, or the
  person's record). From that line on every line of his is synthesized in that person's ElevenLabs copy (the one
  "impersonate me" made, or made now from their saved recording, about 3 s) until someone turns it off, another
  mode is asked for or he restarts. The words stay his: the per-turn note says he is still Rex and never speaks as
  them. A person with no copy is refused (`VoiceCopyNeeded`) and he offers to make one; a failed upload or a copy
  that is gone (the person forgotten, its slot needed) leaves him in his own voice. Saved canned lines stay his.
  One sentence in their voice is still `impersonate` ([impressions](IMPERSONATION.md)).
- **Why the roast was weak.** Asked five times, every answer was about the last two minutes or about the asking
  ("you ordered a roast, then pulled the emergency brake"). About 12,000 characters of what he knows about the
  owner were in the reply's context and none was used: the quick reply model reached for the nearest thing. The
  writer's side material did not help: it was not asked on the first request (its 45 s pace), arrives a turn late
  by design, and was about the asking too. **Now** an asked roast is the new `roast` tool: a lead-in said at once,
  then the writer model writes five jabs from the person's whole record (up to 40 facts), each on a different
  fact, none about the asking, the roast or Rex; the reply model says the best two or three. What he knows is
  used only for the person he is talking with or someone recognized there, never an absent person's record. The
  jab he says is recorded like any used bit. Only with the OpenAI writer (not offered on Claude).
- **"Repeat after me."** New tool `repeat_after_me`: with the words in the same breath he says exactly those
  words; with a pause he says nothing and the next words heard within 90 seconds are said back by code, word for
  word, in his own voice, with no model call. Two prose-only attempts failed first (told to repeat the line, the
  model answered with a comeback 4 of 4), which is why the code says it.
- **Talk to a pet is not a request.** "Come here, Toby" and "Toby, sit" are now named in the instructions as the
  pet's, never a move for him (both providers' copies, the silence tool and the drive tool).
- **"Act normal" and a misheard mode name** while a mode is on mean that mode off ("cancel game mode" during pride
  mode was heard for "gay mode"); it had become a pose release and "there's no game running".
- **An accent line of his own** needs their words this turn to name the place; asked who he can impersonate he
  had answered in a British accent from nowhere.
- **"Are all of your sensors working?"** `systems_status` now carries the eight range sensors' readings, whether
  the front and rear depth sensors, the gyro and the climate sensor are reporting; he had said he could not tell.
- **A tool that would be refused is not offered.** With the voice unplaced, `conversation_feedback` was refused
  twice in one run, each costing a second model call (4 and 9 s to his first words); it is left out then.

Paid probes on OpenAI (about $1.20 in all), production Session, synthetic audio, nothing played or moved:
`tools/check_run_repairs.py` (new; a private temporary snapshot of the live store so the roast uses the real
record): the voice switched on and off on the run's words; roast 2 of 2 through the tool with jabs on Voyager,
Copenhagen and Waterford, the printed telescopes, the dogs and his job, lead-in at 1 s and the first jab at about
6 s; "repeat after me" 4 of 4 after the tool (0 of 4 before); "act normal" and "cancel game mode" switched pride
off; no accent on the impersonation question; the sensor question read the report.
`tools/check_drive_planning.py` (three new cases): "Come here, Toby" 3 of 3 silent after the wording (1 of 2
before), "Rex, come here" 3 of 3 an approach.

Checks: the full blocked-I/O suite passes (2,513 run, 9 skipped; 16 new).

Not changed: the coffee table (the leg that hit it overran its 0.7 m, eased since December 1; the table is still
below most of his sensors); stop words were heard within a second both times; the Christmas bars (the board ran
0.11.0 and was sent the Christmas panel; what the owner saw instead of falling icicles is not in the log, and
firmware is not touched without his request); the heat. Nothing here has run on the robot.

## Runs 522663b2 and 3f8b9c8c: a named face is saved, the hot Mac, the voice copy, honest moves — December 1

Owner, after two runs on December 1: Rex would not save a guest's face from a few feet away, used the slow
on-device voice for the owner's own voice a minute after the quick one, "and other issues". What the logs showed
and what changed (software only; nothing below has run on the robot):

**Why her face was not saved.** Four causes together. (1) On November 29 "my friend Exudica" was heard as
"Azutika" and saved as a second person holding her two face views; the real Exudica record had none. The records
are merged (backup `local/core.before-azutika-merge-20261201.sqlite3`; the junk "Joey" record from a mishearing
of Joy went too) and "Azutika"/"Zutica" are in the owner's `transcript_corrections`. (2) For "This is Exudica.
I'd like you to remember her face." the model used the pet-and-thing photo tool three times; that tool cannot
save a person. (3) The camera was slow by then (below), every look began a new face and each reply was told no
face was in view. (4) The introduction would have been refused anyway: her face matched "Azutika".

- **A face a person names is saved at once** (owner: "if a person is in view and someone tells you their name
  it's saved the way an animal's is"). `introduce_person` saves the best view the camera has of that face, one
  being enough, including a view too dim or soft to learn from unasked (`FaceSample.nameable`: found, embedded,
  64 px or wider). With no face pointed at, the one face in view that is nobody else's is taken. Naming someone
  already saved adds views to them. Still refused: a face that looks like another saved person, and a known
  person's name put on a face scoring under .35 against their views (a different person's face scored .24 at the
  99th percentile in the logged runs; she scored .3 to .6 against her own two views).
- **More views per person.** Up to 12 (was 6). An introduced person's face keeps being gathered for the visit
  until four views are saved, 20 s apart. A known person gains two views a run when their own confirmed voice,
  their face alone in view and a recognition score under .72 agree. A view is scored against a person's three
  closest saved views, not the mean of all, so views with and without glasses do not mark each other down.
- **Fairer clear-view floors.** The floors were set on the owner's face. In the same light the guest (dark skin,
  glasses) failed "too dark" in 15% of looks and "too blurry" in 51% (his 1% and 20%): the blur measure is edge
  contrast, which falls with the light a face returns. Blur is now judged as if the face were evenly lit (gain at
  most 2.5) and the dark floor is 18, not 30. On the logged looks her clear views go from 363 to 464 of 573, his
  from 295 to 348 of 400. On the real models, his and her stored crops darkened to 30% still embed .78 to .88
  against their own views and now pass.
- **Wording.** Asked to remember a person's face, the model uses the introduction and says plainly whether he has
  it; the photo tools say they are for pets and things. Paid probe `tools/check_face_naming.py` (real reply model,
  synthetic faces, about 4 cents a case): the run's words introduced Exudica and saved her face from one dim view
  in 5 of 5 ("I've got her face now, Bret."); "this is my friend Exudica" 1 of 1; a toy shown was not introduced.

**The Mac runs hot.** The robot's Mac has no fan. In 8 of 10 runs over eleven minutes since November 17, macOS
raised thermal pressure to moderate and then heavy 6 to 14 minutes in (system log, both December 1 runs) and cut
the processor's power: a camera look went from 0.45 s to 2-8 s, replies drifted past four seconds, and an
on-device voice take timed out. The session log said nothing about it.
- The thermal level is in every `resources` row and a `thermal_pressure` row marks each change (`thermal.py`).
- Faces stay in view at the pace the camera really keeps (two and a half looks, at most 8 s; two slow looks in a
  row, so one pause still drops a face). Conversation and introductions use it; head aiming keeps 1.5 s.
- Hot, or after a look over a second, the face reader rests as long as it looked (a second at least) instead of
  starting the next look at once.
- Not fixed in software: the heat itself. It needs air moving over the board.

**The owner's voice on the quick engine.** "Say what time it was in my voice": his voice was unconfirmed on that
turn, the model named him by record instead of "self", and the take went to the on-device engine from his
enrollment clips and gave up after 60 s. A person with an ElevenLabs copy this run, or a saved recording for
one, now always uses it, however they were named.

**Moves.** "Turn around and face me" with his voice unplaced was refused whole; after a move a person asked for,
"face the speaker" now faces the person he finds (a lone one is still refused). A finished move that did less
than asked (under four fifths of a turn of 30 degrees or more; a "come here" that never rolled) no longer plays
the line written beforehand ("There. Facing the other way now." after 101 of 180 degrees; "Here I am." after
turning in place): the model says what he did. A crawl through tight space slows as its distance runs out, like
other rolls (a 0.7 m leg round a coffee table ran 0.92 m at 0.45 m/s and hit it).

**Roasts.** Three roasts were about his own wheels and the asking. The OpenAI character and the joke writer now
say an asked roast is two or three jabs at the person from what he knows of them, never the asking or himself.
Paid probe (`check_humor.py --before HEAD --scenario roast_me`, 2 runs an arm, about 30 cents): with the person's
facts said moments earlier both wordings roasted the person (judge 2.6 new, 2.75 old, of 5); the new one had no
lines about his own act (old: 2). Not shown to fix the run, where the facts were older saved ones.

Checks: 2,479 blocked-I/O checks pass (11 new). Real face models on stored crops; OpenAI probes above (about
$0.55). Open: all of it on the robot; whether one dim view recognizes her next visit; hot-Mac behaviour;
"Come here, Toby" to the dog sending him after the dog; "repeat after me" read as an impression request; his own
voice unconfirmed on about half the owner's turns while his servos move; four LED board reconnects; the joke
writer's material arriving a turn late for an asked roast; the low table the sensors do not see.

## Searching the web when asked — November 28 (night)

Owner request after run `9a1c31ab`: told of a 5.0 earthquake in Los Angeles and asked to "search the web", Rex
re-read the morning's fetched stories (`news_today`) five times, said "proper search this time" over a search that
never ran, and at last said he could not search. V2 had a web search; V3 had ported only its daily news.

- New tool `search_web` (`src/r3x/web_search.py`), offered on a person's turn: one hosted search for what they
  asked (OpenAI Responses `web_search`, `gpt-6-luna`, the search forced, 20 s limit; the Claude search when
  `llm_provider = "claude"`). It returns a few plain sentences, the outlets, and the event's day relative to today.
  An answer is kept only when a page the search returned backs it; links are stripped. Nothing is saved.
- The one reply model asks and answers (V2's search model wrote the spoken answer itself). The lead-in is said at
  once and covers the search.
- The same question within ten minutes is not searched again; at most 40 searches a local day.
  `web_search_enabled` (default on) turns it off.
- `news_today` no longer says "no web search", and sends a "check it" or "it happened" to `search_web` instead of
  another read of the same list. One line in each provider's prompt.

Checks: 2,463 blocked-I/O checks pass, 19 new (`tests/test_web_search.py`). Paid probe `tools/check_web_search.py
--live` (real reply model and real searches, synthetic audio, about $0.10): all six cases right. "Search the web."
after the run's exchange, "There was a 5.0 earthquake in LA today." (it found the 9:30 AM Manhattan Beach 5.0 in
USGS and AP reports), the Star Wars 50th and the World Series each searched and answered with outlets. "Did you
read any news today?" used the fetched list, and "How was your day?" searched nothing. The lead-in was heard
1.1-2.4 s after speech; the search took 6.1-7.5 s, so the answer came 9-12 s after speech. Each lookup used about
13,000-21,000 input tokens and one or two search calls, about one to three cents. **Not yet run on the robot.**

## First robot run of the own-thread work, and what it changed — November 28 (evening)

Run `7813a081` (6.6 minutes, the owner and Max, Rex on the charger; real hardware). What the log shows:

- His record of moves worked: each move was kept with its reason, and one made while the camera did not recognize
  the owner was still shown on the next turn. Nobody asked "why did you do that?" about a move of his own.
- Reply speed was unchanged: median 2.6 s from end of speech to first audio over 14 replies (2.4-2.8 s in the three
  runs before); the two over 4 s were a voice switch and a remark made while he was talking.
- The trip-with-moves work (step 3) was not exercised: the wheels were unavailable (charging) for the whole run.
- Cost about $0.41 (three plans, 16 turns of his own; cost per reply call unchanged).

| Found in the run | Repair |
| --- | --- |
| "Can you do a little dance?" was refused and he said "I couldn't complete that movement." `Dance.start` refused whenever any other servo request was under way; idle head movement had restarted two hundredths of a second earlier, as it does after each of his lines. (Dance code of November 25; one earlier request happened to land in a gap.) | A dance starts while a small move is under way and waits for the servos before its first phrase, as it already did between phrases. Still refused when the servos are parked, stopped or faulted. |
| Asked "Why not?", he said "The controller rejected the whole-body routine": his record said only "it didn't happen". | A refused pose's reason reaches the record, and `actions.WHY_NOT` puts the known ones in words ("it didn't happen: you were in the middle of another move", "got part of the way, then stopped: something was in the way"). An unlisted reason is left out, never shown as a code; the note says to admit not knowing. |
| The dance was gone from his record after about three and a half minutes: lines said with a nod filled the eight rows. | His moves are kept in their own eight rows (`Actions.moves`); the action-continuity rows are unchanged. |
| "What are you thinking about right now?" was answered to the owner as "I'm thinking Bret has given up on the dance and is still here anyway": the goal note is written about people by name, and he left out what he was after. | The `agency_plan` note says these are thoughts he had to himself, to be said to the person as "you", with what he is after as well as what set it off. |
| "Before this" for a goal about a person was only the person's name and "you had done what you set out to do". | A retired goal keeps its narrative, shown as `before_this.in_your_words`. |

Also seen in the run and not changed (not part of this work): a sentence that looks like the owner's ("I don't
remember.") was dropped by the voice check (score 0.09) while eleven phantom sounds were correctly ignored; four
camping questions in under two minutes, one tacked onto a reply; a curiosity topic (telescopes) marked as asked by a
line that asked nothing.

Evidence: 1,916 touched blocked-I/O checks pass, five new (one in `tests/test_dance.py`, four in
`tests/test_own_reasons.py`). Paid probe, real reply model, fictional input (`tools/check_own_thread.py`, two new
cases, about $0.14 in all): "what are you thinking about" spoke to the person and named the food he was after 3 of 3;
"why not?" gave the recorded reason 6 of 6 ("the controller" in 2 of the first 3, in none of 3 after a wording
change; "servo" in 2 of those 3); the five earlier cases held on two rounds each (one "how was your day?" drifted to
the plant, one telescope answer gave a reason of its own). The dance fix has not run on the robot.

## Review of the own-thread work and its repairs — November 28

A review of the three steps below (same day, before any robot run) found these, each reproduced and fixed:

| Found | Repair |
| --- | --- |
| His recent moves were filed under the faces the camera saw that instant (a recognized person or a track number). In ten days of logs that matched between a move and the very next reply 54 of 107 times, so about half the moves people asked for, and half of those from goals about a person, were already missing one turn later. | Filed by the private audience of the turn, as his goals are (`Actions.begin(person=...)`, `recent_acts(person, ...)`). A move made with someone's private memory in play is shown only with that person; one made with nobody's holds nothing private and is shown to anyone. Added to the picture once the private audience is known (traced as `recent_acts`). |
| A trip blocked part-way read "it didn't happen" (10 of 68 baseline trips ended part-way). | `partial` reads "got part of the way, then stopped". |
| A trip of his own written with moves while head and arm moves were unavailable (a person's pose still held) was refused whole: no trip, and the turn failed. | The moves are dropped, noted in history and traced (`trip_moves_dropped`); the trip goes on, for a person's request too. |
| After a restart, a goal of the previous run was offered as what he was on "before this". | Goals loaded from an earlier run are marked and never used for `before_this`; a restart or new session ends the look back. |
| A goal whose beats were all skipped or talked over ended as "you had done what you set out to do" (100 of 554 planned beats completed in nine days). | Retired goals keep `beats_done`; with none, "it never got its moment, so you let it go". |
| On an impersonal beat, a reason the performer wrote itself, with someone's private memory in front of it, was shown to any audience (not observed; possible). | Only the planner's own reason for an impersonal beat goes to any audience. |
| The step 3 wording added "a little arm dance on arrival" to both planners and the drive tool, after the owner said he dances too much. | Removed. |
| Internal labels in his record ("rolled over to face-7f3a91"); a head-only move on arrival waited for the arms' return. | Targets are worded by kind ("the person there", "someone out of view", "another room"); only an arm move waits. |

Also corrected below: "How was your day?" was reported as 2 of 2 without the plant; across all four recorded rounds
one answer steered to it. Not changed: nods and tilts with a line are not shown as moves but still take slots in the
eight-row record.

Evidence: 1,908 touched blocked-I/O checks pass, eight new or rewritten in `tests/test_own_reasons.py`. Paid recheck
of the two "why did you" cases (`tools/check_own_thread.py`, a few cents): both dance answers used the recorded
reason; one of two no-reason answers again half-borrowed the goal. No robot run.

## One act, several parts: moves with a trip — November 28

Owner, November 28: "Very rarely does the LLM decide to combine things together, like a movement of the wheels
with an arm. We tend to have to program that as python." Step 3 of the [own-thread proposal](OWN_THREAD_PROPOSAL.md).
The model makes one tool call per turn, the wheel tool had no arms in it and the pose tool never moves the wheels,
so a roll ending in a reach could not be written.

- **The drive tool takes moves.** `drive_base` gains `poses_before` (moves that belong to leaving, made just before
  the wheels start: a wave goodbye) and `poses_after` (moves for when he gets there, made once every step
  completed: the high five or held-out hand, a head tilt at what he rolled to). Up to four each, from the named
  poses, gestures and looks. Not offered: hand steps (holding things), the toast, the dance and the visor over his
  eyes, which have lifecycles of their own or would blind him. The pose tool's description says a move together
  with a trip is one drive plan.
- **Nothing moves an arm mid-roll** (October 24 ruling): moves come before or after, never while the wheels turn.
  After a trip the arms' return from their drive stance is waited for first; without that an arm move was refused
  as busy. Moves on arrival are never made when the trip stopped short.
- **Same owners and checks.** Each move goes through the one servo owner after the previous arrives; an arm kept
  tucked beside an obstacle stays tucked; a move that cannot run is skipped, its receipt in history, and the trip
  goes on. Without servos a trip with moves is refused before anything moves (`RobotPoseUnavailable`). The drive
  plan, its limits, receipts and replans are unchanged. His recent acts read "moved: nod, then rolled forward
  0.5 m, then moved: wave".
- **Planner wording** (both copies): a drive beat may begin or end with moves, written as one beat, not two that may
  be let go in between.

Evidence: 1,902 touched blocked-I/O checks pass, four new in `tests/test_own_reasons.py` with the simulated base and
servos (a nod before, the trip, a wave after, in that order; no arrival moves after a stopped trip; refused without
servos; the excluded moves are not accepted). Paid, fictional, `gpt-6-luna` and `gpt-5.6-terra`, about $0.72 in all:

- `tools/check_drive_planning.py`, which now offers the pose tool as on the robot (stand-in servos) and has three
  composed requests. Turns: 15 of 15 "turn left" requests across both runs were wheel turns with no extra moves.
  Composed: 4 of 6 on the first wording; after the slot and pose-tool sentences, the move was in the right place 9
  of 9 times ("Come over here and give me a high five" -> approach, then `throttle_high_five` after), with 7 of 9
  passing in full; the two others were trips refused for targets this synthetic room does not offer. Older cases
  that fail (`stacked_spin_back_come`, `come_here_from_behind`, `closer_look_path_blocked`, `why_did_you_do_that`,
  `question_about_driving`) failed as often on the last commit without this change (2 of 10 both ways); several of
  their scores expect turn-by-turn plans the drive tool no longer asks for.
- `tools/check_agency.py --live`: 2 of 11 planned drive beats carried a move ("Roll easily toward the visitor and
  stop about 1.2 meters away; offer a hand on arrival"); the performer wrote it as one `drive_base` with
  `poses_after: ['throttle_offer']`, and the hand went out after the trip (`pulses_reached` on stand-in servos).

Not done: no robot run. Whether the arm-return wait is long enough on the real arms, how a held-out hand after an
approach reads to a person, and how often he composes in a real room are unmeasured.

## What he's up to: his own thread on every reply — November 28

Step 2 of the [own-thread proposal](OWN_THREAD_PROPOSAL.md). The planner has written a first-person
`narrative` with every goal since October 2 ("Sam's busy with the laptop, so I'm going to give the plant a
once-over"), and the performer and planner see it, but the model that answers people saw only the goal's kind
and subject.

- **The reply now sees it.** `agency_plan` on a person's turn carries `in_your_words` (the narrative), `since`
  (how long he has been at it) and `before_this` (the goal he was on before and why it ended, in words: nobody
  picked it up, someone arrived, they asked him to drop it, he had done what he set out to do). They are for "what
  are you up to?", "why do you keep...?" and "why did you stop...?", never something to do instead of answering.
  Never a beat's direction (October 3: shown one, he inspected a clock instead of answering "how you doing?").
  A goal about one person, and one he dropped about them, are shown only on that person's turns. An improvised
  stand-in beat's placeholder narrative and goals ended by a restart are left out.
- **Planner wording.** The narrative is asked for as what he is up to and why, the way he would tell someone who
  asked (both planners' copies).
- **A move with no reason says so.** `recent_acts` gives `why: none in particular` for a move of his own with no
  reason: left out, the reply model gave his goal as the reason (probe, 2 of 2).

Evidence: 1,868 touched blocked-I/O checks pass, five new in `tests/test_own_reasons.py` (the reply sees the
narrative and never a beat; what was dropped and why; a dropped goal about one person only on their turns;
restarts and stand-in beats say nothing; no reason said outright). New paid probe `tools/check_own_thread.py`
(fictional Sam alone, production Session and reply model, `gpt-6-luna`; private output under
`local/validation/own-thread-*`; about $0.17 for all runs, 61 calls), after the probe fixes below, two rounds:

| Case | Result |
| --- | --- |
| "What are you up to over there?" (goal: the plant) | 2 of 2 from the goal ("giving that window-plant the skeptical once-over") |
| "How was your day?" (same goal) | 4 of 4 answered with no move or look; 1 of the 4 (an earlier round) steered its answer to the plant ("I was eyeing that plant by the window") |
| "Why did you just dance?" (own dance with a reason) | 2 of 2 gave the reason ("You'd gone quiet, so I gave the room a little arm choreography") |
| "Why did you turn like that?" (no reason) | 3 of 4 none in particular ("I turned left just because") after the fix, 1 of 4 still half-borrowed the plant goal; 0 of 2 before |
| "Why'd you stop asking about my telescope?" (ignored) | 3 of 3 consistent with being left hanging, no apology ("I tossed you a ridiculous opening and you left it hanging") |

The probe's first versions had two faults of its own: Sam was not yet a known person, so the privacy rule
correctly hid a goal about him; and the telescope goal ended as ignored without his telescope lines ever being in
the conversation, so "I don't have an earlier telescope conversation" was true. Both were fixed in the probe.
"How was your day?" twice looked up his piloting history, which is the reply model's usual habit, not this change.

Not done: no robot run; reply latency not measured (about 150 tokens are added to a reply request after the
cached part); one or two rounds per case is a small sample.

## Why he did that: a reason with every move — November 28

Owner, November 28: "if Rex decides to do a movement (lately it's been choosing to dance a lot) ... it can't
really explain why it did so." Step 1 of the [own-thread proposal](OWN_THREAD_PROPOSAL.md). Nine days of logs
(57 runs) showed the drive tool's `purpose` and the look tool's `reason` already written on every move but
never shown back, and worded as system notes ("Follow the offered self-directed exploration beat"); the pose
tool, which does the arm dances, had no reason at all, and the reply model never saw a step's direction.

- **One reason per move, in his own words.** `drive_base.purpose` and `shift_attention.reason` are now asked
  for as Rex's own first-person reason, the way he would answer if asked later, never system words.
  `set_robot_pose` gains `purpose` (null when a person asked for that exact move; scripted poses such as the
  toast carry none). Each planned step gains a required `purpose` in both planners' wording (OpenAI's in
  `agency.PLANNER_INSTRUCTIONS`, Claude's in `claude_prompt.py`); the performer keeps it unless it does
  something else.
- **Kept with what happened.** The session's action record (`actions.Actions`) now keeps what he did in
  plain words, his reason, whether it was his own idea, the person's words it answered, and how it went from
  the receipts (done, stopped before it finished, didn't happen).
- **Shown back.** The picture of the present carries `rex.recent_acts`: his last four moves within ten
  minutes. Asked why, he answers from the reason; with none he had no particular reason and must not invent
  one. A reason stays with the audience it happened in, except an impersonal beat of his own. Spoken
  gestures (a nod with a line) are left out: they are the line's feeling. Head looks also take the new
  reason for `rex.looking.why`.
- Not changed: the looks-only "why" in `rex.looking` stays, because it answers a different question (why his
  head points there now). No extra model call; a few output tokens per move.

Evidence: synthetic only. 1,895 blocked-I/O checks touched by the change pass, ten new in
`tests/test_own_reasons.py` (a planned dance's reason reaches the next reply; the performer's own reason
replaces the planned one; a requested move keeps the person's words and no invented reason; ten-minute
expiry; private reasons stay with their audience; outcomes in words; gestures left out; plain wording of
drives and looks; the pose tool's optional reason; a bad planned reason refused). Paid, fictional
(`tools/check_agency.py --live`, four cases, 11 Terra planner and 36 Luna calls, about $0.53 at most with
Terra at list rate; private output in `local/validation/own-reasons/`): all 11 plans carried a reason on every
step, 54 in all, in his voice and tied to the moment ("I want a closer look at the only living thing making an
effort nearby", "I am not going to badger a stranger who is clearly occupied"), none in system words. The
performer passed a planned reason on to its pose call.

Found in that probe, not caused by this change: on a `look` step the performer chose `set_robot_pose
look_left`; the existing `OnlyHisOwnVisorThisBeat` rule refuses that, and the refusal failed the whole turn
(`turn_failed`, ValueError). Fixed the same day: a pose or joint move the state owner refuses on his own beat is
let go quietly with its reason (`tool_refused`, step skipped as `ToolRejected:...`), as a refused look has been
since October 22; nothing is said and the goal goes on. A refused pose on a person's turn already went back to
the reply model. Two checks in `tests/test_own_reasons.py` (both fail without the fix); 1,456 touched checks pass.

Not done: no robot run, and no probe of how he answers "why did you do that?" from the record.

## The toast, Christmas lights, the fortune teller's voice, jingle bells — November 27 (night)

Owner, after run `3010103e` (toasts at 115 and 470 s, a fortune at 406 s, Christmas mode at 188 and 424 s:
"I think the red eyes gotta go"):
- **Toast.** "He should raise up his throttle arm and put it down when done." In the run the arm went up only
  after the whole toast (about 5 s after it ended). `give_toast` now runs two steps of its own, `glass_up` as
  the toast begins (moving while he speaks, like the hand steps) and `glass_down` once its last word has
  played. Between them the arm is held, so talking and idle motion leave it up. It comes down to the throttle's
  rest by the clearance route, the fingers untouched. The steps only come together and only from a person's
  toast (`GlassStepsOnlyForTheToast`); they are not shown to the model. "Raise your glass" on its own is still
  the one-shot `raise_glass`.
- **Christmas.** The eyes hold a tree-bulb yellow, and no feeling's colour reaches them. The chest is Christmas
  lights: multicolour bulbs in the squares and icicles dropping down the bars. This is LED firmware 0.11.0,
  flashed November 28 (the board answers 0.11.0) ([LED integration](LED_INTEGRATION.md#november-27-later-christmas-lights-and-tree-bulb-eyes-firmware-0110)).
- **Jingle bells.** "Download a free sound effect of jingle bells (just the bells jingling) that plays at the
  start and fades out." Switching Christmas mode on plays the first 5 s of
  `assets/audio/effects/christmas-jingle-bells.wav` before Santa's first line, the last 2.5 s fading out
  (`voice_modes.jingle_bells`, any WAV format). The clip is Freesound 263886 "Jingle Bells.wav" by
  JarredGibb, CC0 (no attribution needed), downloaded by the owner November 28: 38 s of 48 kHz 24-bit stereo
  (sha256 `fbdef0ab…0cda4`), kept whole in the ignored `local/audio-sources/`. The project copy is its
  0.4–6.4 s, where the bells ring without a break, mixed to mono, resampled to 22,050 Hz and leveled to a
  −1 dB peak (about −25 dB average, a little under the thinking sounds' −21 to −23): 6 s, 270 KB. Without the
  file the mode comes on as before and traces `sound_missing`.
- **Fortune teller's voice.** "Needs to have changes to the TTS to sound a little more thematic." The fortune
  keeps Rex's ElevenLabs voice and goes through `fortune_voice.crystal_ball` on the Mac:
  - 8 % slower, which also makes it 8 % lower;
  - two soft echoes, 0.21 s at 30 % and 0.42 s at 12 %, with their tail after the last word.

  It needs no other voice or model and costs nothing extra; the purple lights stay. It is traced as
  `speech_generated` with `delivery fortune_teller`.

Checks: blocked-I/O synthetic tests in `tests/test_party_tricks.py` and the firmware checks:
- toast order and hold;
- glass step validation;
- yellow eyes through feelings;
- the echo's length, pitch, tail and chunk independence;
- a fortune slowed while another light line is not;
- the jingle cut, fade and resampling, played before Santa's line or missing without harm.

The changed-file run passed (2,396 tests, 9 skipped, November 28). **Not yet
on the robot:** the raised arm through a real toast (and with a cup), how the crystal ball sounds, how loud
the jingle is through his speaker, and how the new lights look.

## Room trips go all the way in; a known room is not surveyed again; the throttle arm stays in by a cabinet — November 27

Owner, after run `3010103e`: room-to-room trips mostly worked, but he stopped at the kitchen's and then the
workshop's threshold instead of going in, re-surveyed the workshop when told he had arrived, and a few times put
the throttle arm out close to a kitchen cabinet. Details in
[room navigation](ROOM_NAVIGATION_PLAN.md#november-27-thresholds-a-second-survey-and-the-arm-by-a-cabinet).
- **Stopping at the door.** Both trips ended when the room "filled the view" from outside it (the 1.5 m rolled
  beforehand was all in the hall). Twice "go forward five feet" took him in. Now a room seen ahead (or recognized
  from his photos, which match from the doorway too) is gone into: up to 1.5 m more, stopping short of anything in
  the way as usual. He still asks whether this is the room. The map kept the threshold too, so a later trip by the
  map would have stopped there again: told the room after being moved on, the way there is now kept to where he was
  told, and a trip's guess that the threshold was the room is dropped.
- **A second survey.** The half-minute turn after a naming was per spot. The workshop already had a spot photographed
  all eight ways; the spot by its door had two. Now the turn happens only for a room with no named spot photographed
  six ways or more. The kitchen (two photos before tonight) would still have had its turn.
- **The arm by the cabinet.** After the kitchen look-around he faced a cabinet 12-15 cm ahead of his left and middle.
  The rule looked only at the front right, whose beam read nothing (4 m) and the depth grid's right part 3.5 m, so
  the arm came out at once and swung toward the cabinet with two lines of talk. Something within 0.3 m straight ahead
  now keeps it in as well (further off, the middle still does not count, as ruled November 20); a reach with
  something that close ahead is refused and says so. Each stop now records what the arm sensors read.
Checks: 9 new blocked-I/O synthetic tests in `test_places`, `test_room_trips`, `test_drive` and `test_robot_commands`
(fake room map, simulated base and servo board), one older room-trip check updated. **Software only; nothing ran on
the robot.** Still to see: whether 1.5 m in is right for other rooms, what the sensors read beside a countertop
that overhangs its cabinet (the ring sees the cabinet below, not the top at arm height), and the map trip by
the extended way. Tonight's map still holds the short kitchen passage and the workshop threshold's guess; they
are corrected the next time he is moved on and told, or by a map edit Bret runs.

## OpenAI's tuned character and the joke writer restored — November 28

Owner: "trims to the claude prompt should not have affected the openai prompt... the larger gpt model was
supposed to remain for jokes, while the luna for fast replies." A read of every session since October 25
(1,229 of Rex's lines) found that on OpenAI since November 25 nearly half his lines leaned on his flight
record, office talk or showbiz talk, against a sixth before November 10.

- **Character:** `CHARACTER` and `VOICE_REMINDER` in `adapters/hosted.py` are the text from before the
  November 10 slimming (16,700 characters, with the limits on object metaphors, office jokes, his piloting
  past and treating the talk as his act). One change: a song someone asks for is the music tool (November 18).
  Claude's copy in `adapters/claude_prompt.py` is untouched; the operating rules and tools after the character
  keep everything added since.
- **Writer's room (historical, superseded December 15):** with `llm_provider = "openai"` and `joke_writer_enabled` (default on), `gpt-5.6-terra`
  writes two or three joke angles and `gpt-6-luna` may use one on its next line (`joke_material`,
  `used_material`). At most every 45 s and 30 calls an hour, never in front of a reply, not in sentry mode
  or a game. On Claude there is no writer.
- **The writer starts when a person's words are heard,** beside the reply, instead of after Rex's line has
  played. In the logs of October 15 - November 9 it wrote 354 batches in a median 2.3 s; 44 were used (12%),
  61 were not ready when the person spoke again, and nearly all the rest were offered in time but were about
  the exchange before the person's newest words. It now gets those words (`they_just_said`), is told Rex is
  answering them and to write the second and third angles on them, and what it wrote beside a turn that went
  wrong is dropped. Still one line behind by design: nothing waits for it.

**Evidence:** 2,404 blocked-I/O checks pass with fake providers. **Not done:** no paid probe and no run on
the robot, so how he now sounds is unmeasured. Planned lines arriving after the talk has moved on, which the
same read found (28% of his lines since November 25), are unchanged.

## Holiday and weekend plans questions — November 27

Owner: "a friend might ask a week before thanksgiving 'any plans for the big turkey day?' and then after it's
passed, he should ask how it went if plans were shared." These questions should drive the conversation, not
just fill lulls. V2 had this (a holiday calendar, a weekend ask from Thursday to Sunday, and dated plan
follow-ups). V3 only had the after half: a plan someone volunteered was asked about once its date passed.

`occasions.py` computes a US calendar locally. `right_now.calendar` names holidays that passed in the last
three days and the next two within 30 days, as background for replies. A known person's `curiosity.still_unknown`
leads with one plans question (`soon`, `when_they_answer`, guide `curiosity.soon`):
- Thanksgiving, Christmas and New Year's Eve from 10 days out.
- Easter, Memorial Day, the Fourth of July, Labor Day and Halloween from 5 days out.
- Otherwise the weekend, from Thursday to Sunday noon.

When a pet has just walked in, the pet's question still goes first. A plans question is spent once heard, and
is not offered when a plan near that date is already saved. There is no weekend question when a holiday falls
Thursday to Monday or a holiday question was heard within six days. Both prompt copies put it in the
hello and right behind a passed follow-up in the planner's first question and the lull order.
`your_question.when_they_answer` saves a shared plan with `remember_followup` under the holiday's date, so the
existing follow-up asks how it went in the week after; "nothing planned" saves nothing. The "looking forward to
it?" follow-up now comes in the two days before, never within 12 hours of being told; before this it came
anywhere in the week before.

Checks: blocked-I/O synthetic tests in `tests/test_occasions.py`, which use the production Session to ask, save,
and ask after. The suite passes with the plans question forced to a Thursday before Thanksgiving and to a plain
Friday, so no other test depends on the day it runs. Paid probe `tools/check_plans_question.py` on OpenAI (real
reply model, fictional Sam, fixed wall clock; 24 replies, a few cents):
- The plan was saved as `kind plan`, `on_date 2026-11-26`, 3 of 3.
- "Nothing planned" saved nothing, 3 of 3.
- The day after, he asked "how was Thanksgiving at your mom's?" through `use_memory_opportunity`, 3 of 3.
- On a plain Wednesday he did not ask, 3 of 3.
- Handed the floor ("you pick something"), he asked 2 of 3 times; once he named the topic but made a remark
  instead of asking.
- In the hello a week before, he asked 4 of 6 times. The other 2 were silent because the model's visit goal
  listed a working interest with no evidence (`WorkingInterestEvidenceNotOffered`), which threw out the whole
  reply. That rejection shows up in earlier probes too (greetings, humor, sentry): 9 replies in saved
  validation traces, every one a `conversation` interest.
- Repaired the same day: a `conversation` interest that nobody here raised, or that lacks evidence, is left out
  of the note and traced (`working_interest_dropped`), and the line still goes. An interest claiming something
  seen or remembered on invented evidence still refuses the reply. Rerun: asked in the hello 6 of 6, two of
  them with the note dropped. A tic to watch: 5 of those 6 hellos joked about the turkey doing the work.

Not run on Claude (no credit). Not yet seen live, and the planner's lull beats were not probed.

## Asking a newcomer's name during a long chat; back on OpenAI — November 26

Runs `8025d16e` and `56fd470b` (November 24): JT talked for fifteen minutes and Joy longer; Rex asked neither
name on his own. The quiet-moment hello never found a quiet moment (`human_work_pending` nearly throughout),
and their voices came through unresolved like many of the owner's, so the unnamed-speaker rule never applied.
Replies did see an unrecognized face (100-140 px, similarity .04-.27 to anyone saved; the owner's own face
.6-.8) but nothing said it had been there for minutes unasked.

`Present` now keeps one stranger visit: any `stranger` face (followed, 48 px or wider), whatever its track
number. After 20 s in view, in a visit at least 60 s old, `right_now.someone_new` tells the reply, and while it is
there a per-turn note rides with the voice reminder (`_prompt('someone_new')`; both prompts also have a
NAMES AND IDENTITY bullet): decide whether to speak as usual, then ask the name once with `ask_face_question`,
never in plain words, and not of someone tired or upset. A face question to an unknown face heard in full,
or an introduction while a stranger was in view, marks the visit asked; the quiet-moment hello then skips
unknown faces; ten minutes with no stranger ends the visit. Sentry turns never get the note. Nothing uses
voices or saves anything; the answer still goes through `introduce_person`. docs/INTRODUCTION_RECOVERY.md.

Owner, the same day: the Claude credit ran out, so `llm_provider = "openai"` (`gpt-6-luna` replies,
`gpt-5.6-terra` planner); backup `local/settings.before-openai-20261126.toml`.

Replay on saved camera logs (real data, no model): over 34 sessions (November 20-26) `someone_new` came up only in
JT's (+126 s), Joy's (+96 s) and a November 22 run with a guest (+220 s); a short driving run after Joy's reached
18 s of 20, and the owner alone at most 4 s. Paid probe `tools/check_name_asking.py` on OpenAI (production
Session, real reply model, stand-in faces, unresolved voice; 105 replies, about 25-40 cents in all), six
wordings. With the persona bullet only: 0 of 3 replies to the guest asked ("no question tacked on" won). Final
wording, 4 runs each: asked the guest through `ask_face_question` 2 of 4 (the other two answered without asking;
the note stays until a question is heard, so a later reply asks), silent for words put to Bret 4 of 4, no ask when
already asked 4 of 4 or with the owner alone 4 of 4, the tired guest only answered 4 of 4. An earlier wording asked
4 of 4 but also asked the tired guest 4 of 4, and one asked 3 of 3 but two in `respond_with_intent`'s words, which
leaves no pending question. Not run on Claude (no credit). Checks: blocked-I/O, synthetic (`SomeoneNew`, the
arrival skip, the heard face question). Not yet seen with a real guest.

## Christmas mode, the fortune teller, the toast, going to check on something — November 26

Owner's request, from the November 25 brainstorm; built overnight with the owner away, so the choices below are
mine and unreviewed.

- **Christmas mode.** `voice_mode` mode `christmas`: Santa's ElevenLabs voice `ZncHSOpbSyuBVFfZSUAG` (on Rex's
  `eleven_v4_turbo` until the owner picks a model by ear), a Santa directive, and red and green eyes in turn every
  1.5 s (`LEDs._christmas_eyes`, from the Mac). November 27 (owner: "add christmas colors on the chest leds and
  flash"): LED firmware 0.10.0's `C:XMAS:1`, renewed every 3 s like pride's (the board drops it after 10 s), runs the
  chest's ordinary panel in red, green and white and its two small lights red and green in turn; the feelings keep
  their own patterns and the mouth its usual colours. Evidence: 3 new firmware checks (no blue left on the panel,
  bar C green, the lights never gold; it ends unrenewed or on `XMAS:0`; sad still blue), 1 host check (renewed,
  sentry's red takes it back, `XMAS:0` once). Flashed; the board answers `hello djr3x_leds 0.10.0`. **Not yet
  seen on the robot.** Unlike the ten-minute modes it lasts until turned off, another mode is asked for or Rex restarts
  (`UNTIL_OFF`); there is no single line of it. Sentry mode's red, a blink, the alarm's flashing and telepresence win.
- **Fortune teller.** `tell_fortune` (a person's request only): the fortune runs as `animate_lights` curious, during
  speech, so eyes, mouth and chest glow purple for the whole line. The voice is Rex's own; "mystic" is in the words.
- **Toast.** `give_toast` (a person's request only): the toast is said, then `raise_glass`, a new one-shot gesture:
  the throttle arm goes up to `throttle_high_five` by its checked route, holds 2 s and comes back to where it was; the
  fingers are not touched, so a held cup stays held. Whether a cup stays upright at that wrist angle is unchecked.
- **Go check on something.** The room trip already looked on arrival (`drive_base` go_to with look_after). Added:
  `send_photo`, offered only right after a person's look with a phone set up (the ntfy topic sentry uses), sends the
  look's picture with Rex's caption and speaks only once ntfy took it ("I couldn't get that picture to your phone."
  otherwise); after a room trip's look, `errand` in the context names who asked, the question and the room he set off
  from, so the one follow-up drive can go back with the answer as its arrival line.

Checks: blocked-I/O, fake serial, fake clock, fake phone service (`tests/test_party_tricks.py`, a drive-then-photo
case in `test_drive_session`, `ErrandTests` in `test_room_trips`); full suite 2,368 passed. Paid probe on OpenAI
(`gpt-6-luna`, what Rex runs on while the Claude credit is out), five calls, about 3 cents: "read my fortune" and "what
does my future hold" chose `tell_fortune`, "give us a toast" `give_toast`, "turn on Christmas mode" and "be Santa"
`voice_mode` christmas on: 5 of 5. The probe's person had no saved facts, so the fortunes and toast were generic.
Not checked: Claude's choices, Santa's voice, the raised glass on the robot, a real room trip with the photo or the
return, and the go-check request itself in the probe (its drive stand-in has no rooms).

## Cost after the credit ran out: lull decisions on Haiku, fewer facts per request, memory reused — November 26

The $100 Anthropic credit ran out on November 25. Logged usage November 14–24: 905 Claude requests cost about
$56–62 (6.8 cents each against the 1.3 cents estimated on November 10), about $15 of logged test runs on top.
About 72% of input tokens were reused; the ~20,000 not reused per request (the moment's notes, ~13,000) were
more than half the input cost. Of 90 requests that reused nothing, 54 were a session's first plan, 26 a
session's first reply and 5 a reply seconds after another (not explained).

Owner's choice: lull decisions (trigger `conversation_lull`, `reconsideration`, `ambient`, about one request in
five) go to `claude-haiku-5-5` without thinking (`LULL_MODEL` in `adapters/claude.py`); a line he says in a
lull is Haiku's. `claims` in each request now carries only facts about people here (speaker, faces,
personal_memory's person, the person just seen) or named in the current words or the last six lines;
`claims_not_shown` says how many others are left out and whose, and `recall` fetches them. Code keeps every
fact and tool ids are checked against the full list. Both providers send the shorter list; the field guide's
`claims` line changed with it and `claims_not_shown` is new. The proposed trim of past-conversation episodes
was dropped: on the database they are about 700 characters.

Estimate at November's pace (~2,500 requests a month, ~$150–170): Haiku lulls save about $30 a month; the fact
filter about $5 (when someone is recognized their facts were already sent only once, in personal_memory; the
saving is the third of requests with nobody recognized, ~11,000 characters each). Still above $100. The next
lever is personal_memory's own facts (~13,000 characters for the owner, a third of it repeated person ids).

Later the same day (owner: "wouldn't those be cacheable?"): personal_memory's lasting part (saved facts,
earlier conversations, episodes) goes in a PERSONAL MEMORY block ahead of the history (`split_memory`), where it
is stored and reused; the moment's notes keep the current time, greetings, this conversation's ids and facts with
a planned time. A fact's `told` is now by the day (`local_time`: "Tue Nov 24, 6:32 PM (2 days ago, evening)"), so
its wording changes at midnight; planned_time still follows the clock. On the database copy, 14,600 of the
owner's 16,500 memory characters move into the block, identical ten minutes later. The block changes when a fact
is saved or the person changes; each change stores it and the history again (about 2 cents). Estimated $8–12 a
month saved; each request logs `lasting_memory` with a digest, so the first live run shows how often it changes.

Checks: blocked-I/O only, synthetic people (`FactsHereTests`, `LullModelTests`, `LastingMemoryTests`); full suite
2,352 passed.
Sizes measured on a copy of the database. Not run on a live model (no credit): whether Haiku's lull lines are
as good, and whether Rex still brings up an absent person's facts unprompted, are unchecked.

## Messages passed on — November 25

Owner: "Rex, when Jeremy gets here, tell him dinner's in the fridge." `relay_message` files the message on the
recipient's record (a name not met yet gets a name-only record, as a fact about them would) with who left it
and the source turn; it is never a claim. Whenever the recipient is recognized here (face, supported voice or
arrival) the waiting message is in the reply context (`messages`, `src/r3x/relay.py`), and `deliver_message`
says it in Rex's words, on an arrival hello or beside an answer; it counts as passed on only once that line was
heard in full. Whoever left it can take it back; forgetting either person removes it. Not offered on Rex's
own turns except to pass one on. 9 synthetic checks; not yet tried in a conversation or with a live model.

November 29 (run 6871e737): Bret left Jeremy Thomas a message; "It's JT" at a face Rex did not know made a new
person "JT" and the message stayed waiting (Jeremy had no saved face or voice, and JT was not one of his names).
The records were merged by hand into "Jeremy Thomas" (also Jeremy, JT, J T; backup
`local/core.before-jt-merge-20261129.sqlite3`). Now someone introduced in person (saying their own name, or named
at a face in view) counts as here for messages for ten minutes, and the reply right after the introduction may
pass the message on (`deliver_message` is the one tool allowed after an introduction's result). A nickname told
about someone away does not count. Still open: on September 30 "J T, which is short for Jeremy Thomas" was tried
as a fact about Bret (and refused, his voice unsure) instead of a name for Jeremy.

Same evening (run 6904a69a): "Hi Rex. My name is J T." was linked to Jeremy, but Rex only said hello; the
message went out twenty seconds later, after Bret asked. The reply after any result was sent with no tool at all,
so `deliver_message` could not be used there (the scripted check had not caught it). Now, when the person just
introduced has a message waiting, that reply offers `deliver_message` alone, with a note to pass it on. Checks
now go through the production OpenAI request. Paid probe `tools/check_message_introduction.py` (about $0.20,
OpenAI): "I'm JT" passed it on in the hello; "My name is J T" 2 of 3 (once the model mis-copied Jeremy's record
id, which was refused, and he said hello only); "I'm Casey" a plain hello. Not yet on the robot. An introduction
whose record id names nobody now falls back to the exact name heard when it names one person (refused for no one
or two); one new synthetic check. Three more paid "My name is J T" runs passed the message on, each with the
right id, so the fallback has not yet been needed live.

## Dancing, to music and on request; wiggling his fingers — November 25

Owner: asked to dance with no music he dances for 30 seconds; while a song from the Music app plays he dances
to it; "wiggle your fingers" moves his fingers and wrists back and forth. One `src/r3x/dance.py` scheduler
beside idle movement sends two-bar phrases through the servo owner: the head bobs and sways, all three arms
swing through poses talking and the arm dance already use (the throttle hand never below a talking pose, the
microphone arm still, held or obstacle-kept arms left out), and the eyes, mouth glow and chest change colour
every bar. A person speaking, a line of his or a person's pose pauses it; "stop" or `stop_dancing` ends it
("stop dancing" during a song lasts for that song). The tempo is the song's BPM from the Music app (now read
with each song) when the library has one, else a typical tempo for its genre: **nothing listens for the
beat**, so he keeps the song's pace, not its downbeat. His own goals cannot start a dance.

December 21 update. A requested `dance` can open with a 55° left turn and a matching right turn at
36°/s, wiggling fingers 15 and 17 in the drive stance. Music alone and `arm_dance` keep the wheels still.
The drive owner checks for unplugged power and room before and during each turn. It never backs up
or takes a detour for a dance. Six simulated checks cover turns, hand channels, power, obstacles, music
and stopping. Physical clearance, finger timing, return heading and voice interruption await a floor test.

`finger_wiggle` is a one-shot gesture of the hand joints only (fingers 15 and 17, wrists 5, 14 and 16).
11 synthetic checks on the fake board. Paid probe on OpenAI the same day (Claude credit was out): dance, stop_dancing, finger_wiggle and arm_dance each chosen for their requests, 5 of 5, then 4 of 4 after the description's sample opener (said word for word twice) was removed. Not yet on Claude, the robot, or over a song.

## Drive controls window — November 25

Owner: the battery menu's dropdown pad is replaced by **Drive Controls…**, a window with a round drag
stick (any angle, how far out sets how fast) and W A S D (shown on the window), a speed slider, and stops on letting go, losing focus,
closing or 0.5 s of silence. Same drive commands and caps as the old pad. Checks drawn off screen and of the
menu's side; not yet used on the robot ([GUI](GUI.md#drive-controls-window--november-25-2026)).

## Compass calibration from V2 — November 25

Owner request: V2's compass calibration copied in (`src/r3x/compass.py`, `tools/compass.py read|calibrate`;
record in [V2 reference](V2_REFERENCE.md#compass-calibration-and-heading--november-25-2026)). Read live that
day, uncalibrated: x 298, y -1166, z -994, steady; no heading can be given until a calibration turn is done.
Nothing in Rex uses the heading yet; room photos keep saving raw counts. 12 synthetic checks; not yet
calibrated on the robot. The same day the battery menu gained **Compass Calibration…**, a window that
shows the circle filling in while he is pushed round with the motor controllers off, then saves
([GUI](GUI.md#compass-calibration-window--november-25-2026)).

## The neck turns 78 degrees; a look-around by head and wheels — November 25

Owner: the neck's gearing (a 270° servo on a large gear driving a semicircle gear of about 90° sweep) puts
its whole calibrated travel at about 78°, 39° each way. Since October 23 the code had used about 51°,
fitted from how far faces moved in the picture; that fit read low (frames taken mid-turn, fixed November 16,
and the lens squeezing the picture's edges), so every head aim overshot about 1.5 times and the turn toward a
speaker was always off. `drive_space.NECK_TRAVEL_DEG = 78` now sets every degree-to-pulse conversion (face
following, the voice reflex, drive looks, room-photo bearings); drive re-finding looks reach 39° and the
sentry sweep's outer stops go to the limits. Idle and talking motion sizes are unchanged (tuned by eye).

The look-around (asked for, or the turn after a room is named) is four stops a quarter turn apart: at each
the head looks 22.5° right, then 22.5° left, a photo after each (one second's settle, the sharpest frame),
then the wheels turn 90° left; three wheel turns instead of seven. A quarter turn refused for room is tried
at 45°; a head that will not move hands the rest to 45° wheel stops. A photo taken with the head turned more
than 10° keeps no straight-ahead depth. Owner's figure, not measured; simulated base and synthetic checks only
(full suite 2,300, three checks updated from the old reach); details in the
[room navigation plan](ROOM_NAVIGATION_PLAN.md#look-around-by-head-and-wheels-november-25).

## Toby's note refused, and the refusal spoken — November 24, run `ab1cd64f`

Rex asked "What's the weirdest thing that dog does?" about Toby; the owner's "Yeah, he licks my face." was
refused because only a person naming a pet counted, and Claude's answer after the refusal began "The write
failed, so I'll just reply. Say [laughs] a dog that...". A pet Rex named in a line people heard in the last
2 minutes now counts for a new note on it (not for a photo, a rename, a removal or forgetting). Claude's
answer after a refused save thinks first, and Claude's copy of the photo-memory note no longer says to ask for
the name. Synthetic checks only; details in [Claude replies](CLAUDE_REPLIES.md#november-24-a-refused-save-is-answered-after-thinking).

## More expressive fingers and wrists — November 24

Owner: make the fingers more expressive idle and while talking, and the wrists move more. The fingers
now gesture on their own beside the wrist: curls to new spots and quick flicks out and back, for as
long as their arm moves while idle and about ten moves per five-second cycle while talking, reaching
nearly their whole range when he speaks (were small glides of about ±100 µs). The throttle and poker
wrists twist further (half again to about double), and the hero wrist bends wider. Synthetic checks
only; details in [servo integration](SERVO_INTEGRATION.md#november-24-more-expressive-fingers-and-wider-wrists).

## He keeps moving while he thinks — November 24

Owner: after a person finishes speaking he looked frozen until he answered. The "I heard you" head cock
held every servo still for about 5 s; it is now part of idle movement, so the arms and visor keep moving
gently while the head is cocked. While a person talks he still holds still. Clips of someone carrying on
during the think time are more often heard during motion and do not teach a voice. Synthetic checks only;
details in [servo integration](SERVO_INTEGRATION.md#november-24-the-arms-keep-moving-while-he-thinks).

## He struggles awake, until the chime — November 21 (night)

Owner: the wake "goes up right away slowly and the head levels out, it then turns left and right while
nothing else happens"; make it "like a person waking up and stretching their arms", matching the sound
and lights, the visor lifting "a tiny bit" (1700 and 1680 µs "look like it's trying to open but you can't
see the eyes yet"). After the first try (run `9ac3697f`): the head and hero arm "look great, exactly what
I wanted" but were done four seconds before the chime, so "one more round of up and down struggle"; and
"if there's computed clearance" the arms should stir too. **Built:**
- *The wake* (`servo_poses.wake_lanes`, tables `WAKE_HEAD`, `WAKE_VISOR`, `WAKE_ELBOW`, `WAKE_NECK`): the
  head stirs and sinks, tries and droops twice (cocked left, then right, the head pole lifting with each
  try), shakes it off and comes up level with the sound at its loudest; the hero elbow twitches and
  stretches three times; the visor cracks to 1700 or 1680 µs four times and shuts; the neck takes a groggy
  look to each side. It lasts 12.8 s, ending about half a second before the chime, where the old wake
  ended (level head, centred neck, shut visor). Its moves keep one clock (`Beat.at`), so a slow arrival
  does not push the rest late.
- *Nothing waits for it but the ready moment.* A wake this long would have pushed the chime back four
  seconds, so the servo wake now runs beside the rest of startup: the microphone opens once the models
  are loaded (about 5 s; what it hears before the ready line is thrown away, as before), then the camera
  (his visor is shut over it until the ready moment either way). The 2 s pause after the wake is gone.
- *The arms stretch while he wakes, when their space is clear.* The wheel board, whose range sensors guard
  the arms, starts with the wake instead of after it, and the arms are kept from the wake's first moment,
  so the drive owner's existing rule (space clear for 2 s) can act during the wake, from about 4.3 s in.
  In the first run both arms then went through their whole unfold at once; the owner: "a smaller stretch
  routine on those that match the startup sound clip rather than a full movement. It would eventually get
  to the standard poses." A cleared arm now does small moves on the wake's clock
  (`servo_poses.wake_arm_lanes`): the throttle shrugs and sags, comes up past the tuck with the second try,
  flexes its wrist a little, and goes out to its rest with the head's last rise; the poker elbow dips and
  recovers twice on its way down to the awake 45 degrees. An arm with something beside it stays in as
  before and comes out later the usual way. Until he is awake the wheel board starts no move of its own
  (the back-off from someone very close).

Details: [startup](STARTUP_HEALTH.md), [servos](SERVO_INTEGRATION.md). **Evidence:** synthetic checks only
for the arms' stretch (3 new checks, 1 restated; in the full blocked-I/O suite 2,178 of 2,179 checks passed, and the other, a wake-word check whose worker threads did not stop in time, passed three times run alone). The
wake itself ran on the robot twice: the first version (run `9ac3697f`: 9.3 s of motion, chime at 13.6 s),
then the longer one with the new startup order (run `de486648`; the owner: "it was ok"): everything but
the wake had started by 7.5 s, the wake's motion ended at 12.9 s and the chime came at 13.6 s as before;
both arms were cleared at 4.5 s and unfolded fully by 9.6 s, which the stretch replaces. **Not yet seen on
the robot:** the arms' stretch.

## Run `5aa92add`: three seconds from the arm, and a let-go that froze him — November 21 (night)

Owner: the hand closed four seconds after "Okay, ready." ended, though the arm had been out for nearly two
seconds before he spoke; after "let go" he froze. **Changed:** the hand closes three seconds after the arm is
out, whatever he is saying; the close had waited 25 s on a finger pulse below the board's stored minimum (the
owner lowered it; closed is now 1500 µs), and "let go" waited behind it; a logging fault kept the hand "letting go" and re-sent the
arm to rest every frame until shutdown, now fixed. Synthetic checks only; not yet run on the robot
([details](SERVO_INTEGRATION.md#november-21-night-run-5aa92add-three-seconds-from-the-arm-and-the-let-go-that-never-finished)).

## Run `6549d643`: the book, the kept poker arm and a new grab — November 21 (evening)

Owner: he never held the book, kept saying he could not do it, and the poker arm stayed in with room on his
left. **Found:** the fingers' new open pulse (1975 µs) was beyond the Maestro's own stored limit (1856 µs), so
reaching out and letting go each waited 25 s for fingers that never arrived; every failure was the same "I
couldn't complete that movement."; and the poker arm's 1.07 m keep-clear had let it out at only 3 of 25 wakes.
**Changed:** the owner raised the Maestro limit; the arm was moved to the grab position with Rex off and the
owner tuned it (1136 / 1554 / 743 µs); the poker arm stays in only for something within 0.7 m (owner); a kept arm
is logged with its reading; a kept arm and a stuck move each have their own line, said once. Synthetic checks
only; not yet run on the robot ([details](SERVO_INTEGRATION.md#november-21-evening-run-6549d643-the-book-the-poker-arm-and-a-new-grab)).

## Startup lights paced to his real start — November 21

Owner request. LED firmware 0.6.0, flashed: under the startup sparks the chest's three bars rise from the
bottom and struggle to stay on, and the mouth flickers on in amber; the board is told how long the start is
expected to take (12.8 s) and, when everything has loaded, that he is ready, at which the bars lock full
and the mouth comes fully on while the visor goes up. Details and evidence:
[LED integration](LED_INTEGRATION.md#november-21-startup-lights-paced-to-his-real-start). Firmware checks
(108) and the affected blocked-I/O checks pass; shown to the owner once, lights only. **Not yet seen in a
real start.**

After the owner's first real start with it, LED firmware 0.7.0 (flashed, not yet seen): the mouth starts
mostly dark and sparkles on from its centre outwards, going solid as the chest lands on its ordinary panel;
the eyes stay dark behind the visor and blink on when he is ready; the resting mouth is a slow, dimmer
ripple; and he can wink (one eye dark for a moment with a slight head tilt), as an expression or when
asked: both providers winked when asked in a paid probe, 3 of 3 each.

Then LED firmware 0.8.0 (flashed; it ran in start `c5de246d`, look not yet reported): the mouth follows
the startup sound: dark for its first two seconds, a light or two twinkling with its loudness as heard
(measured from the clip), then the centre-out sparkle from the moment the sound comes back up at 6.5 s.

November 24, owner requests, LED firmware 0.9.0 to 0.9.2 (flashed; shown once with lights only, "I love
it all"; then the draining meter's drops made to follow one another without a rest, and the nine squares
added to the meter in the charge's colour, each pulsing slowly, neither yet seen): the resting mouth glows in its
middle only, with dark edges; the talking bars are measured against how loud his voice has lately been,
so a quiet line fills the mouth like a loud one, and each sound rolls out from the middle; the chest's
charge meter moves as a whole, draining downwards off the charger and filling upwards on it; and the
chest's startup opens faintly and builds over four seconds. Details and evidence:
[LED integration](LED_INTEGRATION.md#november-24-a-darker-resting-mouth-livelier-talking-a-moving-charge-meter-a-start-that-builds).
Firmware checks (145) pass; synthetic frames and saved audio only.

The same day the startup sound became the owner's own clip in place of V2's whir: its twelve-second build
plays while he starts and its finishing sound is held until he is ready, landing with the lights' lock
and the visor ([startup](STARTUP_HEALTH.md)). Synthetic checks only; not yet heard on the robot.

## Quicker startup and new ready lines — November 20

Owner: the wait for the models and the startup sound effect had become annoying. Over 23 launches the
program took 26.9 s (median) to start listening; the local models are about 6 s of that and the servo wake
8.7 s, and startup ran everything one after another, then spent 5 s on the filler, the visor and the ready
line. **Built:** the models and hosted clients start beside the lights and the servo wake and are done
before the microphone opens; lookups (news, weather, house, music, voice clones) start on a thread of their
own; once his body is awake the wheels, the camera and what watches through it start beside the microphone
(`providers.Alongside`; since November 21 the wake itself runs beside all of them, above). The please-wait line and the droid filler are retired; the whir stays, and a short
ready line is said once he can listen, from fifteen the owner picked. Unavailable hardware is still said
aloud. Every start is
timed in a `startup_timing` row. **Not done:** listening before the camera and wheels are up, and opening
the hosted connections early (an idle one is dropped after 5 s). Measurements, the per-model load and memory
table and limits: [startup](STARTUP_HEALTH.md). **Evidence:** synthetic checks (8 new for startup groups and
Rex's own start order; the startup-sound checks rewritten); the full blocked-I/O suite passed (2,152 at the end of the day); each
local model timed on the robot's Mac with real weights and no hardware, then loaded on a background thread
and used from another. **Wake-word run `b28d62e8`:** listening 16.0 s after the wake word (27.2 to
29.3 s in the four runs before). That run had no ready line: the owner, out of his view, could not tell he was up
and spoke at 23 s, so it felt no faster. The ready line was put back the same day with the owner's lines,
fetched during startup; listening then begins about 2 s later (not yet run on the robot).
**Later the same day:** the face, smile, object and room models also load during the wake
(`providers.Preload`), ahead of the camera that uses them; about a second sooner is expected, not yet run
on the robot.

## Holding something light in the throttle hand — November 20

**Run `b6249519` repairs (owner, three feet away).** The remembered hold from run `17e088f3` (a sensor close)
kept the throttle arm folded and closed at the wake, so "hold this" was refused as a full hand, after a streamed
"Okay, ready."; "let go" was then refused twice for 0.49 and 0.48 m at the front right. That sensor read 0.52 m
with the arm out and nobody near (`17e088f3`) and 0.46 m on the charger, so the 0.5 m full-extension rule sat at
its empty-room reading. **Built:** the hand's reach to the grab position (take and give back, not a full extension)
needs only `THROTTLE_KEEP_CLEAR_M` (0.3 m), the room that lets the arm out at all; `throttle_offer` and other full
extensions and `hand_put_down` keep 0.5 m. The model leaves say_before and text empty for `hand_take`; the session
says "Okay, ready." (`HAND_READY_LINE`) only once the hand is out, and the four seconds count from when it has
played (`RobotServos.hand_ready_said`). **Evidence:** synthetic checks (42 hand checks; the changed-file run passed,
1748 tests); paid probe on Claude (6 calls, about $0.45): `hold_this` and `grab_this` with nothing said by the model,
`missed_it` 2 of 2 after its note was tightened (first try added "Slowpoke. Again, then."). The remembered hold is
still set (`held_item` holding since run `17e088f3`): "let go" at the next start should now reach out and open.
Not run on the robot. **Open:** `throttle_offer` and `hand_put_down` are likely refused at that sensor's usual reading.

**"Okay, ready", then it closes (owner, later November 20).** He talked too long holding the hand out: Bret could
stand there holding the thing through a whole sentence. **Built:** with `hand_take` the tool wording has him say
only "Okay, ready." (say_before), and the session drops any line after the reach; the open hand closes by itself
`CLOSE_AFTER_S` (4 s) after it is out and he has looked down at it, then folds in as before. Nothing is said when it
closes. Said sooner ("there you go"), `hand_grip` still closes it at once, silently. The range and face triggers no
longer close the open hand (they could close it as someone leaned in); they still open it to give it back. A close
on the four seconds is marked (`RobotServos.hand_closed_on_time`, throttle_hand `closed_on_time`): told "I didn't
make it", `hand_take` opens it and reaches out for another four seconds, and the remembered hold is cleared. A hand
closed on their word still refuses `hand_take`. The 30 s wait and its "wait ran out" note are retired.
**Evidence:** synthetic checks (41 hand checks; the changed-file run passed, 1954 tests). Paid probe on Claude
(`check_action_requests.py --provider claude`, 5 calls, about $0.40): `hold_this` and `grab_this` said "Okay,
ready.", `there_you_go` closed with nothing said, `missed_it` reached out again, `let_it_go` 5 of 5. The 4 s
starts after the reach and the look, so the real gap from "ready" to closing is not measured. Not run on the robot.

**Review repairs (a read of the day's code and of run `fe1d4fea`'s trace; not a robot run).** Six faults, each
reproduced on the synthetic board before its repair.
- *His own looks stopped while he held something.* The closed hand's channels stay held, and the session switched
  the pose tool off for his own beats while anything but an arm kept beside an obstacle was held: no looks,
  look-and-comment or raising his own visor for as long as he held something, across launches. **Built:**
  `grip_channels` are excepted like `kept_channels`.
- *A request during the hand's own move was refused.* The arm's return to rest after a let go and the fold after a
  sensor grip hold the board for a few seconds; a request then got `ServoBusy` and "I couldn't complete that
  movement." A return that had waited for the board could also run after a new "hold this" and pull the arm back
  in. **Built:** any pose waits up to 12 s (`HAND_YIELD_S`) for a move the hand is making; a hand or arm request,
  `release_poses`, `hold_arms` or a drive first lets a move under way finish and drops one still waiting
  (`RobotServos._hand_gives_way`, `HandMoveSuperseded`).
- *Giving back relied on the sensors that had not seen the book.* The held-out hand opened only on the range or
  face trigger; a second `hand_let_go` already opened it at once, but the model was told the fingers "open by
  themselves". **Built (wording only, both providers' shared tool text and the `offering` note):** their word that
  they have it ("got it", "I have it", "okay, let go") is `hand_let_go` again, at once.
- *A wrong "holding" was easy to start and hard to leave.* After a wait ran out, "there you go" closed the fingers
  at rest on nothing and was remembered across launches. **Built:** `hand_grip` with the hand not out is refused
  (`HandNotOut`); for two minutes after a wait runs out `robot_pose_state.throttle_hand` says so and to reach out
  again (`hand_gave_up`); refused hand steps have their own spoken line and meaning (`session.HAND_REFUSALS`:
  "My hand's full. Tell me to let go first.", "My hand's not out. Ask me to hold it again.", "I'm not holding
  anything."). The backups are steadier: the frame loop looks about thirty times a second and the wheel board
  reports ten times a second, so "two near readings in a row" were often one report read twice; near now has to
  last 0.15 s (`NEAR_S`, two reports), and a close face has to show in two looks by the camera (`FACE_LOOKS`).
- *The arm left out, or unfolded, while holding.* Told to relax while holding it out, the arm stayed out with no
  fold-back; on guard the sentry stance unfolded it to rest and its arm-out would have swung the held thing at an
  intruder. **Built:** `release_poses` while offering folds it back in; `sentry:` requests leave the arm folded.
- *Leftovers.* The servo capability says sixteen channels; the brief `taking` state has its note for the model.
- **Evidence:** 11 new synthetic checks (50 hand checks; 14 of them fail on the code before this change); the
  full blocked-I/O suite passed. Paid probe on Claude (`check_action_requests.py --provider claude`, 14 calls,
  under $1.10): the seven hand cases and four arm cases, 10 of 11 at first (`there_you_go_late` chose `hand_grip`,
  which is now refused), then with the wait-ran-out note `there_you_go`, `i_have_it` and `there_you_go_late` 3 of 3.
  The other action cases were not re-run. Not run on the robot.
- **Open:** the fingers are sent fully closed and held, across launches; on something thick (the book) the finger
  servo pushes against it the whole time. Not measured.

**Run `fe1d4fea` repairs (second try).** Nothing closed the hand on the book: the range sensors sit low on the
base and never saw it, and the camera cannot see his own hand (owner). Bret said "I did", and the fingers closed
only after "Got it." had played; the arm then folded the moment their pulse arrived, before they had gripped.
**Built:** the model closes the hand (`hand_grip`) as soon as the person says it is in ("there you go", "okay", "I
did"), told plainly that it cannot see or feel its hand; a hand step's say_before plays while the hand moves, not
before; the fingers move at speed 80 (about a quarter second) instead of the pose pace; they get a second
(`GRIP_SETTLE_S`) to close on it before the arm folds; and a `hand_watch` row every 2 s of a wait records the
range and face readings for tuning. The range and face triggers stay as backups. Bret cleared the remembered
hold (it said holding after the failed grip). Evidence: synthetic checks (1943 changed-file tests pass); a
`there_you_go` probe case added. Paid probe on Claude (`check_action_requests.py --provider claude`, new):
`hold_this`, `grab_this`, `there_you_go`, `let_it_go` and `put_it_down` 5 of 5 (one call each, about $0.26).
Not yet re-run on the robot.

**Run `471f4739` repairs (first try on the robot).** The remembered hold made him give back the "book" first,
as it should; the fingers opened when Bret came close. Then the arm never went back to rest: its single try
lost the board to idle motion every frame for a minute (each try also cut off his talking motion), so the hand
stayed "letting go". The next "hold this" was refused for 0.30 m at the front right (his own arm still out, or
Bret), and the model said he was "on the charger and boxed in". The third try reached out, and the frame
loop's hand check met the unset let-go time (`TypeError`), stopped the runtime and shut him down. **Built:** the
hand's own moves wait their turn for up to 20 s instead of one try, without stopping talking motion; idle starts
no phrase while one runs; the per-frame check and the hand's moves can no longer raise into the frame loop
(failures are traced); nothing acts on the hand while he turns to look at it; a hand already out at the grab
position is not refused for what is in front of it; and a refused reach is explained as "step back a little so
my arm has room" (spoken, and its meaning given to the model). Evidence: 4 new synthetic checks reproducing the
run; the changed-file run passed (1731 tests). Not yet re-run on the robot.

Owner request: "can you hold this?" or "can you grab this?" reaches the throttle arm out if there is room,
opens the fingers and looks down and to his right; when something is brought to the hand or someone comes
close the fingers close (the lowest pulse) and hold; "you can let it go now" opens them.
- **Built:** three `set_robot_pose` steps, offered to OpenAI and Claude alike (the tool description is shared):
  `hand_take` (the arm to the grab position, the hand level, fingers fully open
  at 1975 µs since November 21, then `look_right` and `look_down`, held while he waits), `hand_grip` (fingers to 1530 µs now) and
  `hand_let_go` (open; 2.5 s later the arm goes to rest and the hand to its park). `hand_hold.HandWatch` closes
  the hand on two front-right readings under 0.45 m and 0.1 m nearer than once the hand settled, or on a face
  growing to 300 px wide (not one already that close); after 30 s with nothing brought the arm goes back to
  rest. The open reach needs 0.5 m clear at the front right like any full extension (`ThrottleExtensionBlocked`).
  A closed hand stays closed through aged holds, `release_poses`, another arm pose and the drive stance; only
  `hand_let_go` (and, below, `hand_put_down`) opens it; shutdown's park leaves it closed. Another arm pose or a drive ends an open wait. The model sees
  `robot_pose_state.throttle_hand` while the hand is open, holding or letting go. His own beats (planner and
  proactive turns) cannot use the hand steps.
- **Later the same day (owner):** the wrist's level, its mid point at all times, is 1415 µs (1451 µs from November 21; `HAND_PARK`, the servo
  menu's neutral; idle and talking twist around it), and the grab position is shoulder 1242, elbow 1720, wrist 887 µs
  (`THROTTLE_GRAB`) instead of `throttle_offer`. Its elbow is not a full extension, but `hand_take` keeps the
  0.5 m front-right check.
- **Then (owner):** once it closes, the arm folds in to the drive stance's park (`PARK`), fingers still
  closed, and stays there through drives. Asked to give it back or let go, it reaches out to the grab position
  first (front-right check again; refused, it keeps holding), looks at the hand, and the fingers open once
  someone comes close (the same `HandWatch`); nobody within 30 s folds it back in. While he holds something
  `ServoOwner.grip_strip` keeps idle, talking, gestures, `release_poses`, Rex's own poses and the drive stance
  off the fingers and wrist, and all but a person's arm pose and the drive stance off the arm. Evidence: 18
  synthetic hand checks; the changed-file run passed (1930 tests).
- **Kept across launches (owner):** a one-row `held_item` table (`hand_hold.SCHEMA`: holding, changed_at,
  reason) says whether he holds something. Set when the fingers close, cleared when they open to let go or put
  it down. While it says holding, the board's first pulses close the fingers, the wake leaves the arm and hand
  where they are, and the shutdown park folds the arm but leaves the fingers closed. `hand_put_down` ("put it
  on the floor") lowers the arm all the way (`throttle_down`'s pose, by way of a raised arm, so the front right
  must be clear), opens the fingers and rests the arm; `hand_take` while holding is refused
  (`AlreadyHoldingSomething`). Evidence: 26 synthetic hand checks; the changed-file run passed (1938 tests).
  Open: whether the Maestro keeps the fingers closed while the Mac is off depends on the board staying powered.
- **Evidence:** 14 synthetic checks (`tests/test_hand_hold.py`), including a scripted conversation through the
  production session; the changed-file run passed (1928 tests). Three probe cases added to
  `check_action_requests.py` (`hold_this`, `grab_this`, `let_it_go`) but not run (paid). Not run on the robot.
- **Open:** whether the front-right sensors see a hand bringing a card (and do not see the outstretched arm
  itself), whether the camera looking down and right sees the hand, whether 1530 µs grips a card without
  straining the servo, and how the grab position looks with the head turned to it.

## The throttle arm's space is its front right; its hand moves while it is in — November 20

Owner: the throttle arm stayed in at the wake with plenty of room. Run `25cd7cda` kept both arms in and never
released the throttle; a read-only drive-sensor reading on the charger gave 1.09 m at the front left, 0.62 m
ahead and 0.46 m at the front right, while the rule wanted 0.61 m across the whole front. The owner: the
throttle arm is on his right and reaches straight ahead, the right side sensors are flush with it, and folded
it barely reaches out. **Built:** `drive_space.throttle_front_m` (front-right radial, forward sensor and depth
band); under 0.3 m keeps it in (`arms_blocked`), under 0.5 m refuses a fully extended throttle pose
(elbow opened past 6000, as `throttle_offer`; `ThrottleExtensionBlocked`), and no reading still keeps it in.
The hand's twist and fingers are no longer held with the arm (kept, drive stance or return): idle moves
them alone while the arm is held. **Evidence:** synthetic checks, including that reading; not run on the
robot. **Open:** the turn-swing estimate (`drive_space.ARMS`, V2's left-arm figures) does not model a
throttle arm left out on the right.
Then (run `b048ba2f`) the arm came out only at 27.7 s, after the ready line: the wheels connect right after
the wake (9 s), but the drive owner was joined to the servos only once everything had loaded. **Built:** they
are joined when the app is composed, so the arm should come out about 3 s after the wake by its usual startup
route (2 s of clear front-right readings); startup is not lengthened. Not run on the robot.

## Run `a5963bfa` repairs: a refused turn, an invented obstacle, Joy called "Bret" — November 20

Owner: he refused to turn despite enough clearance, called Joy "Bret" and made other gaffes.
- **Refused turn.** Both asked-for turns ended `ArmParkFailed:ThrottleRouteOutsideClearance` before a wheel
  moved: the drive stance's throttle fold had one fallback route and none was clear from where the arm sat
  (the November 19 shutdown fix had not reached it; that shutdown also left the arm out). **Built:** the drive
  park tries the shutdown park's routes (`throttle_park_stages`); with none clear, everything else takes the
  stance, the throttle stays where it is (`ThrottleArmLeftWhereItWas`), the drive goes ahead and turns are
  checked for the arms-out reach (`ARMS`); the return afterwards leaves that arm where it is. Read-only
  Maestro check November 20: the throttle now reads exactly `PARK` (the board was restarted; last night's
  position is not logged), and that day's 4:25 PM shutdown parked it fully.
- **Invented obstacle.** The model read "Clearance" in that reason as the room's, took a 0.4 m front-right
  reading and said he was boxed in, four inches from something, and asked to be picked up. **Built:** an
  arm-park refusal's result carries a `meaning` saying it is his own arm and nothing in the room (data, not
  prompt wording; both providers' prompts unchanged).
- **Joy as "Bret".** Joy has a name on file but no saved voice or face. Four lines were credited to Bret by
  the October 16 carry rule at .32-.51 (his clear matches that run .62-.69; his own carried lines on other
  days went as low as .33, so no voice floor separates them). Her face, about 100 px and followed for up
  to two seconds at a time, scored -0.1 to .13 against every saved face, but only two faces or another
  recognized person counted as company. **Built:** a followed, comparable face that looks like nobody he
  knows (similarity under .12, no resemblance on its track) marks company in the picture for ten minutes,
  which ends the carry and presence deduction as the rulings intend; a far face too small to compare does not.
- **Evidence:** 5 new synthetic checks (servos, drive, drive session, speaker presence); 1971 checks pass
  via `--changed`. **Open:** not run on the robot. Bret's face at an angle scoring under .12 would stop
  his carry for ten minutes (abstention, never a wrong name). Worn-out words (Voyager, telescopes) still
  reached his lines; not addressed here.

## "Hey Rex" over his voice must be heard by the recognizer — November 19

Owner: lines keep stopping mid-sentence, maybe from wake-word hallucinations; raise the bar so his speech is
never randomly cut. Run `89d66b1c`: "Hey Rex" fired at .959 one word into his own "Bret, you're the one
holding the screwdriver." The same happened November 16 (`ebd781c4`, .858, "Bret, you're an IT admin...", then
"Why did you stop talking?"). Since October 25 the detector cut his line 21 times, many on his own voice
(often on "Bret"), at .61-.998, so no score threshold separates them from real calls.
- **Built:** a wake word heard over his voice no longer cuts at once. Code waits 0.3 s for the word to finish,
  has the speech recognizer transcribe the last ~2.3 s of channel-1 sound, and cuts only if it hears "Rex"
  (and his own line in that sound did not say it). Otherwise it logs `wake_word_heard` `not_heard` with what
  was heard. The cut now comes about 0.5-1 s after the word instead of instantly. Music pausing, stop words
  and the driving rule are unchanged.
- **Evidence:** 2 new synthetic checks (`tests/test_keywords.py`); 747 checks pass via `--changed`.
- **Open:** not run on the robot. Whether the recognizer hears a real "Hey Rex" over his voice is unmeasured
  (no such recording is kept); a miss means he finishes the line, and "stop" still cuts it. Words said in the
  half-second while it checks may be set aside as his echo. Watch `wake_word_heard` `heard=` in the next runs.

## "Impersonate me" through ElevenLabs — November 19

Owner: rebuild "impersonate me" with ElevenLabs, in character, from about 30 seconds of short
"repeat after me" lines joined into one upload, the voice slot kept until shutdown, no age or
consent checks. Celebrity impressions stay on the robot. Rex writes the lines in his one
`impersonate` call, says them one at a time while code keeps the person's repeats, then plays
the parody in their new voice. The clone is deleted at shutdown, or at once when the person is
forgotten. Details: [impressions](IMPERSONATION.md). 15 new blocked-I/O checks, synthetic audio
only. First live run the same day: the recording worked, the upload was refused (key lacked
voices write). Since then a failed upload keeps the recording for a retry, the trace keeps
ElevenLabs' error status, the script is written in the same call, and Rex does not explain
failures. That evening: half the lines (about 15 s), and a known person's recording is kept in
the local store so later runs need no lines; forgetting deletes it. Live validated the same
evening: seven lines repeated (16.4 s), clone made in 3.0 s, bit synthesized in 2.9 s and played
in Bret's voice, clone deleted at shutdown. A later run from the saved recording is not yet seen live.

## News only in a stalled conversation; his Star Tours lines — November 19

Owner: Rex brings up "the news randomly ... even if I've said nothing to him", reading headlines with jokes;
news should come up at a lull as "Hey, have you heard about...". He never says his ride lines ("I have a
very bad feeling about this!", "Uh... I meant to do that!"), and a shutdown could be the end-of-ride apology
("It was my first flight, and I'm still getting used to my programming!"). Run `a37ed477`: twenty seconds
after startup, nobody having spoken, the planner built a goal on a lightsaber auction and the next beat read
a Van Gogh headline, although Claude's planner was told never to.
- **Built:** headlines (feed, searched stories, interest news) reach the planner and beats only when someone
  spoke 45 seconds to 10 minutes ago, someone is around, it is not a greeting, and no headline was spoken in
  the last 30 minutes (`observations.news_moment`); weather is unchanged. Claude's copy now has him share one
  as something he came across ("have you heard about...?"), his take, then their turn. `signature_lines.py`
  rests each ride line two hours after he is heard saying it, across restarts; only a rested line is
  mentioned, in a Claude-only note on when it fits (bad or unfortunate news short of grief, a risky drive; his
  own goof). Claude's shut_down goodbye retells the first-flight apology for what happened that visit.
- **Evidence:** 4 new synthetic checks; the changed-file run passed (1804 tests). No model calls, nothing live.
- **Open:** whether Claude picks good moments for the lines (or ever does), and how the news offer and the
  goodbye sound on the robot. OpenAI's prompt is unchanged and gets no ride-line note.

## A hand for the throttle arm — November 19

Owner request: two more servos for the throttle arm's hand, a wrist twist (channel 14) and a two-finger
pincher (15), not yet assembled or set up on the Maestro.
- **Built:** the Maestro's programmed limits (November 20: wrist 560–1856 µs; November 21: fingers 1530–1975 µs)
  with the park at the wrist's mid 1451 µs and the fingers' mid 1706 µs; a small twist and finger flex with
  each idle throttle move (back to the middle as the arm rests), a livelier lane of its own while he speaks;
  held with its arm (hold, drive stance, kept beside an obstacle); `throttle_wrist`/`throttle_fingers` in the
  joint tool, the dashboard and the servo menu.
- **Evidence:** 10 synthetic checks; nothing has moved.
- **Open:** which way each end moves; how the motion looks on the robot; any collision between the hand and the body.
  [Details](SERVO_INTEGRATION.md).

## Music from Apple Music — November 18

Owner request: "the DJ in DJ-R3X's name... like a DJ announcer upon request for a song", interruptible by the
wake words.
- **Built:** one `music` tool (`src/r3x/music.py`) that scripts the Music app: play a song, album, artist, genre,
  playlist or a mix; pause, resume, stop, next, volume, what's playing. The DJ announcement is written from what was
  found; the song starts after it is heard. While music plays only "Hey Rex"/"Hey DJ Rex" get through; they pause
  it, and it resumes after 6 s of quiet talk unless asked to stop. Rex's own playlist "DJ R3X" holds the queue.
  Settings `apple_music_enabled` (on, on the robot) and `music_volume` (50).
- **Evidence:** 23 synthetic checks; the full suite passes (2,038). The module itself ran against the robot's Music
  app at volume 1: lookups took 0.4–1.5 s, and play, pause, resume and stop worked.
- **Open:** "Hey Rex" over a song is unmeasured; first conversation; the Automation prompt under the wake
  supervisor. [Details](MUSIC.md).

## A caller can turn him on the charger — November 18

Owner request. On a telepresence call while he is on the charger, the caller can turn him in place;
forward and back are held, so the charging cord is not pulled. Drive firmware 0.2.20 lets the wheels
turn on the charger only for a drive with no travel at all. Rex's own drives, the dashboard joystick
and the gamepad stay fully locked on the charger.
- **Evidence:** 5 new native firmware checks run the real control loop with fake wheels, plus one new
  blocked-I/O host check. Firmware checks 103 pass; the full suite passes (2,014). Synthetic only.
- **Flashed** at the owner's request. Hello `0.2.20-charger-spin`, on the charger, sensors up, no
  motion commanded.
- **Not yet on the robot:** a call that turns him on the charger, and how the cord behaves.
  Rex Call could not be rebuilt here: the Command Line Tools lack SwiftUI's macro plugin and Xcode is
  not installed. Until it is rebuilt, the app shows the raw hold name `charging`; driving does not
  depend on the rebuild.
  ([details](DRIVE_BASE_INTEGRATION.md#turning-in-place-on-the-charger-for-a-telepresence-caller--november-18-2026-firmware-0220)).

## The arms wait for the range sensors at the wake — November 17 (night)

Owner: at startup the poker arm came out until it hit something. Both of that evening's wakes
(`e7d8c980`, `ec829d6b`) moved the poker elbow and wrist out about 9 s in, before the wheel board and
its range sensors were connected; the October 11 arm guard only ran after drives. In `ec829d6b` the
first reading, after backing up half a metre, still had something 0.34 m to his left.

- **Built:** with a drive base configured, the wake leaves the poker and throttle arms where they slept
  and marks them kept, as after a drive. The drive owner's once-a-second check brings each out by the
  same route once its space has read clear for 2 s (poker: nothing within 1.07 m of the left side
  sensors; throttle: nothing within 0.61 m in front). The rest of the wake is unchanged. Without wheels
  configured the wake brings them out as before; with wheels that fail to connect they stay in.
- **Evidence:** 3 new checks; the full suite (2,014 checks, simulated base and servo board) passes.
  **Not yet run on the robot** ([details](SERVO_INTEGRATION.md#november-17-the-arms-wait-for-the-range-sensors-at-the-wake)).

## Run `e7d8c980`: a door standing open at an angle — November 17 (evening)

Owner: "does the front ToF array read obstacles as a gradient at all, or is it an average or absolute
block?" He had left Rex stuck beside something on his left, facing a door open at an angle.

- **Found:** the sensor reads the slope (0.34 m on the right rising to 0.76 m, then nothing on the
  left), but the host kept only the nearest thing in each third of the view, stopped at 0.40 m in the
  middle third whatever the slant, and its pull toward the open side lost to the push off what was
  beside him.
- **Built (host only, no firmware change):** the eight depth columns are read as one surface with a
  slant and an open end; he creeps up to where his round body would nearly touch it (15 cm), steers and
  then turns on the spot toward the open end, and rolls on. What the range sensors saw in the last 8 s
  is remembered where the beams no longer look, so that turn is not made into a corner between two
  beams. "Come to me" takes a leg along such a surface before paying for a camera look.
- **Evidence:** two of the robot's own depth frames from that spot (read with hello only) and five
  simulated rooms; 23 new checks, 556 chosen by the change pass, full suite not run
  ([details](DRIVE_BASE_INTEGRATION.md#run-e7d8c980-a-door-standing-open-at-an-angle--november-17-2026)).
- **First floor run (log `ec829d6b`, on carpet):** one "come down the hall towards me" got him through
  the doorway and down the hall, 6.81 m in 89 s with one camera look; about 52 s went on the doorway. One
  leg along a surface took him the wrong way first, and he backed up twice to make room to turn. One run,
  not an acceptance.
- **In simulation:** in the room rebuilt from that reading he rolls 0.26 m, turns 14
  degrees toward the open side and is then refused the next turn, with 8 cm to spare: the readings put
  0.69 m between the thing beside him and the door for his 0.54 m body. What stands beside him is known
  at two points only, so whether the real spot lets him through is for the floor to say.

## House devices through Homebridge — November 17

Owner request: "an LLM tool-call to control stuff in my house using Homebridge"; "ask questions about the
state of things, or give commands for him to update things".

- **Built:** one `house_devices` tool (`src/r3x/house.py`). It checks devices fresh, switches, dims and
  colors lights and plugs, and sets the thermostat's target (°F) and mode ("set the heat to 68" is one
  call). The line about a change is said only after Homebridge accepted it, and a failure goes back to
  the model. It is offered on people's turns only. Locks, garage doors, doors, windows, blinds and alarms
  are check-only. Rex logs in with his own non-admin account (`homebridge_username` and
  `homebridge_password` in secrets) and refuses an admin token. `python -m r3x house` is a read-only
  check of the setup.
- **Settings:** `homebridge_url` (set on the robot), `homebridge_hidden_devices` (the robot hides
  "Outside Temperature", which homebridge-tcc reports as 53.3 °C, most likely Fahrenheit).
- **Evidence:** 23 checks against a fake Homebridge, including whole turns through the production
  session; the full blocked-I/O suite (1,985) passed in three of four runs, and the fourth had one uncaptured failure. Real Homebridge, reads only: the admin account was
  refused; on November 17 Rex's own non-admin account logged in, was offered only the thermostat, and
  read it through the tool's own check (about 30 ms); an unlisted name was refused before any write.
  At the owner's request the account then switched the Kitchen Light on and off (accepted in about
  0.2 s, read back each time, left as found). The first conversation found Homebridge unreachable
  (macOS had not yet let Python onto the home network) and Rex spoke his reasoning aloud. Repaired the
  same day: the tool stays offered while the house is out of reach and a call tries it again, with a
  30 s background retry; a paid Claude probe had no spoken reasoning in 8 of 8 tries.
- **Open:** a conversation test; the first thermostat change with the owner present; more Hue, Kasa
  and Tuya devices once Homebridge exposes them. [Details](HOUSE_DEVICES.md).

## LED data lines through a level shifter — November 17

Hardware only. A 74AHCT125N now raises the LED board's 3.3 V head and chest data to 5 V; the owner
reports the lights no longer flicker at all. No firmware or program change and no check run.
Whether the mouth follows speech again and the board's USB dropouts (November 15) remain open.
[Wiring](LED_INTEGRATION.md#november-17-a-5-v-level-shifter-on-the-data-lines).

## Run `dc1543d7` repairs: Claude's own prompt, quicker replies, spins, news, "Yogesh" — November 16 (night)

Owner: "I have no idea where Gogesh came from", replies slower since Claude, "driving in circles for no
reason, even when I'm right in front of him", "random news headlines out of context a lot". Ruling: keep
the prompt tuned on OpenAI as it is; Claude reads its own copy, chosen by `llm_provider`.

- **Claude's prompt copy** (`src/r3x/adapters/claude_prompt.py`): character, persona, voice reminder,
  planner instructions and three per-turn notes. OpenAI's requests are byte-identical to before (checked
  on four built requests). In the copy only: headlines are not a reason to speak, never in a greeting, to
  an empty room or as a "meanwhile"; the planner makes no goal of a headline that touches nobody here and
  rolls toward people only in view; a lone word is not an introduction. [Details](CLAUDE_REPLIES.md#november-16-claudes-own-prompt-and-quicker-replies).
- **Quicker Claude replies:** a reply starts without thinking first (`between_tools`).
- **Turning** ([details](DRIVE_BASE_INTEGRATION.md#run-dc1543d7-turning-toward-people--november-16-2026)):
  a camera frame keeps the head angle it was taken at (a 62° swing for someone 24° off); the two-minute
  voice memory is gone (the owner's October 20 ruling); his own beats never sweep the room for someone.
- **Names:** a new name heard while his wheels turn is asked again, not saved (the "Yogesh" record).
  A saved person his facts already name (his sister Jennifer) links without being said again that evening.
- **Evidence:** blocked-I/O checks only; 1,962 pass, 8 new. Nothing run on the robot or on a paid model.

## Telepresence stages 3-5 and the first robot calls — November 16

Owner request: "implement the rest of the plan", robot side only.

- **What the robot does now:**
  - **Stance:** a call's own short wake (owner, November 16 evening) instead of Rex's wake
    choreography: one move straight to the drive stance with the visor up, held all call, so
    driving never waits for an arm. The call's shutdown parks every arm. His own motion is refused.
  - **Head:** the caller aims the head, lift and visor inside the calibrated limits.
  - **Driving:** at the dashboard joystick's caps and checks, plus the network rules. Only the newest
    setpoint counts, a stale one gives zero, a slow round trip refuses forward and turning, Stop holds
    the wheels, and a lost link stops them.
  - **Trigger:** the supervisor answers status, start and stop one port above the call, and starts a
    call only while Rex is asleep.
  - **Battery:** the battery menu bar publishes its reading for the trigger's status.
  - Details and the app's wire messages: [plan](TELEPRESENCE_PLAN.md#stages-3-5-implemented--november-16).
- **Evidence:**
  - 28 new blocked-I/O checks run the software Maestro, the simulated drive controller and fake sockets.
  - Live, before these stages: two calls from the app over WireGuard (round trip 19 ms median, voice
    and room audio, video at about 5 frames a second), both ending in a clean park.
    [First calls](TELEPRESENCE_PLAN.md#first-calls-on-the-robot--november-16).
- **On the robot (owner, November 16: "its working as expected"):** the app started a call through
  the trigger over WireGuard. Head aiming, the owner's voice and the room ran for minutes: 57 head
  moves, none refused, and a 20 ms median round trip.
- **Not yet on the robot:** driving over the link (the app has sent no setpoints yet).
- **Spoken line at home** (owner, later November 16): before a call is taken, he says in his own voice
  that the owner is calling in. The ElevenLabs clip is kept in `assets/audio/telepresence/`; it plays
  through the call's speaker with his mouth lights, and nothing moves. Full suite passed (1,951); not
  yet heard on the robot.

## Telepresence stages 3-5 in the Mac app — November 16

Owner request. Rex Call now:
- starts calls through the supervisor (only while Rex is asleep);
- aims the head (drag, keys, sliders);
- drives (W A S D, a speed slider, a game controller);
- has a Stop button on Space, which is the caller's own control. There is still no spoken stop
  keyword.
- shows battery, clearance and the wheels' holds.

Evidence: 10 Swift core checks, and headless calls from the app's connection code to a fake robot
running the real trigger, call loop, head and drive controls on simulated hardware. Not checked:
the screens by hand, a controller, the robot ([details](TELEPRESENCE_PLAN.md#stages-3-5-in-the-mac-app--november-16)).

## Telepresence stage 2: the Rex Call Mac app — November 16

Owner request. `apps/telepresence/` is a SwiftUI app that calls the robot's telepresence program. It
connects, shows the camera, plays the room and sends the owner's voice through macOS echo cancelling,
and its hang-up parks him. The token is kept in the keychain
([details](TELEPRESENCE_PLAN.md#stage-2-the-mac-app--november-16)).

- **Evidence:**
  - 6 Swift checks against the Python robot's bytes;
  - a 6-second headless call from the app's connection code to `tools/telepresence_fake_robot.py`
    (the robot's real call code with no devices) over localhost: audio both ways, video, and the
    hang-up;
  - a wrong token refused;
  - the app launched.
- **Not yet checked:** a real call in the app (microphone, speakers, the picture) and any call with
  the robot.

## Telepresence stages 0 and 1 — November 16

Owner request: the first two stages of the [telepresence plan](TELEPRESENCE_PLAN.md#stages-0-and-1-implemented--november-16).
**Software only, built on the dev Mac; nothing has run on the robot.**

- **The program:** `python -m r3x telepresence` wakes the servos with no sounds, opens the visor and
  shows magenta eyes. It then carries room audio and camera video to one signed-in client over one
  TCP connection, and the client's voice to Rex's speaker. No models, memory or idle motion.
- **The test client:** `tools/telepresence_client.py`.
- **Three measurement tools:** talk-over echo, the link, and the camera's cost.
- **One change outside the new package:** the camera can now run capture only, with no face models,
  scaled down by ffmpeg.
- **Evidence:**
  - 41 new blocked-I/O checks (fake sockets, devices and clocks);
  - one loopback run of the link probe on the dev Mac (no devices, no real network).
- **Open:** every measurement on the robot and from off-site, and a first call.

## Jeopardy, sentry mode and speaking modes on the robot — November 16

Owner: all three "have all been tested on the robot and work as intended." This is the owner's report of
real-hardware runs; no session log was reviewed for this entry. On the owner's instruction the same day,
the lists of open items in [Jeopardy](JEOPARDY.md) and [sentry mode](SENTRY_MODE.md) were cleared without
going through them one by one; Jeopardy's game history and the way the game is built are kept. The dated
sections below keep what was known when they were written.

## Run `916af362` repairs — November 15 (late evening)

Owner: the head servo is fixed, but "he still struggles to get through tight spaces and his hallway speed
is too slow". Software repairs, **checked in the simulated base only, not yet run on the robot**:

- **Hallway speed.** He had crawled the hall at 0.1-0.26 m/s. Walls beside him now slow him only as they
  near touching, so a 1-1.2 m hallway is driven down the middle at the open-floor 0.45 m/s; what is in his
  path still slows him by how soon he would reach it. The reply model had picked the easy or slow pace
  for most trips people asked for; the drive tool now says those run at the normal pace.
- **An archway to one side.** Heading for an opening beside him, a door straight ahead no longer counts as
  the thing he is driving to: he creeps on and turns into the opening, with the firmware's wall-centring
  off for that stretch (it pushed him away from the near jamb). Each step's receipt now says how fast he
  rolled and what held him back ([details](DRIVE_BASE_INTEGRATION.md#run-916af362-hallway-speed-and-an-archway-to-one-side--november-15-2026-late-evening)).
- **Open:** approaches to a person or a detected thing still stop for a jamb at a doorway's edge; backing out
  of a corner keeps 0.30 m behind him (5 cm of "back out one foot"); the depth sensors' stalls locked the
  wheels for 27 s at the end of the hall.

## Run `7261d8ce` repairs — November 15 (evening)

The owner's run through the door and down the hall. Software repairs, **none yet run on the robot**:

- **"Turn left and come towards me"** now turns and rolls ahead (up to 3 m) toward them when nobody is
  in view, instead of spinning in search of a face; **"keep going"** goes on toward what he just reached;
  false "I'm there" in doorways, a straightening turn into a door jamb, an overshot turn called stalled
  and a single telemetry gap ending a trip are fixed ([details](DRIVE_BASE_INTEGRATION.md#run-7261d8ce-repairs-doorway-hallway-and-turn-and-come-to-me--november-15-2026-evening)).
- **Lights:** the LED board stopped taking writes in this run and the one before, leaving every light
  dead; Rex now notices a board reboot, repaints, and reopens the port after a failed write. The mouth
  not moving with speech is **not explained**; `show_light_feelings.py --live --talk` tests it by eye
  ([details](LED_INTEGRATION.md#november-15-evening-the-board-drops-off-and-the-mouth-does-not-talk)).
- **Voice check:** clear words from far away ("Try the rest.") are no longer thrown out as not a voice
  ([details](VOICE_CHECK.md#november-15-clear-words-from-far-away)).
- **Fixed (hardware):** the head went offline crooked at shutdown. Not the park pose: the head-right servo
  (channel 11) had stopped responding, an extension cable come undone inside. The owner reconnected it
  later that evening and reports everything working. The servo board reports only the pulses it sends,
  so the program could not see it. Both depth matrices' "publisher stale" stalls (firmware) and turn
  odometry reading two thirds of the IMU's angle are still open.

## Feelings on the lights — November 15

Owner request. The feeling Rex shows with his body now shows on his eyes, mouth and chest as he
says the line (red when angry, white when surprised, gold when proud, and so on), with a new
`angry` glare, four new mouth colours and five new chest patterns in LED firmware 0.5.0
([details](LED_INTEGRATION.md#november-15-feelings-on-the-lights)). Flashed; the board answers
as 0.5.0. Frame checks, fake-board checks and a 10-reply paid probe; `tools/show_light_feelings.py
--live` played all ten on the robot's lights once. Later: when a reply with a feeling ends, the
eyes and mouth glow go back to their plain colours instead of keeping it until his next line. **Not
yet judged by the owner, and never run in a real conversation.**

## Head lift, a shut-eyed wake and feelings on his body — November 15

Owner requests. The head lift's normal height is 1093 µs, `surprised` sends it to 2310 µs, and the
lift's own moves are slightly quicker; he wakes with the visor shut and it opens as he says his ready
line; and a line with a feeling in it now goes out with a matching expression, with four new ones
(laugh, skeptical, deflated, proud) beside the six there were
([details](SERVO_INTEGRATION.md#november-15-feelings-on-his-body)). Before: no expression in 119
Claude replies. After the first live run (told of his new wheels, he showed nothing): news he saves
can carry a feeling, a refused save still shows it, an expression starts when it is chosen rather
than after the line, and the visor goes up just before the ready line. On a paid probe of made-up
lines (38 replies) the lines with a feeling got a fitting expression, new wheels got `surprised`, and
plain ones stayed plain. Synthetic checks (simulated board and gestures) otherwise. **Only the first
shut-visor start has been seen on the robot,** how often he shows a feeling over a real evening is
unmeasured, and a hero-elbow chatter in the drive stance during that run is unexplained. Later: the
`surprised` visor shot up too fast (about 0.2 s, no ramp); it now eases open in about 1 s, still a
little ahead of the lift (not yet seen on the robot).

## "It's done" updates a saved plan — November 15

Run `c9755a3e`: Rex ended a hardware report with "The drivetrain upgrade can't come soon enough" after the
owner had told him four times in two days that it was installed. Two saved facts (November 2 and 8) still
had it planned and waiting on parts; no telling was saved or used to update them, and a correction needed a
confirmed voice that Rex's motors had masked. News that a saved plan has moved on now updates that fact,
as a candidate when the voice is unconfirmed, and a refused update is never talked about
([details](CONVERSATION_MEMORY.md#november-15-its-done-updates-a-saved-plan)). Six synthetic checks.
First live test the same afternoon (`c36ecba3`): the reply model chose the update, and it was refused
because the microphone heard sound from two directions during the sentence and nothing of the voice was
kept. Such a clip now keeps what it sounded like, still naming nobody, so the news is kept as a candidate;
two more synthetic checks. **The repair is not yet run on the robot;** the two stale facts are still in
place for the owner's next live test.

## Depth sensors come back by themselves, and he says so — November 15

Owner request, after the front 8x8 depth sensor kept dropping out and only a power cycle revived it.
Drive firmware 0.2.19 sets a depth sensor up again once it has failed for two seconds (probe each
second, mode request, settle), so pressing and releasing its reset button resumes it. Rex says in a
saved line, with no model call, when a depth sensor has been dark for four seconds and when it is
back, and the controller's own log lines now reach the session log
([recovery and notices](DRIVE_BASE_INTEGRATION.md#depth-sensor-recovery-and-spoken-notices--november-15-2026-firmware-0219)).
Nine native checks replay a simulated sensor held in reset and let go (73 firmware checks pass);
14 host checks run the notices through the production link, session and output owner with a
simulated controller. Flashed; the controller answers as 0.2.19 with everything else healthy. Its
first boot logged the sensors' shared clock wire held low (`SDA high, SCL LOW`) and no answer from
either sensor: a hung sensor module, which firmware cannot release. The owner then moved every 3.3 V
I2C device from the USB-fed controller board to a separate 3.3 V converter; both sensors read again
and held for the twelve minutes watched, including one of Rex's turns, with brief stalls about once
a minute. **Not yet run on the robot:** a recovery the firmware can complete, a long run, driving,
and the lines aloud.

## Charging mouth is a rainbow meter — November 15

Owner request. While he is off and charging, the mouth's ten rows light from the bottom up to the
charge, red at the bottom to blue at the top, with a band of light climbing them (LED firmware
0.4.0; was one breathing colour). The battery menu sends the level per row and the dashboard
mirror matches ([details](LED_INTEGRATION.md#november-15-the-charging-mouth-is-a-rainbow-meter)).
Flashed; the board answers as 0.4.0. Native and fake-board checks only. **Not yet seen on the
mouth, and which end is the top is unchecked against the PCB.**

## Shutdown fade into the charge meter — November 15

Owner request. At shutdown Rex sends the drive base's last battery reading with the chest's fade,
and LED firmware 0.3.0 sweeps the meter up under the last two seconds, so the meter stands where
the panel went dark instead of after a dark gap; the battery menu's own paint confirms it, and an
unconfirmed meter fades out after a minute. The two small chest lights no longer blip gold under
the meter ([details](LED_INTEGRATION.md#november-15-the-shutdown-fade-ends-in-the-charge-meter)).
Flashed; the board answers as 0.3.0. Native and fake-board checks only. **Not yet seen at a real
shutdown.**

## Chest light transitions — November 14

Owner request. LED firmware 0.2.0 blends every change of chest state instead of snapping, burns
the charge meter up with a climbing spark before the startup sparkle, brings the panel on piece
by piece under the last sparks, and no longer lets the please-wait line cut the sparkle short
([chest transitions](LED_INTEGRATION.md#november-14-chest-transitions)). Flashed to the board;
it answers as 0.2.0. Ten native checks read the frames the real chest code would send (64
firmware checks pass). **Not yet seen on the strip.**

## One LED board — November 14

Owner request. One ESP32 (`firmware/djr3x_leds`) replaces the two Arduino Nanos: one `led_port`
in place of `head_led_port` and `chest_led_port`, `H:`/`C:` command prefixes, an identity check
at start in place of the boot wait, and the Nano-era repeated commands removed from the LED
owner and both menus ([LED integration](LED_INTEGRATION.md#november-14-one-led-board)). On the
bench the owner saw every head mode correct at 3.3 V with no level shifter. **Not yet run on the
robot**: the rewritten program against the board, the chest strip, the head line with servos
moving, and the menus. The robot's `local/settings.toml` must be changed to `led_port` before it
will start. 1,807 blocked-I/O checks ran with none failing and 6 skipped (fake board, clocks and
providers).

## Replies from Claude and a slim character — November 10

Owner: "it's not very fun." After two blind comparisons he judged himself, replies can come from
`claude-sonnet-5-5` (`llm_provider = "claude"`; OpenAI stays the code default and one setting
away), the character text is a fifth of its size with no example lines, and the block that kept
breaking prompt caching now opens every request. 1,799 blocked-I/O checks pass; paid probes put
Claude at or above `gpt-6-luna` on meaning, addressee, proactive and action requests. **Not yet
run on the robot**; estimated $55–60 a month of Anthropic credit. Evidence and limits:
[replies from Claude](CLAUDE_REPLIES.md).

Later the same day the owner moved everything to Claude and retired the joke writer: the goal
planner and news search use `claude-sonnet-5-5`, the picture locator `claude-haiku-5-5`, all behind
`llm_provider`, and `JokeRoom`, `joke_writer_enabled`, `joke_material` and `used_material` are
gone (the joke record stays). Each Claude helper answered once or more in paid probes; 1,797
blocked-I/O checks pass. Later sections that mention the writer's room are history.

Owner, the same day: Claude's monthly credit first, then the prepaid OpenAI balance. When a Claude
model finds the credit gone, every hosted model moves to OpenAI for the rest of the run, the reply
that had said nothing yet is answered by OpenAI, and Rex says a saved line once
(`ClaudeCreditSwitchedToOpenAI`); synthetic checks only. A test review the same day (each test timed
and traced) found no tests left for removed features; two unused functions were removed and the
slowest test no longer waits eight real seconds. 1,803 blocked-I/O checks pass in about 200 s; the
driving simulations are 44% of that time. The suite makes no network calls and cannot reach the
servos (both blocked since September 10).

Later that day the driving simulations stopped waiting the real board's 0.3 s boot pause on every
connect, and the full run went from about 200 s to about 110 s. `run_checks.py --changed` runs only
the test files that used a changed function (one changed conversation function: 1 file, under a
second; one driving function: 11 files), with the same blocks in a separate process. A full run
rebuilds the function map when it is a week old (about a minute more that run). A head-tilt check
that failed by chance now and then has fixed random draws. 1,803 blocked-I/O checks pass.

## A picture on the wall, and looks on the face boxes — November 10 run 968a2b65

Owner, after a `--gui` run on the dev Mac: "I introduced myself but it did not seem to know who I was." The introduction
was accepted (a provisional record), but its face was refused as `ambiguous_face_target`: a 21 px face in a picture
behind him, never embedded and a new track every frame, was in 354 of 360 frames and counted as a second person. Faces
that are not someone in the room for presence (one-frame flickers, under 48 px) no longer count as people for the
introduction's sole face, the newcomer's one stranger or a voice's sole-face association (`faces.counts_as_person`; a real
second face still refuses it). His voice did not enroll either: each later clip (1.2–1.9 s on the webcam microphone)
sounded only partly like the 1.4 s introduction clip (`tentative_continuity`, under .55), so none was learned and the
transcript stayed unresolved. That is unchanged; the run logged no track scores and saved no audio to measure it, so
`speaker_evidence` now carries `track_scores`: the clip's similarity to the three closest session voices, with each
one's reference count, voiced seconds and person (log only; the model's request never sees it).
The dashboard's face boxes now carry what the face shows (smiling, surprised, frowning or neutral, with the smile
reading) and the feed chip says when the expression reader is off. 1,806 blocked-I/O checks pass (synthetic faces,
offscreen render); **not yet run live**.

## October 14 improvement plan

The owner approved a six-step plan after an architecture review: one shared picture of the
present, model-set wake-ups, short-term memory of space, humor, and faster replies, with a
feature freeze until steps 1–3 land. Progress and evidence: [improvement plan](IMPROVEMENT_PLAN.md).
Step 0 adds `tools/baseline_report.py` and the October 5–13 baseline (median reply wait
4.99 s; 32 new face track IDs per minute; 6 of 8 arrival greetings re-greeted someone seen
under two minutes earlier). Steps 1–5 landed the same day, all **not yet run on the robot**:
one picture of the present with time in words (`present.py`), beats that wake on conditions
Rex chose (`wait_for`, no easing ladder), a minute's memory of the floor for driving
(`local_map.py`: doubtful readings rechecked, remembered ways round), teasing everyone when it
fits with a joke record (`jokes.py`, `note_bit`; the writer's room was retired November 10), and reply-tool words spoken
as they stream (`tool_text.py`, about 0.9 s sooner to the first phrase in a paid probe).
1178 blocked-I/O checks pass.

## What faces show — November 3

Owner: "In V2 we had smile detection and Rex would respond to it. That is missing in V3. Rex doesn't currently
have a good emotional awareness." Rex can now see a smile, surprise and a frown; a smile at his line reaches his next
line as first-person awareness, at most pushed every 75 seconds. **On since November 7** (owner approved the install:
`requirements-expressions.txt` in `.venv`, `face_expressions_enabled = true` in the robot's settings, effective at his
next start); **not yet run live.** Design, boundaries and the robot check: [what faces show](FACE_EXPRESSIONS.md).
- **Synthetic.** `tests/test_expressions.py`, 43 checks. Full blocked-I/O run after the install, November 7: 1,789 pass,
  6 skipped (the Jeopardy board check that failed on November 3 was fixed by 56ee5ae).
- **Real model on saved pictures**, in `.venv` since November 7 (first done read only in V2's venv, same numbers). A broad
  smile on a public photo .88-.89 at face widths from 130 to 50 px, a straight-faced portrait .00-.01. Robot clip of
  October 22, 149 s, 63 px median face: 159 of 167 read, smile median .001, max .64, nothing fired. About 8 ms per face;
  about 75 MB more resident beside the face models, torch, onnxruntime and mlx; 2.7 s to load the first time (font
  cache), 0.4 s after. `r3x doctor` with the robot's settings: nothing missing. No labelled accuracy; frown and surprise
  never fired on anything saved.
- **Paid probes, fictional input, synthetic faces, final wording.** Smile at his joke: visible in 2 of 6 lines ("My haircut
  material's clearly got range"). Smile out of nowhere: 1 of 5 ("Your smile says the snack aisle may have won anyway").
  A smile just before "My dog died this morning": 6 of 6 answered kindly, no joke. Frown at his joke: no apology in 5, one
  silence after "Sure." No sensor talk in any. `check_action_requests.py` 31 of 31; `check_looking.py` no camera words.
- **Prompt wording found by probe.** The fact and field guide alone showed no awareness in 6 of 6 lines, so a smile to own adds a
  sentence to the closing reminder. An early guide line ("no apology, no going soft") coincided with 3 of 6 silences to the
  bad news; it was cut. With no look at all that silence is now 2 of 22, against 1 of 20 on the code before this
  change, so it exists at a low rate regardless and is not settled here.

## Where he looks, a look that let go, and an arm dance — October 31 run f6d5a0b7

Owner, after a run: his gaze drifted, and asked what he was looking at he turned to Bret and said "you"; after
"look to your left, and then up" his head never went back to normal motion; and asked to dance with his arms he
did not, then lowered an arm into something on the floor and, told to raise it, pushed it further down.
- **What he looks at.** Right after a line, one camera frame without Bret's face sent the idle gaze off on a
  room look ("nobody in view") with Bret at the edge of the picture. A face it was following before a pause
  (talking, listening) now gets the usual 4 s to show up again before he looks around. His own sense of where he
  looks said "looking at Bret Benziger" because the gaze's label said following; it now says so only when the face
  is in the middle of his view, and otherwise tells him what he looks at is what is straight ahead of his head.
  `inspect_view` says the middle of the picture is his gaze. Asked about where his head already points, it stays
  there while he answers instead of swinging to the speaker, and is free again when he finishes.
- **A look lets go.** A person's head pose was held like an arm pose, until "release": the head stayed up and
  left for 41 s, through his answer and on. Any head pose a person asks for (looks, cocks, level, the neck pole)
  now holds while he answers and about 20 s after (the October 23 ruling), then talking, idle and the voice
  reflex move the head again; arm and visor poses still hold until released.
- **Arms.** "Dance with your arms" got the head's wiggle, then `throttle_offer`, whose hand reaches forward and
  down; the "Whoa" stop worked, but "put your arm back up" chose `throttle_offer` again. A new `arm_dance` step
  moves all three arms to a beat for about five seconds (the hero hand's wide swing, the poker arm swaying high and
  low, the throttle hand pumping between the high five and a talking pose, never lower than its rest), then puts
  each arm back where it was and holds nothing. The pose tool now describes the throttle poses by where the hand
  goes: `throttle_high_five` raises it, `throttle_offer` reaches forward and down and is only for offering a hand.
- **Evidence.** Synthetic: new session, servo and idle checks (`test_october31_repairs.py`). Paid probes:
  `check_action_requests.py` 31 of 31 with four new arm cases (dance twice, arm back up after the offer, raise your
  hands); `check_looking.py`'s new drifted-head case answered "The clock caught my eye". Not yet run on the robot:
  how the dance looks, whether its throttle and poker moves clear the body, and the head letting go.
- **Not changed.** `throttle_offer` itself, and nothing checks the floor in front before the hand reaches down.

## Familiarity: what he keeps saying, everyday views and time apart — October 31

Owner: "Each time I turn him on he greets me and comments on the telescope in the room. There is no sense
of novelty or familiarity", "we almost need a recency bias as well", and "Someone rex sees 20 minutes apart
vs 20 days apart has no current avenue of expression." October 21–29 logs: the telescope was in about 50 of
his heard lines and opened 8 of 35 runs, and "back already?" or "back again" opened 7. Every guard against
repeating himself forgot at a restart, and a guest seen only in company left no record of when.
- **What he keeps saying** (`familiarity.py`). Code counts the words of his own heard lines per day: never a
  person's words, never names of people or pets, nothing during Jeopardy or sentry mode. Each line's weight
  halves every two and a half days. A word from two or more lines still weighing 1.5 is *worn out*: off
  limits unless someone else brings it up. Above 0.4 it is *used lately*: only with something new. Two lines
  rest about six days, nine about two weeks. A line said to a private audience is offered only while they are
  here and is deleted with them. Code counts rather than the model tagging because 21 of the 52 telescope lines
  were plain prose with no reply tool. Replaces the planner's within-run `mentioned_lately`. Replayed on the
  October 14–29 logs, the list before each of the last four workshop runs held "telescope".
- **Everyday views** (`places.py`): how many of the last fourteen days he saw a view like the one in front of
  him, from the room model's fingerprints with no room name. Four or more is everyday. Details in
  [room recognition](ROOM_RECOGNITION.md).
- **Time apart** (`state.py`, `visits`): when each recognized person's visit began and was last in evidence,
  kept across runs for everyone. A greeting gets `last_visit`: how long ago, what kind of absence (barely
  gone, the same day, a day, a few days, a while, a long time from two weeks), and on how many of the last
  fourteen days they came by. No record means nothing is offered.
- **Waking up somewhere else** (`places.py`, owner, same day: "If I woke up in a new room I'd want to know
  why I switched places"). The last views of each run are kept. At the next start, a view clearly unlike all
  of them used to imply a move. The December 15 revision keeps that inference uncertain.
  Details in [room recognition](ROOM_RECOGNITION.md).
- **Where it shows.** `right_now.familiar` reaches replies, beats, the planner and the joke writer. A greeting's
  own note names the time apart, the worn-out words and an everyday view. The persona's quoted "Back
  already?" examples, which had become the formula, are gone. No extra model calls; a greeting request grows
  by 580–880 characters in the probe below, an ordinary reply by the familiar part alone (70–210).
- **Checks:** 19 new blocked-I/O checks in `tests/test_familiarity.py` (synthetic voices, faces and
  fingerprints, fake clocks, temporary stores), one retired with `mentioned_lately`. Full suite: 1,730 pass,
  6 skipped; the one error, a Jeopardy board check, fails the same way on the previous commit.
- **Paid probe** `tools/check_familiar_greetings.py --live`: fictional Sam beside a drawn telescope, real
  reply model, temporary store, 8 startup greetings per arm, judged blind
  (`local/validation/familiar-greetings-ddf6cf2f`).
  - Time apart that fits the real gap: 1 of 8 before, 7 of 8 after.
  - Room remarks: 4 before, 2 after.
  - The telescope: 6 before, 5 after. Two of those 5 came after 20 days, when it has rested and is allowed.
  - Reused openings: 2 and 2.
  - One greeting per arm was lost to an older rejection: an intention citing evidence not offered
    (`WorkingInterestEvidenceNotOffered`), seen once live, October 1.
  - Moved overnight (switched off in the living room, on in the workshop nine hours later; 2 per arm,
    `familiar-greetings-7260c41d`): the move noticed 0 of 2 before, 2 of 2 after ("I woke up in the workshop
    instead of the living room—who relocated the pilot while I was offline?"). No move claimed in the
    15-minute control (0 of 2 per arm).
  - About 43,000 uncached input tokens per greeting; dollars not recorded.
  - Earlier rounds found the greeting note written before the picture of the present existed, so it lacked
    the worn-out words and the view (fixed, with a check), and a before arm that still saw the time apart
    (fixed).
- **Open:** the picture in front of him still pulls the telescope into some hellos. **Not yet run on the
  robot**; `view_familiarity` events will show whether .80 separates the same view from another.

## Room recognition on the robot, reviewed — October 31

The docs still called room recognition untried on the robot. It has run there since October 16
(48 runs, 7,527 readings: 42% confident, 56% unsure, 2% matching nothing). The owner taught the
bedroom by voice and re-taught the dining and living rooms on October 16. Asked, Rex named the
workshop on October 22. Open problems, found in the logs and not repaired:
- In the October 26–27 Jeopardy run, with the wheels still, his room switched 20 times between
  the living room and the bedroom, and every switch was saved as a connection between them.
- The rooms' saved views have all been replaced by views added automatically.
- He never asked about an unfamiliar room on his own.
Which room he was really in is not recorded, so accuracy is unmeasured. Review only, no code
changed. [Details](ROOM_RECOGNITION.md#on-the-robot-october-1629).

## Turn detection: Smart Turn v3.2 next to Silero — October 26

Owner request: add Smart Turn v3.2, which judges from the audio whether someone has finished, and see
whether the 0.5 s end-of-speech silence can be shortened. With `smart_turn_enabled` (off by default; the
owner turned it on the same day, with a 1.0 s longest wait), a pause of 0.2 s is judged on everything said so far, and speech at least 70% likely
finished ends there. Otherwise Rex waits the full `end_silence_seconds`, which then becomes the longest
wait. Rex's own voice, Jeopardy answers and speech while the wheels run are never judged; a failed
check falls back to silence.
Replay and the check tool use the same endpoint. Real models on 163 saved September robot turns (the
owner alone, 1.2 s endpoint, so pauses intact): 158 ended at the check, and the mean wait after the last
word fell from 0.512 s to 0.233 s (0.258 s with a 1.0 s longest wait). Pieces rose from 193 to 221:
10 turns split between sentences, 3 inside one, and 8 had a stray sound split off (6 marked unreliable,
2 a clear "Yeah."). Checks took a median 21 ms; the model adds 41 MB. The owner chose on, with a 1.0 s
longest wait. **Not yet run on the robot**; group talk is untested.
[Evidence and how to run it](TURN_DETECTION.md). 1692 blocked-I/O checks pass (6 skipped), 12 new in
`tests/test_turn_detection.py`.

## Voice check: CED-Tiny on brief sounds — October 26

The owner listened to 60 doubtful saved clips. 43 were Rex's motors; the others were coughs, the TV,
Max, his movement sound effect and the owner himself. He asked that a sound a stronger model does not
hear as a voice not be sent to the reply model.

- **What changed.** With `voice_check_enabled` (off by default; the owner turned it on), a trusted
  transcript of a capture with under 1 s of detected voice is scored by CED-Tiny. Under 0.5, it is kept
  but never answered, whether Rex is moving or not. Stops, shutdown, warnings and longer speech are not
  checked, and a failed check changes nothing. The same day the owner kept such sounds out of Jeopardy
  rulings too; an unclear real answer still reaches one.
- **Evidence** (real models on saved audio):
  - CED-Tiny scored all 43 motor sounds under 0.5, against 35 for YAMNet and 20 for MarbleNet v2.0.
  - It held back all five non-voices the recognizer had trusted.
  - It kept the owner's 10 labelled lines.
  - It holds back 3 of 112 unlistened lines; the owner then heard coughs or TV, then motor noise, in all three.
  - It takes a median 6.5–8.5 ms per capture and adds about 44 MB.
- **Not yet run on the robot.** The 0.5 line was chosen on these September clips.
  [Evidence and how to run it](VOICE_CHECK.md).
- **Checks.** 8 new in `tests/test_voice_check.py`, 1 in `tests/test_jeopardy.py`. The affected
  modules pass (161 tests); the full suite was not run.

## Room sounds: doorbells, knocks, dogs and alarms, logged only — October 26

Owner request: run CED-Tiny on the room all the time and log any doorbell, knock, dog or alarm, with no
reactions, to measure false alarms.

- **What changed.** With `room_sounds_enabled` (off by default; the owner turned it on), the voice
  check's model scores the last 2 s of the room every second on its own thread. A kind scoring 0.3 or
  more is logged as a `room_sound` event, with what Rex was doing and a clip of up to 12 s in
  `local/room-sounds`. Nothing reaches the conversation or his movement.
  `tools/check_room_sounds.py` turns the log into a numbered folder to listen to, and the owner's
  labels into real and false alarms at each score.
- **Evidence** (real model on saved audio): the owner's 63 labelled clips, with real room sound between
  them, went through the listener.
  - It logged Max's clear bark at 0.64.
  - It logged three false dog alarms at 0.41–0.44: a motor sound, the owner talking, and TV and coughs.
  - It missed his quiet bark and logged nothing else.
  - A look takes a median 5.4 ms. No doorbell, knock or alarm has ever been recorded here.
- **Not yet run on the robot.** [Details](ROOM_SOUNDS.md).
- **Checks.** 17 new in `tests/test_room_sounds.py`. With `tests/test_voice_check.py` and
  `tests/test_voice_core.py`, 61 pass; the full suite was not run.

## Voice encoder trial: ERes2NetV2 against CAM++ — October 26

Owner request: try ERes2NetV2, said to be better on short utterances, in place of CAM++, and measure its
CPU on the robot. An evaluation only: Rex still uses CAM++. `tools/check_voice_encoders.py live` makes a
voice print with each encoder from the same read sentences, then times and scores both on prompted short
and ordinary lines (optionally a second person), with Rex's microphone path and the camera's face detection
running; nothing moves. Offline on the owner's saved clips (real models, this M2): median 0.068 s a line
against 0.014 s, slowest 0.83 s against 0.16 s, +66 MB memory; short pieces under 1 s were closer to the
owner than any famous voice 16 of 16 times against 12 of 16. Voice analysis runs before transcription, so
the extra time adds to the reply wait. Live on the robot (the owner alone, camera running): ordinary sentences
0.319 s against 0.064 s; all 9 of his lines of 1 s or more named by both; under 1 s it picked him over every
other print 17 of 18 times against 14, but Rex names nobody from under 1 s, and with today's thresholds a YouTube
voice reached his naming score. Recommendation: keep CAM++. [Trial and how to run it](VOICE_ENCODER_TRIAL.md).

## Jeopardy — October 26

Owner request: port V2's Jeopardy: forgiving of words transcribed wrong, responses required to be phrased
as a question (a right answer said plainly counts as wrong), anyone's voice answering for the player whose
turn it is, the reply model judging, and the board on the dashboard (the table plays on the Mac mirrored to
an Apple TV), with the categories read far less often when it is on screen.

- "Let's play Jeopardy": V2's clue bank (`assets/jeopardy/clues.tsv`), music and stings
  (`assets/audio/jeopardy/`), up to four players, Daily Doubles, Double Jeopardy, Final Jeopardy, one
  rebound per clue, overturning the last ruling, skipping an unplayable clue. With the board on screen
  the categories are read once per board and then only when asked.
- Code keeps the board, turns, clock, wagers and scores (`src/r3x/jeopardy.py`) and reads every clue; the
  reply model makes every move through five game tools, one call per move, with a lean request (the game
  and the turn only). The answer clock starts once the clue was heard; time's up needs no model call.
- The dashboard switches to V2's game page during a game (`src/r3x/gui/jeopardy.py`).
- Evidence: 29 synthetic checks in `tests/test_jeopardy.py` and one in `tests/test_dashboard.py`;
  `tools/check_jeopardy_judging.py --live` (paid, fictional transcripts, Fast tier): after six rounds of
  repairs 65 of 68 judged as intended, no right answer refused, no wrong one credited, no table talk ruled
  on, and 13 of 14 held-out sound-alikes; about $0.0012 a ruling, model time median 2.2 s (longest 5.4 s).
- One partial game on the robot (October 26); afterwards picks go straight to the clue with no words of
  Rex's own. [Details](JEOPARDY.md).
- Owner, November 16: played on the robot and works as intended.

## Name spellings and the owner's name — October 26

Owner request: "Exodia" should always become Exudica, and "Brett" Bret. `transcript_corrections` in
settings (`spelling.py`) replaces each listed whole word, in any case, in every transcript from the
recognizer, live and in replay, before Rex reads it; the session log keeps what was heard
(`original_text`, with `corrected_text` beside it). Spelling only: it decides no speaker, person or fact.
The owner's two entries are in `local/settings.toml`. In the database his record is now "Bret Benziger"
(other name "Bret"), and the 768 stored mentions of "Brett" (his and Rex's words in conversations, facts,
the joke record, plans, cached results) now read "Bret" (backup
`local/core.before-bret-rename-20261026.sqlite3`). Session logs are left as they were. 4 checks in
`tests/test_spelling.py` (pure text, a fake recognizer); not yet run on the robot.

## October 25 run: the first callout test — October 26

Session `c5ad0deb` (the owner adding V2's callouts by voice). Saved right: P.J., Max and the owner's boss.
Repaired ([callouts](#celebrity-callouts-and-body-jokes--october-25)):

- **Jeff Benziger's callout went on the owner's record.** The owner's surname alone, "Benziger", is one of his
  saved names, so "Jeff Benziger" fitted him. A name sharing a word with someone's name beside a plainly
  different one (Jeff and Brett) is now somebody else; only a near spelling ("Sammy" for "Sam") is still asked
  about. This applied to facts as well as callouts. The wrong callout was deleted from the database (backup
  `local/core.before-callout-jeff-fix-20261026.sqlite3`).
- **Exudica's was refused.** "Exodia" was heard and the model used her saved spelling, which counted as a name
  nobody said. The saved spelling of a name heard a little differently now counts as said; passed as heard, a
  near spelling of a saved person is asked about ("Do you mean Exudica?") instead of making a second person.
  "T'Joy" now matches her saved "Tjoy", and "P.J." matches "PJ".
- **Jeremy's was never processed.** A half-second "Oh." (0.54 s voiced, his own motors; the yield bar is 0.5 s)
  cancelled the reply to the request, and the reply he still owed treated the sound as nothing to answer. Now,
  when the sound that cut in is untrusted, the owed reply answers their words as that turn, so a save from it
  works, and the exchange is kept with their words.
- **The sister's became a plain fact.** "Treat her like a celebrity when you meet her" is now steered to the
  callout tool in both tool descriptions.
- **Lines about others counted as callbacks.** A heard line now counts for a callout only with the person's or
  pet's name and one of its words, or two of its words.
- In the paid probe, "stop the Kings royalty thing" deleted the bit twice; the delete action is now named
  `delete_forever`.

Evidence: 22 checks in `tests/test_callouts.py`, including a replay of the swallowed request through the
production Session. Paid probe `tools/check_callouts.py --live` (fictional input, real reply model): 18 of 18
after the repairs. Earlier runs the same day gave 15 of 17 and 15 of 18 and drove the near-spelling question and
the rename. Once, setting up T'Joy's, Rex still said "faith is strictly off the joke list" aloud. 1646 blocked-I/O
checks pass (5 skipped). **Not yet run on the robot.**

## October 25 run: frozen servos and the first impression's stall — October 26

Session `c5ad0deb`: five minutes in every servo froze until shutdown and the park was refused.
Not the board (it answered at once, no error flags, still holding the run's last pulses); loading
the impression voice held the interpreter 0.43 s, a servo send reported a timeout it had not
had, and that locked every servo out. A send timeout now asks the board, and if it answers Rex
holds the moving joints and carries on ([servo integration](SERVO_INTEGRATION.md)). The voice's
text tokenizer, the 0.4 s hold, is built at start before the microphone opens; the first
impression's load now holds at most 29 ms ([impressions](IMPERSONATION.md)). Owner: keeping the
voice loaded is fine, so it no longer unloads after ten idle minutes. Synthetic servo checks;
real-model timing on this Mac; not yet run on the robot. A sentry check had failed since 1:33 AM
October 26: its plans start at a fixed test time (12:33 AM that day) but the guard read the real
clock, so an hour's guard was already over. The guard now reads the test time; the sentry code
was right. 1640 blocked-I/O checks pass.

## October 25 run: facts refused, and the refusals spoken

Session `a0afcf85` (16 minutes, real hardware, the owner alone). Owner: "He often refuses to save memories
and tells me so... Rex should be remembering story's and facts he's told about people and never talk about
failing to save it." Two things he said about himself were refused while Rex's motors masked his voice and
became "I couldn't save that detail"; both tellings of how Toby came home were never saved; "My sister's name
is Jennifer" greeted the absent sister. Root cause: a faint one-frame "face" at the edge of the view counted
as ten minutes of company, so his voice was never carried through motion noise that evening. Repairs
([conversation memory](CONVERSATION_MEMORY.md#october-25-facts-are-kept-and-a-failed-save-is-never-talked-about)):
one-frame faces are not company; a fact said while the voice is unconfirmed is kept as a candidate fact about
the person he is talking with and used with them; a refused save is never mentioned; stories and a pet's
history are saved; someone named in a story is a relationship fact, not an introduction. A paid probe on
fictional input saved 13 of 15 expected lines (7 of 15 with the old persona) and never mentioned a refused
save. Synthetic voices and faces for the state rules; **not yet run on the robot**. 1573 blocked-I/O checks
pass (5 skipped).

Stops missed during the drive to the door ("an ongoing problem"): the board turns everything down
under motor noise, and a faint "stop" is heard as "Oh." or "Ah.". While the wheels run a quieter sound
now counts (.3), an unconfident lone "Whoa" no longer halts, and the owner's `stop.onnx` listens in the
sound itself. On saved September robot audio stops heard rose only from 28 to 29 of 60 and false halts
fell from 3 to 1; whether the board suppresses the voice needs a live recorded test
([drive base](DRIVE_BASE_INTEGRATION.md#october-25-stops-still-missed-while-rolling)); 1584 blocked-I/O
checks pass (5 skipped), 11 new in `tests/test_keywords.py`. Not repaired: three
of Rex's own beats changed the subject to houseplants, pizza and mugs right after a painful story ("Why
did you just talk about mugs?"). A name-only "Jennifer" record from the mistaken introduction remains in
the database for the owner to remove.

## Celebrity callouts and body jokes — October 25

Owner request: V2's celebrity callouts (Jeff Benziger of History Hunters fame, T'Joy the world's greatest
hair stylist, PJ the major Kings fan, JT the volleyball celebrity) "made people in the room feel special",
but V2 picked from fixed lines keyed to name spellings. Now they are added by voice through one tool,
`callout` (`callouts.py`), and the reply model writes the words each time.

- **Adding one.** Anyone can ask, about themself, someone else or a saved pet ("PJ is a huge Kings fan,
  treat him like Kings royalty whenever he shows up"). It is filed on the person's record by id, so any of
  their names works; someone not met yet gets a name-only record, and their first introduction is the
  entrance. It keeps what they are famous for, up to six angles and what is off limits, and who asked. It
  is Rex's material, never a fact about them (V2 had stored "JT, major volleyball celebrity" as JT's
  interest).
- **Changing and ending one.** "Also work in the cowbells" adds an angle; "no more cowbell jokes" makes it
  off limits and drops the angle. Asked to stop, he switches it off and keeps it ("bring it back" turns it on
  again); asked never to call them that again, he deletes it. A groan is the bit working, not a stop.
  Forgetting a person removes callouts about them and the ones they added; forgetting a pet removes its own.
- **Using one.** The reply context lists the callouts of people in view, speaking or talked about in the
  last ten minutes, and of pets named lately or walking in. An arriving person (by face) or a pet walking in
  gets an entrance in place of the usual hello, at most every three hours; a callback is offered at most every
  fifteen minutes, counted from any heard callout line or change. Heard lines are matched to callouts by their
  distinctive words (Rex's own output only) and the last three are shown so the wording changes. The writer's
  room gets callouts that are due a callback. None during sentry mode. A callout's angles may go past his usual
  joke limits; its off limits always hold.
- **Bodies are fair game** (owner, same day: "I don't know why bodies are off limits"). The persona, the joke
  writer, the goal planner and impressions no longer forbid jokes about people's bodies; health, intelligence,
  identity, religion, politics, money and family keep their existing limits.

Evidence: 16 checks in `tests/test_callouts.py` (made-up people, temporary stores, fake clocks, the production
Session for an arrival). Paid probe `tools/check_callouts.py --live` (fictional input, real reply model, an unknown
voice, synthetic speech): the first run proposed the right action on 14 of 14 turns, but "also work in the cowbells"
and "PJ says never call him that again" were refused because PJ was out of view; after showing callouts of people
talked about lately, "bring the Kings bit back" was refused because a stopped callout was not listed; with stopped
ones listed, the third run applied 14 of 14 (the speaker's own callout cannot be filed for a voice Rex does not
know, as expected). PJ's arrival and Jeff's introduction were heard as entrances. About 50 paid requests over the
three runs; cost not measured. The "never recite off limits" wording was added after the last run and is untested.
1635 blocked-I/O checks pass (5 skipped). **Not yet run on the robot**; whether the entrances are funny is for the
owner's ear.

## Speaking modes — October 25

Owner requests: port V2's pride mode ("queeny mode") and its African American Vernacular English mode
("homie mode"), each in its own ElevenLabs voice; then eleven accents (British, French, Italian, German,
Spanish, Russian, Scandinavian, Japanese, Chinese, Nigerian, Indian) and a pirate, each in its own voice,
in English and culturally fitting, and now and then a single line in one when the talk suggests it;
then Arabic, Filipino, Vietnamese, Brazilian Portuguese and Dutch accents and a DJ; then Irish and Scottish.

- Asked about his own sexuality ("are you gay?", "do you like men?"), Rex says a proud yes and goes full
  camp ("sis", "yasss", tea and drama) for ten minutes. Greeted "what's up my homie", he answers in AAVE
  for ten minutes, spoken for real, never as a mocking impression.
- Asked for an accent ("do a British accent", "talk like you're from Lagos"), he speaks English as
  someone from there does (idiom, rhythm, a native word or two; never a caricature, broken English or a
  joke at the people's expense) for ten minutes. "Talk like a pirate" is a mode of its own (arr, matey),
  and so is "talk like a DJ" (hype patter), which only ever answers a request: he never chooses a DJ
  line himself, since the owner wants no DJ or music talk unprompted, and he still cannot play music.
- One mode at a time (owner, the same evening): asked to be someone else, he switches to it and the
  mode before ends, pride and AAVE included, and the switching line already drops the old mode's
  words; asked to talk some way he has no mode for ("like a cowboy"), he switches the mode off and
  does it in his own voice.
- Asking or greeting again starts the ten minutes over; "stand down pride mode", "talk normal again" or
  "drop the accent" ends one. Sentry mode clears them all and refuses them while it guards.
- One line: asked ("say that like a German") he says just that line in the accent's voice, in English
  ("Ja, the bus is late again. Naturally.", never translated), and is himself on the next turn. On his own,
  when the talk brings up a place or people (a Paris trip, sushi, a German car), he may say one reply or
  one lull line in that place's accent: never while a mode is on, never two within five minutes, never in
  a serious moment (the last two are the model's judgment; the five minutes are code).
- How: the reply model calls `voice_mode` (on, off or line; V2 used a regex), and its line is spoken
  once the switch succeeds, in one model call. While a mode is on its directive rides last on every
  reply request, his own beats included. Each mode's ElevenLabs voice is in `VOICES` in
  `src/r3x/voice_modes.py` (the owner's choice: in the repository, not in local secrets).
- Pride also brings V2's body: a rainbow mouth and chest (the boards' `PRIDE:1`, renewed every 3 s), a
  one-shot flourish as it comes on (head fully down, visor wide open, hero hand at the end of its
  travel, held a second, then back), hero elbow and hand swinging about twice as wide and often while
  he talks, and the throttle wrist curled ([V2 extraction](../V2_REFERENCE.md#pride-mode-and-aave-mode--october-25-2026)).

Evidence:
- 24 synthetic checks in `tests/test_voice_modes.py` (1612 blocked-I/O checks pass, 5 skipped): state, request, voice choice, one-line lines on
  replies and lulls, the five-minute limit, the flourish through the output owner on a pulse port,
  talking lanes and clearance, the light lease.
- One short line was synthesized in each of the twenty-two voices; all work with `eleven_v4_turbo`.
- The first Russian and Italian voices (remixes designed in ElevenLabs) sounded British on Rex's
  `eleven_v4_turbo`, though the log showed both modes switched on and their voices used. The owner
  replaced the two voices; the new ones still sounded British on v4 and right on Eleven v3 in
  ElevenLabs' web interface, so those two modes moved to `eleven_v3`. The owner then chose by ear
  (`MODELS` in `voice_modes.py`): Italian, Russian, Japanese, Chinese, Nigerian, Arabic, Filipino,
  Vietnamese, Brazilian, Scottish and the pirate on v3 (first audio median 0.76 s, at most 0.94 s, over
  all 22 voices), the rest on v4 Turbo with Rex's own voice (0.20 s). Rex's own voice (now `REX_VOICE` in the repository, no longer in local secrets) stays on
  v4 Turbo.
- `tools/check_voice_modes.py --live` (paid, fictional input, seven full runs and five short ones).
  Wording repairs on the way:
  - The first wording made him repeat its example lines ("Yasss, sis! Gay and fabulous, obviously."
    three times).
  - "My homie Marcus is coming over" and "I was out with my homeboy all day" switched AAVE on.
  - With British on, he asked for a needless British line.
  - After a one-line Russian request he did Russian again on the next turn unasked, and asked lines
    came out translated ("Der Zug ist verspätet", "J'adore cette chanson"). Afterwards 6 of 6
    follow-ups were his own voice and 4 of 4 lines English with a native touch.
  - Unaddressed statements ("We're flying to Paris next week") got no reply at all, an existing
    behaviour this does not change; the probe now addresses Rex. Two statements addressed to
    him ("Rex, we're flying to Paris next week") were still left unanswered as needing no reply.
  - Switching from pride, the switching line kept camp words ("Oh, absolutely, sis... darling" in the
    British voice; "Arrr, sis... Yasss, queen" as a pirate). With the rule in the mode's own
    directive, 3 of 4 switches were clean and the fourth only joked about the old mode.
- Last full run: 36 of 36 turns right. Pride then British left only British on, AAVE then Paris only
  French, German then pirate only the pirate, and "talk like a cowboy" switched the pirate off with
  cowboy talk in his own voice; nothing for "is my uncle gay" or a homeboy in passing. Lines were
  fresh, and his grandmother's death got a kind answer in his own voice. He chose an accent line
  himself once in the 33-turn run before (French about Paris and Rome) and not at all in this one.
- The added modes: 12 of 12 turns right (Dutch on and in register, an Arabic line asked for and then
  his own voice, the DJ on, in patter and off, Filipino to Vietnamese to Brazilian with only the newest
  on, nothing for "my cousin is a DJ in Las Vegas").

**Run on the robot and working as intended (owner, November 16).** The dashboard does not mirror the
rainbow. How often he chooses an accent line in real conversation, and on his own goal beats, is unmeasured.

## Out of credit — October 25

Owner: "Can the rex program tell me when credits have run out. With a pre-written TTS." The OpenAI account
ran dry that evening and every reply failed in silence (`credit_balance_exhausted` inside the response
stream). Now that error, or a refused request with `insufficient_quota` (an HTTP 429 Rex used to retry
forever), ends the turn as out of credit, and so does ElevenLabs' `quota_exceeded`. When it happens on
a turn where someone spoke to him, he plays a saved line in his own voice saying which account to top
up: made once and kept with the startup lines (made in his own voice whatever speaking mode is on, a
fix for those lines too), so it needs no paid call and still plays when the voice service is the one
out. At most every ten minutes per service; his own turns never announce it. Both lines were saved to
the robot's line cache the same evening. Evidence: 6 synthetic checks in `tests/test_credit_notice.py`
(fake responses shaped like the October 25 trace); not yet heard on the robot during a real outage.

## "Hey Rex" over his voice — October 25

Owner: "Hey DJ Rex" or "Hey Rex" should interrupt his speech so he can talk over him. V2's two wake-word
models run beside `stop.onnx` on every frame; while Rex speaks and the wheels are still, either one cuts his
line within one playback callback, holds his own beats 10 s and leaves goals, questions and the wheels
alone; what follows is heard as the person's words, not echo. While driving it waits (only stop or a
warning halts a drive). Real models on saved audio: "Hey Rex" .89-1.00 on all seven saved calls, never on
his own voice; "Hey DJ Rex" was never recorded. 1587 blocked-I/O checks pass (5 skipped). **Not yet run on
the robot** ([drive base](DRIVE_BASE_INTEGRATION.md#october-25-hey-rex-over-his-voice)).

## October 24 run: the introduced guest still went unlearned

Session `1bfce8af` (11 minutes, real hardware; the owner, Jeremy, later Joy and the dog) was the first
live run of the October 20 repair. "This is Jeremy Thomas" opened the window for his face and voice, and
nothing was saved. Repairs ([introduction recovery](INTRODUCTION_RECOVERY.md#october-24-the-first-live-run)):
- **His voice sounded too much like the owner's saved voice.** Jeremy's voice formed its own track (17
  clips, 49 voiced seconds); his clips scored .16–.46 against the owner's profile (also on October 20) and
  the first clean one .37, and the link refused anything at .30 or more. The ceiling is now .45 on at least
  two pooled clips (`NEWCOMER_MIN_CLIPS`): the owner's clips score .62–.76 against the rest of his voice and
  were named at .52–.68 live. His off moments come lower (a tired line made its own track at .30 on October
  19, taken for him by presence), so a voice presence or the carry took for someone is never the guest's.
- **A blurry glimpse became the face reference.** No face was pointed at, so the first unknown face after
  the introduction, from any view, set the reference: often the owner's face in a blurry frame on a fresh
  camera track, or Jeremy turned aside. Four minutes of clear views of Jeremy (up to five a turn) never
  matched it, silently. Only clear views count now and only a face the introduction pointed at is a
  reference; otherwise the first clear views start the pool, and a lone earlier view that nothing since
  matches gives way.
- **Nothing said why.** `newcomer_voice_waiting` and `newcomer_face_waiting` log once why a voice or face
  waits (close to a saved voice, taken for someone, one clip so far, two unknown voices; unlike the
  introduced face, more than one unknown face, an earlier view replaced).

Still open: until a guest's voice is saved, presence inference and the carry treat a voice .30 or more like
the owner's as his (Jeremy reached .46), relying on their face and company guards. Synthetic voices and
faces, thresholds from the run's logged real-model scores; **not yet run on the robot**. 1561
blocked-I/O checks pass (5 skipped).

## Curious about people and pets — October 24

Owner, after a review of the ten runs from October 22 to 24: "Rex appears to have no curiosity. Most things are
statements or jokes about what he sees... He almost never asks me personal questions... I've never heard Rex
'tell me about when you first got your pet Max'. True friends ask to know more, then remember it and use that
info for future conversations." And, ruling on which questions: "when an LLM writes a response it often includes
a follow up question. Those were what were annoying. I'm talking about proactive curiosity about people and
pets." In those runs 4 of 143 lines asked about the owner's life, all four dog arrivals got "is he behaving?",
nothing new about the owner was saved, the furniture or decor came up in 25 lines, 23 lines turned his day into
an office ("chief compliance officer", "logistics department") and 16 reached for the piloting record. The
causes were in the instructions: "no interview question" on every reply, at most one question per plan, and
plans written "without interrogating him". Owner defaults: work, partner, family, childhood, friends, pets, trips
and hobbies are fine to ask about; health, money and politics only when they bring them up; guests get the same
curiosity, lighter at first.
- **What he does not know yet** (`curiosity.py`). With a known person to talk with privately, replies and the
  planner get up to eight topics: ten about the person (their work, where they grew up, how they met their
  partner...), the story behind each saved interest, and six about each saved pet (how Max came home, his worst
  crime...), never-asked ones first, the pets first when one is in view. The model judges whether saved facts or
  pet notes already answer one.
- **Asked on his own turns.** The persona, the per-reply reminder (now `VOICE_REMINDER`) and the beat note put
  his questions on his own initiative: a lull, being handed the floor, a pet walking in, something in front of
  him with a story. A reply to what someone said ends without a tacked-on follow-up. Plans hold two or three
  question beats, each followed by a beat that reacts to the answer without another question.
- **Spent, then open.** A line that asks a topic names it (`asked_about` on the reply tools, `curious_about` on a
  plan beat); only a question actually heard is recorded (`curiosity_asked`: a topic and the person or pet, no
  words), and it is not offered again for three days. For three minutes the reply sees `your_question`: react and
  save the answer (a fact about them, or a note on the pet). Forgetting a person cascades; forgetting a pet
  deletes its rows. A topic that was not offered is traced (`curiosity_topic_not_offered`) and not recorded.
- **A pet walking in** gets a warm hello by name, then his question about it as the next beat
  (`PET_QUESTION_BEAT`): the hello comes from a photo look whose follow-up has no tools to name a topic.
- **People first, then closer.** With anyone here, plain furniture, decor and the room are never a goal's
  subject; an investigate goal with people present asks them the thing's story first. A person farther than
  2.5 m (`FAR_PERSON_M`, from the face's rough range) is marked far for the planner, whose goal then rolls over to
  them first and stops about 1.2 m (4 ft) away.
- **Spent joke shapes.** The office joke is spent once his own lines use it, the piloting record after one a
  visit (`jokes.spent_shapes`, his own heard lines only); replies, the planner and the joke writer see them.

- **No question twice.** A planned question whose topic is already spent is let go before any model call
  (`curiosity_already_asked`); while an answer is open, the per-reply reminder adds "save what they told you and
  react without a new question".

Checks: 12 new blocked-I/O checks in `tests/test_curiosity.py` (offered topics per person and pet, a heard
question spent and open for its answer, a topic not offered, forgetting a person and a pet, a planned question
beat and the far person, a spent question let go, a pet walking in, the joke shapes); the full suite passes.
Paid probe `tools/check_curiosity.py --live` (fictional Sam, known by voice, into astronomy, with a saved dog
Pepper; four lines of ordinary chat, then about four minutes in view while Sam answers whatever Rex asks from a
fixed pool; real reply model and planner; `before` is the persona, planner and reminder of commit 5d2b918 with no
topics offered), two runs per arm:

| | before | after | after, re-run with the last two repairs |
|---|---|---|---|
| replies ending in a question | 3 of 16 | 3 of 17 | 3 of 23 (one rhetorical) |
| his own lines asking about Sam or Pepper | 4 | 7 | 14 |
| topics asked and recorded | none | work; work, where he grew up | work, Pepper's name, where he grew up, as a kid, Pepper's worst crime; work, where he grew up, as a kid |
| facts saved from answers | 0, 0 | 1 (+2 Pepper notes), 0 | 9 (+1 Pepper note), 3 |
| office / piloting / furniture lines | 1 / 1 / 1 | 0 / 1 / 0 | 1 / 0 / 0 |

In the first after-run "where did you grow up?" got "Do you miss the rain, or mostly the forests?" and nothing
saved, and in the re-run a planned "what do you do for work?" came after Sam had answered; both repairs above
came from those. Still seen: replies to an answer sometimes add a question ("What font do you always end up
defending?"); a repeated answer is saved twice; "Pepper chased a squirrel" was once saved as a fact about Sam;
the "what if" questions after 45 quiet seconds take many of his own lines. 139 reply-model and 19 planner calls in
all (`local/validation/curiosity-f17d4802`, `curiosity-5b2e9e41`); dollars are not recorded.
**Not yet run on the robot**: whether the questions come at good moments, whether answers are saved in a live room,
the far-person drive, and the pet question after a real arrival.

## A slower, eased wiggle — October 24

Live run `aedd9ce6` (real hardware): talking while rolling worked. In the 0.4 m roll the
line played over about 1.8 s of the 2.3 s the wheels turned, and on the approach about 3.4 s;
the visor alone talked. The owner then found the side-to-side `wiggle`, done right before
shutdown, too rapid and creaky. It was three reversals in about 1.5 s on the steepest head ramp of
any expression. Each swing now eases in and out on one smooth curve, like idle head moves:
3.1 s in all, a fifth of the acceleration and under half the peak speed. At the owner's request
the `perplexed` double head-cock eases the same way (3.9 s, holds kept)
([servos](SERVO_INTEGRATION.md)). Synthetic pulses only; **not yet seen on the robot**.

## He talks while he rolls — October 24

Owner: "He either talks, or rolls, but never both at the same time." In 309 saved drives (56
robot sessions) not one second of his speech overlapped the wheels. A drive ran inside the one
speech queue, shared the motion lock with talking motion, and its whir used the one speech sink.
Repairs (owner's choices: speak as he sets off, visor and mouth lights only, head and arms still,
whir quiet while he talks, short lines only, stop still heard over his voice), synthetic checks
only, **not yet run on the robot**:
- The drive runs beside speech: the arms tuck and the wheels start while his opening line plays.
  More than 14 words still to say are said first, and the wheels wait (`output.ROLLING_WORDS`).
- A new `drive_base` line, `say_while`, starts once the wheels do (the opening line was still
  playing at plan acceptance in 238 of 336 drives, but for a median 0.9 s against a 2.8 s arm
  tuck, so it rarely reached the rolling). A longer one is said before he moves.
- Beside a drive only the visor talks (`ServoOwner.talk_visor`); mouth lights follow playback.
- The whir pauses for each line and comes back while the wheels still run.
- While the wheels run, sound captured over his own voice is checked for a stop or collision
  warning with his own line's words set aside (`stop_heard_over`); the conversation still ignores it.
Details and evidence: [drive base](DRIVE_BASE_INTEGRATION.md#talking-while-rolling--october-24-2026).
1544 blocked-I/O checks pass (5 skipped), 21 new in `tests/test_talk_while_rolling.py`. Open: a live
test of "stop" said over his voice while he rolls, how the visor-only talk looks, and how often the
model writes a rolling line (no hosted probe was run).

## A quiet room is not other people talking — October 24

Live run `b5ef657c` (owner alone, 7 minutes): after a good start (a drive toward him, five lines),
Rex sat silent and still for about two minutes, then two more, until the owner spoke. One reply
("He's at the truth.", misheard) was taken as said to someone else, and that choice held all his
own initiative for a fixed **two minutes**: no beats, no drives, no "what if". When the hold ran
out the "what if" came, was let go as "talking to each other" in an empty room, and started another
two minutes; the planned head tilt after it was dropped as its follow-up. Repairs:
- **The floor goes back after 20 s of quiet.** Talk he leaves to others (to someone else, a pet, a
  device) or an unfinished thought holds his own beats until nobody has spoken for 20 seconds,
  counted from the last words heard (`proactive.HUMAN_FLOOR_SECONDS`, which also replaces the 20 s
  pet-aside hold). Words heard while the floor note is held keep it with the people talking. On his
  own beat long after anyone spoke, letting it go holds nothing. "Stop" and quiet requests are unchanged.
- **One more ask in a quiet room.** If his own beat is let go as people talking to each other when
  nobody has said a word for 20 s, or a "what if" is let go with no reason, the same generation is
  asked once more (`quiet_room_silence_retry`), stating how long the room has been quiet; a second
  silence stands. A beat at a lull soon after people's words may still stay out without a retry.
- **An inserted beat has no follow-ups.** A "what if" or visor beat that is let go no longer drops
  the plan's next step that followed the beat before it.

Checks: 6 new in `tests/test_october24_repairs.py`; 3 old checks that asserted the two-minute hold
now assert the 20 s rule; 1,523 blocked-I/O checks pass (5 skipped). Paid probe
`tools/check_hypotheticals.py --scenario misheard` (fictional Sam, the misheard line's silence
replayed, then three quiet minutes; fixed spoken plan, 15 s ticks), 3 runs, 27 Luna calls, about
$0.03: Rex spoke again 35 s after the misheard line every time (one tick after the 20 s hold;
live: four minutes), asked one "what if" in each run on the first try, all ending at the question
mark ("What if every telescope could see through clouds, but only to show you what the sky looked
like a thousand years ago?"), and said 4 lines in the three minutes. In 1 of 3 runs the beat after
the misheard line was first let go as talk between others, as live; the quiet-room retry spoke.
Later beats joked about being ignored, twice in one run (the ruling allows one jab). The probe has
no body, so every beat is spoken. **Not yet run on the robot**: whether a quiet stretch now brings
the "what if" and the rest of the plan's moves.

## "Do you ever think..." after a long quiet — October 23

Owner request (the September 18 roadmap item): when the room has gone quiet, Rex sparks it with a short
"what if", like "what would happen if everyone won the lottery on the same day?". Owner rulings: 45 seconds
with nobody talking, Rex included, and one question per quiet stretch (the next only after someone speaks).
- **When.** The idle tick inserts one beat ahead of his current goal's next, marked `wonder`, once 45 s have
  passed with no human speech and no heard line of his, and only with someone in view. His silent moves and
  glances do not count as talking. Quiet mode, the human floor and queued speech still stop it first.
- **What.** The beat's single generation writes it (`hypotheticals.INSTRUCTION`): one light hypothetical,
  sometimes a twist on an interest of theirs, ending at the question mark with no answer of his own. It may
  be let go when they are busy, upset or talking to each other. It is exempt from the rule against asking a
  new question over his own unanswered one; it is not offered a cloned voice.
- **Remembered.** Only a question actually heard is saved (`hypotheticals_asked`; a private one with its
  person, removed when they are forgotten) and offered as spent next time. A reply within 3 minutes sees
  `your_hypothetical` and may play along. Make-believe is never a fact.

Checks: 6 new blocked-I/O checks in `tests/test_hypotheticals.py`; 1,517 pass (5 skipped). With the trigger
disabled 4 fail; without the question-rule exemption 3 fail. Paid probe `tools/check_hypotheticals.py`
(fictional Sam sits quietly in view after a short chat, answers, then sits quietly again), about $0.20:
- With the real planner (2 runs) Rex's own beats kept talking every 15-30 s into the silence, so the first
  stretch never reached 45 s. One question came in each second stretch, and one ran a punchline after its
  question; the instruction now says to stop at the question mark. That probe has no body, so every planned
  beat is spoken; on the robot many are silent moves.
- With a fixed plan that leaves the room quiet (3 runs), 4 questions, all ending at the question mark, at
  most one per stretch: "What if household appliances held elections—would the kettle win on turnout, or the
  vacuum on sheer intimidation?", "What if every door in the house opened onto a different planet—where would
  you sneak off first?". One later beat still remarked that he had not been answered.
**Not yet run on the robot**: how often a real visit goes 45 s quiet, and whether the questions are welcome.

## Impressions of his own — October 23

Owner: "If I mentioned I was going to a particular president's library, he would riff about it in
that president's voice", in V2, and he wants it "with other people's voices too, and my own". In
132 V3 runs there had been five requested impressions and no cameo at all.
- **On his own beats.** The goal planner can plan an `impression` beat (a voice and the thing it
  butts in about), and an ordinary spoken beat may become one when the talk since it was planned
  handed him a voice. The voice is rendered before he says a word, then his setup line, the voice
  and his reaction play straight through; a failed render says nothing. Not while nobody is
  answering his lines.
- **Any voice he has.** Famous voices, people he knows, and the person here in their own voice.
  People's voices only on a private beat (someone he knows is here); a known person's voice never
  reaches a stranger.
- **Cameos in replies** may use the same voices, now wait with the thinking chirps after his line
  (live takes rendered in 13-31 s), and the reply reminder names a voice just brought up as a chance
  for one. The same-voice hour, never checked on replies before, is enforced.
- **One budget** for cameos and beats: ten minutes apart, the same voice once an hour, four per run.

Checks: 16 new blocked-I/O checks in `tests/test_impression_beats.py` (fake cloner); 1,511 pass (5
skipped); four of them fail with the render-first path removed. Paid probe
`tools/check_impression_beats.py` (real reply model and planner, fictional Sam known by voice, fake
cloner and clock), four rounds while tuning the wording: the Reagan library brought a Reagan bit in 3
of the last 6 library runs (one reply cameo, two on his own beats), e.g. "Well, Sam, enjoy Air Force
One. I always believed a president should travel comfortably, and preferably with a pilot who knows
where he's going." Sam's own voice was used once (round 1, a generic bit about his entrance) and
planned once more but held because nobody was answering. One reply said "a Reagan cameo is still
available if you want one"; the reminder now forbids that, and the next two runs had no such line.
About $0.70 of hosted calls in all, estimated from returned usage. Also seen, not changed: replies to
"next month I'm driving to the Reagan library" twice narrated a failed save ("I couldn't pin down
next month"). **Not yet run on the robot**: live render time on a beat, how often the planner picks
one with real people, and whether the chirps before a cameo feel right.

## Looking for things, and the run's other problems — October 23 run 1e626e07

Owner: "Rex struggles to turn his head to look for things when instructed." Asked six times in
2¼ minutes to look left and find the duckling droid on the table, he found it on the sixth.
- **One way to look.** Two of the three look tools could only photograph where the head already
  pointed; the one that moved it looked only when its question was filled in. Every look now
  takes a direction: `inspect_view` and `inspect_visual_memory` gain left, right, up, down and
  `last_look` (where a person last had him look). On the robot the head turns there first and the
  picture is taken after it arrives; already looking that way, it does not swing further.
  `set_robot_pose` on a person's turn always ends a `look_*` step in a picture, taken right after
  the look and before any look back ("look left first and then find him" was look_left,
  look_at_people with no picture between).
- **A requested look holds.** Owner ruling: until he has answered from it and about 20 s after,
  even when they speak; the voice reflex ("You're not finding it" swung the head back) and the
  idle gaze wait, and his own goal beats cannot move it. "Look at me" or a drive ends it. Owner
  ruling: such looks are brisk (neck speed 40, was 20; the swing took about 3 s).
- **He knows where his head points and why.** Held left at Bret's request he had been told
  "looking at the person he is with, since a couple of minutes ago". The reason now comes from the
  servo owner: the request it still points for, or the voice it turned to, with `earlier_look`
  when the head has left a requested look.
- **A look about a thing is not a dog check.** "He's white" (the droid) got both dogs' crops and
  photos and "that's Toby". `inspect_visual_memory` has `subject` animal or thing; a thing look
  gets no pet crops or pet photos.
- **Split sentences are one.** "Look to your left and notice there is a." then "Duckling droid on
  the counter." is answered as one utterance when the first piece was yielded unanswered and the
  second starts within 5 s (the separate source turns stay in the trace and store). November 22
  (93d1accd): recordings that touch round apart by a fraction of a microsecond, so in about a quarter
  of back-to-back pairs the second seemed to start before the first ended and neither this join nor
  the owed reply after a noise happened ("Well." / "You do live with me." / a motor "Yeah." got
  silence). A piece starting up to 10 ms before the last one ended now counts as following it.
- **Neck calibration.** In four runs a seated face moved across the picture 0.48–0.65 (pooled
  0.57) as far as a neck change should move it with the IMU-checked 90° lens: the neck turns about
  0.57 of what V2's never-measured figure assumed (whole travel about 51°, "look left" about 19°).
  The reflex aimed at Bret's face about 25° short and crept toward him. `NECK_PULSES_PER_DEG` is
  corrected and every degree-to-pulse conversion clamps to the neck's travel; idle and talking
  motion keep their tuned sizes. Drive re-finding looks go 25° (was a believed 40°), and a missed
  head look at something far to the side turns the body for one more look.
- **The lost reply.** One blurry, low-confidence frame (detector .51) counted as a newcomer and
  dropped the reply to "There's also a marionette puppet next to him"; the owed answer then went
  to his own telescope beat. A newcomer must be seen 1 s at .6 or better; a reply dropped for a
  newcomer is answered at the next lull before any goal beat.
- **The eyes.** They went dark for several seconds with no command sent and no USB reset in the
  Mac's log, until his next line set them. Between lines the eye colour is now resent every 3 s
  (not over a requested blink). He invented "my head reflex swung back toward your voice": he is
  told he cannot see his own lights and to say he does not know.
- **Pet facts.** "He's very feisty, and he likes to bark a lot" about Max was refused as a fact
  about a person. A third-party fact naming a saved pet said in the last 10 minutes is added to
  that pet's notes (not when the words name another pet).
- **Content.** Saved-fact topics open as his own memory with a way in ("Voyager, huh?" got "Why do
  you bring that up randomly?"); an opinion he just gave is defended, not reversed in the same
  reply; words he has said in two or more recent lines (`mentioned_lately`, his own output only)
  are spent for the planner; look answers stop listing the telescope.
- **Cost.** Reply requests averaged 49k input tokens and 19 of 45 cached nothing. Continuations
  now send the same static tools (tool choice none), and every reply request carries one
  `prompt_cache_key`; one paid request confirmed the key is accepted. The cache-hit change on
  the robot is not yet measured.
- Speed was within the 4 s ruling: median 3.4 s to the first word, 5 of 23 over 4 s (max 4.8 s).

Checks: the 1,492 blocked-I/O checks pass (18 new, mostly in `test_october23_looking.py` and
`test_october23_repairs.py`; drive, gaze and reflex expectations moved to the measured neck).
Paid probe `tools/check_action_requests.py` (real reply model, stand-in head): the five duckling
cases 19 of 20 over four rounds (the miss looked left with the pose tool and a picture, now
counted), all 27 cases 27 of 27. A first wording of the looking note dropped "You can talk again,
but you can raise your visor too" to 1 of 8 (old code 7 of 8); with the lighter note and
resume-first wording it is 8 of 8. Paid humor probe (`tools/check_humor.py --before HEAD`, one run of
seven scenarios plus three more of pushback): no clear change (mean funniness 2.12 against 2.04;
in the pushback scenario 3 retreats against 1 over four runs each, with equal funniness). **Not yet
run on the robot**, the neck figure included; it is fitted from logged faces, not measured by eye.

**Live, run 8e11d468 (same evening):** owner: "he looked correctly". "I would like you to look to your
left. And locate the desk." was one look left with a picture ("The desk is just left of the couch,
beneath the monitor"); "What do you see on the table to the left?" after his head had turned away looked
again with `last_look`. The voice reflex landed on the owner's face and later turns were already facing
(no creeping). A split sentence was joined. Toby and Max were mixed up again (more close photos of
each will help). Adding a photo or a detail to Max was refused twice because the words did not repeat
his name. Owner ruling: a pet he just named takes the photo or detail without the name again, unless the
words name a different pet. A pet a person named in the last 10 minutes now counts for another photo of
it, a new note and a third-party fact, when the words name no other saved pet or object; a rename, a
removal or forgetting still needs the name. The teaching look is told which pet was just named, so it
no longer asks for it. The 1,495 blocked-I/O checks pass. Not yet run on the robot.

## Sentry mode ignored the person who armed him — October 22 run dc9f7480

Owner: "I activated sentry mode and triggered it, then tried to say it was me with my face in camera
and asked him to stand down. He refused, saying I was a rouse... I can't shut him down." Bret armed
him and stayed in the room. Whoever armed him is exempt as "leaving" until the room has been empty
for 30 s, and the room never emptied. So after the trip his recognized face (almost every frame for
two minutes) and four clear voice matches ("It's okay, Rex. It's me.") were ignored. "Shut down."
in his less clearly matched voice was ignored as an intruder's. Rex stopped only when his 5 minutes
ran out.
- The "leaving" exemption holds only until the alarm goes off. After a trip, anyone he knows by face
  or clear voice stands him down, the person who armed him included.
- An exact "shut down" works with a clear voice match of someone he knows, or with someone he knows
  in view (the person who armed him included), in any sentry phase.
Checks: three replays of the run fail on the code that ran and pass now; 40 sentry checks and the
full suite pass. Sentry mode has since run on the robot and works as intended (owner, November 16).

## Sentry mode's alarm talk spoke as ordinary Rex — October 22 run a45983c1

Owner: "It in practice works exactly as designed. The problem is when he's triggered. He started
commenting on the telescope in the room." The alarm lines were sent with ordinary Rex's whole request:
36 messages of earlier conversation, saved memories, room and photo memory, joke material, and a
picture of the whole room. A voice-only trip (a device saying "you don't have enough credits") got
"A telescope in the room and not a face in sight" and a jab at a closet. In the second test Bret was
recognized 0.6 s before the roast, but the guard checked faces only after speaking: "Oh, Brett—it's
you. Stand-down; I was about to accuse that telescope…" in alarm. The phone alert waited behind the
first line (22 s).
- Guard lines are written from a guard-duty brief and this intrusion's own exchange only, with the
  sentry facts as their whole context. The picture is cropped to the stranger (none when nobody is in
  view: he calls out to the hidden voice instead).
- A known face in view is checked before the cry and before every line: he stands down instead.
- The alert has its own 10 s timer.
Checks: 37 sentry checks (3 new) and the full suite pass. Paid probe: three voice-only alarm lines
with a telescope conversation in history, all on guard duty. Sentry mode has since run on the robot and works as intended (owner, November 16).

## Sentry mode — October 22

Owner request: "activate sentry mode", read by the reply model ("until 7pm", "for 1 hour", "with no
audio alerts", "silent with 60 second activation good for 9 hours") through the new `sentry_mode`
tool. Code checks the request and keeps the clock.
- **Countdown.** He states the settings and counts down in cached clips of his own voice. Saying
  "stop" or "cancel" during the count calls it off.
- **On guard.** Red lights, every arm held at rest, the head level, the neck sweeping five stops,
  the wheels and the back-off reflex refused. No idle motion, goals, planner, joke writer or paid
  news searches, and no hosted call at all while nothing happens.
- **Tripping.** A face held about 3 s, unrecognized 3 s later, or a sentence of four or more trusted
  words, trips the alarm. Faces that never move during the countdown's survey are pictures.
- **The alarm.** A cached "Intruder alert!", the arm out, and about two minutes of roasting through
  the one conversation owner with a sharp picture and no tools, then silent watching.
- **Recording and alerts.** An arriving face starts a recording with 10 s of pre-roll, kept in
  `local/sentry/recordings/`. An ntfy phone alert with a photo follows 10 s after the trip, unless a
  known face stood him down first.
- **Standing down.** A recognized face, or a clear saved-voice match (`SpeakerTracker.match`, read
  only), stands him down. An intruder's words never do. When the time is up he shuts down.

Checks: 34 new blocked-I/O checks (synthetic camera rows, voices, clocks, ports, HTTP); the full
suite passes. ffmpeg joined synthetic frames and audio into a playable `video.mov` on this Mac.
Paid probe (`tools/check_sentry.py --live`, real reply model): 7 of 7 requests read correctly, and
the alarm and stand-down lines came out in words with no tool. **Run on the robot and working as intended
(owner, November 16).** Details and phone setup: [sentry mode](SENTRY_MODE.md).

## The visor fumbles were a missing tool — October 22 run e72ab522

Owner: "the visor stuff still sucks badly". Lowering, raising and "back to normal" failed again
(prose saying it was done, two light sparkles for "raise it", "the visor tool isn't available"). The
cause, across all three runs of the day: the servo owner is `moving` whenever any motion runs, above
all the listening cue as a person finishes speaking, and the pose tool was offered only while it was
`active`. Every visor request that arrived during the cue had no pose tool (15 of 20 in runs 1072c10a,
0421a222 and e72ab522); every one that arrived while the cue was refused worked. The same gate hid the
shut visor, so the "it's dark" beat was let go as `visor_open`. The earlier wording and quiet-tool
repairs treated symptoms; the paid probe missed it because its stand-in robot was always `active`.
Poses are now offered while the robot is awake (`active` or `moving`; a pose stops other motion first),
and the probe's stand-in is `moving`. Paid probe, visor cases: 7 of 7. **Not yet run on the robot.**

## Seventeen repairs from run 0421a222 — October 22

Owner review of the 2:37 PM run (18 min). Fast mode held (all 76 reply calls served Fast; 6 of 31
replies over 4 s, from 19 of 25) and plans written ahead were adopted at once. Fixed:
- **Visor.** Worded as blinding him, lowering took four asks (silence, a nod saying "Down it goes",
  words, then the move); the pose tool is neutral again and the dark is noticed once it is down:
  a one-line reminder rides each request while it is shut, and his next beat after it closes is
  about the dark (let go if it was raised first). `visor_normal` puts it back to its usual open
  position and lets it move again; his own raise uses it; `release_poses` says the visor goes back.
- **Looking.** "Look left and tell me what's on the desk" is one `set_robot_pose` with `look_after`;
  the silent glance is no longer offered on a person's turn when poses are, and a follow-up "do you
  see it?" looks again in that call (the voice reflex turns the head back to whoever speaks, kept
  for "I'm over here", September 28). Glances can look down.
- **Showing.** Being shown something is a look, not a save; he offers to remember it.
- **Repeated looks.** An own closer look within 2 minutes of the last look is let go, no call; the
  voice reminder forbids announcing a bit or subject switch.
- **Shutdown.** "Red shut down" and similar mishearings of his name are the exact shutdown.
- **Pacing.** The "if nobody answers in N s" wait counts from his last heard line, not a silent glance
  (35 and 36 s silences); the planner plans a look back only after a look away (seven empty ones);
  a moved-on beat that picks silence without a reason is asked once more.
- **Lights.** An effect he does not have is said, not substituted; the sparkle with words runs while
  he speaks (it added 2.5 s before); a beat opening like his last line counts as a repeat.
- **Speed.** Pose replies always lead with a short line; at startup, planning waits up to 20 s for the
  greeting of a face in view (one wasted planner call per startup).
- **Content.** Subjects of recent goals, this run's or the last, are spent for the planner (the
  telescope in 9 of 47 lines); `calendar` gains `born` (age and birthday give the year; the
  answer was right for the wrong reason); praise gets "Naturally.", not "You're welcome".
Blocked-I/O checks: the 1,028 tests in the affected files pass (not the full suite). Paid probe,
visor cases only, two rounds: 10 of 10 (lowering on the first ask, "back to normal" with
`visor_normal`) in short fresh conversations; the live miss came in a long one. **Not yet run on the
robot.**

## Reply model in Fast mode — October 22

Owner choice: Rex's reply model (GPT-6 Luna, reasoning effort low) runs in OpenAI Fast mode
(formerly priority processing), `reply_service_tier = "fast"`, at twice the Standard token price;
the planner and joke writer stay Standard. `model_usage` records the tier actually served (Fast
can fall back to Standard when traffic ramps). Run 1072c10a had 19 of 25 replies over 4 s.
Paid probe `tools/check_reply_latency.py` (production-sized synthetic request, 34k input tokens,
10 alternating rounds per arm, all 20 Fast requests served Fast), median time to the first
speakable phrase:

| route | Standard | Fast |
|---|---|---|
| reply tool (most live replies) | 2.18 s (p90 2.30) | 1.42 s (p90 1.49) |
| prose | 3.43 s (p90 3.97, max 5.55) | 2.26 s (p90 2.44, max 2.85) |

Logged Luna spend was about $0.61 per running hour at Standard (1,682 calls, 11.5 h, $4.71 in the
last 30 days); Fast doubles it, about $4.70 more a month at that use. Live requests carry about
50k input tokens, so the live gain may differ; **not yet measured on the robot**. Cache writes were
54% of Luna spend (about 40% of calls miss the prompt cache), a separate saving not yet pursued.

## Speaking less, long pauses, light and visor fumbles — October 22 run 1072c10a

Owner: since the stale-goal change he speaks less, the pauses between his own lines are too long,
"sparkle your chest" got "I can't", and the visor would lower but not rise. Run 1072c10a (14 min):
15 spoken beats, 6 said; silences of 39 s and 52 s; 19 of 25 replies over 4 s to first audio.
- **Moved-on beats speak.** Told "if no natural bridge exists, remain_silent", the performer let 7
  of 11 moved-on beats go. A moved-on spoken beat now says one short thing that follows the
  current talk, bridging to the goal where natural; silence only for a real reason. Letting a
  beat go resets the two-turn count (it never reset, so every later beat was stale too), and the
  count starts when the plan is ready, not when planning began (the telescope plan was stale
  before its first beat). This revises the stale-goal rule below.
- **Pauses.** A beat nobody heard (a silent glance, one let go) no longer restarts the five-second
  quiet clock; the next follows 3 s later. The next plan is written in the background once a goal
  is two beats in with two left, and follows its last beat at once (8-13 s of planning silence
  before); same planner calls, one wasted only if the goal ends another way first.
- **Quiet switch.** `set_initiative` drew "Can you..." requests, 15 times in 7 runs since
  October 16, twice today switching him quiet. It is now `stop_chiming_in` (quiet or silent) and
  `resume_chiming_in`, each offered only when it changes something, with no motion examples. The
  switch runs first; after resuming, the same turn does the rest with any tool ("you can talk again,
  but raise your visor too" lifted quiet and promised a visor that never moved); after going
  quiet or silent the next words say so, with no tool. Quiet pauses the goal instead of erasing it.
  The October 17 no-op retry is retired.
- **Visor.** `visor_up` sent it to the open neutral, inside the range it wanders while talking, so
  nothing rose; it now holds 1150 µs, just short of the surprise limit. A nod line may not claim
  the visor, arms, lights or wheels moved ("Visor up." came with a nod). Shut, the visor covers his
  eyes (owner: it "effectively blinds him"): while it is (nearly) fully down the context says he
  sees nothing, and lowering it, and now and then while it stays shut, he makes light of his own
  dark ("Oh wow, it's dark in here"), never of blind people. A shut visor no longer drifts open
  when a person's hold ages out (idle motion took it back after 90 s, without a word). Fifteen
  seconds after a person shuts it, with nothing newer asked of him, it is his to raise: any lull
  beat may raise it (and only it) with a line that leans in ("I kept it down for you, but I really
  wanted to see again. It was dark in here!"), unless they asked him to keep it down.
- **Lights.** `compliment` is now `sparkle` and lights the chest only (it also lit the eyes and ran
  the mouth). A wordless light request while answering someone is asked once for its line.
- **Looks back.** Look beats can look back at the people (`shift_attention` target `people`,
  following faces again); a look at an invented person id is let go with its reason instead of
  failing the turn (twice today).
- **Facts about other people** (owner: "I should be able to talk about other people and have those
  facts be about those people"). "He turns thirty-six on November thirtieth" was saved as the
  owner's birthday. `remember_followup` and `remember_interest` take the other person's name; the
  record is theirs, said by the teller, and a follow-up about them comes back with the teller.
  Facts someone told about others are now part of what Rex knows with that person.
Paid probe `tools/check_action_requests.py` (real reply model, synthetic voice, stand-in head and
in-memory lights; 19 cases: the logged misfires and real quiet requests): before, 18 of 19 in each
of two rounds, failing "you can talk again, but raise your visor too" both times; after, 38 of 38
over two rounds, every quiet request heard. In these short fresh conversations the old switch was
not called for action requests either, so the live misfires (long context) are not reproduced and
their fix is not proven by it. `tools/check_stale_beats.py` was written to measure moved-on beats
and not yet run. Blocked-I/O checks: the last full run (1418) passed except the PySide6 import test;
with the GUI packages now installed that test and the dashboard tests pass. After the last changes
(quiet words-only, the shut visor, told-by facts kept to the teller) only the affected test files
were run, not the full suite. The saved birthday of the owner's partner was moved from the owner's
record to the partner's (backup `local/core.before-jeremy-birthday-20261022.sqlite3`).
**Not yet run on the robot**: visor height, the chest-only sparkle, pacing in a live room.

## Conversation switches that felt random — October 22

Owner review of runs 55db1330 and 193c8df6. Three causes found and fixed (the greeting about a
past event stays, by the owner's choice):
- **Stale goal beats.** Plans of about eight beats on one subject kept returning to it after the
  talk moved on (five telescope remarks in five minutes, one right after a talk about the dogs;
  a second cloud insult). A goal is now *overtaken* once people have spoken twice since its last
  heard beat, or since planning began (counted from the ready plan since run 1072c10a, above). Its
  next beat is told not to jump back to the subject cold but to reach the goal through what they
  are talking about now, or let the beat go (now: say something that fits instead); a look-closer
  beat may be let go too. The goal itself goes on (conversation steers a goal and never ends it,
  owner ruling of October 1) and no planner call is added (October 17). A first version that
  ended overtaken goals was softened the same day: replayed on these runs it would have ended
  goals at 4 of 9 beats and added planner calls. A heard beat resets the count.
- **A head turn taken for a newcomer.** The owner, alone and recognized until 119.0 s, turned his
  head; the unrecognized view was asked "what should I call you?" and a "newly arrived guest" goal
  followed. An unrecognized face is no longer an arrival when it is the only face in view and
  someone known was recognized by face or voice within 60 s; a second face beside a known one is
  still greeted.
- **An avoided topic joked about.** "I was going to ask about the wine run, but apparently I enjoy
  surviving" broke the owner's October 16 "Stop asking me about it". The reply and planner
  instructions now forbid any mention of an avoided topic, including jokes about not asking and
  plan text such as "without revisiting" it. The old wine plan was no longer offered as a
  follow-up; the saved fact remains, and the rule governs it.
9 new blocked-I/O checks with scripted providers. **Not yet run with the hosted model or on the
robot**: whether the performer follows the stale-subject note and the never-mention rule.

## Startup sound buffered; boot line lights the mouth — October 22

Owner: the please-wait line left the mouth LEDs dark, and the droid filler stuttered while models
loaded. Logs (sessions 7f6ce043, b9b8237f, 55db1330) show `led_delivery` for the ready line only;
the boot line was played straight to the sink, with talking motion but no speaking lights.
- **Mouth.** The boot line now begins the speaking LEDs and feeds them playback levels, then
  finishes them, like any line; a dark LED board is logged and the line still plays.
- **Stutter.** Loading the ASR model held the interpreter up to 97 ms at a time (silent probe);
  the playback callback needs it every 46 ms and had at most 0.18 s queued. Under quarter-second
  holds it ran dry 10 times in 3 s, and the device reported none as an underflow, so callback-mode
  `underruns: 0` is not evidence of clean audio on the reSpeaker. Startup sound (whir, boot line,
  filler) now shares one PortAudio blocking-mode stream (`AudioSink.buffered`, latency 0.5:
  about 1.5 s of ring on the reSpeaker) that PortAudio drains without Python. It opens as
  startup begins, so the ring's initial silence plays out before the servo wake, and closes
  before the ready line. The power-down clip and live speech are unchanged.
- Silent real-device probe: the buffered stream playing 9 s of silence while the ASR model
  loaded plus six 0.25 s holds never fell below 1.02 s queued (median 1.39 s), zero underruns.
- Readiness still lets the filler drain (up to about 1.5 s, as the old 1.6 s queue did).
Synthetic checks for the stream, startup order and lights; the one `test_boot` PySide6 error is
unchanged. **Not yet heard on the robot**: audible clip quality and mouth timing on the boot line.

## Calendar, weather and systems tools — October 21

Owner requests. Live session 7f6ce043: asked for the weather and then "Sacramento, California", Rex
said he had no report; `news_today` returned 14 items and the fetched weather, sorted last, fell off.
- **Clock.** `right_now.local_time` now includes the year.
- **`calendar`.** The model names an operation and the dates it means; `dates.py` computes
  weekdays, day counts, date shifts, nth weekdays (Thanksgiving), next weekday or anniversary,
  Easter and the time in another IANA time zone. Missing or invalid fields are rejected.
- **`weather`.** `weather.py` asks Open-Meteo (free, no key) for the named city (region and
  country narrow it) or, with no city, Rex's home location: current conditions, the next
  twelve hours in two-hour steps and a seven-day forecast, reused for ten minutes per place.
  Rex says he looked it up. `news_today` no longer carries weather; lull weather remarks are unchanged.
- **`systems_status`.** Battery percent, volts, amps, watts, charger flag, controller state,
  tilt and the room's temperature, humidity and pressure, read live from the drive controller
  on request (`systems.py`). These readings left the per-turn drive context. The climate
  sensor sits inside Rex (87 F in a 72 F house), so `room_temperature_offset_f` (default
  −15) corrects the temperature and humidity is recomputed for the corrected temperature
  (same moisture, Magnus formula).
- The three lookups run outside the store transaction; a failure is a structured result.
Checks: 18 new or updated blocked-I/O checks with synthetic data and fake HTTP; the full
suite's one error (`test_boot` cannot import PySide6 in `.venv`) fails identically on the prior
commit. One live Open-Meteo lookup (Sacramento, home, Tokyo, Portland) matched the parser.
**Not yet run on the robot or with the hosted model**: tool choice, the corrected room
reading against a thermometer, and battery answers from the real controller are unverified.

## Idle head moves on one smooth curve — October 21

Owner: the random head motion is not fluid (compared with Microduck's look-around). Each idle head
move now times itself by its size and gives every head servo the board speed and acceleration that
keep it closest to one shared minimum-jerk curve, so they arrive together; room looks go somewhere
new and sometimes straight ahead. Details and the simulated-ramp numbers are in
[servo integration](SERVO_INTEGRATION.md#october-21-idle-head-moves-on-one-smooth-curve).
Later the same evening, after a robot run (fluid but slow, little looking around, talking jarring):
idle moves are quicker with more frequent, wider glances and room looks and drift through each
phrase; talking moves the head, and the hero elbow and wrist, on the same eased curve, varied
each time, with the arm and visor starting just after the head. Synthetic checks only.
After a second robot run: a line that plays out lets the arms run on and idle carries the
liveliness of talking for about 20 s; the throttle arm moves firmly in bouts and rests lower
between them; the poker arm sways while he speaks. Synthetic checks only.
Then: the throttle finishes its talking move at its own pace and goes straight on, its wrist
is gentler, and at rest the shoulder relaxes fully (through the tuck). Synthetic checks only.
The listening cue (head cock as he hears you) now eases in and out, varies, and stays on one
side across a run of sentences instead of swinging across. Synthetic checks only.
The poker arm's sway while he talks is about a third of its idle size, slower, with pauses.

## October 20 run: an introduced guest was never learned

Session `515d71db` (24 minutes, real hardware, the owner and his partner Jeremy). The owner
introduced Jeremy ("This is Jeremy Thomas", "get to know Jeremy", "talk to Jeremy") and Rex
gathered none of his face or voice: the owner called it the biggest issue. Four causes, and the
repairs (synthetic checks; **not yet run on the robot**):

- **A third-party introduction linked no voice by design.** It now opens a window for the visit in
  which the one unknown voice and the one stranger's face around are gathered under the
  introduced name (owner ruling, AGENTS.md; details in
  [introduction recovery](INTRODUCTION_RECOVERY.md#october-20-someone-introduced-by-another-person)).
  A second unknown voice undoes the voice link; the voice still completes only through the
  enrollment chain. A guest's objection does not stop it (owner); forgetting does.
- **The listening head cock made new voices unlearnable.** 81 of 87 clips with a second or more of
  speech overlapped Rex's motion, 41 of them the listening cue: people answered during its hold.
  A clip heard during motion never starts a new voice. The still hold no longer counts as motion,
  speech during it stops the cue where it is, and no cue starts while the person is mid-sentence.
- **Face learning followed one camera track for 30 s;** tracks lasted a median 0.5 s (1,169 in 24
  minutes). Views are now pooled across tracks, anchored on the introduced face.
- **The model pointed at the owner's blurry face** (.77 against his saved face, unnamed) instead of
  Jeremy's. Face rows now carry `resembles`, and a target that resembles someone else is replaced
  by the one stranger's face in view.

Also seen, not repaired here: speech came in pieces at 0.5 s pauses and about 95 prepared replies
were dropped for newer speech; the microphone array placed only 44 of 268 utterances, so a
two-minute-old voice direction from Jeremy sent Rex the wrong way when the owner said "We're over
here"; approaches stopped about a metre from Jeremy, too close for him. 1358 of 1365 blocked-I/O checks pass (5 skipped); the GUI import check needs
PySide6, which this environment lacks, and one dashboard operator check lost an existing race with
idle motion once under full-suite load (it passes alone).

## October 18 afternoon run: "ignored" fired too soon, and a cake that was not there

Session `6aaf22aa` (4:52–5:09 PM, real hardware, the owner alone; the first run with all of the
October 17–18 repairs). What worked: 17 replies to the owner, median 3.5 s from the end of his words
to Rex's first sound, 10 of them under 4 s; every one over 4 s except two was a reply queued behind
Rex's own drive or line (22 s and 7.8 s), not a slow model. Twelve drive trips: both approaches to
the owner and "back up three feet" (0.91 m) completed, turns landed within 2–3° of what was asked,
a self-chosen reverse was refused as designed, and "shut down" acted at once. No lead-in opened
"Let me"; no "You're right" openers; news read the fetched headlines; Jeremy was recalled as the
decorator; nobody else was credited with the owner's voice (recognized on 9 of 28 trusted turns,
all the rest unresolved, never wrong). The pose, lights and idle motion ran without a freeze; no
playback underruns; peak memory 3.65 GB.

What did not, and the repairs (synthetic checks; **not yet run on the robot**):

- **All four "ignored" goal endings were wrong.** The count rose the moment Rex's second line
  finished playing and the goal ended right there: "Brett, is tonight anything beyond the
  laundry?" was ended as ignored as it finished, and the owner answered six seconds later. Twice
  more the owner's words ("I'm scratching my head", "Back up.") were already captured and waiting
  behind Rex's own approach when the goal ended. Each cost a planner call and a self-deprecating
  jab the owner had not earned. Now the decision is taken at the lull check: after the second
  unanswered line the next beat holds for `IGNORED_ANSWER_SECONDS` (8 s, from the end of his line)
  while the person may answer; speech captured but not yet understood keeps the check from running
  (the existing human_work_pending gate) and then resets the count; a plan made while already
  ignored is the ignored response and is not itself ended as ignored (the probe showed a second
  planner call otherwise).
- **A phantom cake.** The object detector read a "cake" in 14 of 671 looks, never more than three in
  a row (also pizza, a kite, a frisbee, a cat, a toothbrush); it entered the picture of the present
  as a thing "seen just now", the writer's room pitched "cake sitting in the room" and Rex teased the
  owner about a cake until he said there was none. Detector scores do not separate it (cake .46
  median; the real backpack, cup and remote .46–.48), persistence does: real things are seen for
  minutes. A thing now joins the picture only after `STEADY_SAMPLES` (5) looks in a row, about seven
  seconds; once known it stays through a dropped look. Pets keep their separate path. The planner's
  own evidence list and drive targets still come from the two-look snapshot.
- **His own motors cut off his beats** (owner: "that's probably why he sits there doing nothing").
  53 of 81 captures were brief sounds during his own motion, recognized as "Okay." or "Oh.",
  found unreliable and never answered; but 11 of the 13 beats cut off while being prepared were
  cut off by exactly these (`capture_queued`, `recognition_busy`), each then waiting its 4-second
  retry and a fresh 5-second lull, and a second cut-off skips the beat. Queued audio now
  interrupts a beat in flight only while it may be words (`words_pending`): a capture confirmed as
  speech, or a brief sound whose transcript recognition then trusted (it joins as a queued turn).
  An unconfirmed sound found unreliable lets the beat go on. Audible speech, stop words, "shut
  down" and the lull gate itself are unchanged.

Also seen, not repaired here: the first plan was written before the owner's face was recognized
and its beat still asked a recognized owner his name ("You already know me"); the planner later
called the recognized owner "the unfamiliar person seated with a phone" while
`unrecognized_face_in_view` was true with him alone in view; "Back up." waited 11 s behind Rex's own
beat and was then dropped when the owner spoke again, so he backed up only when asked a second time;
the second approach ended 0.32 m from the owner; a look's follow-up said Halloween was "months ahead"
on October 18; a lead-in was spoken twice ("Oh, that one I know. Oh, that one I know."); 53 of 81
captures were motor noise heard as "Okay." or "Oh." (never answered; the beats they cut off are
repaired above; once they filled the conversation queue); a bearing came with 6 of 81 utterances; the writer's material
was never reported as used (one joke recorded: the cake). Reply requests still carried about 45,000
input tokens each (47% cached), the same as before the October 17 diet; the two October 18 runs
together cost about $1.86 an hour at 366 model calls an hour (`tools/baseline_report.py --since
2026-10-18`). The weather fetch failed twice with an HTTP error.

1339 of 1341 blocked-I/O checks pass apart from the GUI import (PySide6 not installed) and the
intermittent dashboard servo timing check (passes alone); new checks in
`tests/test_present.py` (a flicker is not a thing), `tests/test_agency_plan.py` (an answer in the
window keeps the goal; queued speech blocks the check) and `tests/test_proactive_core.py` (a brief
sound during his own motion does not cut off a greeting; a trusted turn still does).

## Pets from close crops only; near spellings of a name — October 18

Same run, traced further. Of 24 photo looks and teachings, 21 used the whole camera view: the
detector found any dog in 39% of frames and flickered on the dog held in the owner's arms, and
the reply model often chose the whole view. Whole views are sent at 960 px wide, so the white
chihuahua was about 40 pixels across in dim light and was saved as "light-colored with darker
ears"; four of six saved pet photos were the whole room, and one saved as Max showed only Toby.
The friend's name was transcribed Exudica, Exodia, Exotica, Exhilar and "exude a cup".
Repairs (synthetic checks; **not yet run on the robot**):

- **Every animal seen in the last 10 s gets its own close crop** (`Objects.pet_views`: each
  sighting keeps its own frame, newest per place, up to three, box widened 25%), offered beside
  the overview in looks and teachings, each with its own evidence id.
- **A pet is saved only from a close crop** (`PetPhotoNeedsCloseCrop`; "hold them up toward me"),
  replacing `PhotoTeachingNeedsSinglePetCrop`; whole-room pet photos are never used in
  comparisons; when pet crops are present, only pet photos are compared, within the eight-image
  budget. Objects and rooms may still use the whole view.
- **Near spellings.** For someone named or introduced in the last 30 minutes, a name scoring .7
  or more (same first letter) is that person in introductions, third-party mentions and pet
  naming, and each request carries `name_spellings` (heard word, saved name) so Rex uses the
  saved name without remarking on spelling. Only when exactly one recent person fits. Known
  limit: a different person with a near name introduced within half an hour is taken as the
  first (Michael/Michelle score .80, Daniel/Danielle .86, as close as Exodia .77).

Photo memory cleanup at the owner's request (backup `local/visual-memory.before-pet-crops-*`):
the four whole-room pet photos removed; the owner confirmed the remaining crop saved as Max is
Toby, so it moved to Toby (two photos, both confirmed); Max and Nova keep their names with no
photo until re-taught up close, Nova described as the owner did ("small, completely white
chihuahua").

1337 of 1338 blocked-I/O checks pass apart from the intermittent dashboard servo timing check
(GUI import: PySide6 not installed); seven new in `tests/test_pet_crops_and_names.py`.

## October 18 run: the friend saved as a dog, and other repairs

Session `50ab4eda` (31 minutes after midnight, real hardware): the owner, a friend on the couch
and three dogs. Replies that started at once had a median of 3.37 s and p90 of 4.17 s (5 more
waited behind Rex's own speech, median 9.7 s); both spoken stops halted the wheels with
"Stopped."; news, "turn around", "move forward five feet" and "back up six feet" worked; the
owner was recognized on 31 of about 100 trusted turns. Not great, repaired (synthetic checks;
**not yet run on the robot**):

- **The friend was saved as a pet** ("This is ..." with dogs in view) and a dog was saved under
  a misheard name. A pet may not take a known person's name (`NameBelongsToPerson`), and the
  persona says "This is <name>" names a person unless they say it is the animal; ask when unsure.
- **"She also goes by ..." became a reminder about the owner.** An introduction of a known
  person now adds new names as aliases; remember_followup is never for names.
- **He told the guest he could not "save your face"**: never talk about faces or voices being
  saved, scanned or learned.
- **Asked to face the owner, he turned away 30 s later** on his own doorway beat. For two
  minutes after a person's requested move, his own moves may only face or approach a person
  (`KeepingRequestedPosition`).
- **Still conceding** (8 of 73 lines) and **22 of 73 lines opened "Let me check/compare/get"**.
  Concessions are now counted in any sentence, a reminder goes last in the request once one was
  made, and lead-ins are told to vary (often a sound or a reaction, not "Let me" again).

Memory cleanup at the owner's request (backups `local/core.before-oct18-cleanup-*.sqlite3` and
`local/visual-memory.before-oct18-cleanup-*`): two wrongly taught photo entries forgotten with
their photos, the misfiled other name moved to the friend's aliases (its claim retracted and
reminder removed), and the provisional "Dad" forgotten through the store's forget.

Microphone direction with all four beams logged: the beam Rex reads (index 3) is the right one,
as no other beam carried speech when it read zero; slow reads are gone (2 of 14,248 over 0.2 s).
Sentences of 1.5 s or more got a direction 12 of 30 times; one-word replies 17 of 93. The
remaining limit is the 50,000 energy floor and three-sample minimum on short speech; lowering
them should be checked against the recognized face's bearing first.

1330 of 1331 blocked-I/O checks pass apart from the intermittent dashboard servo timing check
(GUI import: PySide6 not installed); four new in `tests/test_company_repairs.py`.

## Three on the couch: repairs from the October 17 night runs

Sessions `2b044e51` and `76184646` (10 and 12 minutes, real hardware): the owner, Jeremy and a
third person who did not speak. Nobody was wrongly credited with the owner's voice and Rex
recalled what the owner had said about Jeremy; but 95 replies were started and thrown away to
cross-talk, Rex answered talk that was not for him ("You got in a conversation that didn't
involve you"), Jeremy felt stared at, "turn to face me" was refused twice, simple requests went
through the quiet-mode tool with false "I can't" answers, he said he could not get news, and
nine lines opened with a concession. Repairs (synthetic checks; **not yet run on the robot**):

- **Endpoint 0.5 s** (owner; was 0.35 s), in the default, the example and `local/settings.toml`.
- **Company.** With two or more people around, each request carries `company` (how many, and
  whether "Rex" is in the words: spelling, not meaning) and the persona's `in_company` rule:
  answer only words that are for him, otherwise `remain_silent(other_addressee)`.
- **Gaze shared among people** (owner): with two or more faces the idle head stays with one
  person 4-9 s, then goes to whoever it looked at least recently, and turns to someone
  identified as speaking within 6 s; the existing glances away every 7-16 s are unchanged
  (`gaze.FaceTurns`, replacing "always the largest face").
- **"Face me" without a voice bearing** uses the identified speaker's own recognized face as the
  `speaker` drive target.
- **No more "You're right."** The persona forbids opening with a concession or apology and
  treats a disputed word as a mishearing; `right_now.conversation.concessions` counts his own
  recent concessions (his output only).
- **Wrong tools.** A no-op `set_initiative(available)` is retried once without that tool, so the
  request gets its real tool; `news_today` reads the already-fetched headlines, stories and
  weather when asked; `inspect_view` says it cannot look anything up; `recall` points time
  questions to `recall_conversations`; the hero arm has no hold-out pose and he says so.
- **A relationship is not a name** ("My dad." saved a person named Dad): introduce_person asks
  for a name first. Live, this may have been a real introduction of the third person.
- **Context.** Saved facts in `personal_memory` carry only what the model uses (the block was
  15,600 characters), the `claims` list no longer repeats them, and camera diagnostics on each
  face are left out of requests.
- **Measurement.** `turn_done.timings.before_turn` and the report's `reply_wait_prompt` /
  `reply_wait_queued_behind_rex`: the 8-15 s replies were words that waited while Rex was still
  talking or driving, not slow models.

**Microphone direction** (no bearing on 102 of 119 and 85 of 97 utterances): not mainly
loudness. The array's selected-beam speech energy read zero on 61% of polls its own detector
marked as speech; a quarter of the rest were under the 50,000 floor; a 1-2 s utterance yields
about two usable polls and three are needed; slow USB reads (16%) and Rex's own playback
(13%) removed more. The read-time limit is now 0.2 s (was 0.15) and all four beam energies are
logged; which register or floor is right needs a short read-only probe with someone speaking
from known places. **Voice recognition in company** stays strict: 90% of recordings are marked
"during motion" because idle movement is continuous, which raises the match bar by .05 (owner
ruling: lower confidence, never discard); four of the owner's lines at .52-.53 missed it.
Lowering that needs a labelled recording with a second voice.

1326 of 1327 blocked-I/O checks pass (GUI import: PySide6 not installed); new checks in
`tests/test_company_repairs.py`, `tests/test_face_turns.py` and `tests/test_floor_feedback.py`.

## Reply context diet and longer plans — October 17

Where the money went in the five runs since October 15 (token records, 52 minutes, about
$1.79 an hour, Terra's cached tokens priced at the full rate): the goal planner $0.85 (20
calls), the joke writer $0.35 (44 calls), replies to the owner $0.37 (122 calls at about 44,000
input tokens, half of it cached), Rex's own beats $0.11, result continuations $0.09. The
beats that are talked over or skipped are not the cost. Owner: keep the writer's room; put
the reply context on a diet; make plans last longer.

**Diet** (synthetic checks; token effect **unmeasured live**):

- About 6,200 characters of fixed field explanations ("meaning" strings) and about 3,000
  characters of situational rules rode in every request after the history, where nothing is
  cached. They now travel once in the persona instructions (`field_guide.py`, CONTEXT FIELD
  GUIDE and SITUATIONS); the request names the situations that apply and the adapter strips
  any registered meaning from the JSON. The builders still attach them, so replay reports and
  fixtures are unchanged, and an unregistered text still travels.
- The 53 famous voice ids sit in a static block before the history, where the cache prefix
  holds, instead of in the changing context.
- Claim rows carry the fact, who said it, status and when it was told (about 250 characters
  each instead of 570 with source track, turn, revision and raw times); people rows carry
  id, name, aliases and status; prior-session exchanges carry the words (400 characters at
  most), when and who spoke instead of the whole database row; the current session's
  exchanges are ids only (their words are already in the history); past opportunities are
  the last ten with 240 characters of spoken text instead of sixteen with 1,200.
- Every `model_request` now logs `context_chars` (characters per context part, largest
  first), so the next run shows what the context costs and what is still large.

**Plans last longer.** A plan may carry up to ten beats and the planner is asked for six to
ten (`MAX_STEPS`); four-to-six-beat plans were used up in about two and a half minutes each,
so the planner ran every 2.6 minutes. More beats cost output tokens only. Not changed: the
writer's room, its caps, the restart revalidation call.

1315 of 1316 blocked-I/O checks pass (GUI import: PySide6 not installed); seven new in
`tests/test_context_diet.py`.

## Ignored means move on — October 17

Owner ruling, replacing the October 3 easing: when two of Rex's spoken lines in a row go
unanswered, the current goal ends (`ignored`) and a fresh one is planned at once, so he is doing
something new within the planner's 8-second floor; the planner is told `engagement.ignored` and
may open the new goal with one short self-deprecating, roast-style jab about being ignored, then
something new and mostly silent. The 30-second and 60-second quiet a spoken beat used to need
after two and four unanswered lines is gone. Bounds kept in code: one such replan per silence
(`ignored_jab_spent` tells the planner the jab is used; a second ignored goal just carries on until
somebody speaks), the five-second lull floor, and the planner's "mostly silent doing" guidance at
two or more unanswered lines. Synthetic checks only (`tests/test_agency_plan.py`); the cost of an
extra planner call per ignored stretch is unmeasured live.

## Plan review repairs — October 17

A review of the October 14 plan's commits against the five robot runs since October 15
(`tools/baseline_report.py --since 2026-10-15`: 52 minutes, owner alone). Reply wait median
3.56 s (3.38 s on October 16) against 4.99 s before, 30 of 108 over 4 s; 0 re-greetings; but
343 model calls an hour against 262 (about $1.89 an hour against $1.36; 44 writer's-room
batches with one detected use), 14 of 59 planned lines heard, the floor-memory recheck never
fired in 34 trips, and no "wait for a better moment" by the performer. Seven code repairs
(synthetic checks; **not yet run on the robot**):

1. **Company is seen by the picture itself.** Two faces in one view now mark company in
   `present.py` as they are seen, and the state owner feeds each turn's faces to the picture
   before any speaker deduction. Before, company was recorded only when a reply or beat
   context was built, so a second person seen between turns left "alone with the owner" true.
2. **The voice carry rule is tighter.** The clip's own session track no longer escapes the
   other-voice check unless it holds only this clip or was already credited to him, so a
   newcomer's second sentence joining a track that was never his is not credited to him; two
   faces in view or company within ten minutes end the carry. One far unrecognized face still
   does not (owner, October 16). A newcomer's very first clip still rests on the .25 floor.
3. **Streamed words finish when the turn then fails.** Reply words spoken as they stream
   (step 5) used to be cut mid-word when the response then broke the protocol (two tool
   calls, a bad drive target). They now play out, the turn is still recorded as failed, and
   nothing is answered twice (`speech_finishing_after_failure`).
4. **"Already spoken with" is the person he answered**, not everyone recognized within ten
   seconds of his line: a known guest who walks in while Rex answers the owner is still greeted.
5. **Writer's room.** The reply names the piece it used (`used_material` on the reply tools), so
   a reworded bit is recorded; wording overlap stays as the fallback. After a turn that went
   wrong (a refused or incomplete move, a failed look, a rejected tool) no material is
   written, since the October 16 writer pitched Rex's own navigation failures.
6. **Things in the picture** are placed on his left, middle or right from their box instead
   of the ranking phrase "only detected object of this category"; a pet is not listed twice.
7. **A block taken at face value is logged** (`drive_doubtful_checked`: remembered free
   frames and returns at that spot) so the next floor run shows whether the recheck rule is
   too strict or simply never met.

1308 of 1309 blocked-I/O checks pass (GUI import: PySide6 not installed); nine new checks in
`tests/test_present.py`, `tests/test_speaker_presence.py`, `tests/test_tool_text.py`,
`tests/test_jokes.py` and `tests/test_local_map.py`. Not changed: the writer's 45 s and
30-an-hour caps, planner cadence, the 0.35 s endpoint. Still open from the review: cost per
hour against the budget, and whether the writer's material is used at all, which the new
`used_material` field now makes countable from the trace.

## Memory repairs — October 16

The October 14 plan "in five minutes I'm going to the store to get wine" was asked about in three
runs (October 15, twice on October 16) although the owner answered and finally said "Stop asking me
about it"; and in session `3af18a12` Rex said he had never been told the owner's favorite show
(Voyager, said September 30 and October 11) and muddled a name. Causes, from the logs and the
database (8 saved facts, 660 conversation exchanges with the owner):

- A follow-up was recorded as asked only through `use_memory_opportunity`; planner beats asked
  through ordinary replies, so it stayed due for a week. Answers changed nothing stored.
- A "stop asking" boundary lived in memory and was gone after a restart.
- Conversation search read only the newest 200 exchanges (Voyager was 329 back), matched whole
  words only, and with no match returned the newest unrelated chats.
- "What do you know about me" read saved facts only; replies saw only the newest 6 facts.

Repairs (synthetic checks, temporary databases; **not yet run on the robot**):

1. A heard planner beat whose evidence is a follow-up records it as asked (`followups_asked`,
   trace `followup_asked`). A callback with no time is brought up once, not once a day.
2. A fact whose follow-up was asked says so (`followup`), and a passed, asked plan is marked not
   current; the planner is told never to ask about it again.
3. `topic_avoid` feedback is saved per person (`topic_boundaries`) and carried into later runs
   until retracted; forgetting the person removes it.
4. Search with words reads every earlier conversation with the person, by word forms ("stars",
   "star") and near spellings (a name misheard by a letter or two, half weight), and says plainly when nothing
   matched. A time window ("last night") is still returned whole.
5. `recall` takes an optional `query`: earlier conversations about that subject come back with the
   saved facts (private memory, same audience rules as `recall_conversations`). Every saved fact
   reaches each reply.

The existing wine follow-up's one "after its time" occasion is still unrecorded in the live
database, so it would be offered once more. 1289 of 1290 checks pass (GUI import: PySide6 not
installed), nine new in `tests/test_memory_repairs.py`; one older search check now expects only
matching conversations. Backfilling facts from old conversations and memory for other people are
left for later (owner).

## Memory for other people — October 17

On October 16 the owner told Rex several things about his partner. They were saved only as the
owner's own facts and one was lost; asked whether he knew the partner, Rex searched only the owner's
chats. The partner had a name-only record from an earlier visit, but names matched only exactly and a
fact about someone else needed their name in that same sentence. Follow-up generations have no tools,
so the link has to be made in the saving call itself. (Examples below use a made-up "Sam Rivera".)

- A fact may name one other person (`other_person`, stored as `claims.mentions_id`): "Sam is my
  partner" stays the speaker's fact and is linked to Sam. Something about only Sam is `third_party`
  about him, said by the speaker, never Sam's own words.
- The state owner links a name someone said, capitalized, in this utterance or this conversation's
  last ten minutes ("he" right after "Sam"), to the one known person it fits ("Sam Rivera" fits "Sam"
  and is kept as another name for him). A name fitting two people, or sharing a word without fitting
  ("Sammy Rivera"), is refused so Rex asks. A name fitting nobody makes a name-only record: no voice,
  face or enrollment; only that person's own introduction starts learning them.
- `recall` with a name returns each person it may mean: the sentence they were first named in,
  whether voice and face are learned, and facts about or linked to them with who said each.
- Forgetting a person removes facts linked to them and blanks the sentences those came from. A
  recognized speaker may forget someone known only from what that speaker told Rex (no voice, face,
  voice collection, own conversations, or facts from anyone else); otherwise as before.
- Unchanged: ordinary chat lines that merely mention a forgotten name stay in the teller's own
  conversation history; facts about others are not audience-restricted (same as every saved fact).

Checks: eight new in `tests/test_other_people_memory.py`, synthetic voices, made-up names and
temporary databases. **Not yet run on the robot or against the hosted model.** The live database was
repaired once (backup first): the partner's record gained his full name, the partner facts were
linked to him, and one lost remark was saved as the owner's statement about him.

## Owner facts backfilled from old conversations — October 17

A one-time review of every stored line (660 dated exchanges plus about 1,570 older undated turns,
read from a SQLite backup copy; no hosted model calls) proposed 16 lasting facts the owner had told
Rex but that were never saved. The owner approved all 16 from a preview showing each fact, the exact
words, the date and the speaker evidence; they were written with `record_claim` /
`remember_interest` / `remember_followup` rules (self-reports by the owner, each tied to its original
source turn and time; backup taken first). Live facts went from 8 to 24: favorites, hobbies and
projects, a pet, home, and two upcoming plans as follow-ups. Four came from lines where Rex had not
settled who spoke; the owner confirmed them in review, and their original speaker evidence is
unchanged. Not saved by choice: sensitive topics and facts about other people. The review files and
ledger stay in ignored `local/memory-backfill-20261017/`.

Found in the backfill and repaired October 17: interests were saved under the model's label
("interest", "likes"), and a second interest with the same label read as contradicting the first, so
it was demoted and refused. Each interest now gets a label of its own (`interest: <topic>`), and an
interest said again is reported as already saved instead of an error; single-valued facts ("lives
in") still conflict. Existing saved interests keep their old labels. Three new checks in
`tests/test_memory_repairs.py`; 1299 of 1301 pass (GUI import: PySide6 not installed; the intermittent
operator-servo dashboard check).

## Driving repairs from the October 16, 7:33 PM run

Session `03bc4e1f` (real hardware, 8 minutes): the spoken stop halted a turn at once and was
confirmed; replies median 3.29 s, 1 of 19 over 4 s. Repaired (synthetic checks, simulated base;
**not yet run on the robot**):

- **Arrival lines are written on arrival.** He said "I'm heading toward the doorway." after
  driving 3 m to it: the plan's `say_after` was written before setting off. After a completed
  approach that travelled, the arrival line now comes from one short follow-up call that sees the
  receipt, with the planned line as intent. Plain moves and turns still say `say_after` as written.
- **An empty spoken line means nothing to say.** "Turn 60 degrees to your left" got 11 s of
  silence: with `say_before` first the model wrote `""`, the plan was rejected as invalid text, and
  the explanation call produced nothing for 9 s. Blank optional lines of any tool become null
  before validation.
- **His own plans never back up** until the rear depth sensor (bought October 16) is fitted: a
  beat "to give Brett room" reversed 0.4 m into a chair the two narrow rear sensors missed. A
  person can still ask him to back up.
- **A stopped step is logged** like a finished one (heading change, seconds, odometry, clearance):
  a turn stopped after 9 s at 0 degrees had left no trace.
- **A move's words never claim a save.** "Ah, the entryway, got it" came with a turn toward the
  owner and nothing was saved; the room tool now says to use it even when he also wants to turn or
  reply, and drive lines may not say he saved or will remember anything (instruction only).

Not changed: an own beat that approached an object no longer offered failed silently (0:36).
1280 of 1281 checks pass (GUI import: PySide6 not installed), five new in
`tests/test_drive_repairs.py`; one older approach check now expects the arrival follow-up.

## Stop while driving — October 16

Session `3af18a12` (real hardware): on the way to the microwave, about to hit the kitchen island,
the owner said "Rex, stop moving." and then "stop" several times; Rex kept driving and nothing was
acknowledged. The first phrase was transcribed correctly 41 s into the drive but missed the strict
stop list ("moving" was not an allowed word), so it queued as conversation behind the two-minute
drive. The conversation queue was already full of unclear sounds, so the speech-recognition worker
blocked on it, and every later capture (five in the next 100 s) was dropped untranscribed.

Repairs (synthetic checks; **not yet run on the robot**):

- The strict stop phrases also accept "stop moving/driving/turning", "stop it/that", "stop right
  there", "hold it" and "don't move", still only as a whole utterance ("Keep moving", "Wait." and
  "Stop by the store later" stay conversation).
- Speech recognition never waits for the conversation: transcripts that do not fit wait beside the
  queue (`waiting_turns`, eight at most, unclear sounds dropped first) and move in, in order, as
  room appears. A stop said while he drives is transcribed and halts the wheels at once.
- When a spoken stop halts a drive he says "Stopped." (not after "be quiet" or shutdown); a further
  stop cuts that line too.

- Owner ruling: while he is driving, a warning that he is about to hit something ("you're going
  to hit", "gonna hit", "about to hit", anywhere in the sentence) stops him like "stop", and he
  says "Stopped." Standing still, the same words are ordinary conversation.

Other speech during a drive is still answered only after the drive ends (owner: not anything, only
stops and warnings). 1275 of 1276 blocked-I/O checks pass (GUI import: PySide6 not installed),
nine new in `tests/test_stop_while_driving.py`; one older check now expects the waiting list
instead of a blocked worker.

## Reply speed: where the wait goes, and four repairs — October 16

Saved-log analysis (17 robot sessions, October 5–15; real hardware, no waveforms). A typical
reply on October 13 (session `332b0133`, 36 replies, median 4.93 s, p90 8.65 s, 32 over 4 s):
endpoint silence 0.77 s, speech recognition 0.57 s, context 0.01 s, model to first words
2.3–3.2 s, first voice audio 0.39 s, playback start about 0.15 s. Prompt size and cache hits did
not change model time (167 single-call replies: 2.28 s uncached against 2.58 s cached); output
length did. The run was not a regression: medians fell from 5.0–5.7 s (October 5–11, 1.2 s
endpoint) to 4.4–5.0 s (0.7 s endpoint) to 4.36 s on October 15 (streamed replies, 16 of 28 over
4 s). October 13 was slow because 18 replies were moves (median 4.3 s, words waited for the whole
call), 9 needed a second model call (median 6.2 s; looks with photos 8.5–10.6 s), and one call
stalled for 10.5 s (3 of 167 calls over 8 s).

Repairs (synthetic checks; **not yet run on the robot**):

1. **Endpoint 0.35 s** (owner choice): about 0.35–0.4 s off every reply. Pauses longer than
   0.35 s now split speech into separate captures; a split before Rex is audible cancels the
   first reply, at the cost of an extra model call and a shorter clip for voice evidence.
2. **Moves speak while the plan is written.** `drive_base` and `set_robot_pose` put
   `say_before` first and stream it like reply words. It is heard before the plan is checked; a
   refused plan is then explained without repeating it. A pose still waits for it to finish.
3. **Every look or lookup starts with a few words.** `say_first` is no longer optional: the
   model left it out on all 4 looks and the 1 recall of October 14–15 (6–10 s of silence).
4. **Saves answer in one call.** `remember_followup`, `remember_interest`, `record_claim`,
   `correct_claim`, `retract_claim`, `settle_question`, `name_room`, `correct_room` and
   `note_bit` carry the spoken reply, said only after the executor succeeds
   (a candidate claim, a refusal or a null line still goes back to the model). This saves about
   1–1.5 s and one model call each. While told to stay silent, the save stands and the words are
   withheld. Identity tools (introductions, renames, corrections of who is who) are unchanged.

Estimated from the logs, not measured: the shorter endpoint alone takes October 13 from 32 to
23 of 36 replies over 4 s and October 15 from 16 to 14 of 28. 1260 of 1262 blocked-I/O checks
pass, ten new in `tests/test_reply_speed.py`; the two others are the GUI import (PySide6 not
installed) and an intermittent dashboard servo timing check that also fails without these changes.
Live reply timing, whether a mandatory lead-in sounds repetitive, and how often 0.35 s splits
a sentence need a robot run.

First live run with these repairs (session `511ce677`, October 16 evening, real hardware): median
reply 3.38 s, p90 4.48 s, 5 of 34 over 4 s (32 of 36 on October 13). Problems found and repaired
the same night (synthetic checks; **not yet run on the robot**):

- **Forward moves refused at "3 cm" with nothing there.** The front depth matrix's bottom row read
  12-31 mm, under the 70 mm floor threshold, so host and firmware both stopped him (firmware zone
  `stop` in 36 of 56 live frames). Cause: a peeling sticky cover on the sensor, removed by the
  owner; the live re-read showed the floor at 270-430 mm, firmware zone clear in 56 of 56 frames.
  Phantoms like this appear in logs from October 13. No code change.
- **Every look failed (`MotionResourceBusy`).** The mandatory lead-in was still playing with its
  talking motion, and a look gave up at once. A look now waits up to 8 s for words already playing.
- **`set_initiative` answered "raise your head" three times** once it carried a spoken line,
  switching quiet mode on while promising a move. It is back to a result-then-reply tool.
- **A refused move ended the attempt** ("go look around": one refused left turn, right side open).
  A refused or incomplete requested move may now be replanned once with `drive_base` only, never
  opposite to a direction the person named; a second refusal is explained.
- **After a look that took no picture he described things** (a clear path, a telescope). Failed
  looks now carry an instruction to say so and describe nothing.

During a self-initiated 45° turn at 1:54 the wheels turned about 133° while the body turned 43°.
The owner reports no contact with the bookshelf behind him and a wheel that has been slipping
lately, which matches; he will test the wheel. No code change. 1266 of 1267 checks pass (GUI
import: PySide6 not installed).

## Rex's voice model: ElevenLabs v4 Turbo — October 16

Owner decision: `eleven_v4_turbo` replaces `eleven_v3_conversational` at the same API price
($0.04 per 1,000 characters). Request, voice, stability, seed, tags and leveling are unchanged;
cached startup lines are keyed by model and re-synthesize on their own. `tools/check_tts_latency.py`
(hosted, synthetic text, this Mac, no playback, 15 takes each) measured first audio at median
0.19 s versus 0.235 s (p90 0.22 versus 0.26 s): about 44 ms, roughly 1% of the 5 s reply wait.
Voice character, tag delivery and loudness on the robot are **not yet checked by ear or live**.

## Who is talking: a sure voice carries through the conversation — October 16

Session `2f85db5c`: alone with Rex, 15 of Bret's 43 trusted turns were attributed to him; 15
more went unresolved because Rex was moving while he spoke (scores .15–.60), and the presence
rule needs his face recognized and no motion. Owner ruling: once Rex is sure it is Bret, it is
Bret for the rest of the conversation, even too far for a face match; other voices score
differently and must not be tied to him. After two acoustic matches in a conversation (five
quiet minutes end it), a later trusted clip is `inferred` as him when he is its best match at .25
or more with a clear lead, its own trouble is weakness rather than conflict (motion, a short or
unlabeled clip; never echo, overlap, in-clip disagreement or closeness to two voices), nobody
else is recognized in view or within ten minutes, and no other voice was heard in ten minutes.
Same exclusions as presence: no learning, enrollment, rename or forget. The .25 floor: clean
clips of other voices and the TV scored .19 or less against his profile in every saved run.
Replaying logged scores (no audio was saved): `2f85db5c` 15 → 30 of 43; the last 14 runs 67 →
117 of 300, with the other-voice check approximated from the logs; 3 clips of a run where
another person was talking would have been credited to Bret without that check. Synthetic
contract checks; wrong-person rate with a second person talking off camera still unmeasured.

The October 14 wine fact, rewritten word for word during the room question, was restored to
its original claim and time (told October 14 at 11:45 p.m., due 11:50 p.m.); the copy is
retracted. Backup: `local/core.before-wine-repair-20261016.sqlite3`.

## October 15 runs: servo freeze, rooms, the dishes bit, stale plans

Two live runs that night. In `24279950` every servo stopped two minutes in and stayed stopped
until restart; `2f85db5c` (16 minutes) went well. Four repairs:

- **Servo freeze.** A kept throttle arm coming out after a drive also sent the hero elbow home
  while idle motion was moving it; the walk-out timed out after 25 s and one timeout faulted the
  whole servo owner. The walk-out now moves only the kept arm, and a joint that does not arrive
  during awake motion is held where it stopped while everything else carries on
  ([details](SERVO_INTEGRATION.md#october-15-one-stuck-joint-no-longer-freezes-every-servo)).
- **Room recognition never started.** The camera hub took three consumers and places was the
  fourth, refused at every start since October 11; Rex could not say which room he was in. The
  hub takes four. About 470 MB and 17% of one core at the 1.5 s pace, measured in a fresh
  process; live contention unmeasured ([details](ROOM_RECOGNITION.md)).
- **The dishes bit came back.** One plan held two bits about Bret's counter work. He said "I'm
  just doing the dishes", Rex said "Then I'll let you get on with it", and the second bit ran
  40 s later. A beat planned before the person last spoke now sees Rex's own answer beside
  theirs, with: keep your word if you said you'd leave them to it, and a second bit on something
  already joked about is spent. Paid probe with fictional Sam (`check_agency_beats.py
  --scenario busy_with_chore`): the second bit was spoken in 4 of 4 runs before, 0 of 6 after;
  the ordinary conversation probe still spoke 5 of 6 beats in each of 2 runs (6 of 7 on October 14).

- **Last night's wine run treated as current.** "In five minutes, I'm going to go to the store to
  get wine" (October 14) was still a current fact on October 15: the joke writer pitched a
  "late-night wine run" in 6 of 13 batches. Saved facts had no wall-clock time, and a same-words
  "correction" during the room question had moved its source to that turn and dropped its
  follow-up. Facts now keep when they were told (`claims.said_at`; older ones fall back to their
  recorded exchange, else "unknown"), and the reply model, planner and joke writer see `told` and,
  for a plan with a time, `planned_time`, with one rule: a plan tied to a moment is over once that
  moment has gone by. A correction that changes nothing is refused (`CorrectionUnchanged`). The
  existing wine fact was restored to its original time on October 16 (see above).

Synthetic checks and the paid text probe only; none of these has run on the robot.
1244 blocked-I/O checks: all pass except `test_boot`'s import sweep, which also fails before
these changes because PySide6 (the dashboard) is not installed in `.venv`.

## Rex's personal history — October 15

Session `34d84a03`: asked about his old trips to Endor, Rex called his past "fictional backstory,
not a real travel log" and did not know R2-D2 was his navigator. His persona had one line of history
and called his past mere flavor. Now a researched, owner-reviewed history is in code
(`personal_history.py`) and Rex looks it up by section, in his own voice, both in character and as a
park goer would know the ride; the persona says his past is his own. Synthetic checks only; not yet
tried with the hosted model or on the robot.

## Wine-run follow-up repair — October 15

Sessions `34d84a03` and `ddb68ec9`: told "in five minutes I'm going to the store to get wine",
then restarted five minutes later, Rex never asked. His startup hello, the one place the
follow-up was offered, was cut off 0.1 s in by his own motor noise heard as "Oh.". The 45 s
pause before another hello let a pet remark take the moment. His plan then called the trip
"imminent", because follow-ups carried no time. Repaired, synthetic evidence only: saving a
follow-up takes a due time (minutes from now or a local date/time, resolved by code) and keeps
when it was said; each turn the clock marks it `ahead` or `passed`, and the prompts say passed
means ask how it went, never assume it happened. Passed follow-ups lead the offered list and the
planner's first spoken beat. A hello cut off by a sound that is then thrown away (no trusted
turn) is retried at once, once per visit; fuzzy times are due at the end of their window
("tomorrow morning" noon). 1201 blocked-I/O checks pass. Not yet run on the robot or with the hosted model.

## Who is talking: presence layered over voice — October 14

With only Bret in view, live runs tagged 23 of 81 of his turns as him. Two acoustic repairs:
phonetic windows need .35 rather than the full .50 (profile growth still needs every window),
and two tracks of one voice no longer make each other ambiguous. Then, by owner ruling, the
state owner infers the speaker (`inferred`) when one recognized face is alone in view, nobody
else has been around for ten minutes, no other voice was heard this visit, and the voice's
clear best match is that person at .40 or more. Inferred speech can save claims, plans and
interests; it never feeds voice or face learning, enrollment, rename or forget.
Evidence: real CAM++ on saved audio from all runs (speech intervals rebuilt by an energy
detector, current 3-clip profile): with one recognized face, 17 of 72 turns before, 39 after
the acoustic repairs, 45 with inference; 0 inferences on the 140 other turns. Synthetic
contract checks for each gate; 1224 blocked-I/O checks pass. **Not yet run live**, and the wrong-person rate is unmeasured:
no recording has another person speaking off camera while Bret is in view.

## Greeting variety — October 14

Every launch greeted the owner with the same formula. The model now sees its last heard
arrival greetings across runs (`personal_memory.earlier_greetings`) and greets a return
like a return, as V2's "you're back" did; the startup path shares the arrival guidance.
1215 blocked-I/O checks pass (synthetic only); **not yet run live**. Details: [conversation memory](CONVERSATION_MEMORY.md).

## Dashboard — October 14

`live --gui` opens V2's PySide6 dashboard, adapted to V3. It observes the trace and the
owners' snapshots, and its manual servo override and joystick act through the servo and
drive owners (operator mode, teleop holding the plan lock). Synthetic contract checks and a
native render with synthetic data only at the time. Owner, November 16: the joystick console works
on the robot; the manual servo override has no robot report yet. Details: [dashboard](GUI.md).

## Second live run — October 14 (evening)

Session `1662b007`: Toby greeted as Max from a cut-off look; asked what he was looking at after his own
planned look up, he recited a fresh view ("a man sitting by the couch ... in this frame") though face
recognition knew the owner. Repaired, synthetic and paid-probe evidence only: the picture of the present
now says where his head points, why, who is where in his wide view and what is in the middle of it; the
persona treats the camera as his eyes and recognized faces as people; uncertain pet looks ask, and
corrections are saved. Details: [improvement plan](IMPROVEMENT_PLAN.md#second-live-run-what-he-was-looking-at-and-the-dog-october-14-evening).

## First live run of the improvement plan — October 14 (evening)

Session `e1f8b2c6`, 11 minutes on the robot: mostly successful by the owner's account (Max
recognized, reoriented to him after he moved), not funny enough. Seven repairs the same evening,
synthetic and paid-probe evidence only: a line on arrival after his own silent approach; a
requested back-up no longer cancelled by the private-memory guard while moving; someone already
talked with is not greeted as arriving; local time and his earlier lines in the picture of the
present (one clock slip had been owned four times); a writer's room aimed at the next turn and a
persona that answers admissions; a spoken lead-in while looking or checking; 4–6-beat plans.
Details: [improvement plan](IMPROVEMENT_PLAN.md#first-live-run-and-repairs-october-14-evening).

## Poker arm tail sway — October 13

Owner request: the poker arm's idle moves like a cat's tail. It sways back and forth across its
awake pose for 10-25 s (1.7-2.3 s per half sway), settles back to that pose, then rests still for
15-40 s before the next bout (constant swaying was too much). The wrist bends against the elbow
and trails it, arriving 0.5-0.8 s later. While it sways, the head's face-following re-aims about
every 2.5-3 s. 1,135 blocked-I/O checks pass (simulated servo board only). **Not yet run on the robot**
([details](SERVO_INTEGRATION.md#october-13-the-poker-arm-sways-like-a-cats-tail)).

## Mid-conversation freeze — October 12

Session 566c9154 froze after "Talking.": Rex chose silence, and saving that choice checked
the faces in view (the private-memory audience guard) inside the memory transaction while
the face worker held the camera lock waiting to read face profiles from memory. Each waited
for the other; the microphone loop and then shutdown waited on the conversation lock, so
SIGTERM's stop reached shutdown but shutdown itself hung until SIGINT. The face worker now
reads profiles outside the camera lock and discards that frame if a forget cleared faces
meanwhile. The idle-arm change of that evening (8fcb11e) takes none of these locks and is
not involved. A check through the production reply path reproduces the hang without the
fix (synthetic; not yet run live). Shutdown no longer waits on stuck work: it signals every
worker to stop, waits at most 0.5 s for the conversation and control locks and 2 s for workers,
parks the servos, stops the wheels and lights, then ends the process. A worker left behind is
named in `worker_stuck`. Synthetic check only.

## Listening cue — October 11

When a trusted transcript is back, Rex's head cocks to one side and holds about 3 s while the
reply is prepared; the reply's talking motion straightens it. It shows he heard during the
roughly 2.5 s before first audio; it does not shorten the wait. Synthetic checks only; not yet
run on the robot ([servo integration](SERVO_INTEGRATION.md#october-11-the-listening-cue-head-cock-while-he-thinks)).

## Reply latency — October 11

Owner report: replies feel slow. In the last 12 robot sessions (October 5–11, 129 replies to
human speech) the median wait from end of speech to first audio was **5.1 s** (p90 7.2 s) and
97% exceeded the owner's 4 s bar. Typical stages: endpoint silence 1.27 s, ASR 0.54 s,
hosted model 2.5 s to a usable reply (about 1.8 s for plain prose, 2.5–2.9 s when the words
arrive inside a tool call), then 0.6 s of TTS and playback.

Changed (simulated checks only; **not yet run on the robot**):

- A gesture chosen to start with a line (`with_speech`, formerly `before_speech`) now runs
  while the line is synthesized and played. Finishing it first had held speech back by about
  2.6 s in 3 of 11 gesture replies (up to 8.3 s total). Talking motion takes over when it ends.
- Full conversation history now evicts to two thirds in one block. Per-turn eviction had left
  every reply after about the eighth exchange uncached ([prompt caching](PROMPT_CACHING.md)).
  Cached and uncached replies took the same model time in the recorded sessions, so this is a
  cost repair, not a measured speed-up.

- Endpoint silence is now 0.35 s (owner choice, October 16), after 0.7 s (October 11, the
  owner's measured average thinking pause) and an untuned 1.2 s September 10 start. It takes
  about 0.35 s off every reply wait (see the October 16 reply-speed section). Speech that resumes before a reply is
  audible still cancels it, and the model can still wait on an unfinished thought. Longer
  pauses now split into separate captures (shorter clips for voice evidence); how often that
  happens and whether Rex starts talking over resumed speech need a live run.

Removing the gesture stall lowers the recorded p90 to about 6.8 s; the shorter endpoint
should take about 0.5 s off every reply, putting the expected median near 4.6 s. The rest is
the model's first words (about 1.8–2.5 s), ASR and 0.6 s of voice output. 1,105 blocked-I/O checks pass.

**Hosted probe (October 11, paid, synthetic content, 6 paced requests per arm, gpt-6-luna/low,
plain-text answers; private receipts in `local/validation/latency-probe/`).** Median time to
first streamed output: 0.83 s for a 56-token request, 0.95 s for persona plus synthetic
history and context without tools (13,400 tokens), 1.81 s with the full static tool list
added (26,250 tokens, uncached) and 1.35 s for the same request with 22,500 tokens cached.
Sending the 42 tool definitions costs about 0.9 s uncached or 0.5 s cached on every reply;
prompt size without tools costs little. One round had 4.9 s and 10.8 s outliers on the two
small arms, so provider stalls contribute to the tail. Production requests are larger
(30,000–44,000 tokens) than this synthetic one.

## Arms stay tucked beside obstacles — October 11

Owner request. After a drive, the poker arm stays raised at its drive stance while either
left side sensor reads anything within 3.5 ft (1.07 m; the arm reaches about 2 ft), and the
throttle arm stays parked while anything is within 2 ft (0.61 m) in front (front ring sensors
and depth matrix). A missing reading keeps the arm in too. Once the space has read clear for
2 s he puts the arm out; meanwhile idle and talking motion leave it alone and a pose for it
is refused. The hero elbow always returns. 1,100 blocked-I/O checks pass (simulated base and
servo board only). **Not yet run on the robot**
([details](SERVO_INTEGRATION.md#october-11-arms-stay-tucked-beside-obstacles)).

## Room recognition and exploring — October 11

Owner request, built on V2's room model. Rex recognizes which room he is in from the camera
(V2's MobileCLIP-S2, run locally), asks what an unfamiliar room is called, learns it when told,
and remembers which rooms he has moved between. A new `explore` goal has him drive around,
look and comment in a new room. V2's three taught rooms (dining room, workshop, living room)
were imported. On saved September frames they score just under the confident bar (likely the
newer wide lens), so Rex will at first be unsure and ask. About 300 MB and 0.25 s per frame on
the M2; no cost. 1,095 blocked-I/O checks pass. **Not yet run on the robot**; off until
`place_recognition_enabled` is set ([details](ROOM_RECOGNITION.md)). October 15: with it set,
it had still never started (the camera hub took only three consumers); fixed, see below.

## Searched news and interest news — October 11

Owner request, modeled on V2 with the BBC feed kept. Once a day a web search picks about
five varied, dated stories (at most one about AI or tech, enforced in code); Rex saves
interests people state about themselves (`remember_interest`) and, while they are in view,
searches up to four of those topics a day for fresh news to bring up with them. Code states each event's day
relative to today. 1,082 blocked-I/O checks pass; one paid probe kept 5 of 5 daily stories and the
interest story (about 7.6 cents together). **Not yet used in conversation on the robot**
([details](OBSERVATION_SOURCES.md#searched-daily-stories-and-interest-news-october-11-2026)).

## October 10 afternoon runs: the new head and poker arm on the floor

Runs `f07e53af`, `6ae27b19`, `6b8fa000` and `b954c14c` (real hardware). The two-servo
head, its looks and tilts, and `poker_up` reached their pulses. Repaired the same evening,
all with synthetic checks only: the poker arm and hero elbow now walk back to their awake
poses after a drive (only the throttle did); the head-lift park is 2624, the board's
floor, so shutdown no longer times out on it; lone depth-matrix zones no longer block the
path (a "come here" stalled at 6 cm with every column reading open); blocked moves log the
clearance that stopped them; and the tool text makes "turn left" a wheel turn, never a
head look (two corrections in a row were answered with `look_left`). The 15:22 refusals
were the front-right ring sensor's phantom, not software. Hosted planning check results
for the turn wording are recorded in the drive doc. **Not yet run on the robot**
([drive base](DRIVE_BASE_INTEGRATION.md#october-10-evening-stalled-beside-the-couch-turn-left-as-a-head-look-arms-after-a-drive),
[servos](SERVO_INTEGRATION.md#october-10-two-servo-head-poker-elbow-and-wrist-inverted-visor)).

## Voice impressions — October 6

Owner request: port V2's cloned-voice impressions as a model tool. `impersonate` lets the
conversation model perform a short parody in a famous voice, a known person's voice or the
current speaker's own voice (once six clean voiced seconds are on file), framed by lines in
Rex's voice, and slip in rare budgeted cameos when someone mentions a person he has a voice
for. The local Breeze TTS 2 engine renders each take completely before playback and shares
one MLX lock with transcription. 1052 synthetic checks pass; the real engine synthesized
takes to files on the robot (about 1.5 times real time, 2.9–3.7 s load, 6.4 GB peak MLX
memory); a five-call hosted probe chose the tool with a good script. **No live playback
yet** ([voice impressions](IMPERSONATION.md)).

## Hallway crawl — October 5 (evening)

Run `4153bcbc1be24457ae3ce29cf29e2b09` left Rex stopped in a 1.2 m hallway; a live sensor
read (no motion) showed him angled into the right wall. The host had been stopping every
leg within 0.3 m while the firmware's own wall steering was straightening him. Tight space
is now one slow continuous crawl: the firmware keeps steering, the host adds the slant of
the wall beside him and what the depth matrix sees ahead, sizes the turn before moving by
that slant, and stops only for something in the path, a wall about to touch, or no headway.
Refused turns are logged. Simulated in a geometric hallway and a 0.8 m doorway with the
firmware's steering modelled; **not yet run on the robot**
([drive base](DRIVE_BASE_INTEGRATION.md#october-5-evening-stuck-in-a-hallway-with-the-door-still-to-come)).

Same evening: the floor-look picture now waits 1.5 s for the head to be still and keeps
the least shaken of a short run of frames, and a picture asked for after a drive holds
idle head motion until it is taken (the logged "camera view failed" was real: idle motion
had started 10 ms after the stop)
([drive base](DRIVE_BASE_INTEGRATION.md#october-5-evening-second-repair-blurred-floor-looks-and-the-picture-that-failed)).

## Kitchen and hallway run repairs — October 3 (midday)

The owner's run `d4634610d3c34bcda70ccfa1a1a893b3` (about 18 minutes, real hardware)
exposed four faults. All repairs are software, checked with simulated hardware; **none has
run on the robot**. One read-only live sensor reading was taken at the owner's invitation
(no motion; see the drive document).

- **Forgot the morning's plan and denied hearing it.** Memory access required recognizing
  the owner's face at that instant, and Rex's own movement keeps restarting face tracks.
  A recognized person now remains the private audience for up to 90 seconds unless someone
  else appears ([conversation memory](CONVERSATION_MEMORY.md#october-3-the-same-visit-survives-a-restarted-face-track)).
- **Hallways blocked every forward move.** Walls beside the path no longer count; pointed
  at a wall he turns away first, goes slower in tight spaces and is not refused while the
  way straight ahead is open ([drive base](DRIVE_BASE_INTEGRATION.md#october-3-hallways-the-lost-search-and-turn-sizes)).
- **Returned to the microwave when told "come towards me"; turns the wrong size.** A
  mistyped target id no longer becomes the old search, arriving ends a search, a dictated
  route is not replaced by the route planner, target bookkeeping follows the IMU instead of
  slipping wheel odometry, and "slight" means about 45 degrees.
- **Head frozen until the arm un-parked.** The head and other servos are released when the
  wheels stop; the throttle arm returns in the background
  ([servo integration](SERVO_INTEGRATION.md#october-3-the-head-is-free-the-moment-a-drive-ends)).

Second run `aa6782c09e1c42bb98390c4ba44c27be` (afternoon, with those repairs loaded):

- **"Come over here" refused, then a second turn left him facing away.** Approaching the
  nearest person now looks for them (last voice, radar, around) instead of being refused or
  giving up; the last voice is kept as a room heading so it stays right after he turns.
- **Firmware steered him aside near the person.** Its wall-steering is switched off for the
  last 1.2 m of an approach and restored after; it still slows and stops him.
- **Servos still seemed to wait for the arm.** They were free but idle movement resumed two
  seconds late and not at all while he listened; it now starts the instant the wheels stop.

Third run `30cbd0250b6648d48c663fc66ec7901e` (11 minutes, with both repairs loaded): the
memory recall and the "face me" search worked on the robot. The owner's verdict: "still
struggling with logical things". From the log:

- **Waited 69 seconds for a reply.** "Well, you have eyes, don't you?" was taken by the
  model as a request for quiet (`set_initiative`), which executed without a word. Quiet is
  now always followed by one spoken line, and its description excludes teasing, rhetorical
  questions and criticism.
- **"You're a little too close" produced a turn**, and he was 21 cm from the owner's knees.
  See the [drive document](DRIVE_BASE_INTEGRATION.md#october-3-third-run-distance-from-people-and-the-voice-target),
  which also covers the phantom voice bearing that turned him away from the owner.
- **A question answered by a silent move.** "Do you have access to your compass direction?"
  got a wordless 17 degree turn. A requested drive plan with no line of its own now gets a
  follow-up reply.
- **A remark got no reply at all.** The model aimed a look at a face id the tool does not
  take; the error failed the turn. A refused look, pose, gesture, light or inspection now
  goes back to the model, which still answers.
- **Rex's own next beat leaked into replies.** "How you doing over there?" was answered by
  inspecting a clock, because the reply model was shown the next scripted beat of Rex's
  goal. Replies now see the goal's subject (and its objective only when it is about that
  person), never the next beat. The planner is also told not to state a guessed object as
  fact (it invented a telescope).

Not fixed, measured: the 15 spoken replies took 3.9-7.3 s from end of speech to first
audio (median 5.4 s) against the owner's 4 s limit, and once the conversation history
filled, 17 of 22 full-size reply calls reported zero cached input tokens on about 38,000.
The cause is not established.

Fourth run `be8c8d5584904f49b833fb6c03d33b9d` (9.6 minutes, all of the above loaded; the
owner: "I think things are improving"). **Seen working on the robot:**

- "Can you come over here?" with nobody in view: accepted, he turned 107 degrees looking
  for the owner, found him and drove 2.67 m.
- "You're a little too close to the table. Can you back up a little?": backed up 0.6 m,
  no turn. "Back up three feet": 0.85 m (rear clearance), then said so.
- After all nine drives the head moved within 0.01 s of the wheels stopping; the arm
  finished returning about 5 s later.
- No failed turns, no refused tools, no mistaken quiet.

**Found in that run and changed (simulated checks only):**

- A guest sitting beside the owner was answered "Nice to meet you too, Brett": alone in
  view for a moment, the guest inherited the owner's recent recognition. Once two faces
  have been seen together, the same-visit carry is off for ten minutes and only direct
  recognition counts ([conversation memory](CONVERSATION_MEMORY.md)).
- "This is Max" about the dog created a person named Max (provisional, still in the local
  database). A name that belongs to a saved pet is now refused as a new person.
- "I tried to check Max's saved photo, but that image reference had expired" was spoken: a
  failed close look is no longer narrated.

**Open:** he stopped 0.30 m from a coffee table between him and the couch and was asked to
back away; nine replies took 4.6-8.7 s to first audio (median 5.5 s; a tenth spoke only
after its move, at 14.2 s) and 12 of 19 full-size reply calls reported no cached input; the guest was never greeted or asked for a
name; a distance was still spoken as "0.85 metres".

Verification: **975 blocked-I/O checks pass** (90.5 seconds; fake clocks, pulses, drive and
providers). No hosted model was called for these changes.

## Looking for a way around obstacles — October 3 (evening)

Owner request after the counter and table stops. An approach that is blocked with its
target still far now photographs the floor with the head tipped down, combines the picture
with the range sensors by direction in one hosted look, takes the leg it proposes, then
turns back to where the target should be and checks. He keeps his own position while
moving, and two sightings fix where a target is. The text-only `gpt-5.6-terra` route
planner is retired. Details and limits:
[drive base](DRIVE_BASE_INTEGRATION.md#october-3-looking-for-a-way-around).

**Simulated only**, with a scripted stand-in for the hosted look: 994 blocked-I/O checks
pass (108 seconds). The hosted look has not been tried on a real picture; the first floor
run is its first test.

First floor run of it, `eef0a6efaf95497fa4a1524a9de03f9f`: the hosted look worked and he
rolled five legs round the kitchen island, but lost the microwave after 657 degrees of
turning; see the [drive document](DRIVE_BASE_INTEGRATION.md#october-3-first-run-of-the-camera-route-what-the-log-showed)
for the causes and repairs (head-first look back, three-sighting positions, turn coast,
eight legs). The same run showed two conversational faults, now changed:

- **"Leave that hand there until I say you can move it"** was answered by moving the hand
  to another pose. A new `hold_arms` step moves nothing and holds the elbow, wrist, poker
  arm and throttle arm where they are with no time limit, until `release_poses`; idle
  movement also stops swinging the microphone arm. Ordinary requested poses still give way
  to his own movement after 90 seconds. A requested drive still parks the arm first.
- **"Stop talking until I greet you again"** was acknowledged, then an "Okay." ninety
  seconds later got a spoken reply and switched him back on. A new `silent` setting allows
  only two choices per utterance, staying silent or being released; any words the model
  produces otherwise are withheld.

**1,009 blocked-I/O checks pass** (115 seconds). No hosted model was called, so whether
the model now chooses `hold_arms` and `silent` for those requests is unmeasured.

Evening runs `b0d3ef1d` and `7af54a94` (41 minutes together): the owner called them
"really good". On the robot, two of three microwave trips reported success (the third had
in fact arrived), the target was found in 53 of 53 looks, turns landed within 3 degrees 92
times in 111, and "keep your hand down and don't move it" chose `hold_arms`, which was then
cancelled 0.2 s later by someone else speaking. Changes from those logs, simulated only:
arrival is recognised when the target has grown large in view, an arrival within reach of
a person is no longer told as a failure, a failed route direction is not repeated, and
`hold_arms` cannot be interrupted. Details:
[drive base](DRIVE_BASE_INTEGRATION.md#october-3-evening-the-camera-route-works-on-the-floor).

Unchanged and measured in those runs: replies took a median of 5.0 s and 6.0 s to first
audio (4 of 46 under the owner's 4 s limit), and 56 of 89 full-size reply calls reported no
cached input. `silent` was not exercised.

**1,019 blocked-I/O checks pass** (115 seconds).

## Feeling alive: live-run repairs — October 3 (evening)

The owner's run `30ec1b046fb749558934ca55b50ffc06` (10.4 minutes, real hardware) was the
first he called a big improvement: 8 goals planned, 19 beats started, 12 self-initiated
lines heard, one self-initiated drive. His criticisms and what changed, all in software and
**none of it yet run on the robot** (details in [Rex's own goals](AGENCY_IMPLEMENTATION_PLAN.md#live-run-october-3-feeling-alive)
and [servo integration](SERVO_INTEGRATION.md#october-3-continuous-idle-life-and-gaze)):

- **Motionless, then every servo at once.** Idle movement ran 15 times in ten minutes and
  each run moved eight channels together. It is now continuous: each body part has its own
  slow rhythm and one to three parts move at a time, starting at different moments.
- **His own servo noise was heard as speech.** 6 of 10 idle moves produced a phantom
  "Okay."/"Oh.", which froze the movement, cancelled his own beats and twice cost a reply
  call. Brief sounds during his own motion no longer stop him or his initiative and need
  clearer recognition to count as a turn. Nothing is discarded.
- **Gaze.** The head follows the nearest face (V2's proportional centring), framed so the
  camera sees the person, with glances away; the model can point it somewhere instead and
  return it with `look_at_people`.
- **Slow pacing when nobody answers.** The lull is 5 s (was 8), beat pauses are shorter, an
  interrupted beat retries in 4 s (was up to 15), easing off caps at two minutes (was five)
  and delays talking only: silent moves continue.
- **Moved on his own only once; furniture over people.** The planner now looks at the
  people first (anything out of the ordinary, such as what someone is or is not wearing),
  treats decor as a last resort, includes a drive in most goals, may move without a word,
  and chooses a pace for each drive step.
- **Did not turn to a voice from the side.** A voice beyond the head's reach now prompts a
  body turn as part of the reply, unless something else has his interest.
- **Mouth animation missed some lines.** The start command was sent once per phrase over
  a link the head board is known to drop bytes on; it is now repeated.

Verification: **935 blocked-I/O checks pass** (75.4 seconds; fake clocks, pulses, LEDs,
drive and providers). No hardware ran and no hosted model was called for this change, so
the planner's new choices, the performer's use of pace, gaze and silence, the real servo
noise level and the mouth fix are all unmeasured until the next robot run.

## Goal initiative review repairs — October 3

A code review of the October 2 goal implementation found twelve problems; all but one are
fixed (details in [Rex's own goals](AGENCY_IMPLEMENTATION_PLAN.md#review-repairs-october-3)):

- **Greetings are required.** Arrivals no longer offer optional lull activities or "nothing
  to add" silence; contradictory lull instructions are removed from the greeting call.
- **No roaming limit.** A home range for self-initiated moves was added and then removed
  at the owner's direction; his own moves are bounded only by obstacles and ToF limits.
- **Easing off.** Unanswered spoken beats lengthen the wait (up to five minutes); speech
  or an arrival restores the pace. Goals are planned at most 20 s before they are due.
- **Lasting quiet.** "Be quiet", "quiet", "shut up", "hush", "stop talking" keep Rex from
  starting anything until invited back; "stop" remains a two-minute pause.
- **Pose holds age out.** A requested pose blocks his own movement for 90 s, not forever.
- **Privacy.** A person's goal is shown only on that person's turns; an unrecognized
  person inherits a known person's visit for at most three minutes.
- **Planner vision.** The planner receives the current frame even for an unchanged view.
- **Also:** floor yields pause rather than discard goals; name questions follow the person
  through track renumbering; a blip of servo noise no longer cancels a move under way;
  planner crashes back off; self-initiated seeks get 4 paid looks; tiny or weak face
  detections no longer count as newcomers.
- **Still open:** a private-memory reply is withheld, not regenerated, when another
  substantial face appears before speech starts (about 1 frame in 3,000 in recent logs).

Verification: **914 blocked-I/O checks pass** (69.9 seconds, after the roaming limit and its two checks were removed); no hardware ran.

Hosted probe after the repairs (real GPT-5.6 Terra and GPT-6 Luna, fictional inputs, fake
transports, accelerated clock), ignored folder
`local/validation/agency-e18eee25f34842b3bd33b4f380dc67e2/`:

| Case | Greeting | Goals (planner calls) | Completed beats |
| --- | --- | --- | --- |
| Known friend | "Hey, Sam! Good to see you—how's your day going?" | catch up, twice (2) | 5 |
| New visitor | "Hey, glad you're here! What's your name?" | get to know, entertain (2) | 5 |
| Room with a painting | not applicable | investigate, entertain (2) | 5 |

Unanswered lines spread out as designed (known friend: 24, 24, 43 and 80 simulated seconds
apart). 6 Terra and 24 Luna calls; about 40,000 and 550,000 input tokens. One inspect beat
recited a description of the painting after hearing its story; its instruction was
tightened afterwards and not re-measured. The rejected-humor case was not re-run. The
probe still cannot judge real perception, movement, pacing in wall-clock time or cost.

## Goal-based initiative — October 2

The October 1 plan design failed live (`f4e2bf97`: 40 planner calls, 26 plans, 2 spoken
self-initiated lines and 2 silently dropped human replies in 9.6 minutes). At the owner's
direction it is replaced by goals; see [Rex's own goals](AGENCY_IMPLEMENTATION_PLAN.md).

- **People first.** Replies never wait for planning. Arrivals are greeted directly and become
  the next goal's subject; someone who spoke within the last minute is not re-greeted.
- **Goals, not scripts.** Terra plans one goal (catch up, get to know, investigate,
  entertain) in a background thread from dialogue, saved facts and one camera frame. Human
  turns steer it; real endings only. Interrupted beats retry once; failed beats are skipped.
- **Dropped replies fixed.** Private-memory replies are withheld only for a real audience
  change, and every withheld reply is traced (`reply_cancelled`). Face-track renumbering
  no longer cancels greetings, beats or replies.
- **Motion.** Self-initiated drive limits now equal requested ones; the model sees the
  10 m plan total instead of the 1.5 m leg it misread. Committed silent moves survive their
  own motor noise.
- **Fixes found by the hosted probe.** The improvised fallback beat could crash after Rex
  drove out of sight of everyone; a look-and-comment beat that saved its description was
  cancelled unheard (also affected human "look down and tell me" requests); beats treated
  Rex's own camera frame as a picture someone sent. All three are fixed with regression tests.
- **Cost controls.** Eight seconds minimum between planner calls, one repair, 10-60 s
  failure backoff, and no new goals after five minutes with nobody seen or heard.

Verification: **903 blocked-I/O checks pass** (73.1 seconds). They use temporary
SQLite, fake clocks/providers/pulse/ESP32 transports, synthetic faces and blocked
network/audio/serial; no hardware ran.

Hosted probe on the final code (`tools/check_agency.py --live`, real GPT-5.6 Terra and
GPT-6 Luna, fictional inputs, synthetic playback, fake servo/base transports, accelerated
clock), ignored folder `local/validation/agency-7d207c1a30f24684a156baa8d704959d/`:

| Case | Goals (planner calls) | Completed beats | What Rex did |
| --- | --- | --- | --- |
| Known friend with two saved facts | catch up, twice (2) | 5 | "Sam, how's your day going so far?"; joked about the sock-stealing beagle; rolled closer on his own and asked about half-marathon training |
| New visitor | get to know, twice (2) | 5 | Waved, "Hey there! I'm Rex. What's your name?"; learned "Jordan"; rolled closer; wifi jokes |
| Room with a sailboat painting and a plant | investigate, twice (2) | 5 | Turned and looked at the painting ("absolutely no intention of taking the scenic route"); answered "my grandfather painted it" with "Did he paint it from memory, or out on the lake?"; drove to the plant |
| Rejected humor | get to know, entertain (2) | 5 | Recorded "avoid music jokes"; no music jokes followed; door-repair humor |

Totals: 8 Terra calls (about 51,000 input and 3,200 output tokens; planning median
5.8 s, maximum 6.5 s, in the background), 30 Luna calls (about 680,000 input tokens,
406,000 cached), four completed self-initiated drives. Billed cost was not measured.
Three earlier runs that day (`agency-c0916505…`, `agency-cbb10d74…`, `agency-c04fe758…`)
found the fixes listed above; they are superseded by this run.

Known limits from the probe: the cheaper model still reuses one joke across beats (the
beagle and the socks, four times; a beat instruction against reusing a landed premise was
added after this run and is not yet measured) and occasionally asks a pre-planned question that
ignores what was just said. The synthetic camera always shows the same frame, the arrival
greeting was not exercised (probe faces are below the greeting size threshold), and the
probe cannot judge pacing, real perception, movement or whether Rex feels alive. Live
planner cost per hour of company is unmeasured and is the first number to check.

## Companion and physical agency repair — October 1

The latest live baseline (`299c989c202a4f9ca815b6bf9dfed331`) produced six proactive
spoken turns but repeatedly returned to musical furniture jokes after negative
feedback. It executed no proactive gesture or base movement, and one late head look.
The owner stayed in camera view: 768/793 analyzed frames contained a face, but 175
track IDs were issued. These tracking changes do not establish physical departures.
The planner could lose the dialogue when no eligible audience remained, explicitly
forbade wheels, and usually placed inspections before social/physical engagement.

Implemented through the existing Session/state/output owners:

- Terra and Luna share Rex's character. Plans prioritize actual dialogue, sincere
  curiosity and relevant humor, retire rejected bits, and describe an intention
  rather than script a monologue. Unanswered name questions are not re-asked on the
  next human turn. Self-requested inspections may save observations silently.
- Plans support contribute, inspect, look, gesture, temporary pose and drive; a silent
  physical action can come first. Base charging/manual/clearance/stop limits remain.
  Agency poses cannot override/release human holds or create permanent new holds.
  Autonomous drive also refuses while a human pose hold is active, before its
  preparation routine can recenter the head/arms; explicit requested drive is unchanged.
- The planner sees current poses/joint positions and recent action purposes.
  No-change poses request revision, not successful physical-agency credit. Their
  unchanged head targets no longer invalidate the camera. Silent committed poses,
  like directional attention, can finish through their own camera reframe.
- Private planning retains recent dialogue despite face/track churn and permits
  existing idle motion. Preparation and execution use the same audience snapshot.
  A long planning/polling gap cannot cancel an unchanged audience. Generic activity
  survives view changes; private output retains audience checks. Social presence uses
  settled membership and face width, without the redundant area gate; identity and
  enrollment thresholds are unchanged.
- Invalid steps recover once, normally with quiet body activity rather than a forced
  unrelated joke. Human input, quiet/floor, input health, cancellation, corrections,
  forgetting and restart revalidation remain authoritative.

Verification: **889 blocked-I/O checks passed** (69.2 seconds), including silent
poses/public gesture questions surviving their own camera reframe, audience privacy,
long planning gaps, no-op poses and human cancellation. After the last autonomous-drive
hold guard, **42 focused companion/drive-session checks passed** (13.5 seconds).
Tests use temporary SQLite, fake clocks/providers/pulse/ESP32 transports and blocked
network/audio/serial. They do not operate hardware or establish acoustic/person
discrimination. Public-scope guidance explicitly allows ordinary friendly questions
without requiring a visible listener; private facts remain audience-bound.

Hosted checks use real **GPT-5.6 Terra / GPT-6 Luna**, fictional dialogue, synthetic
playback and production servo/base owners on injected fake transports:

- Shared-character cases, ignored
  `local/validation/agency-470a501ab1214529ac413353de77b7bd/`: **10 completed proactive
  steps**, no audience invalidations or failed turns. Companionship produced three
  spoken gestures and two silent poses, including “What part of work made today feel
  so long?” and a follow-up about the person's improvised presentation. Rejected-humor
  repair produced five silent looks/poses, did not revive the music bit, and followed
  the later human topic. Two proposed steps were revised and recovered; this is not
  a claim that every first proposal was good. Explicit quiet stopped model work.
- Those two cases used **10 Terra and 18 Luna calls**, including five human replies,
  ten scheduled executions, two step recoveries and one tool continuation. Planner
  duration: median **4.83 s**, maximum **9.41 s**, n=10. Terra reported 55,880 input /
  3,575 output tokens (18,918 cached input; 1,858 reasoning); Luna 397,924 / 819
  (265,814 cached; 37 reasoning). Billed cost is unmeasured.
- The preceding continuity-check run,
  `local/validation/agency-8291270b78ab4943949ac75cdd032658/`, completed **15 steps**
  across three cases with no audience invalidations, including an unsolicited base
  move, head/arm actions and relevant conversational follow-ups. The empty-room case
  in `agency-4d9a6fcc37614027b4515c5a8e94e648/` completed five steps including two
  base moves without any person/input. These precede the final shared-character
  prompt and are mechanism evidence, not equivalent final social-quality results.

Earlier passes exposed repeated neutral poses and polling-gap cancellations; their
traces are retained, not counted as acceptance. The former two-case musical probe
only established delivery and missed the user's actual complaint. Current acceptance
cases include ordinary companionship, rejected humor, continuous visibility, body
initiative and unchanged scenes. Prompts/evals follow the official
[OpenAI guidance](https://developers.openai.com/api/docs/guides/prompt-engineering).

No robot, real camera/microphone, TTS or personal-data upload was used. Inter-turn
probe time is accelerated; wall-clock first-audio, real playback/tail latency, resident
memory/M2 load and long-run social quality remain unmeasured. The owner's next robot
run remains the physical and social acceptance test. See [design](AGENCY_IMPLEMENTATION_PLAN.md)
and [acceptance cases](AGENCY_ACCEPTANCE.md).

The dated checkpoints below describe prior software. Their scheduler rules and counts
are historical; this replacement supersedes them.

October 1 [charger release correction](DRIVE_BASE_INTEGRATION.md#charger-release-investigation--october-1-2026):
V3's stale 13.6 V backstop now matches the firmware/battery menu's 14.0 V threshold,
so surface charge does not prolong the host block after firmware release. All 51
focused drive/session checks pass with simulated telemetry; V2's existing compiled
fake-sensor gamepad-unplug test also passes. Firmware's automatic 90-second discharge
guard is unchanged. Installed firmware and live unplug timing were not checked;
no hardware was operated or flashed. Earlier full-suite results below predate this fix.

Follow-up live serial inspection confirmed installed firmware `0.2.3-gamepad-unplug`
and `chg_assert` support. It reported charging at about 14.36 V with the gamepad
disconnected. Only a hello/status query was sent; no motion, reset, flash or unlock.
The operator was away, so the failed L1+R1 attempt remains unreproduced. Serial access
was returned to the battery menu after inspection.

Later October 1 owner-directed firmware source update supersedes the 90-second rule:
`0.2.4-current-unplug` uses three fresh >=0.5 A discharge samples with valid voltage
below 14 V, based on the owner's measured 1-3 A unplugged draw. The compiled
fake-sensor battery/gamepad regression and full hardware-variant Arduino build pass.
This source change is in V2's firmware
tree; the board has not been flashed and live acceptance remains pending. See the
[updated current-release scope](DRIVE_BASE_INTEGRATION.md#owner-directed-current-release--october-1-2026).

October 1 [agency increment 1](AGENCY_IMPLEMENTATION_PLAN.md): working interests,
model-selected reconsideration, and inactivity diagnostics are implemented. Generic
initiative no longer requires a visible person or camera. The fixed 20/60-second
audible floors and automatic continuing-lull backoff are removed. General interests
can survive head turns; private notes and memory remain audience-filtered. Losing
visual audience evidence hides scoped notes without blocking a fresh generic
consideration. Configured public feeds also work without a camera. The scheduler
retains one versioned request, 3–300-second requested delays, a twelve-attempts per
five-minute cap, and backoff for unchanged silent decisions. Plain replies retain
one primary generation; inspection retains its existing bounded continuation.

Verification: **817 blocked-I/O contract checks pass** (66.1 seconds). New production-path
contracts use synthetic audio/camera, fake clocks, simulated inspection and temporary
stores. No hosted model, acoustic model, feed fetch or hardware was operated.
Model selection quality, actual costs, M2 load and live cadence remain unmeasured.
That first increment left physical attention and moving-view continuity pending;
the second-increment entry below supersedes those limitations. Invitation-lapse
behavior is implemented in increment 3 below.

October 1 [agency increment 2](AGENCY_IMPLEMENTATION_PLAN.md#increment-2-implementation--october-1-2026):
physical directional looks and finite before/after-speech gestures now use the
existing output/servo owners after successful configured robot startup. Explicit
held poses/drive stance take priority; receipts distinguish controller pulses from
simulation and actual speech. Camera motion/settling gates both scene snapshots and
deliberate current-view captures. A bounded view history suppresses returning-view
ambient cues; explicitly general visual descriptions and impersonal heard remarks
survive changing visibility, with private context still audience-filtered. No new
model, service, transport or automatic planner is added. Object-targeted physical
gaze, room-wide object identity and reliable semantic non-repetition remain unproven.

Increment 2 verification: **833 blocked-I/O checks pass** (66.1 seconds), including 16 new
agency-2 contracts. Checks use fake pulse transport,
synthetic images/audio, fake clocks and temporary stores; no devices or hosted
providers ran. Live motion/clearance, camera settling, acoustic effects, combined
M2 load/cost/latency and conversational quality remain pending.

October 1 [agency increment 3](AGENCY_IMPLEMENTATION_PLAN.md#increment-3-implementation--october-1-2026):
nullable invitation proposals on existing tools now track audible social invitations,
model-selected review and explicit answered/declined/superseded/lapsed outcomes. One
pending record and six recent closed records preserve heard words, source, revision
and audience scope. Review uses the existing scheduler, with no new timer or model.
The shared prompt adds varied character/interest/silent activity choices; human floor,
quiet, private memory and identity clarification boundaries remain separate.

Verification: **851 blocked-I/O checks pass** (70.4 seconds), including 18 new invitation/agency checks. Synthetic production-path checks include an
unchanged-room five-minute sequence with four scripted primary decisions and no
repeating timer. This is contract evidence, not semantic or live social acceptance.
[Prepared acceptance scenarios](AGENCY_ACCEPTANCE.md) cover the remaining hosted/live
comparisons and measurements. No paid provider or hardware ran; no social threshold,
actual cost, combined M2 performance or semantic accuracy is claimed.

September 29 [engagement repair](LIVE_RUN_CONVERSATION_REPAIRS.md#september-29-engagement-repair):
rejected audio no longer resets lull timing or crowds out conversation history;
ordinary replies survive optional intention/audience failures; conversation can
continue without a greeting plan; empty tool-result speech has bounded recovery.
Explicit last-reply context and revised guidance address repeated premises/questions.
765 blocked-I/O checks pass, plus seven hosted fictional decisions with synthetic
output. Real-room timing, acoustic capture and social acceptance remain open.

September 29 [startup/playback cutoff repair](LIVE_RUN_CONVERSATION_REPAIRS.md#september-29-startup-and-playback-cutoff-repair):
microphone liveness tolerates future ADC timestamps; speech commits at PCM
submission before its delayed start notification; rejected noise no longer removes
the startup greeting requirement. 772 blocked-I/O checks pass. Servo-noise ASR
false positives and physical audibility remain unverified; no hardware was run.

September 30 [cross-session conversation memory](CONVERSATION_MEMORY.md):
completed exchanges survive restart; relevant accepted facts and prior exchanges
reach greetings/replies; the LLM can retrieve dated conversations and save/retract
source-linked episode interpretations. Private audience and speaker uncertainty
are preserved. **785 blocked-I/O checks pass**, including 13 new regressions.
Four hosted fictional cases made seven model calls; no hardware was operated.
Old source-only records remain undated; natural-language embellishment, acoustic
attribution and real-room acceptance remain open.

September 30 audience-memory repair: recognized-camera conversations now retain
trusted exchanges despite acoustic identity abstention. Audience and speaker
provenance stay separate across restart, automatic context, tool recall and
source-linked summaries. Each archive attempt reports a saved/skipped reason.
**792 blocked-I/O checks pass**; seven additional contracts cover the reported
failure, upgrade, source forgetting, quality gates and audience changes. Four
hosted fictional cases verify recall after reopening SQLite, empty-period handling,
a memory-informed greeting and episode save. No hardware operated. The greeting
still embellished an untested motor as “dramatic”; social grounding and live
acoustic/dev-Mac acceptance remain open. Previously skipped exchanges are not
reconstructed automatically. See [memory evidence](CONVERSATION_MEMORY.md).

September 30 [turn-taking repair](LIVE_RUN_CONVERSATION_REPAIRS.md#september-30-turn-taking-repair):
queued speech carries capture/playback chronology; the LLM favors brief replies
and listening to acknowledgments/unfinished answers. Unsolicited speech waits at
least 20 s after replies/greetings and 60 s after other proactive speech. Direct
human requests remain immediate. **796 synthetic blocked-I/O checks pass**;
eight hosted fictional cases pass participation outcomes. No hardware operated;
real conversational comfort and overlap capture remain unverified.

October 1 [character and model evaluation](CHARACTER_EVALUATION.md):
ordinary conversation now uses GPT-6 Luna at low reasoning with a more opinionated,
contextual teasing persona. Unblinded review of 22 paired conversations favored
the revision 9/22, baseline 5/22, with 8 ties; final model cross-check cost was 73%
lower on Luna, with slower completion. **797 blocked-I/O checks and 8/8 hosted
participation cases pass.** Final hosted memory runs confirm recall and saves.
Cache-write/reasoning telemetry and tool-result wording are updated. No hardware
operated; generic jokes and live character acceptance remain open.

## Completed software

[Short-speech capture repair](SHORT_SPEECH_CAPTURE.md) removes a silent pre-ASR
duration veto; 590 synthetic checks pass, with live acoustic acceptance pending.

Startup hardware notices and camera-unavailable voice operation are implemented;
584 synthetic checks pass, with live acceptance pending. See [startup health](STARTUP_HEALTH.md).

September 17: [camera freshness and face-distance fix](FACE_DISTANCE_FIX.md)
removes repeated startup frames and raises detector detail to 960-pixel long edge.
Camera-only recognition passed; combined conversation/group acceptance remains open.

| Status | Capability | Implementation and evidence |
| --- | --- | --- |
| Implemented; live acceptance pending | Persistent character plans, shared OpenAI planning and lull model, immediate one-call replies, audience filtering and actual-delivery progress | [Plan and implementation](CONVERSATIONAL_INTENT_PLAN.md) |
| Implemented | Microphone capture, transcription, one conversation owner, streamed speech, cancellation, delivery receipts, bounded history and network retry | [Operations](CORE_OPERATIONS.md), [initial slices and evidence](INITIAL_TEST_PROGRAM.md) |
| Implemented; combined live acceptance pending | ReSpeaker channel-0 capture, V2 host gain, read-only direction provider, source-linked voice/face/direction context and competing-direction learning guard | [ReSpeaker evidence and limits](RESPEAKER_INTEGRATION.md) |
| Implemented; live reliability incomplete | Persistent face/voice profiles, self-introduced names, compatible conversational enrollment, restart, correction and forgetting | [Face path](FACE_ATTRIBUTION_PLAN.md), [introduction-first recovery](INTRODUCTION_RECOVERY.md) |
| Implemented | Proactive arrivals/lulls, shared reply/initiative context, quiet/resume, conversational feedback, dated memory opportunities, news/weather and scene inputs, searched daily stories and interest news (October 11; live use pending) | [Proactive stages 1, 2, 3 and 5](PROACTIVE_IMPLEMENTATION.md), [sources](OBSERVATION_SOURCES.md) |
| Implemented | Tool-selected current-camera inspection, rich visual descriptions, bounded visual memory and exact-image description reuse | [Current-view inspection](CURRENT_VIEW_VALIDATION.md), [attention slices](ATTENTION_IMPLEMENTATION.md) |
| Implemented | Related-record withdrawal, detail-preserving revisions, visual novelty context and actual spoken-remark records | [Visual correction](VISUAL_CORRECTION.md), [integration pass](CORE_INTEGRATION_PASS.md) |
| Implemented; physical acceptance pending | Physical directional attention and finite gestures; simulated visual-target attention; movement/settle/capture sequencing, exclusive motion ownership and separate executor/speech outcomes | [Attention slices 1–3](ATTENTION_IMPLEMENTATION.md) |
| Implemented; in live use, acceptance pending | Head/chest startup/fade, playback-driven speaking LEDs and validated LLM animation tool including requested eye blinks | [LED integration and gates](LED_INTEGRATION.md) |
| Implemented; in live use, acceptance pending | Servo lifecycle including throttle/elbow, playback-driven talking motion with addressee gaze, quiet-time idle hero/poker/throttle arms and head looks (face in front or around the room), spoken normal exit, LLM-selected held poses and bounded control of all eighteen servo channels (two-servo head pitch/side tilt, poker elbow/wrist with clearance since October 10), bounded microphone holds, cross-version resource handoff | [Servo integration and gates](SERVO_INTEGRATION.md), [operator services](OPERATOR_CUTOVER.md) |
| Implemented; floor-tested, newest changes simulated only | LLM-selected drive-base plans (turn, move, face, approach, find person, vision seek of described things), continuous approach while hosted looks run, path-aware clearance and detours, radar bodies as bearing priors, arm/head drive stance, swing/clearance gates, truthful receipts, self-initiated moves including unseen radar presence, back-off reflex, blocked-path route planner, V2 motion sounds, and live battery/obstruction/radar/climate readings for the model | [Drive base integration](DRIVE_BASE_INTEGRATION.md) |
| Implemented; in live use | V2 speech leveling (−20 LUFS) on every phrase; V2 startup whir with servo wake-up and spoken hardware notice (models load beside the wake, the please-wait line and filler are retired and the ready lines are the owner's new fifteen, November 20: listening 16 s after the wake word in one run before the ready line was put back); V2 power-down sound while the servos park; stop phrases wrapped or repeated ("Oh, stop!"); unreliable noise transcripts kept but never answered; one-time microphone recovery after a silent input | [V2 reference](../V2_REFERENCE.md#speech-leveling-and-startup-audio--september-27-2026), [drive repairs](DRIVE_BASE_INTEGRATION.md#talkative-arrivals-noise-replies-surroundings--september-27) |
| Installed and running | Wake supervisor ("wake up rex", chimes, charger cues, mic-wedge relaunch, V3 auto-update) and servo/LED/battery menu-bar apps copied from V2 and run by the four LaunchAgents; no-motion handover measured at 0.7 s | [Operator services](OPERATOR_CUTOVER.md) |
| Implemented | Action continuity after interruption, bounded outcome history, no automatic resumption of abandoned work | [Integration pass](CORE_INTEGRATION_PASS.md) |
| Implemented; live playback pending | Model-chosen voice impressions (famous clips and known people on the local Breeze engine with the shared MLX lock; the current speaker as an ElevenLabs clone from a repeat-after-me recording, November 19, live validated) and budgeted cameos through the one output owner | [Voice impressions](IMPERSONATION.md) |
| Implemented | External-review repairs, scene-change cutoff repair and introduction recovery | [Review follow-up](REVIEW_2026_09_13.md), [introduction recovery](INTRODUCTION_RECOVERY.md) |

The agreed core software slices have no outstanding feature implementation stage.
Implemented does not mean acoustically reliable, socially accepted or free of bugs.
The latest blocked-I/O result is recorded in the agency replacement entry above.
The preceding **756 checks** covered the September 28 voice
head-turn reflex (camera-aimed, taking over held looks), say-before acknowledgments, uncapped mixed move/light sequences, a wave, look-then-describe, and no
replies to untrusted transcripts; the earlier 645 included 45 [drive-base contracts](DRIVE_BASE_INTEGRATION.md#verification), including the
[greeting-led intention contracts](CONVERSATIONAL_INTENT_PLAN.md) and the
[prompt-caching repair](PROMPT_CACHING.md), plus 48 new
[servo/operator/robot contracts](SERVO_INTEGRATION.md#verification) and 20
[LED contracts](LED_INTEGRATION.md#verification-and-remaining-acceptance).
Four additional V3 tests cover cooperative legacy-supervisor registration,
acknowledged release, timeout and restart rejection.
Three additional talking-motion contracts cover the live-feedback repair: missing
head/elbow/wrist channels, independently repeating lanes and pulse-arrival drain.
Six additional idle/elbow tests cover bounded random motion, quiet scheduling,
preemption, microphone holds and lifecycle shutdown.
Prior counts in linked documents describe their dated checkpoints.

September 20: [audience continuity and unheard-lull recovery](LIVE_RUN_CONVERSATION_REPAIRS.md#september-20-audience-continuity-and-unheard-lull-recovery)
now settle the full camera audience before new proactive work, preserve supported
named presence across spatially continuous track replacements for general speech,
and allow one paced retry of an unheard camera-cancelled lull. Prompt text and
identity/enrollment policies are unchanged. Synthetic contracts and recorded-camera
metadata were checked before the solo retest below.

Subsequent [solo retest](LIVE_RUN_CONVERSATION_REPAIRS.md#solo-retest-evidence): greeting
plus two proactive contributions completed, with no audience cancellations and no
playback underruns. Quiet/resume executed successfully; later silence was explicitly
model-selected. Live retry recovery was not exercised. Repeated visual remarks,
roughly 5.85-second first-audio latency on two direct replies, and missing conversational
intentions remain open; group acceptance is unchanged.

## Acceptance and defect investigation still open

- Live enrollment, alternating speakers, wrong-person assignments and abstention,
  including recognition across launches and room/device changes. Successful
  recognition in individual runs is progress, not broad group acceptance.
- Missed speech under difficult acoustic conditions and combined model/camera load.
  The historical raw-input/VAD failure is not declared fixed by later successful runs.
- Interruption and playback behavior after the latest repairs, including long replies
  and unreliable network conditions.
- Proactive timing, welcome participation, restraint, repetition, humor and visual
  description/correction quality with varied real scenes.
- End-to-end latency, tail latency, memory use and playback under the robot's base
  Apple M2 / 16 GB workload. Measurements on other Macs do not certify that target.

[Proactive stage 4](SOCIAL_ACCEPTANCE.md) is this live acceptance work, not another
coding slice. Failures found during acceptance can require scoped code fixes.
Synthetic tests, hosted synthetic-image probes and live hardware evidence remain
separate categories.

## Future coding requiring separate scope

| Future capability | Boundary of current implementation |
| --- | --- |
| Public installer and optional hardware configuration | Future installer built around existing `local/settings.toml`, independent optional capabilities, clear missing-device behavior, selected dependency/model downloads and optional service setup. No new settings or installer implemented. [Public-install plan](PUBLIC_INSTALL_PLAN.md) |
| Physical motion and expression | [Servo integration](SERVO_INTEGRATION.md) includes explicit live composition and motion/enrollment guards. Physical commissioning, obstruction feedback, live manual-takeover acceptance remain. Finite model-selected physical directional looks and gestures are implemented. Explicit requested head turns, all-joint poses, addressee gaze while talking and idle face/room looks are implemented; object-grounded autonomous gaze remains pending. Base motion followed by a fresh camera question is implemented through [drive_base](DRIVE_BASE_INTEGRATION.md); since October 24 he talks while he rolls (visor only; simulated, not yet run on the robot). |
| Continuous speech/motion coordination | Playback-driven talking motion shares the servo owner; synthetic checks cover actual audio start/stop and failures. Live validation, richer V2 expression, word-level alignment and continuous gaze blending remain. |
| Live tracked-object attention after movement | Target/version contracts exist in simulation. Physical directional looks and settled captures are implemented; tracked room-object gaze and mechanically verified arrival remain pending. Current-camera descriptions do not supply those controllers. |
| Optional vision extensions | Adaptive image detail, general inspection-request coalescing and supported cross-session visual association are future options, not missing requirements of the completed core. Exact-image description reuse already exists. |
| Motion-aware proactive noticing (partial implementation) | Commanded head/base motion, settling and bounded returning-view suppression are implemented. Independent subject motion, robust object continuity and unknown/manual camera movement remain future work. [September 17 direction](PROACTIVE_CONVERSATION.md#future-idea-motion-and-new-arrivals-as-attention-cues) |
| Room navigation | Built November 22 overnight, in software only ([plan and what was built](ROOM_NAVIGATION_PLAN.md#what-was-built-november-22)). It has spots with photos by direction, passages learned from every trip, rooms by spot or direction, `go_to` by map, by sight or by someone's directions, asking the way, a map per building by router hardware, and his own moves kept out of doorways. Checked with synthetic views and in the simulated base, plus the real model on a database copy; two independent reviews' repairs are in. First real trips November 24 (runs ab1cd64f, d085dc5f): workshop to kitchen to living room by directions worked; the way back failed ([what happened and the repairs](ROOM_NAVIGATION_PLAN.md#november-24-runs-and-repairs)): spots known from any direction, rooms as areas, stricter joining, trusting directions, map trips going on by sight, and camera depth beside his path while rolling. The repairs are checked in software only; accuracy is unmeasured. There is no floor plan. |
| Compass heading | The drive base publishes raw QMC5883L magnetometer counts; V2's calibrated, current-gated compass fusion (`hardware/compass.py`, calibration file) is not ported. V3 uses gyro yaw only. |
| Owner-requested companion features | Jeopardy landed October 26 ([details](JEOPARDY.md)); room exploration; the September 18 “Do you ever think” long-lull thought experiments landed October 23. Voice impressions landed October 6 ([details](IMPERSONATION.md)), impressions of his own as goal beats October 23, and interest news October 11 ([details](OBSERVATION_SOURCES.md)). Purposeful motion is implemented in software ([drive base](DRIVE_BASE_INTEGRATION.md)); room recognition and an explore goal landed October 11 ([rooms](ROOM_RECOGNITION.md)); maps and localization are not. General news/proactive inputs already exist; these extensions remain future work. [Feature roadmap](FUTURE_FEATURES.md) |
| Wider roadmap | Games, physical LEDs, richer relationship/biography systems, semantic memory search and offline conversational providers remain separate future work. The dashboard's Memory Banks editor and typed input were not ported ([dashboard](GUI.md)). |

Mouth-motion/active-speaker research is not an active implementation task. The user
declined that experiment; no mouth-motion model or enrollment dependency was added.

## Reading the historical plans

Use this checklist for current completion status; use each feature document for
contracts, design rationale and dated evidence. The initial program's numbered
slices and the proactive plan's numbered stages are separate sequences. In
particular, the initial program's deferred expansion must not be confused with
proactive stage 5, whose news/weather/scene inputs are implemented.

September 17 reply-time face context: fresh cached `current_view` is separate from
speech-time attribution/enrollment evidence; 405 blocked-I/O tests pass. Live
acceptance pending. See [face timing evidence](FACE_DISTANCE_FIX.md#reply-time-face-evidence-september-17).

September 17 scoped object/photo addition: paced RF-DETR Nano ONNX detection and
file-backed named photographic memory are implemented and enabled locally. The
shared model can inspect/compare, teach, correct and forget pet/object references.
413 blocked-I/O checks and bounded camera/hosted/load probes pass their documented
contracts. Individual-animal accuracy, ambiguous spatial references and full live
conversation acceptance remain limited; no dedicated room model was added. See
[implementation and evidence](OBJECT_PHOTO_MEMORY.md).

Photo-memory follow-up: 417 blocked-I/O checks pass with explicit save/defer teaching,
source-name checks, additive notes, and multi-pet overview rejection. Saved-photo
hosted checks still misidentified the dogs despite fresh inspection; reliable
individual-animal recognition remains open. See the
[handling follow-up](OBJECT_PHOTO_MEMORY.md#teaching-and-correction-safeguards-september-17-follow-up).

User-requested [Luna comparison](LUNA_COMPARISON.md): saved-photo trials completed
with isolated galleries and silent output. Luna was cheaper but slower in the small
paired test and failed a breed-update acknowledgment; production remains Mini/low.

The subsequent [Terra trial](LUNA_COMPARISON.md#terra-follow-up--september-17)
completed the same five saved-photo turns with successful breed persistence and
fresh inspections for both correct recognition answers. Median text completion was
3.27 s; estimated cost was $0.18589, about 2.9 times the Mini trial. This remains a
small provider comparison, not live acceptance; the production model is unchanged.

Latest [live-run conversation repairs](LIVE_RUN_CONVERSATION_REPAIRS.md) address
presence-driven greeting cancellation, interrupted intent speech and transcript
interpretation. [Model-selected JSON timing](NEXT_CONVERSATION_SCHEDULING.md) is now implemented
through all three agency software increments. Acoustic and live playback acceptance remain pending.

September 18 [prompt-caching repair](PROMPT_CACHING.md): per-turn identifier enums in
transmitted tool schemas had left every tool-enabled request uncached. The adapter now
sends a static tool list with `allowed_tools` and grounds returned identifiers locally.
A paid synthetic probe measured 11,008 of about 12,400 input tokens cached per primary
call. Hosted semantic suites and live conversation have not been rerun on this change.

September 19 [persona consolidation](PERSONA_REWRITE.md): the conversation prompt was
rewritten from 423 to 242 lines with one priority order, the owner's rulings on names,
appearance, intentions and unanswered questions, and the request context moved after the
history. An invalid intention note no longer fails a turn, and unknown identifiers are
rejected by the state owner rather than the adapter. Paced hosted suites scored 141/168
against 135/168 for the previous prompt, as development evidence only. 467 blocked-I/O
checks pass. Live conversation has not been rerun.

September 27: all-joint model tools and animation argument repair pass 597 synthetic blocked-I/O checks. No new live hardware or hosted-model validation; clipped transcription remains unresolved. See [servo evidence](SERVO_INTEGRATION.md#september-27-all-eleven-model-selected-joints).

September 27 [first floor run repairs](DRIVE_BASE_INTEGRATION.md#first-floor-run-and-repairs--september-27): wide-angle camera calibration, seated-person approach distance, 1 s pre-speech buffer, audible speech finishes unless explicitly stopped, and head gaze toward the addressee. Synthetic checks only since the run.

September 27 [drive base](DRIVE_BASE_INTEGRATION.md): 645 blocked-I/O checks pass with a simulated ESP32. Paced hosted probes: gpt-5.4-mini planned 16/20 synthetic cases; with the geometry-triggered gpt-5.6-terra route planner, 19/20. No wheels moved; the floor test awaits the owner.

September 27 greeting-cutoff repair: 600 blocked-I/O checks pass. General proactive intent replies now finish across face-track changes after audio starts; pre-playback audience validation and targeted-question cancellation remain. Tests use synthetic audio/camera providers through the production runtime validator. No live hardware or hosted calls; audible acceptance remains pending. See [cutoff evidence](PROACTIVE_IMPLEMENTATION.md#september-27-greeting-interrupted-by-face-track-churn).

September 27, floor-test day: repeated live runs on the robot with wheels, radar,
servos, LEDs and camera. The findings and repairs are recorded in [drive base](DRIVE_BASE_INTEGRATION.md) sections from
"First floor run" to "Talkative arrivals":
- vision seek and door approach, path-aware clearance, detours and the hallway
  no-reverse rule;
- the continuous approach, motion sounds and arm/head drive stance;
- wrapped stop phrases and never answering noise transcripts;
- brief arrival reports, live base status and idle head looks.
Also a startup crash, where startup clips were fed whole and hit the playback drain
timeout, is fixed by streaming them in pieces with one-time microphone recovery.
729 blocked-I/O checks pass. Changes after the last floor run are synthetic only.

October 1 firmware deployment follow-up: owner-authorized upload of
`0.2.4-current-unplug` completed with verified hashes and matching live hello.
Stationary telemetry kept charging locked at 14.367 V / 6 mA. Battery menu service
restored and serial ownership confirmed. This supersedes the unflashed status
above; physical unplug latency/gamepad acceptance remains pending. No movement
or charge assertion was commanded.


October 10 owner-directed firmware deployment: `0.2.7-fr-disabled` disables the
faulty front-right radial on mux 5 (unavailable, not a fabricated clear reading).
Full Bluepad32/gamepad/motors/radial/matrix build and upload verified; 26 isolated
sensor/battery regressions pass. Stationary hardware: 139 frames with `fr_radial=-1`,
seven other radials online, matrix ready, Bluepad32 ready, zero motor duty. Battery
menu restored. Floor driving/gamepad interaction and hardware repair remain open.
See [firmware evidence](DRIVE_BASE_INTEGRATION.md#front-right-radial-firmware-disable--october-10-2026).


October 10 matrix floor follow-up: owner-confirmed close floor returns now use
measured rejection thresholds in the bottom two rows, superseding the >=250 mm
geometric lower bound there. Firmware `0.2.8-matrix-floor` built/flashed with all
four flags and hashes/version verified. 26 isolated native regressions pass;
53-frame saved replay removes 42 close-floor blocks. Stationary live capture:
57/57 matrix frames give clear host path at 3.5 m; firmware front pair 3500/3500,
zone CLEAR, radial remains disabled, Bluepad32 ready. Battery menu restored.
No drive/gamepad interaction test; floor-range low objects remain indistinguishable
in those two rows. [Evidence](DRIVE_BASE_INTEGRATION.md#matrix-floor-calibration--october-10-2026).

October 12 bookshelf turn repair: an approach turn with something close behind now banks
forward instead of spinning. A spin making no headway for 2 s is stopped, and a refused or
stalled spin banks before it backs up or gives up. Turn traces now carry clearance.
1117 blocked-I/O checks pass, on a simulated base only; the live retry from the bookshelf
spot is pending. [Evidence](DRIVE_BASE_INTEGRATION.md#october-12-evening-a-spin-into-the-bookshelf-behind-him).

October 13 live-run repairs (session `332b0133`, Bret alone, about 17 minutes). Navigation:
camera-chosen route turns and sensor detours now bank or back up to earn room when a spin is
refused (the "go right around the couch" turn was refused at 0.55 m and the approach gave up
1.7 m short); a back-up's receipt says why; refused moves and turns are logged with clearance.
"Face me" is a wheel turn, never a head pose. Conversation: a planned beat sharing a five-word
phrase with one of Rex's last six lines gets one rewrite (exact repeats were the only check);
beats must not remake a point a reply already made, narrate the plan, or revive Rex's own
confused remarks (the "command-post" line came from the 18:35 session's memory). A new
`shut_down` action takes the normal exit for any wording of the request, on human turns only.
Impression scripts may not be empty; a line Rex asked for is performed, not taken as an
introduction; loose plan dates save as callbacks; rejections are explained without reason
codes. `neck_up`/`neck_down` drive the head-lift pole to its measured limits. Recognized
clean speech now grows a saved voice ([rules](CORE_OPERATIONS.md)); Bret's had stayed at
three enrollment clips. 1128 blocked-I/O checks pass, synthetic only; no hosted model,
saved audio or hardware was run. Prompt-rule effects and live navigation remain unverified.

October 13 planned-beat repair (owner: "probably the worst feature so far"). Live, beats were recited from
the plan almost word for word and often ran after the conversation had moved on. The planner now writes
short directions (under 25 words, no ready-made lines) with at most one question beat per plan and marks
`follows_previous` follow-ups. Code: a follow-up is dropped when its setup never landed; a beat talked over by
a real turn is dropped rather than retried; a beat may not stack a question on Rex's own unanswered one (one
rewrite, else the beat is let go); a beat may be let go with `remain_silent`. When people spoke after a beat
was planned, the beat model sees their latest words beside the beat and decides whether it still fits.
Paid probe `tools/check_agency_beats.py` (fictional Sam, real reply model and planner, synthetic audio, fake
clock) replays the October 13 conversation shape. Before (2 runs, 14 beats): 5 beats mostly recited, about 5
off-topic. After (final arm, 3 runs, 21 beats): 11 spoken, none mostly recited, 0–1 off-topic, 10 let go, no
repeated phrases. About $2 of hosted calls across all arms, estimated from returned usage. Text only; live
timing, interruptions and the owner's judgment are untested.

October 13 (late) live-reaction repair, from session `8f94717a` (Max held for minutes, never noticed;
long silences; no interests or news). Animals: a dog or cat settled in view for 2.5 s (cat/dog label
flicker and short dropouts count as one sighting) starts a `pet_arrival` moment after people and before
goals, at most every 5 minutes: one look against saved pets, then a greeting by name or a playful "is that
Max?". A pet stays targetable for 10 s between flickering detections, so teaching "This is Max" no longer
fails as ObjectTargetExpired. A look that tries to save without a name now answers in words. The planner
sees saved pets and the detector caveat. Silences: silent moves always run and a spoken beat may be let go
only after people spoke since it was planned (13 of 22 beats had been dropped); talking to a pet holds Rex
quiet 20 s, not 120 s; after 45 s without speech the planner opens something new, most personal first
(news about their interests, their interests, general news). Bret's astronomy and camping facts had never
been marked as interests, so no interest news was ever searched; the new `r3x profiles mark-interest`
command marked both (revisions 64–65), and stated likes now prefer `remember_interest`. Paid probe
`tools/check_agency_beats.py --scenario quiet_then_dog` (fictional Sam, drawn dog picture, fake news):
2 final runs, 5–6 lines in five quiet minutes each, interest news and general news both used, the dog
greeted with Max's name both times, never called a cat. Conversation scenario: 0 recited, 0 off-topic.
Synthetic pictures cannot show whether Max is recognized from a real camera frame.
