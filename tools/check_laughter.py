"""Exercise the installed detector on shipped recordings, without a microphone or playback."""
from pathlib import Path
import resource
import statistics
import sys
import time

from r3x.adapters.laughter import LaughDetector, MODEL_FILE
from r3x.capture import Frame
from r3x.contracts import Capture
from r3x.laughter import LaughExchange
from r3x.laughs import ASSETS, read_pcm
from r3x.settings import ScratchPaths


class Measurements:
    def __init__(self):
        self.times = []
        self.peak = 0.

    def emit(self, event, **fields):
        if event == 'laugh_inference':
            self.times.append(fields['seconds'] * 1000)
            self.peak = max(self.peak, fields['score'])

    @staticmethod
    def clock():
        return 10.  # Simulated end of the independent capture below.


def replay(exchange, pcm, at):
    detector = exchange.detector
    trace = Measurements()
    exchange.trace = trace
    exchange.arm('laugh_along', 'test', 0, at)
    # Advance simulated input time, letting each scheduled job finish first.
    for block in range(128):
        start = at + block * .032
        part = pcm[block*1024:(block+1)*1024].ljust(1024, b'\0')
        detector.feed(Frame(part, start, start+.032), exchange.window)
        if block % 8 != 7:
            continue
        deadline = time.monotonic() + 5.
        while not detector.results:
            if detector.failure or time.monotonic() > deadline:
                raise RuntimeError(detector.failure or 'Detector timed out')
            time.sleep(.001)
        burst = exchange.candidate(start+.032)
        if burst or not exchange.window:
            break
    return burst, trace


def main():
    import numpy as np
    root = ScratchPaths.for_project(Path(__file__).resolve().parents[1]).root
    detector = LaughDetector(root / MODEL_FILE)
    times = []
    detected = 0
    cpu = 0.
    try:
        began = time.monotonic()
        detector.start()
        print(f'Load and warmup {time.monotonic()-began:.2f} s')
        exchange = LaughExchange(detector, Measurements())
        for i, number in enumerate(('silence', '83', '90', '16', '26')):
            pcm = b''
            if number != 'silence':
                samples = np.frombuffer(read_pcm(ASSETS / (number+'.wav')), '<i2')
                positions = np.arange(0, len(samples), 22050/16000)
                pcm = np.interp(positions, np.arange(len(samples)), samples).astype('<i2').tobytes()
            started = time.process_time()
            burst, trace = replay(exchange, pcm, i*10.)
            cpu += time.process_time()-started
            times.extend(trace.times)
            reaction = f'intensity {burst.score}, step {burst.rank+1}' if burst else 'no response'
            print(f'{number:>7}   peak probability {trace.peak:.4f}   {reaction}')
            if burst and not pcm:
                raise RuntimeError('False response to silence')
            detected += int(bool(burst))
            # No preceding joke. Include the same quiet tail as an early speech endpoint.
            audio = (pcm or bytes(64000)) + bytes(7168)
            capture = Capture(number, 'offline', audio, 10.-len(audio)/32000, 9.776, 10.)
            separate = LaughExchange(detector, Measurements())
            reviewed = separate.review(capture, 0, trusted=False)
            print('          independent capture:', 'offer a decision' if reviewed else 'no candidate')
            if bool(reviewed) != bool(pcm):
                raise RuntimeError('Unexpected captured laughter result on ' + number)
        if not detected:
            raise RuntimeError('No laughter detected on shipped clips')
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        mib = peak / (1024**2 if sys.platform == 'darwin' else 1024)
        print(f'CPU {1000*cpu/len(times):.1f} ms/window   estimated {100*cpu/(len(times)*.256):.1f}% '
              'of one core while listening for a laugh')
        print(f'{len(times)} windows   median {statistics.median(times):.1f} ms   '
              f'p95 {np.percentile(times, 95):.1f} ms   peak process RSS {mib:.0f} MiB')
    finally:
        detector.close()


if __name__ == '__main__':
    main()
