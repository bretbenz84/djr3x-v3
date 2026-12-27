"""Offline M-series Mac comparison. See docs/ASR_COMPARISON.md for setup and scoring."""
import argparse
import hashlib
from importlib import metadata
import json
import math
import os
from pathlib import Path
import random
import re
import resource
import statistics
import subprocess
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "local/asr-test"
MODELS = ("qwen", "fluid", "granite", "qvac")
FLUID_SHA = "a895beec91f927837e48e1db8824dc1d226a29847e053cbf1f85118919a15559"


def clips(folder: Path) -> list[Path]:
    paths = [manifest.parent / json.loads(line)["file"]
             for manifest in sorted(folder.glob("*/unreviewed.jsonl"))
             for line in manifest.read_text().splitlines() if line.strip()]
    if not paths:
        paths = sorted(folder.rglob("*.wav"))
    if not paths:
        raise ValueError(f"No captures under {folder}")
    random.Random(42).shuffle(paths)
    return paths


def read(path: Path) -> bytes:
    with wave.open(str(path)) as wav:
        if wav.getparams()[:3] != (1, 2, 16000) or not wav.getnframes():
            raise ValueError(f"Expected mono PCM16 16 kHz: {path}")
        return wav.readframes(wav.getnframes())


def memory() -> dict[str, int]:
    import ctypes
    # Darwin sys/resource.h, rusage_info_v4: UUID followed by uint64 fields.
    info = (ctypes.c_uint64 * 64)()
    if ctypes.CDLL(None).proc_pid_rusage(os.getpid(), 4, ctypes.byref(info)):
        raise OSError("proc_pid_rusage failed")
    return dict(footprint=info[9], peak_footprint=info[30], rss=info[8],
                peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def fluid_decoder(folder: Path):
    source = folder / "fluid_speech_mlx.py"
    if hashlib.sha256(source.read_bytes()).hexdigest() != FLUID_SHA:
        raise ValueError("Unexpected Fluid loader")
    sys.path.insert(0, str(folder))
    import fluid_speech_mlx as fluid
    model = fluid.load(folder, bits=8)

    def decode(audio):
        return model.generate(fluid.log_mel(audio, model.preprocessor_config))[0]
    return decode


def load(name: str):
    import numpy as np
    folder = HOME / name
    if name == "qwen":
        from r3x.adapters.asr import QwenASR
        from r3x.contracts import Capture, Cancellation
        from r3x.settings import Settings
        model = QwenASR(ROOT / "local/models/qwen3-asr", Settings().asr_trust_logprob)
        model.start()

        def transcribe(pcm):
            seconds = len(pcm) / 32000
            capture = Capture("bench", "saved", pcm, 0., seconds, seconds)
            result = model.transcribe(capture, Cancellation())
            return result.text, result.trusted
        return transcribe

    if name == "qvac":
        import sherpa_onnx
        model = sherpa_onnx.OfflineRecognizer.from_transducer(
            *(str(folder / f"{part}.int8.onnx") for part in ("encoder", "decoder", "joiner")),
            tokens=str(folder / "tokens.txt"), num_threads=4, feature_dim=128,
            model_type="nemo_transducer")

        def decode(audio):
            stream = model.create_stream()
            stream.accept_waveform(16000, audio)
            model.decode_stream(stream)
            return stream.result.text
    else:
        import mlx.core as mx
        if name == "fluid":
            generate = fluid_decoder(folder)

            def decode(audio):
                return generate(audio).text
        else:
            from mlx_audio.stt.utils import load_model
            model = load_model(str(folder))

            def decode(audio):
                return model.generate(audio).text

    def transcribe(pcm):
        text = decode(np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
        if name != "qvac":
            mx.synchronize()
        return text.strip(), None
    return transcribe


def worker(name: str, paths: list[Path], output: Path, cache_mib: int | None):
    sys.path[:0] = [str(ROOT / "src"), str(HOME / "packages")]
    started = time.perf_counter()
    if name != "qvac":
        import mlx.core as mx
        if cache_mib is not None:
            mx.set_cache_limit(cache_mib * 2**20)
    transcribe = load(name)
    loaded = time.perf_counter()
    transcribe(read(paths[0]))
    warm = time.perf_counter()
    print(name, "loaded", round(loaded - started, 2), "warmup", round(warm - loaded, 2), flush=True)
    with output.open("x") as out:
        for path in paths:
            pcm = read(path)
            start = time.perf_counter()
            text, trusted = transcribe(pcm)
            ms = 1000 * (time.perf_counter() - start)
            row = dict(sha256=hashlib.sha256(pcm).hexdigest(), seconds=len(pcm)/32000,
                       text=text, trusted=trusted, ms=ms, **memory())
            if name != "qvac":
                row.update(cache=mx.get_cache_memory(), active=mx.get_active_memory())
            print(json.dumps(row), file=out, flush=True)
    return dict(load_s=loaded - started, warmup_s=warm - loaded)


def run(args):
    paths = clips(args.audio)[:args.limit]
    if args.worker:
        name, folder = args.worker
        if name not in MODELS or Path(folder).resolve().parent != HOME.resolve():
            raise ValueError("Invalid worker arguments")
        timing = worker(name, paths, Path(folder) / (name + ".jsonl"), args.cache_mib)
        (Path(folder) / (name + ".json")).write_text(json.dumps(timing))
        return
    folder = HOME / time.strftime("run-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    order = MODELS[::-1] if args.reverse else MODELS
    versions = {dist.name: dist.version for dist in metadata.distributions(path=[str(HOME / "packages")])}
    for package in ("mlx", "mlx-audio", "numpy"):
        versions[package] = metadata.version(package)
    info = dict(order=order, cache_mib=args.cache_mib, versions=versions, python=sys.version,
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                dirty=bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)),
                mac=subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string", "hw.memsize"],
                                            text=True).splitlines(), count=len(paths))
    (folder / "run.json").write_text(json.dumps(info))
    cache = [] if args.cache_mib is None else ["--cache-mib", str(args.cache_mib)]
    for name in order:
        subprocess.run([sys.executable, __file__, "--local-audio", "--audio", str(args.audio),
                        "--limit", str(len(paths)), "--worker", name, str(folder), *cache],
                       env=dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1"), check=True)
    return folder


def words(text: str) -> list[str]:
    """Ignore case, punctuation and small integer formatting."""
    numbers = ("zero one two three four five six seven eight nine ten eleven twelve "
               "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()
    aliases = {str(i): word for i, word in enumerate(numbers)}
    aliases["ok"] = "okay"
    text = text.casefold().replace("’", "").replace("'", "").replace("+", " plus ")
    return [aliases.get(token, token) for token in re.findall(r"[^\W_]+", text)]


def distance(reference: list[str], predicted: list[str]) -> int:
    row = list(range(len(predicted) + 1))
    for i, expected in enumerate(reference, 1):
        previous, row = row, [i]
        for j, actual in enumerate(predicted, 1):
            row.append(min(previous[j] + 1, row[-1] + 1,
                           previous[j-1] + (actual != expected)))
    return row[-1]


def summarize(rows, refs):
    times = sorted(r["ms"] for r in rows)
    result = dict(clips=len(rows), audio_s=round(sum(r["seconds"] for r in rows), 3),
                  median_ms=round(statistics.median(times), 2),
                  p95_ms=round(times[math.ceil(.95 * len(times))-1], 2),
                  median_GiB=round(statistics.median(r["footprint"] for r in rows)/2**30, 3),
                  peak_GiB=round(max(r["peak_footprint"] for r in rows)/2**30, 3),
                  peak_rss_GiB=round(max(r["peak_rss"] for r in rows)/2**30, 3))
    speech_times = sorted(r["ms"] for r in rows if refs.get(r["sha256"]))
    if speech_times:
        result.update(speech_median_ms=round(statistics.median(speech_times), 2),
                      speech_p95_ms=round(speech_times[math.ceil(.95 * len(speech_times))-1], 2))
    speech = exact = errors = count = noise = false = 0
    rex = rex_hits = short_stops = stop_hits = 0
    for row in rows:
        label = refs.get(row["sha256"])
        if label is None:
            continue
        actual = words(row["text"])
        if label == "":
            noise += 1
            false += bool(actual)
            continue
        expected = words(label)
        if not expected:
            raise ValueError("Invalid speech reference")
        if "rex" in expected:
            rex += 1
            rex_hits += "rex" in actual
        if "stop" in expected and len(expected) <= 5:
            short_stops += 1
            stop_hits += "stop" in actual
        speech += 1
        exact += expected == actual
        errors += distance(expected, actual)
        count += len(expected)
    result.update(speech=speech, exact=exact, errors=errors, words=count,
                  wer_pct=round(100*errors/count, 2) if count else None,
                  rex_hits=rex_hits, rex_clips=rex, stop_hits=stop_hits, short_stops=short_stops,
                  noise=noise, noise_with_words=false, unscored=len(rows)-speech-noise)
    if rows[0].get("trusted") is not None:
        result["trusted_noise"] = sum(r["trusted"] for r in rows if refs.get(r["sha256"]) == "")
    return result


def report(folder: Path, reference_file: Path) -> None:
    refs = json.loads(reference_file.read_text()) if reference_file.exists() else {}
    info = json.loads((folder / "run.json").read_text())
    sequence = None
    summary = {}
    for name in MODELS:
        rows = [json.loads(line) for line in (folder / (name + ".jsonl")).read_text().splitlines()]
        ids = [r["sha256"] for r in rows]
        if len(ids) != info["count"] or (sequence is not None and sequence != ids):
            raise ValueError("Incomplete or mismatched audio sets")
        sequence = ids
        timing = json.loads((folder / (name + ".json")).read_text())
        summary[name] = dict(**summarize(rows, refs), **timing)
        print(name, json.dumps(summary[name]))
    if not summary["qwen"]["speech"]:
        print("No matching speech references. Accuracy unavailable.")
    summary["dataset_sha256"] = hashlib.sha256("".join(sequence).encode()).hexdigest()
    if refs:
        summary["reference_sha256"] = hashlib.sha256(reference_file.read_bytes()).hexdigest()
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-audio", required=True, action="store_true")
    parser.add_argument("--audio", type=Path, default=ROOT / "local/recordings")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    parser.add_argument("--references", type=Path, default=HOME / "references.json")
    parser.add_argument("--rescore", type=Path)
    parser.add_argument("--cache-mib", type=int, help="Limit MLX allocator cache in each worker")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if args.cache_mib is not None and args.cache_mib < 0:
        parser.error("cache size must be nonnegative")
    if args.limit is not None and args.limit < 1:
        parser.error("limit must be positive")
    folder = args.rescore or run(args)
    if folder:
        report(folder, args.references)


if __name__ == "__main__":
    main()
