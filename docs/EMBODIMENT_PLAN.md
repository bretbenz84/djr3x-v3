# Rex's body language and attention

December 12, 2026 · V3 design and implementation plan

**Goal.** With the sound muted, a viewer should be able to tell whom Rex is
addressing, what caught his attention and how he took the news. Keep enough
unhurried movement to make him feel alive. Let an important gesture have the
stage to itself.

## Groundwork in the code

| Moment | What changes in this slice |
| --- | --- |
| Someone just spoke | [FaceTurns](../src/r3x/gaze.py) keeps their matching visible face through the existing six-second window, even if the group seating timer expires. The next speaker can take over immediately. The old dwell clock keeps running so the others get their turn. |
| Rex is listening | [IdleMotion](../src/r3x/idle_motion.py) drops a scheduled or lingering glance on the next gaze update during the listening cue or recent speaker focus. A centered neck stays centered. Without a face the listening cue defers room scans. Pitch, tilt, lift and hands can still move. After engagement, a fresh glance interval begins. A requested look retains priority. |
| Rex begins a speaking cycle | [Talking motion](../src/r3x/servo_poses.py) first aims at the available gaze anchor and allows 0.55 seconds of dwell after pulse arrival. Ordinary emphasis follows. Playback never waits for a motor. A short line can end before the head arrives. |
| A phrase starts with `[whispers]`, `[sighs]` or `[exhales]` | [OutputOwner](../src/r3x/output.py) uses the leading filtered tag at playback. Talking motion sends no decorative arm, wrist or finger targets and keeps a steady neck bearing. Without a bearing it uses the current neck position. The visor and small head accents continue. An explicit performance can still take over. The next ordinary phrase gets ordinary motion. |

[SpeechPosture](../src/r3x/servos.py) packages the neck aim, pitch, existing pride
flair and quiet cue in an immutable snapshot carried by each versioned talking
request. This replaces mutable talking fields on the executor. It lasts for that
talking worker. A gesture can interrupt it and playback can resume with the same
quiet cue. No new thread, model, prompt, setting or firmware is required.

[Live wiring](../src/r3x/app.py) uses the state owner's conversational speaker ID
for both speaking and idle gaze. A game player can take priority without continually
resetting the glance timer. The existing direction and largest-face fallbacks are
still estimates. An inferred speaker remains inferred. No gaze decision writes
speaker evidence or confers permission to learn.

**Limits.** The snapshot covers a phrase, not a persistent mood. The dwell and
choice of quiet tags are first tuning choices. Quiet suppresses new decorative
commands and cannot guarantee a previous move has physically stopped. Natural
glances and unguided room looks still exist outside engagement. No new camera
analysis, radar reaction, automatic wheel turn or editor ships in this slice.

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

## Next increments, in order

### 1. Finish conversational focus

Carry a short-lived target and reason across listening, thinking, speaking and
waiting for an answer. Prefer an explicit addressee, then a freshly supported
speaker. Track a visible anonymous target without naming it. Expire old bearings
and invalidate them on a reframe. Look back for the question or punchline.
A new speaker, explicit look, stop or target loss can supersede the old focus.

Replay two seated people trading turns, a renumbered track, an absent face, a
requested table inspection and an interruption. Record the intended target,
source, age, chosen bearing, competing hold and result. Count wrong targets,
unnecessary switches and missed opportunities separately.

### 2. Make a feeling outlast its gesture

Start with three highly distinguishable postures. Reuse the existing finite
expression as the onset. Reduce unrelated motion through the hold, then ease
toward neutral. Do not snap back between streamed phrases.

| Feeling | Onset | Hold and recovery |
| --- | --- | --- |
| Skeptical | Turn to the person, narrow the visor, tilt once | Hands pause, poker arm settles, visor relaxes after the line |
| Delighted | Rise, open the visor, add one buoyant hand accent where clear | Stay a little taller, then soften the poker sway |
| Deflated | Lower the lift and chin, let the visor droop | Sparse hand movement, slow recovery unless a new turn changes it |

Use the existing explicit expression and intensity first. A compatible delivery
cue can fill in missing detail. Keep timing on the session clock. Test rejected
and interrupted gestures, failed playback, a change of feeling mid-reply, stop,
restart and stale completions. Never revive a cancelled performance. Check how
visor movement affects the camera before relying on a view during a squint.

### 3. Coordinate performance with the voice

Extend only after the first three postures read clearly. Try a conspiratorial
pause for mischief, two light head accents for a laugh and a quiet hold after
a dry joke. Let the hero hand emphasize a point, the throttle hand present
and the poker arm reveal excitement. Reserve stillness for important beats.
Use phrase boundaries and actual playback events first. Add word timing only
if measured synchronization warrants it. The existing model can choose a
silent reaction. A missing smile alone says nothing about whether a joke failed.

### 4. Notice, investigate and return

Use existing fresh face and object observations first. Track source, bearing,
time, persistence, novelty and the previous focus in session memory. Suppress
self-motion, stale frames and repeated distractions. A brief head glance may
borrow attention at a natural pause. Recheck after settling and return to the
previous person if still relevant. A sustained investigation belongs to the
agency planner. Avoid narration by default.

Example — a dog enters at the edge of the image. Rex pauses his hand, looks
toward the movement, follows briefly and returns to the listener. If the dog
leaves, abandon the track. If the listener speaks again, yield immediately.
Test this against a television, track churn, head motion and an empty room.
Calibrate image-to-head aiming before claiming object-directed gaze.

Radar can later suggest unseen activity. It never identifies anyone. Keep room
sounds logging-only until false alarms are measured and reactions separately
authorized. A sound class alone supplies no direction.

### 5. Social orientation and signature mannerisms

Consider a deliberate turn in place only after sustained engagement outside
comfortable neck travel. Preserve the [drive rules](DRIVE_BASE_INTEGRATION.md)
including the December 6 ruling against steering by microphone bearing.
Use an existing validated drive action, reacquire the face after settling and
do not infer permission to approach. A group can share a body heading while
the head addresses individuals. Evaluate this separately from head-only work.

Try a double take, a proud DJ flourish, a glance at his own repaired hand and
an offended look away followed by a check back. Give each a specific reason
and suppress repetition.

## Tuning and scope

Build a small **Expression Studio** alongside the existing operator controls
once three postures are available. Preview the same line with neutral and
expressive movement. Show the source cue, target, reason, timing, suppressed
channels and actual outcome. Let the operator compare intensity and recovery
before saving validated values. Start with simulation. Any hardware preview
must go through the existing operator handoff, cancellation and stop controls.

The original rough estimate for the whole effort was 15–29 focused engineering
days including supervised tuning, plus 2–4 for a first editor. Treat this as a
planning range. Re-estimate after the first live gaze and posture comparisons.
Peripheral aiming and mechanical readability are the largest unknowns.
Each increment should leave the usual conversation path usable on its own.

## Acceptance and evidence

Run `.venv/bin/python tools/run_checks.py` from V3. The blocked-I/O tests cover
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
