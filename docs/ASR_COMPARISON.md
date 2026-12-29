# Offline transcription comparison on Apple Silicon

Rex now uses Fluid Speech Pro locally. [Install or update it here](../README.md#install).
Only the historical four-way comparison below needs Qwen installed under `local/models/qwen3-asr`.
The setup script downloads about 2.4 GB of pinned candidate files, verifies SHA-256
checksums and installs extra Python packages under ignored `local/asr-test/packages`.
It leaves the live environment and settings alone. The benchmark requires macOS
and Metal. Run it separately from live Rex.

```sh
bash tools/setup_asr_benchmark.sh
.venv/bin/python tools/benchmark_asr.py --local-audio
.venv/bin/python tools/benchmark_asr.py --local-audio --reverse
.venv/bin/python tools/benchmark_asr.py --local-audio --reverse --cache-mib 128
```

For the same comparison on another Mac, privately transfer the session folders
under `local/recordings/` (only the `unreviewed.jsonl` manifests and their referenced
WAVs are needed) and `local/asr-test/references.json` to the same relative locations.
Keep both out of Git. No session logs, database, secrets or voice profiles are required.
Use `--audio DIR` for another recordings root. Without session manifests, every
WAV below that directory is included. Input must be 16 kHz mono 16-bit PCM.
Use `--limit 6` for a quick installation check.

Each run prints a private folder with timing, per-clip transcripts and aggregate
`summary.json`. Without references, timing and memory still work. To score your
own audio, supply `--references FILE` containing a JSON object mapping SHA-256 of
the raw PCM bytes (excluding WAV header) to independent transcripts. An empty
string means noise, null or missing means unscored. To score again without
inference, pass `--local-audio --rescore RUN_DIRECTORY --references FILE`.
Never use an evaluated model's own text as ground truth.

## Method

Each model starts in a separate process and gets one untimed warm-up decode
before the same shuffled clips. Time starts at PCM in memory and ends at text,
including feature extraction and MLX synchronization. A failure stops the run.
Footprint is macOS physical memory charged to the worker, sampled after each
clip, plus the kernel lifetime peak including loading. RSS is also recorded.
These are isolated ASR numbers. Capture, endpointing, VAD, the voice check,
spelling corrections, command handling, camera, TTS and device I/O are excluded.

- Qwen3-ASR 1.7B 8-bit uses the frozen benchmark adapter with the former trust floor.
- [Fluid Speech Pro 8-bit](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro-mlx)
  uses the publisher's pinned MLX loader and features, verbatim mode. The four-way baseline
  keeps raw PCM. The production adapter adds the 32 ms tested below.
- [Granite Speech 5.0 TurboCTC](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc)
  uses the multilingual checkpoint with mlx-audio 0.5.1.
- [QVAC TranscribePsy2 0.6B](https://huggingface.co/mujoosmanovic/sherpa-onnx-transcribepsy2-0.6b-int8)
  uses a community INT8 ONNX export with sherpa-onnx on four CPU threads.

Word error rate divides total insertions, deletions and substitutions by reference
words. Scoring ignores punctuation and case, joins apostrophes, and normalizes
0–20, plus signs and OK. Noise is scored separately by counting clips with any
decoded word, before confidence filtering. A word on noise does not imply that
Rex acted. This baseline does not apply Fluid trust calibration.

## December 26 M2 results

Two default-cache passes on the 16 GB M2, reversing model order on pass two.
Each completed 252 captures (771.168 s) from 21 sessions. I listened to the
level-adjusted audio before inspecting decoded text and made provisional
reference labels for 111 foreground utterances (885 words) and 55 noise clips.
The other 86 included background voices, fragments or unclear sounds. All
252 count for memory and overall timing. The models received the original PCM.
Labels are a single AI listening pass without owner verification. This sample
favors intelligible speech and cannot establish household-wide accuracy.

| Model | Word errors | Exact /111 | Rex /22 | Short stop /3 | Words on noise /55 | Speech median / p95 ms | Median / peak GiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen | 9 (1.02%) | 103 | 20 | 3 | 55 | 501–557 / 811–894 | 2.72 / 3.67 |
| Fluid | 7 (0.79%) | 105 | 22 | 2 | 7 | 91–102 / 138–163 | 4.32 / 5.25 |
| Granite | 16 (1.81%) | 99 | 19 | 3 | 15 | 49–53 / 74–81 | 2.55 / 2.99 |
| QVAC | 26 (2.94%) | 92 | 18 | 1 | 12 | 134–152 / 224–251 | 1.17–1.18 / 1.19 |

Accuracy counts were identical across passes. Rex and stop columns count the
literal word in the transcript when present in the reference, restricting stop
to utterances of five words or fewer. One stop was clipped. These are word
checks only. The live stop path also has a keyword detector. Fluid's two-word
advantage over Qwen is too small to establish superiority. Its process grew
from 1.01 to 5.25 GiB, despite peak RSS of just 0.83 GiB. Measure the full
application under sustained load before accepting any replacement.

### Cache experiment

A third pass in reverse order set the MLX allocator cache limit to 128 MiB
in each benchmark worker. All four word-error counts stayed the same.

| Model | Median / peak GiB | Speech median / p95 ms |
|---|---:|---:|
| Qwen | 2.73 / 3.63 | 2720 / 4460 |
| Fluid | 0.94 / 1.18 | 600 / 998 |
| Granite | 1.37 / 1.54 | 319 / 559 |
| QVAC (CPU, unaffected by MLX setting) | 1.11 / 1.19 | 183 / 310 |

All three MLX decoders slowed substantially and even the CPU control slowed.
The Mac was shared and system conditions were uncontrolled. This pass shows
the smaller footprint is possible, but does not isolate the latency cost of the
cache setting. Do not assume that Fluid delivers both 100 ms and 0.94 GiB.
Qwen's default ASR threshold accepted 9 of 55 noise clips on this pass before
downstream checks. Trust was only recorded on this pass. Keep the live model
unchanged pending a matched cache trial, independent label review, noisy-stop
coverage and confidence calibration.

Measured with Python 3.11.9, MLX 0.32.0 and mlx-audio 0.5.1. The first pass
started on e32bd69, subsequent passes on 1a9f22b, each with uncommitted work.
The ASR adapter was unchanged. Model revisions are in the setup script.
Private summaries include dataset and reference digests for rerun comparison.

## December 27 • Fluid and a stop across playback

A fourth benchmark pass on the same M2 at 0dc2340 with a 512 MiB MLX cache
gave Fluid 105 ms median and 167 ms p95 speech decoding, 1.32 GiB median and
1.53 GiB peak process footprint. Qwen measured 553/889 ms and 2.73/3.67 GiB,
Granite 55/84 ms and 1.75/1.88 GiB, QVAC 141/228 ms and 1.18/1.19 GiB.
All four accuracy counts matched the earlier runs. The benchmark worker owns
its cache. Effects on the shared live MLX process remain unknown.

### Reproduce the diagnostic

After benchmark setup, with the session manifests, recordings and private labels
described above, run `.venv/bin/python tools/check_fluid_confidence.py --local-audio`.
It uses Fluid 8-bit at 512 MiB, writes per-clip scores and boundary experiments
to a new private folder, then prints an aggregate report. To change the labels
without decoding again, add `--rescore DIRECTORY --references FILE`. Training
requires correct and incorrect nonempty transcripts outside each held-out session.

### What happened

The three-stop test treated each capture as a complete utterance. One request
actually spans two adjacent WAVs. The first ends during the word, with speech
detected right up to the last frame. The second starts within one sample of it
and has speech from the first frame. The playback echo flag flips from true to
false. This matches the [capture boundary](../src/r3x/capture.py) that keeps
playback preroll out of the next turn. Neither capture was marked truncated.

The historical log rejected the first part for playback echo and Qwen transcribed
the second as a trusted stop. The drive action had already finished. This is a
saved-audio ASR miss by Fluid, with no evidence that Fluid controlled the wheels.
Current [drive interruption checks](../src/r3x/runtime.py) can separately examine
echo-risk speech while moving. The diagnostic uses the real `stop_heard_over`
text rule with no own speech supplied. It does not exercise the keyword model,
playback subtraction, movement state or cancellation.

Fluid omitted the final word and read the second fragment as an affirmative.
Joining the original PCM recovered the stop. Adding just 32 ms of the following
audio or 32 ms of zeros to the first half also recovered it. With the second
half, adding 32 ms of preceding audio failed and 64 ms worked. These are
sensitivity tests on one event. The echo boundary must remain intact for normal
conversation and learning. No diagnostic join goes into Rex's state.

### Confidence

The pinned greedy decoder reports one minus normalized token entropy. Scores
describe emitted tokens only. The incomplete transcript still had a minimum
score of 0.989. A missing word can leave no weak token to flag.

For each of 21 sessions, fit the threshold on the other 20 and count decisions
only on that held-out session. Use tokens containing letters or digits, reject
empty decodes, and maximize balanced accuracy between exact transcripts and
incorrect nonempty outputs (including words on noise). Prefer the stricter floor
on ties. Each audio treatment is evaluated separately. The 86 unlabeled clips
are excluded from fitting and accuracy. The same provisional references and
three short stops are reused, so this is exploratory model selection.

| Trailing zeros | Exact /111 | Word errors /885 | Noise with words /55 | Stop rule /3 | Exact accepted | Errors accepted | Noise accepted |
|---|---:|---:|---:|---:|---:|---:|---:|
| None | 105 | 7 | 7 | 2 | 92 | 2 | 0 |
| 32 ms | 107 | 5 | 7 | 3 | 90 | 0 | 0 |
| 500 ms | 106 | 5 | 4 | 3 | 92 | 1 | 0 |

Acceptance uses the minimum token score with session-held-out floors. For
32 ms the floors ranged from 0.93452 to 0.93538. The mean score accepted 84
exact and two incorrect transcripts on that treatment. A fixed **0.935**
minimum is a candidate for testing on new recordings. Replaying it on these
same clips accepted 90 exact, zero incorrect and zero noise transcripts, at
the cost of withholding trust from 17 exact transcripts. The score is not a
probability. A correct short stop scored 0.874 and would fail that gate.

Across ten contiguous echo-to-clear boundaries, only the split request
triggered the stop text rule in any tested variant. Leading silence on the
second part never recovered it. Padding the first part is useful only if
the stop path actually examines it. Do not change the live echo guard or
require this confidence floor for an emergency interruption. Before switching,
check new independent labels and hard negatives, especially Rex saying stop
during playback, overlapping voices and drive noise. That investigation left the live system unchanged.


## December 27 • Production switch on the M2

Live and saved replay now use Fluid Speech Pro 8-bit. The pinned loader, config
and weights are verified before use. One worker loads and runs the model because
MLX streams are thread-local. Each call holds the shared Metal lock, applies a
512 MiB free-cache limit and restores the prior limit afterward. Batch cancellation
discards the return once native inference completes. Only ASR receives 32 ms
of trailing zeros. Original capture timing, voice evidence, playback isolation
and the existing keyword detector are unchanged.

The minimum lexical token confidence goes into traces and source evidence,
separate from the old log-probability field. Empty and truncated transcripts
cannot earn trust. The initial 0.935 floor was revised December 28 below.
Brief suspected self-noise and the clear-word
exception to the voice check use a stricter provisional 0.99 minimum. The normal
trust requirement still applies to shutdown. A strict stop command that explicitly
contains the word “stop” can interrupt without promoting the transcript to trusted.
Drive peeks continue to use their own playback-aware stop rule.

**Saved-audio verification.** A cross-thread launch, decode, close and restart
through the live ASR configuration succeeded. All 252 raw transcripts and token
minima matched the 32 ms diagnostic. Of the 111 labeled utterances, 107 matched
exactly and 90 earned trust. No incorrect or noise transcript earned trust in
that sample. The three original short stop texts all interrupted in the rule
check, including the one below the trust threshold. The isolated worker took
103 ms median and 161 ms p95 on labeled speech, with median/peak process
footprint 1.32/1.53 GiB. These figures exclude capture, other models and playback.

**Drive-noise limitation.** In `tools/check_stop_hearing.py --local-audio` the
two intact driving stops mixed with saved drive noise at five levels yielded
20/60 detections, compared with 29/60 in the saved Qwen results. At 0, −6, −12,
−18 and −24 dB relative to the original clip level, Fluid detected 7, 7, 5, 0
and 1 of 12. No false halts occurred on 248 other mixed utterances or 939 s of
noise. The keyword detector alone detected none of those mixes. These are
repeated synthetic mixes of two recordings, separate from the playback split.
A voice stop can be missed. The live moving robot, simultaneous voice cloning,
room conversation, false interruptions and trust calibration on new speakers
are unverified. Do not rely on voice alone to stop the robot.

## December 28 • Sentence confidence and playback onset

Two complete sentences in a live run scored 0.9260 and 0.9254. Both were
withheld before conversation. The third attempt scored 0.9665 and passed.
These are trace scores. There was no saved waveform to compare loudness.

The production minimum is now **0.90 for three or more words** and **0.935
for shorter turns**. Count whitespace-separated parts containing a letter
or digit before spelling corrections. Longer lines have more chances for a
single low token. Short replies include the highest-scoring noise error.
The self-noise check, voice check and independent stop path are unchanged.

Run the diagnostic above and inspect `pad32.fixed_minimum`. These counts are
fixed-policy comparisons on the same provisional labels used for selection.

| Minimum | Exact accepted /107 | Different wording accepted /4 | Noise accepted /55 |
|---|---:|---:|---:|
| 0.935 | 90 | 0 | 0 |
| 0.925 | 96 | 1 | 1 |
| 0.920 | 99 | 2 | 1 |
| 0.900 | 100 | 3 | 1 |
| Current by length | 100 | 2 | 0 |

The two differences were “gonna” for “going to” and “yes” for “yeah”.
The short gate rejected “High size” for “high five” and “Yeah” on noise.
All 12 newly accepted clips came from six sessions without playback risk
on those clips. None of the 86 unscored clips gained trust. Fresh M2 replay
through the production adapter matched the saved texts and token minima on
all 252 clips. Labeled speech took 107 ms median and 167 ms p95, with
1.32/1.55 GiB median/peak process footprint. Independent labels remain needed.

Another live capture split at playback onset after 96 ms of detected speech.
Before first audio, each non-echo speech frame with stationary wheels now
defers pending playback for up to 160 ms from that frame, capped at 650 ms
of additional waiting. This leaves time for the existing motion confirmation
and continuation checks. A `playback_deferred` event marks the wait.
The synthetic microphone test preserved all 1.024 s of voiced input in one
capture and yielded the unheard reply. Brief noise alone allowed delivery.
Playback and its echo tail remain isolated. Test real simultaneous starts,
false delays and already-audible playback separately on the robot.
