# Voice check: CED-Tiny on brief sounds

October 26, 2026. Owner request, after listening to 60 doubtful saved clips: a brief sound that a stronger
sound model does not hear as a human voice is not sent to the reply model. **Implemented and checked on
saved robot audio. The owner turned it on the same day; it has not run on the robot yet.**

## December 28 · Short answers in Twenty Questions

When Rex is guessing, a pending, delivered question allows a narrow exception
to the general rule below. It requires the same private audience, a short
yes/no form within 15 seconds, and 0.25 to under 1 second of detected voice.
Echo, overlap, mixed voices, split or truncated clips, suspected self-noise
and wheel risk remain excluded. The transcript stays untrusted.

With at least 0.32 seconds voiced, Fluid minimum 0.93 and CED score 0.30,
the conversation owner may interpret a possible answer for this question.
Weaker candidates down to Fluid 0.88 can only request clarification or stay
silent. Neither route can settle the game, establish identity, teach a voice,
or authorize ordinary tools. A `twenty_review` trace records the decision.

Applying those thresholds to the five missed replies' logged scores would
send four for consideration and one for clarification, assuming the audience
and pending question still match. These clips had no saved waveforms.
On 252 older recordings, fresh CED-Tiny scores paired with the saved Fluid
32 ms results and recorded VAD durations admitted none of 55 labeled noise
clips even with a simulated open question. Only one labeled speech clip
matched the short forms and it already passed CED. New room tests are needed
to measure recovery and false accepts.

## General behavior

- **What gets checked.** A transcript of a capture with under 1 s of detected voice
  (`VOICE_CHECK_MAX_VOICED`) is scored by CED-Tiny, whether or not the recognizer trusted it. The score is the highest of AudioSet's "Speech",
  "Conversation" and "Narration, monologue".
- **Below 0.5** (`NOT_SPEECH_SCORE`), the transcript is marked unreliable and not a voice. It stays in
  the trace, but Rex never answers it, shows no listening cue, and does not interrupt a beat for it.
  The trace records `voice_check` (score, verdict, time), `transcript_distrusted` with reason
  `not_a_voice` when the recognizer had trusted it, and `untrusted_not_answered` with `not_a_voice`.
- **Kept out of Jeopardy rulings** (owner, same day). An unclear answer during a clue still reaches the
  ruling and is asked for again, but a sound that is not a voice does not: no model call, no lost retry,
  and the player's clock runs on.
- **It applies whether or not Rex is moving.** The October 3 motion rule still runs first. A sound it
  already distrusts is scored too, only to keep it out of a ruling.
- **Never checked:** stop and shutdown commands, collision warnings, and longer speech. A failed check
  leaves the usual trust in place.
- **The model:** CED-Tiny (Xiaomi, Apache-2.0 weights), the sherpa-onnx export `model.onnx`
  (22,256,662 bytes, SHA-256 `afe72c12…dd2a4df`), with CED's own mel front end through torchaudio.
  It is optional (`voice_check_enabled`, off by default). Rex runs without it if the model is missing.
- **Not in replay.** The identity replay (`replay.py`) does not apply this rule; it skips the motion
  rule too.

## Evidence (real models on saved audio, this M2)

The owner listened to the 60 doubtful clips among the 172 saved September 20 and 27 captures:

- 43 were his motor sounds;
- 4 were coughs or throat clears, two of them with the TV;
- 2 were Max barking;
- 1 was Rex's movement sound effect;
- 10 were the owner speaking.

Nobody has listened to the other 112 trusted lines; the 3 the check holds back were labelled afterwards.

| Score under 0.5 | Motor sounds | Owner's lines |
|---|---|---|
| YAMNet (v2) | 35 of 43 | 0 of 10 |
| **CED-Tiny** | **43 of 43** | 1 of 10 (a 0.03 s tail of a shouted stop, exempt as a stop) |
| NVIDIA MarbleNet v2.0 | 20 of 43 | 0 of 10 |

- **Gap between motors and stops.** CED-Tiny's highest motor score was 0.44. The owner's real stops
  scored 0.59 and 0.77 ("Oh, stop!").
- **What Rex's rule held back** (`tools/check_voice_check.py saved --labels`):
  - every non-voice the recognizer had trusted: 3 motor sounds, Max's bark and the movement sound
    effect. In September two of those motor sounds got a reply ("All right.").
  - 3 more lines, scoring 0.25–0.31: "How do you like the show?", "First, you check out." and
    "Cough. Cough. Cough." The owner then listened: each was coughs or TV noise followed by motor noise.
  - So of the 63 clips the owner listened to, it held back 8, and every one was not a voice.
- **What it kept.** All 10 of the owner's lines are still answered.
- **Cost.** Median 6.5–8.5 ms a capture (slowest 24 ms) on two threads, and about 44 MB of memory.

## Not chosen

- **YAMNet** scored a motor sound 0.94, above a real "Oh, stop!" (0.77). Its dog class fired on all
  7 of the owner's sampled lines.
- **MarbleNet v2.0** was fooled by the motors (median peak 0.56) and by Rex's movement sound effect (0.95).
- **Doorbell and dog alerts** are not part of this. At 0.35, CED-Tiny's dog class raised 1 true and
  3 false alarms and missed a quiet bark. The owner then had the same model log household sounds, with
  no reactions, to count false alarms: [room sounds](ROOM_SOUNDS.md).

The research comparison is private, in `local/reports/Sound models better than YAMNet.md`.

## November 15: clear words from far away

Run `7261d8ce`. Of the 39 brief sounds the check scored as not a voice, 36 were short "Oh.",
"Okay.", "Yes." or "Yeah." while his servos or wheels moved (nobody has listened to them), and three were
the owner's real words, spoken from the hallway behind him: "Try the rest." (a command; scored 0.07),
"Rex." (0.02) and "You." (0.20). The
first two were recognized word-perfect (average log-probability 0.0) with over half a second of voice.
Now a transcript the recognizer trusted, at -0.01 or better, with at least 0.4 s of voice and no
suspicion of his own motors, is not overruled by the check (`CLEAR_WORDS_LOGPROB`, `CLEAR_WORDS_VOICED`).
In that run no motor sound came near (all were suspected, or recognized at -0.375 or worse), and the
September cough and TV lines the recognizer trusted were at -0.06 and worse. "You." (0.19 s) is still
held back. Tuned on this one run and the September clips; synthetic runtime checks only.

## Open

- **A robot run:** how often `not_a_voice` fires, the live check time, and whether a real short reply
  is ever held back.
- **Tuned on the same clips.** The 0.5 line was chosen on these clips, with 10 labelled lines.
- **Old audio.** All of it is September audio, from before continuous idle motion.
- **The moving flag ends too early.** Five motor sounds came while Rex was logged as still: the flag
  ends 0.5 s after the servo controller's last pulse. Not changed here.

```sh
.venv/bin/python tools/check_voice_check.py prepare     # once: download and verify the model
.venv/bin/python tools/check_voice_check.py saved --labels local/validation/doubtful-clips-20261026/labels.json
```
