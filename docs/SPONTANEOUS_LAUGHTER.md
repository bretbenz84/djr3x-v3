# When someone laughs with Rex

December 15, 2026. Implemented for live conversation, off by default. The M2 has run the detector
on saved clips. Listening in the room after the December 15 repair remains unverified.

## Updating an existing robot

With Rex stopped, run these from the v3 checkout.

```sh
git pull --ff-only
.venv/bin/python -m pip install -r requirements-live.txt
.venv/bin/python tools/prepare_core_models.py --laughter-only
.venv/bin/python tools/check_laughter.py
```

The existing NumPy and ONNX Runtime pins cover the new capability. Model preparation is a separate
step from pip. It downloads the 362 MB [Zencastr ONNX model](https://huggingface.co/zencastr/laughter-detection/tree/849623f8338341d7e07be00a487337e0086ec14d)
and both MIT notices to `local/models/laughter/`. It verifies SHA-256 for all three and reuses
verified files. A fresh install with `tools/prepare_core_models.py` includes them too.
The check runs offline on silence and four shipped recordings with no microphone or speakers.

Add or change this top-level line in `local/settings.toml`.

```toml
spontaneous_laughter_enabled = true
```

Run `.venv/bin/python -m r3x doctor`, check for missing dependencies and restart Rex normally.
To turn it off, set the same entry to false and restart. No model download happens at startup.

## Trying it

Ask Rex for a joke. Wait for the punchline, then give a small laugh. If he answers,
laugh harder after his clip finishes, then ease off or start talking. Try silence on another
joke. Also try a longer laugh during a playful exchange without asking for a joke. Try laughing
followed by actual words. Rex should give the words priority. A laugh does not guarantee a reply.

To follow the latest session from another terminal while Rex is awake, run

```sh
tail -n 100 -f "$(ls -t local/sessions/*.jsonl | head -1)" | grep --line-buffered '"event": "laugh_'
```

- `laugh_armed` means Rex chose a conditional response and finished the line. Without that
  event, only the separate captured-laugh check described below can notice laughter.
- `laugh_inference` shows peak probability, inference seconds and skipped jobs.
- `laugh_selected` shows onset and end on the session clock, active seconds, dBFS,
  pulse count, intensity, requested step and selected recording. `laugh_delivered` confirms
  playback and reports seconds from onset and last active sound to the first device audio.
- `laugh_duplicate` means the same sound also reached speech recognition.
  `laugh_end` explains why the exchange closed.

- For a captured laugh, compare `laugh_review` (peak score and active duration), `laugh_skipped`
  (reason), and `laugh_decision` (join or silent). A missing take ends with `take_unavailable`.
  Check `laugh_selected` and `laugh_delivered` separately. A playback receipt cannot establish
  what someone in the room heard.

## Captured laughter during conversation

In the December 15 run a brief untrusted “Okay.” closed a joke's invitation about two seconds
after the punchline. Rejected sounds now leave it open. A trusted turn still closes it.
In two runs five laugh-only transcripts were rejected as speech. A laugh can now be checked
as a sound even when the voice or motion checks reject it as speech.

When ASR returns just a laughter marker such as “Ha ha ha ha ha”, the conversation worker
can run one extra local detector pass over the last four seconds of that capture, padded to
at least a second. No audio goes to the reply model. A marker alone never authorizes playback.
The pass needs at least three active 50 ms frames at a detector score of 0.85 or higher.
Trusted speech additionally needs 0.95 coverage of every voiced interval. Stop and mixed
words keep the ordinary path. Echo risk, the playback tail, overlap, split captures, wheel
noise, stale input and queued speech can rule out the check. No capture becomes trusted
speech or speaker evidence through this path.

During an invitation, fresh confirmation can use the authorized response directly. Outside
it, a confirmed sound gets one reply-model request with conversation history, anonymous
duration and intensity. The only accepted response that can play is a wordless laugh via
`react`. Silence, an invalid response, a new speaker or a late decision leave the speaker
quiet. The initial evidence has to be fresh within 1.4 seconds. A new model choice has
until four seconds after the last active sound to start playback. A completed laugh can
continue locally. No always-on inference was added. Outside an invitation this path still
depends on speech recognition producing a laugh-only marker.

## Listening after a playful line

The reply model may choose `if_they_laugh` in the same generation as an ordinary
`respond_with_intent` or `respond_with_gesture` reply. Both hosted adapters offer it
when the capability and reviewed voice are available. The default is null. Plain text,
an unsolicited initiative, an interrupted or unverified line and inline tags never arm it.
Since December 15 a completed standalone `react` with chuckles, laughs, laughs hard,
laughs uncontrollably, laughs playfully, snickers or snort laughs opens `laugh_along` under
the same eligibility checks. A snicker can start the exchange without being a rung on the
intensity scale. Nervous, relieved and sheepish reactions do not start one.
A transcript alone cannot trigger playback. A burst over 1.4 seconds old is discarded. If
there is still time for a fresh onset, `laugh_skipped` records the miss and listening continues
until the original deadline. Speech and stop still take priority.
`chuckle_once` permits one small answer. `laugh_along` permits up to four answers,
with a 20-second limit on starting them. There is no second LLM or TTS request to laugh.

[VoiceRuntime](../src/r3x/runtime.py) shares channel 0 with the [detector](../src/r3x/adapters/laughter.py)
before speech VAD. The Flex AEC, keyword beam, Silero, Qwen3-ASR and sleep behavior stay in place.
No second microphone or new audio recording. The optional CPU session warms once. The worker
keeps about a second of frames and runs streaming checks only during an open window, about every 256 ms,
with two CPU threads and one replaceable waiting job. It masks frames touching earlier playback
and ones marked as echo risks. A laugh overlapping Rex needs fresh evidence after playback.
Capture gaps invalidate the exchange. A detector failure leaves ordinary conversation available.

[State](../src/r3x/laughter.py) accepts an onset within four seconds of completed audio.
Each one-second window is padded to the model's four seconds with a one-second valid length.
Overlapping 160 ms probability bins at or above 0.85 identify candidate sound.
Active 50 ms frames above background contribute once. The score weights upper active level
relative to background at 55%, duration at 30% and repeated rises at 15%. Confidence gates
detection only. Brief loud sounds have a ceiling and sustained laughter a minimum.
The newest human burst determines the reply, with a one-step adjustment within a group
when a change would otherwise repeat the same step.

| Performance | Reviewed recordings from light to strong |
|---|---|
| Chuckle | 83, 85, 82, 84, 81 |
| Laugh | 88, 87, 86, 89, 90 |
| Big laugh | 16, 19, 09, 06 |
| Fit | 30, 28, 26 |

After roughly 350 ms of quiet or 1.85 seconds of sustained laughter, the conversation
worker checks the floor, current revision, queued words and cancellation. It skips stale
responses. The [output owner](../src/r3x/output.py) plays the selected verified recording,
trimmed and only attenuated. Local review takes precedence. A missing take can step down or
leave silence. Only a completed performance can authorize another window. Speech, stop,
quiet, pending questions, music, driving, games and sentry mode take priority.

If Silero also hears speech, the fast response requires strong acoustic coverage of every
active voiced interval. Stop and shutdown are checked first. Only narrow nonverbal
transcripts such as “ha ha” with full coverage at 0.95 or higher may be reconciled.
Ambiguous or mixed words keep the usual path. If ASR wins the race before enough acoustic
evidence arrives, Rex may miss a laugh. No detector wait is added to speech recognition.

The next eligible reply within 30 seconds can see the completed exchanges once, including
times, intensity and what Rex played. They identify nobody and carry no audio. They do not
directly create a memory, update rapport or mark a joke as successful.

Since December 17 an accepted, fully played round also lifts Rex's
[session mood](EMBODIMENT_PLAN.md#session-mood). This can outlast the one-use summary.

## Evidence and open questions

December 15 repair. The M2 verified all 17 ranked clips against the local selection. Offline
ONNX checks detected shipped takes 83, 90, 16 and 26 and rejected silence in both streaming
and captured audio. Across 42 streaming windows the median was 189.1 ms and p95 was
190.2 ms, peak process RSS 444 MiB, estimated CPU 147% of one core while active.
The five full-capture checks took 187–189 ms each. With a scripted decision to join,
clip 26 as input selected take 06 and delivered 2.56 seconds to a simulated sink.
These are digital recordings. The original human laughs were not replayed.

December 15. After a scripted standalone `react` laugh, a real detector replay of shipped
clip 83 at 20%, 100% and 5% amplitude produced intensities 43, 63 and 26 through the
session. Simulated playback delivered a laugh, a hard laugh and a chuckle, with zero
synthesis requests. This exercises the handoff and changing intensity. It excludes live
capture, competing speech recognition and room noise.

The owner preferred the 17-step standalone Mac experiment over four broad categories.
The integrated offline check on the M5 Pro used the real ONNX model on silence and four
digital Rex clips. Silence produced no response and all four clips produced candidates.
Across 42 windows, median inference was 47.6 ms and p95 was 51.6 ms. Load and warmup took
0.59 s. Peak process RSS was 457 MiB. Process CPU time averaged 92 ms per window, about
36% of one core at the active cadence. Those are isolated measurements. The model stays
resident while enabled. Digital clip levels do not establish human intensity accuracy.

A separate replay fed the same clip (83) into the real detector and session at 4%, 20%,
100% and 5% amplitude. Peak probabilities stayed above 0.99. Intensities were 20, 43, 62
and 26. The simulated output heard a chuckle, laugh, hard laugh and chuckle. With a
scripted reply and synthetic speech, the session counted one reply request, one synthesis,
four completed recordings and zero further database revisions.

The [blocked-I/O checks](../tests/test_spontaneous_laughter.py) exercise delivery, escalation,
backing off, ASR ordering, mixed speech, stop, stale work and failures. Provider request tests
inspect both prompts without making a paid call. Still needed on the M2 are live choice rates,
false responses to talking, coughs, TV and Rex alone, missed laughs and human judgments of
timing. Compare enabled and disabled runs for speech latency, CPU, memory, skipped windows,
capture gaps, keyword misses and underruns. The short input window and thresholds are
experimental. Neither timing nor accuracy has been validated with a live group.
