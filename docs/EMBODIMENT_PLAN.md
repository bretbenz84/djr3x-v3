# Rex's body language and attention

December 12, 2026 · V3 design and implementation plan

**Goal.** With the sound muted, a viewer should be able to tell whom Rex is
addressing, what caught his attention and how he took the news. Keep enough
unhurried movement to make him feel alive. Let an important gesture have the
stage to itself.

The [preference plan](REX_PREFERENCES_PLAN.md) proposes how Rex's own tastes
could influence which reactions he chooses and how those tastes could evolve.

## Arms during a reply

December 15. The same delivered feeling that shapes the head can give a reply
one arm accent across streamed phrases. A subtle expression reduces travel.
The arm starts from its current position. Quiet delivery and held joints take
priority. The first values need a live viewing.

| Feeling | What to watch for |
| --- | --- |
| Amused | A short throttle bounce with a brief pause. |
| Proud | A larger, longer lift, separate from the occasional hero flourish. |
| Warm | A small, gentle movement. From low rest only the elbow moves. |
| Deflated | A raised throttle sinks and stays there for idle to take over. A low one stays low. |
| Delighted | The existing single hero hand accent. |
| Skeptical or offended | The head carries it and the arms stay quiet. |

[Ordinary speech and idle](SERVO_INTEGRATION.md#december-15--arms-during-conversation)
stagger the arms. Short lines give one hand time to lead, longer ones let
the other answer. These movements use phrase timing.
They do not track individual words or infer a mood from the transcript.

## Groundwork in the code

| Moment | What changes in this slice |
| --- | --- |
| Someone just spoke | [FaceTurns](../src/r3x/gaze.py) keeps their matching visible face through the existing six-second window, even if the group seating timer expires. The next speaker can take over immediately. The old dwell clock keeps running so the others get their turn. |
| Rex is listening | [IdleMotion](../src/r3x/idle_motion.py) drops a scheduled or lingering glance on the next gaze update during the listening cue or recent speaker focus. A centered neck stays centered. Without a face the listening cue defers room scans. Pitch, tilt, lift and hands can still move. After engagement, a fresh glance interval begins. A requested look retains priority. |
| Rex begins a speaking cycle | [Talking motion](../src/r3x/servo_poses.py) first aims at the available gaze anchor and allows 0.55 seconds of dwell after pulse arrival. Ordinary emphasis follows. Playback never waits for a motor. A short line can end before the head arrives. |
| A phrase starts with `[whispers]`, `[sighs]` or `[exhales]` | [OutputOwner](../src/r3x/output.py) uses the leading filtered tag at playback. Talking motion sends no decorative arm, wrist or finger targets and keeps a steady neck bearing. Without a bearing it uses the current neck position. The visor and small head accents continue. An explicit performance can still take over. The next ordinary phrase loses the quiet cue. A delivered expression can still shape it. |

[SpeechPosture](../src/r3x/servos.py) packages the neck aim, pitch, existing pride
flair, quiet cue and sampled feeling in an immutable snapshot carried by each
versioned talking request. Each cycle can sample the feeling again. A gesture can interrupt it and playback can resume with the same
quiet cue. No new thread, model, prompt, setting or firmware is required.

[Live wiring](../src/r3x/app.py) uses the state owner's conversational speaker ID
for both speaking and idle gaze. A game player can take priority without continually
resetting the glance timer. The existing direction and largest-face fallbacks are
still estimates. An inferred speaker remains inferred. No gaze decision writes
speaker evidence or confers permission to learn.

**Limits.** The dwell and
choice of quiet tags are first tuning choices. Quiet suppresses new decorative
commands and cannot guarantee a previous move has physically stopped. Natural
glances and unguided room looks still exist outside engagement. No new camera
analysis, radar reaction, automatic wheel turn or editor ships in this slice.

## Emotional posture implemented December 12

The existing conversational gesture or spoken-result expression selects the
feeling. Its last movement eases toward a less pronounced pose. A successful,
validated gesture receipt lets [CoreState's embodiment state](../src/r3x/embodiment.py)
carry the feeling through the rest of the reply and into idle. A direct
`set_robot_pose` demonstration still returns to its starting position.

| Model expression | Speaking posture | Idle recovery |
| --- | --- | --- |
| `skeptical` | Small head tilt and lowered chin, visor at the narrow end of its speaking range. Arms rest. | The tilt and visor relax while gaze stays available. |
| `wiggle` (delighted) | After the playful wiggle, Rex stands taller with a more open visor. A free hero elbow and wrist get at most one accent during ordinary speech. | Poker movement can continue while height and visor ease toward normal. |
| `deflated` | Lift and chin stay lowered, visor droops and a raised throttle sinks. | The head gradually comes up. Decorative arm movement resumes after recovery. |

The existing `subtle` intensity halves the offsets. There are no additional
model requests. Neither speech keywords nor facial observations set a feeling.
The finite squint can obscure the camera briefly. The sustained visor targets
stay within the existing speech range. A short line may end before the hand
accent can run. Quiet delivery suppresses that accent.

The first tuning uses a two-second hold after the output worker finishes,
then four seconds of decreasing strength, with a 45-second ceiling from gesture
delivery. Motion samples this on existing cycles. Delays, missing frames, held
channels or a long movement can skip part of the fade. The next gesture
supersedes the previous one. A different reply's playback, cancellation, a
failed delivery or a new session clears the associated state. A stale receipt
cannot bring it back. Listening, a deliberate look, still mode and camera
settling take priority over expressive idle. No recovery motion runs on a
timer of its own.

The trace records a `posture` row for each phase of a lasting feeling:
`started` when the gesture is delivered, `speech` and `idle` the first time
each mover reads it, `released` when the reply finishes, and `ended` with the
reason (`faded`, `ceiling`, `another_reply`, `new_gesture`, `playback_failed`
or `cleared`) and how long it lasted. A read shows the mover saw the feeling.
It does not confirm the joints arrived.

[Blocked-I/O checks](../tests/test_embodiment.py) cover simulated pulses, a
multi-phrase reply, subtle intensity, recovery, supersession, failed playback,
held joints, stop and restart. Live timing, visibility of each emotion,
camera framing and microphone interference still need supervised evaluation.

## Choosing the feeling — December 12

In 19 saved December 1–12 sessions, the model chose skeptical 58 times in
148 gesture proposals. Of the 76 successful gestures that would carry a
posture under today's rules, 44 were skeptical and 26 were laughs. These
are controller outcomes. The logs cannot say what a viewer saw.

The [gesture tool](../src/r3x/semantics.py) used to suggest skeptical for
a dry jab and for receiving a friendly dig. Both reply providers now ask
how Rex took the moment. He can sound dry while delighted, proud or a little
hurt. Skeptical is for real doubt. Relevant opinions and private rapport
can color his reaction. Someone in distress comes first.

When the latest expression occurs at least twice in the last three successful
head expressions from the session's eight recent gesture receipts, the reply
gets a short reminder to consider another feeling. Failed and cancelled
attempts do not count. A repeat is fine when it fits or someone asks for it.
The same model still chooses the words and gesture in one generation.

## Voice and body timing implemented December 12

[OutputOwner](../src/r3x/output.py) reads explicit delivery tags at the start
of each filtered speech phrase. The voice receives the tags as before. The
body cue starts only at the playback callback. A phrase that fails before
playback produces no tag-driven movement. There is no extra model call.

| Leading tag | Performance |
| --- | --- |
| `[laughs]` | Two small head lifts with a lighter second beat, an opening visor and a return to the listener. |
| `[mischievously]` | A conspiratorial pause and tilt, a small glance toward the side with more neck travel, then back to the listener. |
| `[sarcastic]` | Hold a restrained skeptical posture at 80% strength, with hands quiet through the phrase. |
| `[excited]` | Use the delighted posture at 85% strength. Share its one hero-hand accent per turn, even across streamed phrases. |

Among consecutive leading tags, a whisper, sigh or exhale keeps movement
quiet. Otherwise the first supported movement cue wins. Tags after spoken
words still go to the voice. `[curious]` and `[snorts]` remain voice-only.
The four new cues expire with the phrase. They supply no lasting feeling,
gesture receipt or light command.

An explicit performance takes priority. A gesture arriving during playback
can cut an accent short. Giving speech motion back to the line never restarts
the opening laugh or glance. A delivered posture takes precedence over a new
vocal cue. Requested holds still apply, and speech beside a drive uses the
existing visor-only path.

Timing is aligned to the start of audio for a phrase. A short phrase can end
before the planned beats finish. Longer phrases get one laugh or glance,
then restrained talking motion. [Synthetic tests](../tests/test_vocal_motion.py)
exercise the production speech and servo paths. The perceived alignment with
ElevenLabs and mechanical travel remain unmeasured.

## A reaction can be the whole reply — December 12

When a person makes a remark that needs only a reaction, the reply model can
call `react` with one field, `phrase`. It can choose one to four words (up to
40 characters) such as “Wow!”, “I see”, “How rude!”, “Aww”, “Ha!” or “ha ha ha ha”.
The tool groups examples by feeling and leaves room for Rex's own wording.
For a wordless reply it can choose `[chuckles]`, `[laughs]`, `[laughs hard]`, `[sighs]`, `[snorts]`,
`[groans]`, `[gasps]` or `[gasps dramatically]`.
The one longer exception is “I've got a very bad feeling about this!” when a
harmless scheme sounds doomed. The existing signature-line record makes it
available again two hours after playback, even across restarts. A failed
attempt leaves it available.

OpenAI and Claude each get their own instructions. No extra generation, follow-up
sentence or automatic response to a keyword is involved.

Ordinary words go through speech as written. A synthesized sound sends the tag
followed by " ..." to ElevenLabs, which refuses a tag with no text after it
(first live run: three laughs were never heard). A reaction said before plays
from disk in his own voice. Startup fills missing non-laugh sounds. Sighs keep movement
quiet. The other sounds use ordinary speech motion. No separate gesture is
requested. Completed audio records the tag name in `completed_reaction` and
returns gaze to the listener when available. The next turn gets a note about
the sound without adding words to the transcript. Failure or interruption before completion
gets no such note.

[Automated checks](../tests/test_reactions.py) use scripted provider responses,
synthetic playback and a motion stand-in. The earlier 278-session replay predates
this tool. In the first live run OpenAI chose it three times, all
`[laughs]`, and for "Guess what." chose a sentence; its note now covers a setup
waiting for his cue.

### Laugh library

Run `.venv/bin/python tools/pick_laughs.py` with the dashboard dependencies.
Each page groups five auditions by the intended sound. Listen, check **Keep**,
choose a different feeling if needed and click **Save all pages**. Unchecking
a take removes it from rotation. Each recording belongs to one style at a time.
Playback in the picker never starts the robot or calls a service.

The [library](../src/r3x/laughs.py) reads the reviewed mono WAVs and
`assets/audio/laughs/choices.json`. The picker can also hear local auditions
under `local/cache/laugh-auditions/`. Its saved choices in
`local/cache/laugh-library.json` override the shipped list. Both lists tie
each assignment to a digest of the audio. Replacing a clip requires review.
The running program reads changes on subsequent turns.

The reply model chooses a single sound through `react`. Its instructions
consider the joke, the relationship and whether a laugh is welcome. A story
about distress can deserve a serious response even when the speaker laughs.
The three standard laugh tags remain available in speech. The other thirteen
are standalone only and offered only with reviewed audio in Rex's own voice.
The state owner checks the offer. Playback checks the recording again.
There is no extra model request, keyword trigger or automatic laugh at a
human laugh. Spoken “Ha!” and laughter embedded in speech keep the TTS path.

| Choice | What Rex means | Movement at audio onset |
| --- | --- | --- |
| `[amused exhale]` | Barely amused | Small chin dip |
| `[chuckles]` | Quiet enjoyment | Light bob |
| `[laughs]` | That landed | Two lifts |
| `[laughs hard]` | Very funny | Higher rock back and rebound |
| `[laughs uncontrollably]` | Losing composure | Back, forward, two uneven rebounds |
| `[laughs playfully]` | Playful delight | Two small alternating tilts and a settling beat |
| `[snort laughs]` | A surprise punchline | Dip and pop up |
| `[laughs fondly]` | Affection | Gentle lean and rise |
| `[laughs knowingly]` | An inside joke | Small tilt and an eye wink with LEDs |
| `[snickers]` | Suppressed mischief | Side glance and dip |
| `[laughs diabolically]` | Theatrical villainy | Narrow visor, rising chin, rock back |
| `[laughs smugly]` | Pleased with being right | Hold the chin high |
| `[laughs incredulously]` | Amused disbelief | Recoil and tilt |
| `[laughs nervously]` | Apprehension | Short look away and back |
| `[laughs sheepishly]` | Caught out | Lower head and glance away |
| `[laughs with relief]` | A worry has passed | Rise and settle |

Each group shuffles independently across restarts. Selection reserves a take
even if interrupted. Only completed audio counts as a reply. A single take
can repeat. Big laughter can use regular laughter if no big takes remain.
Speaking modes and borrowed voices use live TTS for the basic laughs only.
Motion uses the existing playback, hold and cancellation rules. Short audio
can interrupt an accent before it returns to gaze. A standalone sound alone carries no mood
change. A completed round of shared laughter can leave him happier.

## Session mood

December 17. [Mood](../src/r3x/mood.py) lives in CoreState for one run. A reply or
gesture can propose `feeling_after` after its text. It can be happy, excited,
affectionate, disappointed, bored, lonely or settled. An ordinary line with no
proposal softens the previous feeling by 0.2. A proposal changes the feeling or
strengthens a matching one by 0.55, capped at 1. Settled clears it. These are
initial tuning choices. The state owner checks the line against completed audio.
No mood change follows failed, interrupted or text-only output.

Each completed shared laugh raises happiness according to the clip delivered.
Ordinary laughter adds 0.35, a hard laugh 0.5, an uncontrollable laugh 0.65 and
a chuckle 0.25. An invitation or microphone detection alone adds nothing.
The next planner and reply see the feeling, a qualitative strength and its source
in `right_now.rex.mood`. No mood model or additional generation runs.

The idle owner blends its ordinary head lift toward the corresponding posture and
adjusts movement energy. Strong happiness uses delighted lift. Gaze, deliberate
expressions, listening, held channels, waiting for an answer and still mode retain
priority. No new movement lane runs. See [live checks](INITIAL_TEST_PROGRAM.md#session-mood-and-thinking-aloud).

## Camera and microphone agreement — December 12

The early voice reflex and the reply use the [same visual selection rule](../src/r3x/gaze.py).
December 20 update. With recent company, a lone face more than 25° from a
forward voice can be a listener. The head can aim at the sound instead.
Without a usable forward bearing a group reply holds its aim unless the
target is recognized. A reply to a known speaker excludes faces matched to
other people. With multiple faces an observed bearing must be within
25° of the nearest face and at least 10° closer to it than to the next.
A distant or tied bearing leaves the neck where it is. An attributed
speaker or game player visible at reply time takes precedence.

A face frame older than 1.5 seconds or captured before the head settled
can block an audio turn while the camera still reports it. It cannot
supply an aim. When the camera reports no faces, the original microphone
fallback applies. This may delay a turn toward someone speaking off camera
while a bystander is visible. Test that tradeoff in a group. No bearing
or face selection here changes identity, learning or wheel motion.

## Following movement after the couch test — December 12

A self-chosen tilt now carries the lean for three seconds while idle gaze
continues following faces. A requested pose or a deliberate directional
look keeps its existing hold. A large framing error takes priority over
a scheduled social glance. For a face displaced vertically by at least
20% of frame height, Rex corrects 80% of the estimated pitch error.

Talking motion checks for a fresh face at the start of each motion cycle.
A matching face can update pitch and neck together. With no identified
target and no group evidence, a single fresh face can supply both even when the mic disagrees. A later cycle without usable evidence retains its previous aim.
This does not interrupt a cycle in progress.

The [servo negotiator](SERVO_INTEGRATION.md#december-12-negotiating-servo-conflicts)
replaces the initial 250 ms gesture lock wait. A gesture can reserve the
next turn while idle movement yields. Audio need not wait for that move.
Cancellation, expiry, requested poses and drive constraints still apply.

## Returning to the listener implemented December 12

After completed audio, the next free idle phrase gives the head priority.
[ReplyFocus](../src/r3x/gaze.py) lasts 2.5 seconds after an ordinary reply
and eight seconds after a fully delivered question tool or a spoken line
ending in a question mark. These are initial timings. Punctuation affects
gaze only. An ordinary question creates no pending question in memory.

Rex looks for the requested face track or addressee, then uses the speaker
of this turn when no target was specified. With no target information he
can follow a single visible face. A missing specified target or an ambiguous
view leaves his neck where it is. Only fresh camera observations can adjust
his aim. Looking at someone never establishes who spoke.

During the wait he can lean slightly, nod and vary lift as the arms settle.
Room scans, spontaneous side glances and peripheral distractions wait.
Sustained speech and stop release focus. Silence lets the usual gaze resume.
Requested looks, held poses and game turns keep priority. No extra generation
or playback delay is required. The cue starts after playback, so precise
timing on a punchline and physical eye contact still need evaluation.

## Quiet movement and thinking implemented December 12

When the arms settle, the head keeps moving. At normal idle the head
comes due every 0.75–1.4 seconds. Small drifts use less neck travel.
A part coming due means it can join the next free movement, so a longer
phrase can delay it. After the energy of speech fades, the hero and
throttle arms take separate turns. The poker arm keeps its flowing sway
with longer rests between bouts. There is no scheduled whole-body freeze.

Unprompted room scans now come due every 10–18 seconds at normal pace,
with social glances away every 7–13 seconds. Fresh peripheral activity
still has its own priority. Someone speaking, an explicit hold, camera
settling or other work can still interrupt idle motion.

While Rex waits for the first model output on a person's turn, a long
wait can soften the listening tilt on the same side, with tiny variations
in lift. The cue requires at least one second of waiting and yields to
the existing three-second listening pose. It keeps the neck bearing and
ends on the first output, failure or cancellation. No extra call or delay
is added. Check the rhythm and microphone impact on Rex before tuning.

## Peripheral attention implemented December 12

For example, a dog appears on Rex’s left while the room is quiet. If the
detector sees it again, Rex can tip his head and glance left. After the
camera settles, he checks once and turns back. Someone speaking can take
over at any point. Rex can explain what caught his eye without volunteering
a comment or claiming he recognized the dog.

**4A. Choosing a target.** [PeripheralAttention](../src/r3x/peripheral.py)
compares anonymous boxes from the existing camera and object workers.
It needs two distinct frames. A newly appearing face or pet can qualify
after the view has stabilized. Other objects need a consistent track and
at least 9° of horizontal displacement. The target must be at least 21°
off center. Faces take priority over pets, then other objects. Movement
wins over arrival within a group. Recalled pets, TV and laptop boxes,
stale observations and frames during camera motion are excluded. The
first half second after a reframe is ignored. Repeated polls of one frame
cannot strengthen a cue.

The normal interval between distractions is at least 12 seconds, scaled
by the selected idle pace. A similar target in the same part of the room
waits a minute even if the detector renumbers it. No image, name or
speaker evidence is saved by this feature. It adds no model call.

**4B. Glance and return.** [IdleMotion](../src/r3x/idle_motion.py) can
use its next free phrase for a head turn of up to 22°. Listening, recent
speech, requested looks, held head poses, expressive recovery, stillness,
a game or driving take priority. Only a completed neck command schedules
a return. After 0.85 seconds a fresh detection near the target can end
the glance. Otherwise Rex waits up to 1.3 seconds for faces or 2.1 seconds
for objects, then restores the earlier pose. If a face was near center
beforehand and exactly one face is now near that bearing, he can adjust
the return toward it. This establishes no identity. A newer command or
interruption cancels the return. It expires after three seconds.

The trace records `peripheral_glance` with the cue, bearing, age and
controller receipt for each attempted phase. `peripheral_recheck` records
whether a nearby detection and a return face were available. The
[synthetic tests](../tests/test_peripheral.py) exercise these decisions.
The thresholds need room testing. Detector boxes can miss small movements,
confuse similar targets or pick up faces on a screen. Rex cannot detect
activity beyond the camera frame this way.

## Replay of saved sessions — December 12

[`tools/replay_body_language.py`](../tools/replay_body_language.py) re-makes each
body-language decision from what the camera and microphones logged, using the
production rules in [gaze](../src/r3x/gaze.py), [peripheral](../src/r3x/peripheral.py)
and [embodiment](../src/r3x/embodiment.py). No robot, model or network. It is open
loop: the head is not re-simulated, so a decision's effect on later frames is not
modelled. Sessions before December 12 did not log the neck angle; it is taken as 0,
which matters only where a voice direction is compared with a face.

Over 278 sessions (26.5 hours, 2,840 replies played):

| Question | Result |
| --- | --- |
| Where a reply looks as it starts | The only face in view 33%. The speaker's recognized face 16%, plus 1% recovered on the same track. Head stays put because the camera had not settled 20%. Nobody in view 18%. One of several faces 9%. Stays put because the voice was unclear 3%. |
| A known speaker has no matching face and a face is selected | 129 unidentified faces (4.5% of replies), zero different recognized people. The unidentified faces could include the speaker. |
| Back to the listener after a line | Found in view 63% of the time, median 0.4 s after the line. |
| Glances at the edge of his view | 69 in 4 quiet hours (17.3 an hour). 56 arriving faces, 11 arriving dogs, one moving face and one moving dog. On the second check the target was still there 31 times. |
| Lasting postures, first three | Skeptical 104, delighted 63, deflated 4. |
| Voice tags that cue movement | 46 in 6,173 phrases. |
| Two or more recognized people in view | 0.7 minutes in all. Group gaze cannot be judged from these logs. |

The original count of 169 included 40 successful same-track recoveries. Replay now
separates those matches, unidentified faces, and different recognized people. The
timing window for multi-phrase replies runs from first playback through delivery,
including pauses. A face available to aim at does not establish physical eye contact.

What changed because of it:

- **A face keeps its name through a recognition flicker.** For aiming only,
  [TrackNames](../src/r3x/gaze.py) carries the name last matched on the same camera
  track for ten seconds, unless another face has that name now. It recovered the
  speaker's face at 40 reply starts. It is never written anywhere and is no evidence
  of who spoke.
- **Furniture is never a reason to look.** Couches, chairs, tables and appliances
  join screens as ignored labels.
- **New trace rows.** `gaze_choice` says where a reply looks and why, once per
  change. `head_settled` logs the neck angle so later sessions replay with real
  bearings.

## Seven lasting postures and two signature moves — December 12

Laugh, proud, sympathetic and angry now leave a feeling behind like the first three.
The model's gesture selects it. No prompt or tool wording changed.

| Model expression | Lasting feeling | Posture, first values |
| --- | --- | --- |
| `laugh` | amused | Riding a little high, chin up, a slight lean the other way from skeptical. Poker sway continues. |
| `proud` | proud | Tall, chin up. Poker sway continues. |
| `sympathetic` | warm | A soft lean toward the person with a gentle throttle accent. |
| `angry` | offended | Chin up, eye narrowed. Arms rest. |

With the same replay the mix becomes skeptical 104, delighted 63, amused 39, warm 15,
proud 9, deflated 4.

Two signature moves ride on a full-size gesture, never a subtle one:

- **Offended look-away.** After the glare the head turns 16° aside, toward the side
  with more travel, holds 1.2 seconds and checks back. At most once in three minutes.
- **Proud flourish.** One sweep of the hero elbow and wrist to the far end of the
  talking reach and back. Never the microphone shoulder. At most once in four minutes.

A held joint drops the extra move and keeps the expression. Only a successful
receipt with a change on a signature channel starts the cooldown (`sent_with_gesture`).
The `mannerism` trace records `no_motion` when no change is reported, leaving the
next full gesture eligible, and `too_soon` during cooldown.
[`tests/test_embodiment.py`](../tests/test_embodiment.py) covers the postures, the
gap, the subtle size and a held arm.

## Double take and what caught his eye — December 12

When a face or pet that just arrived at the edge of his view is still there on the
second check, Rex starts back, looks once more, then returns. At most once in 90
seconds, stretched by the idle pace. The `peripheral_glance` row shows the phases
`notice`, `look_back`, `second_look` and `return`.

A glance his head actually made stays in his sense of the moment for two minutes as
`right_now.rex.looking.caught_his_eye`: a label, a side, how it showed up and whether
it was still there. It names nobody. The reply model and the goal planner both read
it, so the planner's existing investigate goal can pick it up. It starts no model
call. A paid probe (OpenAI, fictional scene, six cases, about 690,000 input tokens
with half cached): asked what he was just looking at he named the dog to his left;
asked how many days are in a week he answered and left the dog out. Whether the
planner chooses to investigate a glimpse has not been probed.

## Turning his body toward the conversation — December 12, off by default

`social_turn_enabled` (default false). [SocialTurn](../src/r3x/social_turn.py) decides;
[the runtime](../src/r3x/runtime.py) asks the output owner for the motion resource.
It yields immediately to another performance. Just before dispatch Rex checks the
latest settled view, speech, pending work and cancellation again. The drive owner's
checks still apply (obstacles, a held pose, an errand, the charger). A blocked social
turn cannot bank forward or back up to make room. Shutdown cancels and joins the worker.

It turns only when all of these hold:

- A recognized face is in view and every face in view is more than 24° to one side
  of his body.
- The same recognized people have stayed on that side for 20 seconds, with
  gaps of at most four seconds between settled observations. A change of group
  starts a new clock. Gaze-only name carry cannot authorize a turn.
- At least two speech turns came from members of that group during this interval.
- Someone in that group spoke within 25 seconds, and nobody has spoken or been answered
  for 2.5 seconds.
- No music, game, sentry mode, held look, calm or still idle setting, or drive under way.
- None in the last three minutes, or ten after a stop or a refusal.

He turns toward the middle of the faces in view, at the easy pace, and never
approaches. A microphone bearing is never used. A spoken stop halts it like any drive.
His recent acts record the reported angle and requested side, or an attempt
when no rotation was reported. The trace writes
`social_turn` rows. Older sessions have no neck angle, so the replay cannot yet say
how often this would fire.

## Expression Studio (simulation) — December 12

[`tools/expression_studio.py`](../tools/expression_studio.py) writes
`local/studio/index.html`. Each of the seven expressions, at both sizes, runs through
the production servo owner, talking motion and idle motion against a simulated board,
beside the same steps with no feeling. Small charts show neck, head height, chin, lean,
eye, hero arm and throttle, with a table view and what idle moved as the feeling held and faded.
The simulated board reaches each target at once, so travel time is not shown. It saves
nothing back into the code and has no hardware preview.

## Who decides what

- The conversation model chooses meaning, addressee, deliberate gestures,
  investigations and replies through the existing generation and tool paths.
  Plain text can still stream. Never infer emotion from words with a second
  language handler. A delivery tag is explicit performance syntax.
- The state owner validates any longer-lived intent, records its source turn,
  revision, onset and expiry, and publishes a read-only view. Keep emotion
  separate from engagement. Curious Rex can listen, think, speak or wait.
- The output owner coordinates actual playback, gestures and cancellation.
  A generated line is insufficient evidence of delivery. Keep the current
  drive stance, requested poses, held objects, operator control, arm clearance,
  camera settling and microphone protections ahead of expressive motion.
- The existing servo executor translates bounded poses into movement. Replace
  displaced random behavior where it is scheduled. Avoid a second motion loop.
  Pulse readback cannot establish eye contact or physical joint arrival.

## Remaining work

Everything above from December 12 is unverified on the robot except the first
negotiator run. Follow the [live test plan](EMBODIMENT_LIVE_TESTS.md) one feature at
a time before adding more.

1. **Tune from live runs.** Posture values, the hold and fade, the look-away angle,
   the double-take gap and every turn-in-place threshold are first guesses.
2. **Group gaze.** The logs hold under a minute with two recognized people. Seat two
   or three people and count wrong targets, needless switches and missed turns.
3. **Timing against the voice.** Check whether a tagged laugh lands late and whether
   the return to the listener should begin during the last phrase.
4. **Investigation.** Probe whether the goal planner picks up a glimpse, and whether
   it should. Following a moving target and narrating a discovery are not built.
5. **Not built.** A glance at his own hand has no trigger yet: it needs the owner's
   choice of which hand and when. Radar and room sounds still drive no movement.
   The Studio has no hardware preview and saves no values.

## Acceptance and evidence

Run `.venv/bin/python tools/run_checks.py` from V3, and
`.venv/bin/python tools/replay_body_language.py` for the saved-session replay. The blocked-I/O tests cover
[face selection](../tests/test_face_turns.py), [glances](../tests/test_idle_motion.py),
[opening aim and holds](../tests/test_floor_feedback.py) and
[synthetic audio through the pulse transport](../tests/test_servos.py).
See [implementation status](IMPLEMENTATION_STATUS.md) for run evidence.

Live evaluation remains separate and requires an owner-requested session.

1. **Silent viewing.** Shuffle muted clips with neutral examples. Ask viewers
   which emotion they saw and what Rex was looking at. Record confusions and
   “can't tell” answers. Compare against the previous behavior.
2. **Couch conversation.** Alternate speakers, include a quiet bystander, a
   question and an interruption. Measure correct, wrong and absent orientation
   at reply onset and how long it takes Rex to return after distraction.
3. **Ordinary room.** Watch twenty minutes of activity. Count unexplained large
   moves, repeated distractions, fixed stares and missed arrivals. Check that
   idle still feels alive and requested looks survive.
4. **Regression checks.** Compare first-audio and first-motion median and tail,
   model calls, loaded models, memory, playback interruptions, servo noise,
   voice attribution errors and abstentions. Use real saved audio or supervised
   capture for acoustic conclusions. Keep personal recordings and logs private.
