# Offline transcription comparison on Apple Silicon

Use the v3 live environment with Qwen already installed under `local/models/qwen3-asr`.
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

- Qwen3-ASR 1.7B 8-bit uses Rex's batch adapter with its default trust floor.
- [Fluid Speech Pro 8-bit](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro-mlx)
  uses the publisher's pinned MLX loader and features, verbatim mode.
- [Granite Speech 5.0 TurboCTC](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc)
  uses the multilingual checkpoint with mlx-audio 0.5.1.
- [QVAC TranscribePsy2 0.6B](https://huggingface.co/mujoosmanovic/sherpa-onnx-transcribepsy2-0.6b-int8)
  uses a community INT8 ONNX export with sherpa-onnx on four CPU threads.

Word error rate divides total insertions, deletions and substitutions by reference
words. Scoring ignores punctuation and case, joins apostrophes, and normalizes
0–20, plus signs and OK. Noise is scored separately by counting clips with any
decoded word, before confidence filtering. A word on noise does not imply that
Rex acted. No candidate has a calibrated trust threshold.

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
