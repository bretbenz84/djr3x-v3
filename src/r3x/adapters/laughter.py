"""Zencastr laughter-detection ONNX. Explicit local load, one replaceable CPU job."""
from collections import deque
import hashlib
from pathlib import Path
import threading
import time

from ..contracts import ProviderFailure
from ..providers import Capability
from ..laughter import Reading

REVISION = '849623f8338341d7e07be00a487337e0086ec14d'
MODEL_FILE = 'models/laughter/model.onnx'
SHA256 = 'fa6445a9738c66b319d36b716d860b21703fba1fe41e1137e82ca288b04cb74f'


class LaughDetector:
    def __init__(self, path: Path):
        self.path = path
        self.capability = Capability('laughter', 'Zencastr', 'shared laughter and captured room laughs',
            'laughter-detection:' + REVISION[:12], ('onnxruntime', 'numpy'),
            (str(path), 'CPU:2 threads'), required=False)
        self.session = None
        self.thread = None
        self.failure = None
        self._frames = deque(maxlen=32)
        self._job = None
        self._wake = threading.Condition()
        self._stop = False
        self._next = 0.
        self._epoch = None
        self.results = deque(maxlen=8)
        self.skipped = 0

    def start(self):
        if self.path.resolve() != self.path or not self.path.is_file():
            raise ProviderFailure('LaughterModelMissingOrLinked')
        with self.path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != SHA256:
                raise ProviderFailure('LaughterModelDigestMismatch')
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        self.session = ort.InferenceSession(str(self.path), sess_options=options, providers=['CPUExecutionProvider'])
        self.analyze(0, 0., bytes(32000))
        self.thread = threading.Thread(target=self._run, name='r3x-laughter', daemon=True)
        self.thread.start()

    def analyze(self, epoch: int, end: float, pcm: bytes) -> Reading:
        import numpy as np
        began = time.monotonic()
        wave = np.zeros((1, 64000), dtype=np.float32)
        n = len(pcm) // 2
        if n < 16000 or n > 64000 or n % 800:
            raise ProviderFailure('InvalidLaughterWindow')
        wave[0, :n] = np.frombuffer(pcm, '<i2') / 32768.
        scores, valid = self.session.run(['frame_probs', 'frame_mask'],
            {'waveform': wave, 'n_valid': np.array([n], dtype=np.int64)})
        bins = scores[valid]
        if bins.size != min(24, (n + 2559) // 2560) or not np.all((bins >= 0) & (bins <= 1)):
            raise ProviderFailure('InvalidLaughterScores')
        levels = 10*np.log10(1e-10 + np.mean(wave[0, :n].reshape(-1, 800)**2, axis=1))
        return Reading(epoch, end, tuple(map(float, bins)), tuple(map(float, levels)), time.monotonic()-began)

    def gap(self):
        self._frames.clear()
        with self._wake:
            self._job = None

    def feed(self, frame, window):
        # Listening thread only. Retain a second for replies whose tool finishes after playback.
        self._frames.append(frame)
        if not window or self.failure or self._stop:
            return
        epoch, after, until = window
        if self._epoch != epoch:
            self._epoch, self._next = epoch, after + .25
        if self._next <= frame.ended_at <= until:
            self._next = frame.ended_at + .25
            with self._wake:
                if self._job is not None:
                    self.skipped += 1
                self._job = epoch, after, tuple(self._frames)
                self._wake.notify()

    def _run(self):
        try:
            while True:
                with self._wake:
                    self._wake.wait_for(lambda: self._stop or self._job is not None)
                    if self._stop:
                        return
                    (epoch, after, frames), self._job = self._job, None
                end = frames[-1].ended_at
                # Exclude every frame touching Rex's delivery, including on an isolated mic.
                pcm = b''.join(f.pcm if f.started_at >= after and not f.echo_risk else bytes(len(f.pcm))
                               for f in frames)
                self.results.append(self.analyze(epoch, end, pcm[-32000:].rjust(32000, b'\0')))
        except Exception as exc:
            self.failure = type(exc).__name__

    def cancel(self):
        with self._wake:
            self._stop = True
            self._job = None
            self._wake.notify()

    def close(self):
        self.cancel()
        if self.thread and self.thread.is_alive():
            self.thread.join(2)
            if self.thread.is_alive():
                raise ProviderFailure('LaughterWorkerStuck')
        self.session = None
        self._frames.clear()
        self.results.clear()
