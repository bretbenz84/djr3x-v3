# Voice identification on the Apple M2, December 28, 2026

Offline comparison with saved recordings. CAM++ remains in production. No live microphone,
camera, motion, provider calls, profile writes or changes to enrollment.

## Models and measurement

- [Production CAM++](../src/r3x/adapters/voice.py), the bilingual 3D-Speaker advanced model.
- [ReDimNet2 B2 and B3](https://github.com/PalabraAI/redimnet2/tree/c5bbe0b76e37df698c403f8844e41304ceab6307),
  VoxCeleb2 LM release v1.0.0, SHA-256 prefixes 0545a29679a8 and 02d14efdc184.
  Kept the authors' PyTorch feature extraction, exported the remaining network to dynamic
  ONNX opset 18 and checked cosine agreement with PyTorch on five random inputs per model
  spanning 5,000 to 32,000 samples (1.0000 to four decimal places).
- [ReDimNet2+ LMFT](https://huggingface.co/lab260/redimnet2-plus) using the
  [third-party FP32 ONNX export](https://huggingface.co/suprim/redimnet2-plus-onnx/tree/9a2023b6956223baf85591b2db7ee62ae63c3603),
  SHA-256 prefix 567e20568262. Verified the file checksum. The exporter's parity check
  against the upstream model was not independently repeated.

Each worker loaded one encoder, ONNX Runtime 1.26 CPU (two intra-op threads, one inter-op),
one PyTorch thread, batch size one. Three warm-ups. Two passes reversing both model and
clip order. Timing covers processing from in-memory 16 kHz PCM and saved speech intervals
through two-second windows, silence trimming, each model's own features, normalization,
consistency checks and pooling. No file I/O, VAD, profile search, transcription or playback
in timed calls. Half of the 252 session captures fell below the 0.3 s window minimum for
every model. Only the 126 with embeddings count toward session timing, regardless of speaker or noise.

## Short spoken replies

[October microphone trial](VOICE_ENCODER_TRIAL.md), rescored with each model's own
normalized mean of six read enrollment lines. The 26 competing profiles were the
first six seconds of each of 25 public recordings and one speaker played through
a loudspeaker in the room. No profile was built from a test line. The first result
asks which profile ranked highest by cosine, with no rejection threshold.

| Detected speech | CAM++ | B2 | B3 | ReDimNet2+ |
|---|---:|---:|---:|---:|
| 0.3 to under 0.5 s | 6/10 | 9/10 | 8/10 | 8/10 |
| 0.5 to under 1 s | 8/8 | 8/8 | 8/8 | 8/8 |
| All usable under 1 s | 14/18 | 17/18 | 16/18 | 16/18 |
| 1 s or longer | 9/9 | 9/9 | 9/9 | 9/9 |

All four missed the same 0.35 s response. Three additional replies had under
0.3 s detected speech and produced no embedding. Thus B2 got 17 of 21 brief
attempts right if forced to pick whenever possible, with one wrong choice and
three abstentions. The one-second minimum for direct naming in production
would withhold all 21. This is one speaker in one session. The difference
between B2 and CAM++ comes from just three clips.

## When the right speaker could be missing

For a separate test, took twelve adjacent 0.6 s excerpts per public voice starting
at 6 s, after enrollment. These are fixed slices, including any pauses, from the
same recording as that voice's enrollment. They share recording conditions and are
easier to distinguish than guests in one room. Excerpts from the same voice are correlated.

Split the 25 human WAVs in filename order, alternating between calibration (13) and
test (12). For each encoder, set the cutoff to the highest similarity to a *different*
profile across the 156 calibration excerpts within the calibration group. Accept the
closest profile only above that cutoff. Tested on the other 144 excerpts against
those 12 profiles plus the October owner profile. Then removed the correct profile
on each trial to simulate an unknown visitor. This is an experimental comparison,
not a calibration of Rex's tracker, which also checks margins, windows and other evidence.

| Model | First choice correct /144 | Correct accepted | Wrong accepted | No name | False names with target removed /144 | October correct accepted /21 |
|---|---:|---:|---:|---:|---:|---:|
| CAM++ | 114 | 46 | 0 | 98 | 1 | 3 |
| B2 | 114 | 56 | 0 | 88 | 1 | 6 |
| B3 | 114 | 73 | 0 | 71 | 2 | 5 |
| ReDimNet2+ | 118 | 97 | 2 | 45 | 11 | 10 |

Two calibration excerpts had no usable signal. The last column applies those same
cutoffs to the original 27-profile comparison. All remaining October short attempts
were abstentions. The four cutoffs produced very different false-name rates.
As a sensitivity check, adjusting each cutoff *after seeing the test scores* to
allow one false name in 144 unknown trials gave 52, 57, 62 and 78 correct accepts
respectively on the 144 known trials. This describes the tradeoff on this sample
only. It is not an independent estimate or a recommended production setting.

## Other recordings and motor noise

First-choice matches against the same 27 profiles, without rejection. Used Silero
to locate speech in 20 stored owner recordings and the independently labeled
[September difficult clips](VOICE_CHECK.md). For the artificial mixtures, concatenated
43 owner-labeled motor recordings in filename order, selected offsets with NumPy seed
42, and scaled by RMS over each excerpt. The owner excerpts start at detected speech
onset. The 25 public excerpts start at six seconds. No VAD rerun on mixed audio.

| Test | CAM++ | B2 | B3 | ReDimNet2+ |
|---|---:|---:|---:|---:|
| Full stored owner recordings | 20/20 | 20/20 | 20/20 | 20/20 |
| First 0.6 s | 12/20 | 9/20 | 10/20 | 15/20 |
| Same 0.6 s with motor noise, +10 dB SNR | 8/20 | 10/20 | 8/20 | 9/20 |
| 2 s owner and public excerpts, +10 dB SNR | 43/45 | 44/45 | 43/45 | 45/45 |
| Same 2 s at equal speech and noise power | 38/45 | 37/45 | 39/45 | 42/45 |
| September difficult owner clips, usable | 7/9 | 6/9 | 7/9 | 6/9 |
| Of those, under 1 s | 1/3 | 0/3 | 1/3 | 0/3 |

One September stop tail produced no embedding. The September subset was selected
for difficult sounds. Mixing saved noise does not reproduce a moving microphone.
These tests cannot measure discrimination between two real household speakers.

B2 is worth testing on additional naturally short replies at little extra CPU cost.
ReDimNet2+ did better on the two-second noise mixtures, with a much higher CPU cost.
Neither result justifies changing the production model or lowering the duration
requirement without independently labeled short replies from other people in the room.

## CPU performance

Wall times in ms (median / 90th percentile). CPU time sums worker threads, averaged
per capture. All four used roughly two cores during inference (1.96–1.99 for the
session set). Process peak RSS includes Python, libraries, input buffers and model
loading. It is the larger peak of the two workers for each model.

| Model | 18 short replies | Mean CPU ms, short | 126 session captures | Mean CPU ms, session | 37 session clips with 2–4 s speech | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| CAM++ | 8.0 / 9.8 | 15.5 | 20.8 / 86.0 | 76.9 | 58.8 / 80.3 | 464 |
| B2 | 7.7 / 9.4 | 15.6 | 22.2 / 94.3 | 83.4 | 65.3 / 93.9 | 479 |
| B3 | 13.6 / 18.0 | 28.1 | 47.0 / 189.0 | 166.6 | 129.2 / 188.1 | 492 |
| ReDimNet2+ | 39.5 / 57.0 | 86.8 | 165.6 / 700.1 | 602.3 | 472.7 / 641.0 | 575 |

Embeddings matched exactly across both passes. Accuracy counts each trial once.
No timing from the additional noise mixes or expanded short-clip tests is included.
