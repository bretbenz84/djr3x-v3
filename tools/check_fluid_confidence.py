"""Offline Fluid confidence and capture-boundary experiments. See docs/ASR_COMPARISON.md."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import time
from typing import NamedTuple

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark_asr as bench


def measure(folder: Path, output: Path) -> None:
    import mlx.core as mx
    import numpy as np
    from r3x.session import stop_heard_over
    from r3x.adapters.asr import token_scores

    mx.set_cache_limit(512 * 2**20)
    decode = bench.fluid_decoder(bench.HOME / "fluid")

    def predict(pcm):
        result = decode(np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
        tokens = token_scores(result)
        return dict(text=result.text, tokens=tokens, stop=stop_heard_over(result.text, ""))

    with ((output / "clips.jsonl").open("x") as results,
          (output / "short.jsonl").open("x") as short,
          (output / "padded.jsonl").open("x") as padded,
          (output / "edges.jsonl").open("x") as edges):
        for manifest in sorted(folder.glob("*/unreviewed.jsonl")):
            previous = None
            entries = [json.loads(line) for line in manifest.read_text().splitlines() if line.strip()]
            for entry in sorted(entries, key=lambda e: e["capture_evidence"]["started_at"]):
                evidence = entry["capture_evidence"]
                start = evidence["started_at"]
                pcm = bench.read(manifest.parent / entry["file"])
                key = hashlib.sha256(pcm).hexdigest()
                row = dict(session=manifest.parent.name, sha256=key, **predict(pcm))
                print(json.dumps(row), file=results, flush=True)
                for ms, target in ((32, short), (500, padded)):
                    variant = dict(session=manifest.parent.name, sha256=key,
                                   **predict(pcm + bytes(ms * 32)))
                    print(json.dumps(variant), file=target, flush=True)
                if previous:
                    end, prior, audio, echo = previous
                    if echo and not evidence["echo_risk"] and abs(start - end) <= 1 / 16000:
                        # Counterfactuals only. Never pass playback audio to the live session.
                        variants = {"joined": audio + pcm, "silence": audio + bytes(16000)}
                        for ms in (32, 64, 96, 128, 160, 192, 256, 320, 512):
                            variants[f"leading_zeros_{ms}"] = bytes(ms * 32) + pcm
                            variants[f"zeros_{ms}"] = audio + bytes(ms * 32)
                            variants[f"append_{ms}"] = audio + pcm[:ms * 32]
                            variants[f"prepend_{ms}"] = audio[-ms * 32:] + pcm
                        for name, sample in variants.items():
                            print(json.dumps(dict(left=prior, right=key, variant=name, **predict(sample))),
                                  file=edges, flush=True)
                previous = (start + len(pcm) / 32000, key, pcm, evidence["echo_risk"])


class Sample(NamedTuple):
    session: str
    category: str
    score: float
    short_stop: bool
    detected: bool


def cases(rows, refs, aggregate) -> list[Sample]:
    """Group by recording session. Empty decodes are always rejected."""
    result = []
    for row in rows:
        label = refs.get(row["sha256"])
        if label is None:
            continue
        expected, actual = bench.words(label), bench.words(row["text"])
        score = aggregate(row["tokens"]) if row["tokens"] and actual else -1.
        category = "noise" if not label else "exact" if actual == expected else "error"
        result.append(Sample(row["session"], category, score,
                             "stop" in expected and len(expected) <= 5, row["stop"]))
    return result


def fit(train: list[Sample]) -> float:
    """Maximize balanced accuracy over exact vs incorrect nonempty decodes.

    Empty outputs are already rejected. Prefer the stricter floor on ties.
    """
    good = [x.score for x in train if x.category == "exact" and x.score >= 0]
    bad = [x.score for x in train if x.category != "exact" and x.score >= 0]
    if not good or not bad:
        raise ValueError("Need correct and incorrect nonempty decodes in every training fold")

    def utility(floor):
        return (sum(s >= floor for s in good) * len(bad)
                - sum(s >= floor for s in bad) * len(good), floor)

    return max(set(good) | {1.01}, key=utility)


def validate(samples: list[Sample]) -> dict:
    sessions = sorted({x.session for x in samples})
    if len(sessions) < 2:
        raise ValueError("Need labeled clips from multiple recording sessions")
    floors = {s: fit([x for x in samples if x.session != s]) for s in sessions}
    accepted = [x for x in samples if x.score >= floors[x.session]]
    counts = {kind: sum(x.category == kind for x in accepted) for kind in ("exact", "error", "noise")}
    return dict(sessions=len(sessions), floor_all=fit(samples),
                fold_range=[min(floors.values()), max(floors.values())], accepted=counts,
                accepted_stop_hits=sum(x.short_stop and x.detected for x in accepted))


def analyze(rows, refs):
    from r3x.adapters.asr import trust_floor

    samples = cases(rows, refs, min)
    stats = {key: sum(x.category == key for x in samples) for key in ("exact", "error", "noise")}
    stats["unscored"] = len(rows) - len(samples)
    stats["word_errors"] = sum(bench.distance(bench.words(refs[r["sha256"]]), bench.words(r["text"]))
                               for r in rows if refs.get(r["sha256"]))
    stats["noise_with_words"] = sum(x.category == "noise" and x.score >= 0 for x in samples)
    stats["short_stops"] = sum(x.short_stop for x in samples)
    stats["stop_rule_hits"] = sum(x.short_stop and x.detected for x in samples)
    stats["stop_rule_other_labeled"] = sum(x.detected and not x.short_stop for x in samples)
    stats["minimum"] = validate(samples)
    stats["mean"] = validate(cases(rows, refs, statistics.mean))
    # Fixed policies on the whole labeled cohort, separate from fold fitting.
    labeled = [r for r in rows if refs.get(r["sha256"]) is not None]
    policies = {str(f): (lambda text, f=f: f) for f in (.935, .925, .92, .90)}
    policies["live"] = trust_floor
    stats["fixed_minimum"] = {}
    for name, floor in policies.items():
        accepted = [x for x, row in zip(samples, labeled, strict=True) if x.score >= floor(row["text"])]
        stats["fixed_minimum"][name] = {
            kind: sum(x.category == kind for x in accepted) for kind in ("exact", "error", "noise")}
    return stats


def report(output, refs):
    def read_rows(name):
        return [json.loads(line) for line in (output / name).read_text().splitlines()]

    raw, short, padded = (read_rows(f"{key}.jsonl") for key in ("clips", "short", "padded"))
    keys = [r["sha256"] for r in raw]
    if not keys or any(keys != [r["sha256"] for r in variant] for variant in (short, padded)):
        raise ValueError("Missing or mismatched paired captures")
    edges = read_rows("edges.jsonl")
    summary = dict(clips=len(raw), boundaries=sum(r["variant"] == "joined" for r in edges),
                   raw=analyze(raw, refs), pad32=analyze(short, refs), pad500=analyze(padded, refs))
    for label, variant in (("pad32", short), ("pad500", padded)):
        summary[label]["changed_text"] = sum(bench.words(a["text"]) != bench.words(b["text"])
                                             for a, b in zip(raw, variant))
    hits = {}
    for edge in edges:
        if edge["stop"]:
            hits.setdefault((edge["left"], edge["right"]), []).append(edge["variant"])
    summary["stop_edges"] = list(hits.values())
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-audio", action="store_true", required=True)
    parser.add_argument("--audio", type=Path, default=bench.ROOT / "local/recordings")
    parser.add_argument("--references", type=Path, default=bench.HOME / "references.json")
    parser.add_argument("--rescore", type=Path)
    args = parser.parse_args()
    if not args.references.is_file():
        parser.error("Provide independent PCM-keyed references before calibration")
    refs = json.loads(args.references.read_text())
    sys.path.insert(0, str(bench.ROOT / "src"))
    output = args.rescore or bench.HOME / time.strftime("confidence-%Y%m%d-%H%M%S")
    if not args.rescore:
        if not any(args.audio.glob("*/unreviewed.jsonl")):
            parser.error("Need session manifests with timestamps and echo flags")
        os.environ["HF_HUB_OFFLINE"] = "1"
        sys.path.insert(1, str(bench.HOME / "packages"))
        output.mkdir(parents=True)
        print(output, flush=True)
        measure(args.audio, output)
    print(json.dumps(report(output, refs), indent=2))


if __name__ == "__main__":
    main()
