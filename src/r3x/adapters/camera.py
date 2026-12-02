"""One explicit macOS camera owner, shared latest frames, paced CPU face analysis."""
import shutil
import re
import threading
import time
from uuid import uuid4
from ..contracts import ProviderFailure
from ..expressions import ExpressionWatch
from ..faces import FaceTracker
from ..vision import Frame, FrameHub
from ..providers import Capability
from .face import FaceEncoder, NAMESPACE

def select_camera(device_listing: str, name: str) -> int:
    video,devices = False,[]
    for line in device_listing.splitlines():
        if "AVFoundation video devices:" in line:
            video = True
        elif "AVFoundation audio devices:" in line:
            video = False
        elif video and (match:=re.search(r"\[(\d+)\]\s+(.+)$",line)):
            devices.append((int(match[1]),match[2].strip()))
    exact = [i for i,n in devices if n.casefold()==name.casefold()]
    matches = exact or [i for i,n in devices if name.casefold() in n.casefold()]
    if not name or len(matches)!=1:
        raise ProviderFailure("CameraNameMissingOrAmbiguous")
    return matches[0]



def look_rest(took, thermal=None):
    """Seconds to wait before the next look at faces. Two looks a second while a look is quick. When the
    Mac says it is hot, or a look took over a second (it is being slowed), he rests as long as the look
    took, a second at least: on a slowed processor the face reader was the one job that never paused, and
    replies waited behind it (December 1)."""
    if (thermal or 0) >= 1 or took > 1.:
        return max(1., took)
    return max(0., .5-took)


class Camera:
    """model_path None: capture only (telepresence video), with no face models and no analysis. An
    output_width then has ffmpeg scale the frames down (the height keeps the aspect, rounded even)."""
    def __init__(self, device_name, model_path, trace=None, width=1280, height=720, framerate=30.0, *,
                 output_width=None, thermal_level=None):
        self.device_name, self.trace = device_name, trace
        self.thermal_level = thermal_level   # thermal.ThermalGauge.level, when the app passes one.
        self.width,self.height = width,height
        self.framerate = framerate
        if output_width is not None and (model_path is not None or type(output_width) is not int
                                         or output_width % 2 or not 160 <= output_width <= width):
            raise ValueError('OutputWidthNeedsCaptureOnlyCamera')
        self.frame_width = output_width or width
        self.frame_height = height if output_width is None else max(2, round(height * output_width / width / 2) * 2)
        self.encoder = FaceEncoder(model_path) if model_path is not None else None
        self.process = self.worker = self.analysis_worker = None
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.tracker = FaceTracker(ExpressionWatch())
        self.expressions = None   # adapters.expression.ExpressionReader, when it started.
        self.on_faces = None      # The picture of the present hears about looks between turns.
        self.hub = FrameHub()
        self.hub.register("faces")
        self.failure = None
        self.profiles = lambda: {}
        self.session_id = uuid4().hex
        self.capability = Capability("camera","AVFoundation ffmpeg + SCRFD/EdgeFace CPU",
            "optional persistent face recognition; separate from acoustic identity",NAMESPACE,
            ("opencv-python","numpy","onnxruntime"),("named macOS camera", "ffmpeg", f"{width}x{height}@{framerate}fps; face analysis <=2fps"),required=False) \
            if self.encoder is not None else Capability("camera","AVFoundation ffmpeg","video frames only; no face models",
            None,(),("named macOS camera","ffmpeg",f"{width}x{height}@{framerate}fps scaled to {self.frame_width}x{self.frame_height}"),
            required=False)

    def start(self):
        import subprocess
        if not self.device_name or any(ord(c)<32 for c in self.device_name):
            raise ProviderFailure("CameraNameMissingOrInvalid")
        executable = shutil.which("ffmpeg")
        if not executable: raise ProviderFailure("FFmpegMissing")
        try:
            listing = subprocess.run([executable,"-hide_banner","-f","avfoundation","-list_devices","true","-i",""],
                stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=5)
        except subprocess.TimeoutExpired:
            raise ProviderFailure("CameraEnumerationTimedOut") from None
        index = select_camera(listing.stderr,self.device_name)
        if self.encoder is not None:
            self.encoder.start()
        scale = ["-vf",f"scale={self.frame_width}:{self.frame_height}"] if (self.frame_width,self.frame_height)!=(self.width,self.height) else []
        self.process = subprocess.Popen([executable,"-nostdin","-loglevel","error","-f","avfoundation",
            "-pixel_format","uyvy422","-framerate",str(self.framerate),"-video_size",f"{self.width}x{self.height}","-i",str(index)+":none","-an",
            *scale,"-pix_fmt","bgr24","-fps_mode","passthrough","-f","rawvideo","pipe:1"],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
        self.worker = threading.Thread(target=self._read,name="r3x-camera",daemon=True)
        self.worker.start()
        if self.encoder is not None:
            self.analysis_worker = threading.Thread(target=self._analyze,name="r3x-faces",daemon=True)
            self.analysis_worker.start()
        if not self.ready.wait(10) or self.failure:
            raise ProviderFailure(self.failure or ("CameraDidNotProduceAnalyzedFrame" if self.encoder is not None
                                                   else "CameraDidNotProduceFrame"))

    def _failed(self,exc):
        if not self.stop.is_set():
            self.failure = str(exc) if isinstance(exc, ProviderFailure) else type(exc).__name__
            self.ready.set()
            if self.trace: self.trace.emit("provider_failed",capability="camera",error_type=type(exc).__name__,reason=self.failure)
            self.cancel()

    def _read(self):
        try:
            size = self.frame_width*self.frame_height*3
            previous = None
            duplicates = 0
            while not self.stop.is_set():
                pixels = bytearray()
                while len(pixels)<size and not self.stop.is_set():
                    chunk = self.process.stdout.read(size-len(pixels))
                    if not chunk: raise ProviderFailure("CameraStreamEnded")
                    pixels.extend(chunk)
                if not self.stop.is_set():
                    current = bytes(pixels)
                    if current == previous:
                        duplicates += 1
                        if duplicates == 1 and self.trace:
                            self.trace.emit('camera_duplicate_frame', reason='identical_pixels_not_fresh_evidence')
                        continue
                    if duplicates and self.trace:
                        self.trace.emit('camera_frames_resumed', skipped_duplicates=duplicates)
                    duplicates = 0
                    previous = current
                    self.hub.publish(Frame(uuid4().hex,self.device_name,self.session_id,time.monotonic(),
                                           self.frame_width,self.frame_height,current))
                    if self.encoder is None:
                        self.ready.set()   # Capture only: a frame is all startup waits for.
        except Exception as exc: self._failed(exc)

    def _analyze(self):
        last = None
        try:
            while not self.stop.is_set():
                frame = self.hub.take("faces",last)
                if frame is None: continue
                last = frame.frame_id
                began = time.monotonic()
                if began-frame.at>.5: continue
                detections = self.encoder.analyze(frame)
                readings = self._read_expressions(frame, detections)
                with self.lock: epoch = self.tracker.epoch
                # Memory is read outside the camera lock. October 12: a reply holding the
                # memory lock checked the faces in view while this worker held the camera
                # lock waiting for memory, and Rex froze mid-conversation.
                profiles = self.profiles()
                with self.lock:
                    if self.tracker.epoch != epoch: continue   # A forget cleared faces meanwhile.
                    rows = self.tracker.update([d[0] for d in detections],frame.at,[d[1] for d in detections],profiles,readings)
                self.ready.set()
                self._tell_faces(rows, frame.at)
                if self.trace:
                    self.trace.emit("camera_frame",faces=len(rows),frame_id=frame.frame_id,
                        recognized=sum(r['identity'] is not None for r in rows),
                        detector=getattr(self.encoder.detector,'diagnostics',{}),
                        source_frame_sha256=getattr(self.encoder,'frame_digest',None),
                        face_details=list(rows),
                        processing_seconds=time.monotonic()-began,source_age_seconds=began-frame.at)
                del frame, detections
                self.stop.wait(look_rest(time.monotonic()-began, self.thermal_level() if self.thermal_level else None))
        except Exception as exc: self._failed(exc)

    def _read_expressions(self, frame, detections):
        """What each face shows. A failed reader costs the looks for this run, never the faces."""
        reader = self.expressions
        if reader is None or not detections:
            return None
        try:
            return reader.read_faces(frame, [d[1].native_box for d in detections])
        except Exception as exc:
            self.expressions = None
            if self.trace: self.trace.emit("provider_failed",capability="expressions",error_type=type(exc).__name__)
            return None

    def _tell_faces(self, rows, at):
        """Outside the camera lock (see the October 12 note in _analyze)."""
        if self.on_faces is None or not rows:
            return
        try:
            self.on_faces(rows, at)
        except Exception as exc:   # Bookkeeping must not stop the eyes.
            if self.trace: self.trace.emit("expression_note_failed",error_type=type(exc).__name__)

    def latest(self, now):
        with self.lock:
            if self.failure or self.stop.is_set() or not self.tracker.history: return ()
            at, rows = self.tracker.history[-1]
            return rows if 0<=now-at<=self.tracker.fresh_for else ()

    def during(self,start,end):
        with self.lock:
            return () if self.failure or self.stop.is_set() else self.tracker.during(start,end)

    def invalidate(self):
        with self.lock:
            self.tracker.clear()
            return self.tracker.epoch

    def cancel(self):
        self.stop.set()
        self.hub.close()
        if self.process and self.process.poll() is None: self.process.terminate()

    def close(self):
        self.cancel()
        if self.process:
            import subprocess
            try: self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        for worker in (self.worker,self.analysis_worker):
            if worker:
                worker.join(3)
                if worker.is_alive(): raise ProviderFailure("CameraWorkerDidNotStop")
        if self.process: self.process.stdout.close()
        self.invalidate()
        if self.encoder is not None:
            self.encoder.close()
        self.process = None
