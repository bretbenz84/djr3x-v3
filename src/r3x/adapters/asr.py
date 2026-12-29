"""Offline Fluid Speech Pro 8-bit. The pinned loader is verified before execution."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import math
from pathlib import Path
import threading
import time
from types import ModuleType

from ..contracts import Capture, Cancellation, Cancelled, ProviderFailure, Transcript
from ..providers import Capability
from ..mlx_schedule import MLX_LOCK
from ..spelling import compile_table, correct

MODEL_DIR = "models/fluid-speech-pro"
REVISION = "aeb1d4e43487586b15d86c0a1dd4511e1cf6b7a0"
FILES = {
    "fluid_speech_mlx.py": "a895beec91f927837e48e1db8824dc1d226a29847e053cbf1f85118919a15559",
    "config.json": "c79978692bc5c24bcbfa07032fa4ba75de3846b6cd86ee630673158671312b69",
    "model.8bit.safetensors": "2a09ae3033356b3acd9b782da5183f80609806169e10629dcc38bca766a98ca7",
}
PAD = bytes(512 * 2)  # 32 ms at 16 kHz, only on the ASR copy (see docs/ASR_COMPARISON.md).


def trust_floor(text: str) -> float:
    # A single uncertain token penalizes longer sentences. Keep the stricter
    # floor for short replies, where saved room noise decoded as "Yeah."
    words = sum(any(c.isalnum() for c in part) for part in text.split())
    return .90 if words >= 3 else .935


def prepared(folder: Path) -> bool:
    return (folder.is_absolute() and folder.resolve() == folder
            and all((folder / name).is_file() and not (folder / name).is_symlink() for name in FILES))


def fluid_decoder(folder: Path):
    if not prepared(folder):
        raise ProviderFailure("ASRModelMissingOrLinked")
    source = (folder / "fluid_speech_mlx.py").read_bytes()
    if hashlib.sha256(source).hexdigest() != FILES["fluid_speech_mlx.py"]:
        raise ProviderFailure("ASRLoaderDigestMismatch")
    for name in ("config.json", "model.8bit.safetensors"):
        with (folder / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != FILES[name]:
                raise ProviderFailure("ASRModelDigestMismatch")
    # Run only the checked bytes, without adding a writable model folder to sys.path.
    fluid = ModuleType("fluid_speech_mlx")
    exec(compile(source, str(folder / "fluid_speech_mlx.py"), "exec"), fluid.__dict__)
    model = fluid.load(folder, bits=8)

    def decode(audio):
        return model.generate(fluid.log_mel(audio, model.preprocessor_config))[0]
    return decode


@contextmanager
def asr_metal():
    with MLX_LOCK:
        import mlx.core as mx
        previous = mx.set_cache_limit(512 * 2**20)
        try:
            yield
        finally:
            mx.set_cache_limit(previous)


def decode_pcm(decode, pcm: bytes):
    import numpy as np
    import mlx.core as mx
    result = decode(np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
    mx.synchronize()
    return result


def token_scores(result) -> list[float]:
    return [t.confidence for t in result.tokens if any(c.isalnum() for c in t.text)]


class FluidASR:
    def __init__(self, root: Path, corrections=None):
        self.folder = root / MODEL_DIR
        self.corrections = compile_table(corrections or {})
        self.decode = None
        # MLX streams belong to a thread. Startup, ordinary turns and drive peeks
        # come from different callers, so one worker owns every native operation.
        self.worker: ThreadPoolExecutor | None = None
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.capability = Capability("asr", "parakeet-mlx", "batch transcription with token confidence",
                                     "Fluid Speech Pro 8-bit", ("parakeet-mlx", "dacite", "mlx", "numpy"),
                                     (str(self.folder), "Metal"))

    def start(self):
        with self.lock:
            if self.decode is not None:
                return
            if not prepared(self.folder):
                raise ProviderFailure("ASRModelMissingOrLinked")
            self.stopping.clear()
            worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="r3x-fluid")
            try:
                worker.submit(self._load).result()
            except BaseException:
                worker.shutdown()
                raise
            self.worker = worker

    def _load(self):
        try:
            with asr_metal():
                self.decode = fluid_decoder(self.folder)
        except ProviderFailure:
            raise
        except Exception as exc:
            raise ProviderFailure("ASRLoadFailed") from exc

    def cancel(self):
        self.stopping.set()

    def close(self):
        self.cancel()
        with self.lock:
            if self.worker is not None:
                try:
                    self.worker.submit(self._release).result()
                finally:
                    self.worker.shutdown()
                    self.worker = None

    def _release(self):
        with MLX_LOCK:
            self.decode = None

    def transcribe(self, capture: Capture, cancel: Cancellation) -> Transcript:
        if capture.sample_rate != 16000 or len(capture.pcm) % 2 or not capture.pcm:
            raise ProviderFailure("InvalidASRPCM")
        with self.lock:
            cancel.check()
            if self.worker is None:
                raise ProviderFailure("ASRNotStarted")
            if self.stopping.is_set():
                raise Cancelled()
            return self.worker.submit(self._transcribe, capture, cancel).result()

    def _transcribe(self, capture: Capture, cancel: Cancellation) -> Transcript:
        try:
            with asr_metal():
                cancel.check()
                if self.stopping.is_set():
                    raise Cancelled()
                started = time.monotonic()
                result = decode_pcm(self.decode, capture.pcm + PAD)
        except Cancelled:
            raise
        except Exception as exc:
            raise ProviderFailure("ASRDecodeFailed") from exc
        # Native batch inference is indivisible. Never deliver a stale return.
        cancel.check()
        if self.stopping.is_set():
            raise Cancelled()
        if time.monotonic() - started > 30:
            raise ProviderFailure("ASRDeadline")
        text = result.text.strip()
        scores = token_scores(result)
        minimum = min(scores) if scores and all(math.isfinite(s) and 0 <= s <= 1 for s in scores) else None
        trusted = bool(text and minimum is not None and minimum >= trust_floor(text) and not capture.truncated)
        fixed = correct(text, self.corrections)
        return Transcript(fixed, None, trusted, text if fixed != text else None, min_confidence=minimum)
