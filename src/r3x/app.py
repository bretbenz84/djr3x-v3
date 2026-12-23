"""Explicit composition of the complete core; no hardware starts during inspection."""
from dataclasses import asdict, replace
from pathlib import Path
import platform
import time

from .adapters.laughter import MODEL_FILE as LAUGHTER_MODEL
from .adapters.turn import MODEL_FILE as TURN_MODEL
from .adapters.voice_check import MODEL_FILE as VOICE_CHECK_MODEL
from .camera_depth import MODEL_FILE as DEPTH_MODEL
from .providers import ProviderOwner, dependency_status
from .settings import ScratchPaths, Settings
from .settings import Secrets


class App:
    def __init__(self, settings: Settings, project: Path, owner: ProviderOwner | None = None):
        self.settings = settings
        self.paths = ScratchPaths.for_project(project)
        self.owner = owner if owner is not None else ProviderOwner()
        self.live_components = None
        self.robot = None
        self.leds = None
        self.drive = None
        self.radar = None
        self.startup_audio = None
        self.hardware_handoff = None
        self.cloner = None
        self.voice_clones = None
        self.early = None
        self.model_switch = None

    def configure_live(self):
        from .adapters.asr import QwenASR
        from .adapters.audio import AudioSink, Microphone, SileroVAD
        from .adapters.hosted import ElevenLabsTTS
        from .adapters.voice import CAMPlus
        from .adapters.camera import Camera
        from .thermal import ThermalGauge
        secrets = Secrets.load(self.paths.root)
        asr = QwenASR(self.paths.root / "models/qwen3-asr", self.settings.asr_trust_logprob,
                      self.settings.transcript_corrections)
        vad = SileroVAD(self.settings.vad_threshold)
        turn = None
        if self.settings.smart_turn_enabled:
            from .adapters.turn import SmartTurn
            turn = SmartTurn(self.paths.root / TURN_MODEL)
        detector = None
        if self.settings.spontaneous_laughter_enabled:
            from .adapters.laughter import LaughDetector
            detector = LaughDetector(self.paths.root / LAUGHTER_MODEL)
        voice_check = room_sounds = None
        if self.settings.voice_check_enabled or self.settings.room_sounds_enabled:
            from .adapters.voice_check import VoiceCheck
            voice_check = VoiceCheck(self.paths.root / VOICE_CHECK_MODEL)   # One CED-Tiny for both.
        if self.settings.room_sounds_enabled:
            from .room_sounds import RoomSounds
            room_sounds = RoomSounds(voice_check, self.paths.root / 'room-sounds')
        from .adapters import claude as hosted_models   # Every hosted model follows settings.llm_provider.
        self.model_switch = hosted_models.ModelSwitch()   # Claude first, then the OpenAI balance (owner, November 10).
        brain = hosted_models.reply_brain(self.settings, secrets, self.model_switch)
        agency_planner = hosted_models.agency_planner(self.settings, secrets, self.model_switch)
        # OpenAI only, on demand for joke and roast requests.
        joke_writer = None
        if self.settings.joke_writer_enabled and self.settings.llm_provider == 'openai':
            from .adapters.hosted import OpenAIJokeWriter
            joke_writer = OpenAIJokeWriter(secrets.openai_api_key, self.settings.agency_planner_model,
                                          'fast')   # Someone asked and is waiting.
        # The daily reflection (December 12): paid, so only when the owner has turned it on.
        reflector = hosted_models.reflector(self.settings, secrets) if self.settings.reflection_enabled else None
        from .voice_modes import MODELS, REX_VOICE, VOICES
        tts = ElevenLabsTTS(secrets.elevenlabs_api_key, REX_VOICE, VOICES, MODELS)
        from .speech_level import PCMLeveler
        tts.level = PCMLeveler   # V2 per-phrase loudness leveling (numpy/scipy load on first speech).
        sink = AudioSink(self.settings.output_device_name)
        mic = Microphone(self.settings, lambda: False)
        encoder = CAMPlus(self.paths.root / "models/campplus.onnx")
        camera = Camera(self.settings.camera_device_name,self.paths.root / "models/faces",
                        width=self.settings.camera_width, height=self.settings.camera_height,
                        framerate=self.settings.camera_framerate,
                        thermal_level=ThermalGauge().level) if self.settings.camera_enabled else None
        from .observations import PublicObservations
        from .scene import SceneObserver
        from .news import NewsCache
        search = hosted_models.news_search(self.settings, secrets, self.model_switch) if self.settings.news_search_enabled else None
        public = PublicObservations(self.settings, search=search, cache=NewsCache(self.paths.root / 'cache/news.json')) \
            if self.settings.news_feed_urls or self.settings.weather_enabled or search else None
        scene = SceneObserver(camera) if camera and self.settings.scene_observations_enabled else None
        from .weather import Weather
        weather = Weather(self.settings) if self.settings.weather_enabled else None
        web = None
        if self.settings.web_search_enabled:
            # Looking something up when asked (owner, November 28; V2's web search).
            from .web_search import WebSearch
            web = WebSearch(hosted_models.web_search(self.settings, secrets, self.model_switch), self.settings)
        house = None
        if self.settings.homebridge_url:
            # The house's devices through Homebridge (owner, November 17), with Rex's own non-admin account.
            from .house import House
            house = House(self.settings, secrets.homebridge_username, secrets.homebridge_password)
        music = None
        if self.settings.apple_music_enabled:
            # Songs from the owner's Apple Music library, played by the Music app (owner, November 18).
            from .music import AppleMusic
            music = AppleMusic(self.settings)
        from .objects import Objects
        from .adapters.objects import ObjectDetector
        objects = Objects(camera,ObjectDetector(self.paths.root / 'models/objects/rfdetr-nano.onnx'),scene=scene) if camera and self.settings.object_memory_enabled else None
        places = None
        if camera and self.settings.place_recognition_enabled:
            from .adapters.places import PlaceEncoder
            from .places import Places
            places = Places(camera, PlaceEncoder(self.paths.root / 'models/places/mobileclip-s2.onnx'), None)
        camera_depth = None
        if camera and self.settings.drive_port:
            # What the camera sees beside his path while the wheels roll (owner, November 24: a hallway corner
            # between the depth grid's view and the side beam).
            from .camera_depth import CameraDepth
            camera_depth = CameraDepth(camera, self.paths.root / DEPTH_MODEL)
        from .inspection import CurrentView
        inspection = CurrentView(scene, camera=camera) if scene else None
        from .adapters.flex import FlexControl
        from .direction import Direction
        direction = Direction(FlexControl()) if self.settings.direction_enabled else None
        if self.settings.led_port:
            from .leds import LEDs, LIVE_STARTUP_SECONDS
            # The startup lights are paced to this start and locked by ready() once everything has loaded.
            self.leds = LEDs(self.settings.led_port, startup_seconds=LIVE_STARTUP_SECONDS)
        if self.settings.servo_port:
            from .robot_servos import RobotServos
            # With wheels, their range sensors decide when the reaching arms first come out.
            self.robot = RobotServos(self.settings.servo_port, arm_guard=bool(self.settings.drive_port))
        locator = None
        if self.settings.drive_port:
            from .drive import DriveBase, Radar
            self.radar = Radar(self.settings.radar_port) if self.settings.radar_port else None
            self.drive = DriveBase(self.settings.drive_port, radar=self.radar)
            if self.robot:
                # Owner, November 20: the throttle arm comes out at the wake when its space reads clear.
                # The wheels connect right after the wake; joined only once everything had loaded (about
                # 20 s), the arm came out after the ready line (run b048ba2f, 27.7 s). Joined here, the
                # drive owner reads the front right as soon as it connects. Nothing moves the base before live.
                self.drive.servos = self.robot
                self.robot.arm_space = self.drive.space
            if camera:
                locator = hosted_models.visual_locator(self.settings, secrets, self.model_switch)
        from .adapters.keywords import WORDS
        keywords = None
        if any((self.paths.root / 'models/wake' / (w + '.onnx')).is_file() for w in WORDS):
            # The owner's keywords (October 25): "stop" while the wheels run, "Hey Rex" over his voice.
            from .adapters.keywords import KeywordSpotter
            keywords = KeywordSpotter(self.paths.root / 'models/wake')
        if self.settings.impersonation_enabled:
            from .adapters.breeze import VoiceCloner
            self.cloner = VoiceCloner(self.paths.root / 'models/breeze-tts-8bit', level=PCMLeveler)
            # "Impersonate me" is the speaker's ElevenLabs clone (owner, November 19); famous voices stay local.
            from .adapters.eleven_voices import VoiceClones
            self.voice_clones = VoiceClones(secrets.elevenlabs_api_key, level=PCMLeveler)
        expressions = None
        if camera and self.settings.face_expressions_enabled:
            from .adapters.expression import ExpressionReader
            expressions = ExpressionReader(self.paths.root / 'models/faces/face_landmarker.task')
        # A disconnected camera removes its dependents for this run, not the setting.
        for provider,requires in ((scene,('camera',)),(inspection,('scene_observations',)),(objects,('camera',)),(places,('camera',)),(camera_depth,('camera',))):
            if provider:
                provider.capability = replace(provider.capability,requires=requires)
        self.live_components = (asr, vad, encoder, brain, tts, sink, mic) + tuple(p for p in (camera,expressions,public,weather,web,house,music,scene,inspection,direction,objects,places,camera_depth,locator,agency_planner,joke_writer,reflector,self.cloner,self.voice_clones,keywords,turn,voice_check,room_sounds,detector) if p)
        # Audio output is ready for failure notices before device startup.
        # Servo wake/settle completes before microphone or camera starts. Keep
        # tuple indexing stable for core composition; only lifecycle order changes.
        # Wheels connect after servo wake; connecting never moves the base.
        wheels = tuple(p for p in (self.radar, self.drive) if p)
        # The startup sound's build plays with the servo wake, its finish when he is ready, and a short
        # ready line is said once he can listen; the same owner keeps his saved lines and the power-down clip. The please-wait
        # line and the droid filler are retired (owner, November 20).
        from .startup_audio import StartupAudio
        self.startup_audio = StartupAudio(tts, sink, self.paths.root / 'cache', wake_motion=self.robot is not None)
        if self.leds:
            self.startup_audio.on_build_heard = self.leds.startup_sound   # The mouth follows the startup sound.
        if self.robot:
            self.robot.on_startup = self.startup_audio.motion_started
            self.robot.on_shutdown = self.startup_audio.shutdown_started   # Power-down clip over the park.
        started = [p for p in self.live_components if p not in (tts,sink,self.cloner,turn,voice_check,room_sounds,detector)]
        for checker in (turn, voice_check, room_sounds, detector):
            if checker:
                started.insert(started.index(mic), checker)
        if self.cloner:
            started.insert(started.index(mic), self.cloner)
        from .providers import Alongside, Preload
        present = lambda *group: tuple(p for p in group if p)
        # The face, smile, object and room models need no camera to load, only to be used (owner,
        # November 20: in run b28d62e8 they loaded after the camera's first picture, about a second
        # he waited for). Listed before the providers that own them, so it closes after they have.
        self.early = Preload('camera_models', present(camera.encoder, expressions, objects and objects.detector,
                                                      places and places.encoder),
                             'face, smile, object and room models loaded while the servos wake') if camera else None
        if self.early:
            started.insert(started.index(mic), self.early)
        # Owner, November 20: startup was one queue, 27 s to listening over 23 launches, of which the
        # servo wake is 8.7 s and every local model together about 6 s. Nothing waits its turn now
        # unless it has to. The order below is still the closing order, reversed; only these groups
        # start beside it:
        # - the models and hosted clients, from the first moment, done before the microphone opens
        #   (the voice cloner's tokenizer holds the interpreter about 0.4 s, October 25: it goes
        #   first, before a servo moves, and no heard audio is lost to a load); the camera-side
        #   models follow them, ahead of the camera;
        # - the lookups that reach the network or another app, so a slow one holds up nothing else;
        # - the servo wake itself (owner, November 21: the head and arm were done four seconds before
        #   the chime; "one more round of up and down struggle"). It lasts until just before the chime
        #   (servo_poses.WAKE_SECONDS), which waiting for it would push back, so nothing waits for it
        #   but the ready moment: the microphone opens once the models are loaded, and what it hears
        #   before the ready line is thrown away as before (AudioCapture.discard_pending);
        # - the wheels, from the wake's start: their range sensors are what lets an arm come out
        #   while he wakes (RobotServos.arm_guard). Until he is awake the wheel board starts no move
        #   of its own (reflex_allowed below);
        # - once the microphone is open, and so the camera-side models loaded: the camera with what
        #   watches through it. His visor is shut over it until the ready moment either way.
        lit = self.leds or self.startup_audio   # The last thing before the body.
        beside = (
            Alongside(present(self.cloner, asr, vad, encoder, brain, turn, voice_check, room_sounds, detector, keywords,
                              agency_planner, locator, self.early), after=self.startup_audio, before=mic),
            Alongside(present(public, weather, web, house, music, self.voice_clones, reflector), after=self.startup_audio),
            Alongside(present(self.robot), after=lit),
            Alongside(wheels, after=lit),
            Alongside(present(camera, scene, inspection), after=mic),
            Alongside(present(expressions), after=mic),
            Alongside(present(objects), after=mic),
            Alongside(present(places), after=mic),
            Alongside(present(camera_depth), after=mic),
        )
        if self.robot and self.drive:
            self.drive.reflex_allowed = lambda: self.robot.awake   # No backing off from someone while he is still waking.
        self.owner = ProviderOwner((tts,sink,self.startup_audio) + ((self.leds,) if self.leds else ()) + ((self.robot,) if self.robot else ()) + wheels + tuple(started), beside)

    def readiness(self):
        missing = []
        if self.live_components:
            secrets = Secrets.load(self.paths.root)
            unused = "openai_api_key" if self.settings.llm_provider == "claude" else "anthropic_api_key"
            for name, ready in {**secrets.readiness(), "anthropic_api_key": bool(secrets.anthropic_api_key.strip())}.items():
                if not ready and name != unused:   # Only the chosen provider's key is needed.
                    missing.append(name)
            if not self.settings.input_device_name and self.settings.input_device_index is None:
                missing.append("microphone_selection")
            model = self.paths.root / "models/qwen3-asr"
            if model.resolve() != model or not all((model / name).is_file() for name in
                    ("config.json", "model.safetensors", "vocab.json", "merges.txt", "preprocessor_config.json")):
                missing.append("asr_model_files")
            voice = self.paths.root / "models/campplus.onnx"
            if voice.resolve() != voice or not voice.is_file():
                missing.append("voice_model_file")
            laughter = self.paths.root / LAUGHTER_MODEL
            if self.settings.spontaneous_laughter_enabled and (laughter.resolve() != laughter or not laughter.is_file()):
                missing.append("laughter_model_file")
            if self.settings.smart_turn_enabled and not (self.paths.root / TURN_MODEL).is_file():
                missing.append("turn_model_file")
            if ((self.settings.voice_check_enabled or self.settings.room_sounds_enabled)
                    and not (self.paths.root / VOICE_CHECK_MODEL).is_file()):
                missing.append("voice_check_model_file")
            if self.settings.camera_enabled:
                import shutil
                if not shutil.which("ffmpeg"):
                    missing.append("ffmpeg")
                for name in ("scrfd_10g.onnx", "edgeface_s_gamma_05.onnx"):
                    if not (self.paths.root / "models/faces" / name).is_file():
                        missing.append(name)
            if self.settings.camera_enabled and self.settings.face_expressions_enabled and not (self.paths.root / 'models/faces/face_landmarker.task').is_file():
                missing.append('expression_model_file')
            if self.settings.camera_enabled and self.settings.object_memory_enabled and not (self.paths.root / 'models/objects/rfdetr-nano.onnx').is_file():
                missing.append('object_model_file')
            if self.settings.camera_enabled and self.settings.place_recognition_enabled and not (self.paths.root / 'models/places/mobileclip-s2.onnx').is_file():
                missing.append('place_model_file')
            if self.settings.camera_enabled and self.settings.drive_port and not (self.paths.root / DEPTH_MODEL).is_file():
                missing.append('camera_depth_model_file')
            for provider in self.owner.providers:
                missing.extend(name for name, version in dependency_status(provider.capability).items()
                               if version is None)
        return sorted(set(missing))

    def doctor(self) -> dict:
        return {
            "profile": self.settings.profile,
            "python": platform.python_version(),
            "slice": "0-4-core" if self.live_components else "0-independent-boot",
            "conversation_ready": bool(self.live_components and self.owner.state == "ready"),
            "missing": self.readiness(),
            "scratch_root": str(self.paths.root),
            "lifecycle": self.owner.state,
            "capabilities": [
                {**asdict(p.capability), "dependencies": dependency_status(p.capability)}
                for p in self.owner.providers
            ],
            "results": [asdict(result) for result in self.owner.results],
            "camera_enabled": self.settings.camera_enabled,
            "record_evaluation": self.settings.record_evaluation,
            "limitations": ["Held-out speaker accuracy and live group acceptance remain unmeasured",
                            "Window consistency is not a validated overlap detector",
                            "Face thresholds are provisional; robot-camera and M2 validation remain pending",
                            "Dependency presence is not provider/device validation"],
        }

    def start(self) -> bool:
        self.paths.prepare()
        return self.owner.start()

    def close(self) -> None:
        self.owner.close()

    def _finish_live(self, session_id, review):
        """Keep the live lease, store and trace open until the last provider has closed."""
        try:
            if review is not None:
                # Park hardware and stop all other providers before waiting on the network.
                self.owner.close_only({p.capability.name for p in self.owner.providers
                                       if p is not review.reflector})
                if not any(r.outcome == 'failed' and r.operation in {'cancel', 'close'}
                           for r in self.owner.results):
                    review.at_shutdown(session_id)
        finally:
            self.close()

    def live(self, feed=None):
        """Run Rex until shutdown. feed: the optional dashboard's trace display (it wraps the
        terminal console); it is handed the composed owners just before listening starts."""
        from uuid import uuid4
        from .output import OutputOwner
        from .runtime import VoiceRuntime
        from .session import Session
        from .trace import Trace
        from .terminal import LiveConsole
        from .lease import LiveLease
        from .memory import Memory
        from .state import CoreState
        from .speakers import SpeakerTracker
        from .adapters.voice import NAMESPACE
        from .perception import Perception
        from .dataset import CaptureRecorder
        self.configure_live()
        if self.readiness():
            return False
        self.paths.prepare()
        lease = LiveLease(self.paths.root / "sessions/live.lock")
        lease.acquire()
        self.live_lease = lease  # Retain if cleanup fails while the process remains alive.
        from .hardware_ownership import ControllerHandoff, HardwareLocks
        from .contracts import Cancellation, ProviderFailure
        self.hardware_handoff = ControllerHandoff(HardwareLocks(),port=self.settings.servo_port or None,
            led_ports={zone:port for zone,port in (("leds",self.settings.led_port),
                ("drive_base",self.settings.drive_port),("radar",self.settings.radar_port)) if port})
        try:
            self.hardware_handoff.acquire(Cancellation())
        except BaseException:
            lease.close()
            raise
        session_id = uuid4().hex
        try:
            log_path = self.paths.root / "sessions" / (session_id + ".jsonl")
            trace = Trace(session_id, log_path, display=feed if feed is not None else LiveConsole())
            trace.emit("starting", log_path=str(log_path))
            if feed is not None:
                from .gui.feed import LiveParts   # Early: the avatar mirrors the wake choreography.
                feed.attach(LiveParts(settings=self.settings, owner=self.owner, robot=self.robot, leds=self.leds,
                                      startup_audio=self.startup_audio, log_path=str(log_path)))
        except BaseException:
            self.hardware_handoff.close()
            lease.close()
            raise
        asr, vad, encoder, brain, tts, sink, mic, *optional = self.live_components
        brain.trace = trace
        camera = next((p for p in optional if p.capability.name=='camera'),None)
        public = next((p for p in optional if p.capability.name=='public_observations'),None)
        weather = next((p for p in optional if p.capability.name=='weather_lookup'),None)
        web = next((p for p in optional if p.capability.name=='web_search'),None)
        house = next((p for p in optional if p.capability.name=='house_devices'),None)
        music = next((p for p in optional if p.capability.name=='apple_music'),None)
        scene = next((p for p in optional if p.capability.name=='scene_observations'),None)
        objects = next((p for p in optional if p.capability.name=='objects'),None)
        places = next((p for p in optional if p.capability.name=='places'),None)
        camera_depth = next((p for p in optional if p.capability.name=='camera_depth'),None)
        room_sounds = next((p for p in optional if p.capability.name=='room_sounds'),None)
        for provider in (public,web,house,music,scene,objects,places,room_sounds):
            if provider:provider.trace=trace
        if music:
            music.clock = trace.clock   # Its pauses are timed against the listening loop's clock.
        if camera:
            camera.trace = trace
        memory = Memory(self.paths.root / "core.sqlite3")
        if places:
            places.store = memory   # Started before the providers; rooms live in the core store.
            if self.drive:
                from .drive import DriveBase
                # No trustworthy wheel signal (None) turns the room-change freeze off, as in V2.
                places.motion = lambda: self.drive.motion_risk() if self.drive.state == 'ready' else None
                places.heading = lambda: DriveBase._heading(self.drive.link.snapshot()[0] or {})
                self.drive.on_motion.append(places.note_motion)   # Between slower settled samples too.
                # Room navigation (owner, November 22): wheel travel, where the head points, a still view, and
                # the depth and compass readings kept with each photo.
                drive = self.drive
                places.odometer = drive.odometer
                places.neck = drive._neck
                places.view_settled = drive.view_still
                from .drive_space import clearance as clearance_now
                def depth():
                    # Read without drive.space(), which also feeds the drive's own short memory of the floor.
                    telemetry, matrix = drive.link.snapshot()
                    if drive.state != 'ready' or not telemetry:
                        return None
                    space = clearance_now(telemetry, matrix, drive.clock(), rear_matrix=drive.link.rear_snapshot())
                    return {k: round(v, 2) for k, v in space.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
                places.depth = depth
                places.compass = lambda: {k: m[k] for k in ('x', 'y', 'z') if k in m} if (
                    m := (drive.link.snapshot()[0] or {}).get('mag') or {}).get('ok') else None
            from .adapters.places import router_identity
            places.network = router_identity   # The router's hardware address tells buildings apart.
            places.photos_dir = self.paths.root / 'room-photos'   # Kept indefinitely, never committed (local/).
        inspection = next((p for p in optional if p.capability.name=='current_view'),None)
        output = OutputOwner(tts, sink, trace,inspection=inspection)
        from .output import MusicBed
        output.bed = MusicBed(sink, trace)   # Jeopardy's think music under the room (October 26).
        if self.leds:
            self.leds.trace = trace
            sink.on_pcm = self.leds.pcm
            if self.robot:
                self.robot.before_shutdown = self.leds.cancel
            if self.drive:
                self.leds.charge_meter = self.drive.charge_reading   # The shutdown fade ends in the meter.
        # The Music app's songs come out of his speaker too: the conversation hears only the wake words over
        # them (owner, November 18). output.music is set once the Music app's capability has started.
        mic.echo_risk = lambda: output.echo_risk() or output.music_audible()
        mic.trace = trace
        if self.robot:
            self.robot.trace = trace
        if self.drive:
            self.drive.trace = trace
        def motion_risk():
            return ((self.robot is not None and self.robot.owner.motion_risk()) or
                    (self.drive is not None and self.drive.motion_risk()))
        if self.robot or self.drive:
            mic.motion_risk = motion_risk
        direction = next((p for p in optional if p.capability.name=='direction'),None)
        if direction:
            direction.trace = trace
            # Only playback, the microphone arm or the wheels invalidate a bearing; talking
            # head sway and the other arms do not move the array (September 27: 0 samples).
            direction.echo_risk = lambda: (output.echo_risk() or output.music_audible() or
                (self.robot is not None and self.robot.owner.microphone_moving()) or
                (self.drive is not None and self.drive.motion_risk()))
            if self.robot:
                self.robot.owner.on_motion = direction.invalidate
            if self.drive:
                self.drive.on_motion.append(lambda plan: direction.invalidate())
        runtime = None
        if self.robot:
            # Install before startup/ready speech so those frames also require settling.
            def camera_motion(moving, request_id, kind):
                if runtime:runtime.arrivals.note_base_motion(trace.clock())
                if scene:scene.note_motion(moving,request_id,'head:'+kind)
                if not moving:
                    # Where the neck came to rest, so a saved session can be replayed with real bearings.
                    trace.emit('head_settled', neck_deg=round(self.robot.owner.neck_degrees(), 1), kind=kind)
                if self.drive:self.drive.note_head_motion(moving)   # Each frame keeps the neck angle it was taken at.
            self.robot.owner.on_camera_motion = camera_motion
        success = False
        starting = True
        review = None
        import signal
        import threading
        def terminate(*_):
            raise KeyboardInterrupt()
        # With the dashboard, Qt owns the main thread and routes SIGTERM to a shutdown request.
        main_thread = threading.current_thread() is threading.main_thread()
        previous_sigterm = signal.signal(signal.SIGTERM,terminate) if main_thread else None
        try:
            woke_at = time.time()
            memory.start()
            if self.robot:
                # Holding something when he last stopped keeps the fingers closed from the first pulse.
                from .hand_hold import held, set_held
                self.robot.held_memory = (lambda: held(memory), lambda holding, why: set_held(memory, holding, why))
            if camera:
                from .adapters.face import NAMESPACE as FACE_NAMESPACE
                camera.session_id = session_id
                camera.profiles = lambda: memory.face_profiles(FACE_NAMESPACE)
            from .startup_notice import announce
            self.startup_audio.trace = trace
            def failed_notice():
                self.startup_audio.stop()
                announce(self.settings,self.owner,output,trace,failed=True)
            if not self.owner.start(on_required_failure=failed_notice):
                trace.emit("startup_timing", **self.owner.timings())
                trace.emit("startup_failed", report=self.doctor())
            else:
                # When each part began starting and how long it took: what to read before changing the order.
                trace.emit("startup_timing", **self.owner.timings())
                trace.emit("startup", report=self.doctor(), evidence="live", models=[p.capability.model for p in self.live_components if p.capability.model])
                active = {r.capability for r in self.owner.results if r.operation=='start' and r.outcome=='ok'}
                if 'camera' not in active and 'camera_models' in active:
                    # No camera this run: nothing will use the models loaded ahead of it.
                    self.owner.close_only({'camera_models'})
                camera = camera if 'camera' in active else None
                scene = scene if 'scene_observations' in active else None
                objects = objects if 'objects' in active else None
                places = places if 'places' in active else None
                keywords = next((p for p in optional if p.capability.name=='spoken_keywords' and 'spoken_keywords' in active),None)
                turn = next((p for p in optional if p.capability.name=='turn_detection'),None)
                voice_check = next((p for p in optional if p.capability.name=='voice_check' and 'voice_check' in active
                                    and self.settings.voice_check_enabled),None)
                output.inspection = inspection if 'current_view' in active else None
                # The ready line (and a hardware notice before it) gets the usual talking motion and speaking lights.
                output.robot = self.robot if self.robot and 'robot_servos' in active else None
                if output.robot:
                    from .physical_attention import PhysicalAttention, PhysicalGesture
                    output.attention, output.gestures = PhysicalAttention(output.robot), PhysicalGesture(output.robot)
                    output.attention.start();output.gestures.start()
                output.speech_motion = output.robot.talking if output.robot else None
                output.leds = self.leds if self.leds and 'robot_leds' in active else None
                if output.robot:
                    output.robot.dance.lights = output.leds   # A dance's colours change every bar.
                try:
                    ready = self.startup_audio.ready()   # Chosen and fetched while everything started.
                except Exception as exc:
                    ready = None
                    trace.emit('startup_audio', status='ready_line_failed', error_type=type(exc).__name__,
                               reason=str(exc) if isinstance(exc, ProviderFailure) else None)
                # Everything has loaded. The startup sound's build ends and its finishing sound begins
                # (owner, November 21); with it the lights lock, the visor goes up, and then he speaks.
                self.startup_audio.land()
                if output.leds:
                    # The chest's bars lock full and the mouth comes fully on while the visor goes up.
                    try:
                        output.leds.ready()
                    except Exception as exc:
                        trace.emit('led_lifecycle',kind='ready',status='failed',error_type=type(exc).__name__)
                if output.robot:
                    # Shut since the wake: the visor goes up now, just before he says he is ready.
                    try:
                        output.robot.open_eyes()
                    except Exception as exc:
                        trace.emit('servo_lifecycle',kind='open_eyes',status='failed',error_type=type(exc).__name__)
                self.startup_audio.stop()   # The finishing sound has played out: the speaker is live speech's alone.
                # Unavailable hardware is said first. Without a ready line (run b28d62e8) nothing told
                # someone out of his view that he was up, and the start felt no faster.
                startup_delivery = announce(self.settings,self.owner,output,trace,ready=ready)
                mic.discard_pending()
                from .sentry import canned_lines
                from .session import CREDIT_LINES
                from . import depth_watch
                wheels = bool(self.drive and 'drive_base' in active)
                # Uncached lines, paced, never over speech; the ready lines, sentry mode's when it can run (camera), the
                # out-of-credit notices, saved while the voice service still works, and the depth sensor
                # notices when he has wheels.
                from .startup_audio import READY_LINES
                from .embodiment import OTHER_SOUNDS
                self.startup_audio.warm(READY_LINES + tuple(CREDIT_LINES.values()) + (canned_lines() if camera else ())
                                        + tuple(f'[{sound}]' for sound in OTHER_SOUNDS)   # Laughs ship as reviewed WAVs.
                                        + (depth_watch.canned_lines() if wheels else ()),
                                        busy=output.active.is_set)
                if self.drive and 'drive_base' not in active:
                    # Configured wheels that failed to start: Rex still knows he has them.
                    failure = next((r for r in self.owner.results if r.capability=='drive_base' and r.operation=='start'),None)
                    output.drive_unavailable = 'wheel_controller_not_connected' + (':'+failure.reason if failure and failure.reason else '')
                    if self.robot:
                        self.robot.arm_space = None   # No range sensors: poses are not gated on them.
                    if self.robot and self.robot.kept_arms:
                        # No range sensors this run: the arms the wake left in stay in (owner, October 11).
                        trace.emit('arm_clearance', status='kept_parked', reason='drive_base_unavailable',
                                   arms=sorted(self.robot.kept_arms))
                finds = None   # experience.Finds, when his search camera is on.
                if self.drive and 'drive_base' in active:
                    output.drive = self.drive
                    from .motion_sounds import MotionSounds
                    self.drive.sounds = MotionSounds(sink, trace)   # Plays only while the output owner runs a drive.
                    self.drive.servos = self.robot if self.robot and 'robot_servos' in active else None
                    if self.drive.servos is not None:
                        self.robot.arm_space = self.drive.space
                    self.drive.faces = camera.latest if camera else None
                    self.drive.objects = objects.snapshot if objects else None
                    # After motion every track restarts; re-finding a target cannot wait two samples.
                    self.drive.object_tracks = (lambda: objects.snapshot(min_samples=1)) if objects else None
                    finder = next((p for p in optional if p.capability.name=='visual_locator'),None)
                    if finder and camera and 'visual_locator' in active:
                        from .looking import fresh_look
                        finder.trace = trace
                        # What his search camera matches is held until the trip's receipt says which search
                        # succeeded; that picture is then kept with the experience (owner, December 12).
                        from .experience import Finds
                        finds = Finds(trace.clock)
                        self.drive.locator = finds.watching(finder.locate)
                        self.drive.router = finder.route   # Looks at the floor to get around what blocks an approach.
                        self.drive.look = lambda after: fresh_look(camera, after)
                        if places is not None:
                            places.describer = lambda image, cancel: finder.describe(image, cancel)   # One line per room photo.
                            places.changer = finder.changes   # What is new in a view he has photos of (December 3).
                    if places is not None:
                        self.drive.navigator = places   # Going to rooms by his map (owner, November 22).
                    if camera_depth is not None and 'camera_depth' in active:
                        camera_depth.trace = trace
                        camera_depth.active = self.drive.moving.is_set   # Only while the wheels roll.
                        camera_depth.watch_arms = lambda: bool(self.drive.servos and self.drive.servos.arm_guard
                                                               and self.drive.servos.owner.state in {'active', 'moving'})
                        camera_depth.neck = self.drive._neck
                        self.drive.camera_depth = camera_depth
                state = CoreState(memory,SpeakerTracker(NAMESPACE),trace, face_invalidator=camera.invalidate if camera else None,
                                  require_microphone_hold=self.robot is not None)
                state.dreams.boundary(waking=True, woke_at=woke_at)
                state.observations,state.scene_observer=public,scene
                state.finds = finds
                state.experience_dir = self.paths.root / 'experience-photos'   # Kept under local/, never committed.
                # Pride and AAVE modes (October 25): the voice, and for pride the lights and talking body,
                # follow the state owner's modes; reads only, nothing here switches one.
                if hasattr(tts, 'modes'):
                    tts.modes = lambda: state.voice_modes.active(trace.clock())
                if hasattr(tts, 'borrowed'):
                    tts.borrowed = state.borrowed_voice
                pride = lambda: state.voice_modes.on('pride', trace.clock())
                if self.leds is not None:
                    self.leds.christmas = lambda: state.voice_modes.on('christmas', trace.clock())
                if self.leds:
                    self.leds.pride = pride
                if self.robot:
                    self.robot.talking.flair = pride
                    self.robot.talking.feeling = state.embodiment.sample
                    self.robot.idle.feeling = state.embodiment.sample
                    # What he feels this minute shows first, his session mood under it (director.py, December 23).
                    self.robot.idle.mood = lambda: state.director.posture(trace.clock()) or state.mood.posture()
                state.weather = weather if weather and 'weather_lookup' in active else None
                state.web_search = web if web and 'web_search' in active else None
                state.house = house if house and 'house_devices' in active else None
                state.music = output.music = music if music and 'apple_music' in active else None
                if self.drive:
                    from .systems import report
                    offset = self.settings.room_temperature_offset_f
                    # Configured wheels that failed to start still answer: not connected.
                    state.systems_status = ((lambda: report(self.drive.base_status(), offset)) if 'drive_base' in active
                                            else (lambda: report(None, offset)))
                state.places=places
                if camera:
                    # Looks reach his sense of the moment between turns too (owner, November 3).
                    camera.expressions = next((p for p in optional if p.capability.name=='expressions' and 'expressions' in active),None)
                    camera.on_faces = state.present.camera_view
                if objects:
                    from .photo_memory import PhotoMemory
                    state.objects=objects
                    state.photo_memory=PhotoMemory(self.paths.root / 'visual-memory')
                    state.photo_memory.start()
                perception = Perception(asr,encoder,trace,camera,direction)
                session = Session(session_id, brain, output, trace, state=state)
                if output.robot:
                    output.robot.idle.waiting_since = lambda: session.reply_wait_since
                session.canned = self.startup_audio.speech   # Saved lines, such as the out-of-credit notices.
                session.saved_reaction = self.startup_audio.reaction   # Reactions said before play from disk.
                session.reviewed_laughs = self.startup_audio.reviewed_laughs
                if 'laughter' in active:
                    from .laughter import LaughExchange
                    state.laughter = LaughExchange(next(p for p in optional if p.capability.name == 'laughter'), trace)
                    session.ranked_laugh = self.startup_audio.ranked_laugh
                session.model_switch = self.model_switch
                if self.robot and camera:
                    from .portrait import portrait
                    session.portrait = lambda face, cancel, request: portrait(self.robot, camera, face, cancel, request)
                    from .gaze import FaceTurns, SpeakerAim, TrackNames, aiming_faces, reply_choice, framing_pitch
                    from .drive_space import neck_degrees
                    from .servo_poses import HEAD_PAIR, head_pose
                    from .faces import VISIBLE_FACE_MAX_AGE
                    import random
                    turns = FaceTurns(random.Random(), trace.clock)
                    names = TrackNames()   # Aiming only: a face keeps its name through a recognition flicker.
                    def voice_view():
                        now = trace.clock()
                        return aiming_faces(names.fill(camera.latest(now), now), now, self.robot.owner.head_moved_at)
                    gaze_row = [None]
                    def gaze():
                        faces = voice_view()
                        if faces is None:
                            if gaze_row[0] != 'waiting_for_view':
                                gaze_row[0] = 'waiting_for_view'
                                trace.emit('gaze_choice', source='waiting_for_view', faces=None)
                            return self.robot.owner.commanded.get(0)
                        current = state.current
                        speaker = current[4].speaker_id if current else None
                        direction = getattr(current[3], 'direction', None) if current else None
                        # In a game he talks to the player whose turn it is (V2's player gaze), when he knows their face.
                        player = state.jeopardy.gaze_person() if state.jeopardy.active else None
                        owner = self.robot.owner
                        target = player or speaker
                        choice = reply_choice(faces, owner.neck_degrees(), target, direction, group=state.in_group())
                        neck, face = choice.neck, choice.face
                        # One row per change of target or reason, not one per talking cycle.
                        key = (id(current), choice.source, face.get('track_id') if face else None)
                        if key != gaze_row[0]:
                            gaze_row[0] = key
                            trace.emit('gaze_choice', source=choice.source, faces=len(faces), wanted=target,
                                       wanted_in_view=any(f.get('identity') == target for f in faces) if target else None,
                                       track_id=face.get('track_id') if face else None,
                                       identity=face.get('identity') if face else None,
                                       face_age=round(trace.clock() - face['at'], 2) if face else None,
                                       neck_deg=round(owner.neck_degrees(), 1),
                                       aim_deg=None if neck is None else round(neck_degrees(neck), 1),
                                       voice_bearing_deg=direction.get('bearing_deg') if isinstance(direction, dict) else None,
                                       game_player=bool(player))
                        if face and set(HEAD_PAIR) <= owner.commanded.keys():
                            _, y, _, h = face['box']
                            return SpeakerAim(neck, framing_pitch(head_pose(owner.commanded)[0], y + h/2))
                        return neck
                    self.robot.talking.gaze = gaze
                    def idle_face(focus=None):
                        now = trace.clock()
                        faces = [f for f in names.fill(camera.latest(now), now) if 0 <= now-f['at'] <= VISIBLE_FACE_MAX_AGE and f.get('box')]
                        if focus:
                            return focus.aim(faces, self.robot.owner.neck_degrees())
                        current = state.current
                        # The latest identified speaker (voice or the state owner's inference) draws
                        # the gaze for a few seconds; aiming only, never attribution.
                        speaker = ((current[4].speaker_id, current[1].ended_at)
                                   if current and current[4].speaker_id else None)
                        player = state.jeopardy.gaze_person() if state.jeopardy.active else None
                        return turns(faces, self.robot.owner.neck_degrees(), speaker, player=player)
                    self.robot.idle.face = idle_face
                    self.robot.idle.reply_focus = lambda now: None if state.jeopardy.active else session.reply_focus(now)
                    # How much he fidgets between lines, as a person set it (conversation_settings); a read only.
                    self.robot.idle.pace = lambda: state.initiative.motion_level(trace.clock())
                    def reflex_faces():
                        faces = voice_view()
                        return None if faces is None else [f['box'] for f in faces]
                    self.robot.reflex.faces = reflex_faces
                    self.robot.reflex.in_group = state.in_group
                    def hand_faces():
                        # How close the people in view are and when the camera saw them, for the open
                        # hand (hand_hold.FACE_NEAR_PX, FACE_LOOKS).
                        now = trace.clock()
                        return [(f['face_width_px'], f['at']) for f in camera.latest(now)
                                if 0 <= now-f['at'] <= VISIBLE_FACE_MAX_AGE and f.get('face_width_px')]
                    self.robot.hand_faces = hand_faces
                agency = next((p for p in optional if p.capability.name=='agency_planner'),None)
                if agency and 'agency_planner' in active:
                    agency.trace = trace
                    session.agency_planner = agency
                writer = next((p for p in optional if p.capability.name=='joke_writer'),None)
                if writer and 'joke_writer' in active:
                    writer.trace = trace
                    session.joke_writer = writer
                session.tastes_enabled = self.settings.rex_opinions_enabled
                reflector = next((p for p in optional if p.capability.name=='reflection'),None)
                if reflector and 'reflection' in active:
                    from .reflection import Reflection
                    reflector.trace = trace
                    review = Reflection(state, reflector, self.settings.reflection_monthly_usd,
                                        emit=trace.emit, wall_clock=lambda: state.wall_clock())
                if self.cloner and 'voice_cloner' in active:
                    from .impersonation import ReferenceStore
                    self.cloner.trace = trace
                    output.cloner = self.cloner
                    state.voice_references = ReferenceStore(self.paths.root / 'cache' / 'voice_refs')
                elif self.cloner:
                    failure = next((r for r in self.owner.results if r.capability=='voice_cloner' and r.operation=='start'),None)
                    trace.emit('impersonation_unavailable',reason=failure.reason if failure and failure.reason else (failure.error_type if failure else 'not_started'))
                if self.voice_clones and 'voice_clones' in active:
                    self.voice_clones.trace = trace
                    output.voice_clones = self.voice_clones
                    state.voice_clones = self.voice_clones
                elif self.voice_clones:
                    failure = next((r for r in self.owner.results if r.capability=='voice_clones' and r.operation=='start'),None)
                    trace.emit('own_voice_impressions_unavailable',reason=failure.reason if failure and failure.reason else (failure.error_type if failure else 'not_started'))
                if startup_delivery and startup_delivery.completed_text:
                    session.history.append({'role':'assistant','content':' '.join(startup_delivery.completed_text)})
                if self.settings.camera_enabled and camera is None:
                    session.history.append({'role':'developer','content':
                        'Camera unavailable at startup. No current visual evidence is available this run; do not claim to see.'})
                recorder = CaptureRecorder(self.paths.root / "recordings",session_id) if self.settings.record_evaluation else None
                runtime = VoiceRuntime(mic, vad, asr, session, trace, self.settings.end_silence_seconds,perception,recorder,
                                       lull_seconds=self.settings.proactive_lull_seconds,observations=public,scene_observer=scene,robot=self.robot,
                                       drive=output.drive,keywords=keywords,turn=turn,voice_check=voice_check)
                if output.robot and camera:
                    from .gaze import SPOKE_SECONDS
                    runtime.peripheral = output.robot.idle.peripheral = state.attention.peripheral
                    def may_glance(now):
                        active = state.attention.active
                        current = state.current
                        return (not state.jeopardy.active and not state.attention.pending
                                and not (active and now < active.expires_at)
                                and not (current and current[4].speaker_id and now - current[1].ended_at <= SPOKE_SECONDS)
                                and now - session.last_trusted_speech_at > SPOKE_SECONDS
                                and now - session.last_interaction_at > 2.
                                and not (output.drive and output.drive.motion_risk()))
                    output.robot.idle.may_glance = may_glance
                if output.robot and camera and output.drive is not None and self.settings.social_turn_enabled:
                    # Owner's switch, off until he has watched it: the body may turn to face a conversation.
                    from .social_turn import SocialTurn
                    runtime.social_turn = SocialTurn()
                runtime.music = output.music   # Wake words pause it; quiet talk lets it play again.
                if room_sounds is not None and 'room_sounds' in active:
                    runtime.room_sounds = room_sounds   # Logged only: nothing it hears reaches the conversation.
                if state.house is not None and getattr(state, 'places', None) is not None:
                    # A dark room with a light he can switch: he offers (owner, December 4).
                    from .dark_room import DarkRoomOffer
                    runtime.dark_room = DarkRoomOffer(state.places, state.house, state.store, trace.clock, state.wall_clock, trace)
                if output.drive is not None:
                    # A depth sensor dark for a few seconds, or back, is said aloud (owner, November 15).
                    runtime.depth_watch = depth_watch.DepthSensorWatch()
                if camera:
                    # Sentry mode (owner, October 22) needs the camera: faces trip and stand it down.
                    from .push import Push, valid_topic
                    from .sentry_guard import SentryGuard
                    from .sentry_recording import SentryRecorder
                    topic = Secrets.load(self.paths.root).ntfy_topic
                    push = Push(topic, trace) if valid_topic(topic) else None
                    if topic and push is None:
                        trace.emit('push_notification', outcome='invalid_topic')
                    session.photo_push = push   # A look's picture to the owner's phone (send_photo, November 26).
                    guard = SentryGuard(session, output, trace, camera=camera, canned=self.startup_audio.speech,
                        recorder=SentryRecorder(self.paths.root / 'sentry' / 'recordings', camera.hub.peek, trace),
                        push=push, observations=public,
                        shutdown=lambda reason: runtime.request_shutdown('sentry', reason=reason))
                    session.on_sentry = guard.start
                    runtime.sentry = guard
                    trace.emit('sentry', status='available', push_alerts=push is not None,
                               recordings=str(self.paths.root / 'sentry' / 'recordings'))
                    if output.drive:
                        output.drive.hold = guard.holding_wheels   # The wheels never move while he guards.
                if scene:
                    scene.motion_risk = lambda: bool((output.robot and output.robot.owner.camera_moving) or
                                                     (output.drive and output.drive.motion_risk()))
                    if output.drive:
                        output.drive.on_motion.append(lambda plan: scene.note_motion(
                            output.drive.moving.is_set(),plan.request_id if plan else 'uncommanded','base'))
                if output.drive:
                    output.drive.on_motion.append(lambda plan: runtime.arrivals.note_base_motion(
                        trace.clock(), allow_new=bool(plan and plan.allow_new_arrivals)))
                if feed is not None:
                    # The board is on screen: categories are read once per board, then only when asked (owner, October 26).
                    state.jeopardy.screen = True
                    from .gui.feed import LiveParts
                    feed.attach(LiveParts(runtime=runtime, settings=self.settings, owner=self.owner, memory=memory,
                        camera=camera, objects=objects, places=places, robot=output.robot, leds=output.leds,
                        drive=output.drive, radar=self.radar,
                        sink=sink, log_path=str(log_path)))
                starting = False
                runtime.run()
                success = True
        except Exception as exc:
            if starting:
                trace.emit('startup_failed', error_type=type(exc).__name__,
                           reason=str(exc) if isinstance(exc, ProviderFailure) else None)
            raise
        finally:
            if runtime and (any(w.is_alive() for w in runtime.workers) or getattr(runtime.mic, 'wedged', False) or
                            (runtime.session.output_worker is not None and runtime.session.output_worker.is_alive())):
                # Do not unload native models under an unfinished worker, but still stop the
                # wheels, park the servos and fade the lights: they never wait on those workers.
                # A wedged microphone takes this path too: closing the sound system can hang with it.
                if self.robot:
                    self.robot.on_shutdown = lambda: None   # A stuck output worker may still own the speaker.
                self.owner.close_only({'drive_base','radar','robot_servos','robot_leds'})
                trace.emit("shutdown_failed", reason="active_worker_resources_retained_until_process_exit",
                           hardware_released=[r.capability for r in self.owner.results if r.operation=='close'])
                self.workers_retained = True   # The caller ends the process now; nothing waits for them.
            else:
                self._finish_live(session_id, review if success else None)
                if success and runtime:
                    runtime.session.state.dreams.boundary(waking=False)
                if runtime and runtime.session.state.photo_memory:runtime.session.state.photo_memory.close()
                memory.close()
                trace.emit("shutdown", report=self.doctor())
                # Only acknowledge handoff after device closure, including failed
                # startup cleanup. A stuck/failed closer retains the leases.
                if self.owner.state == 'closed':
                    self.hardware_handoff.close()
            trace.close()
            if self.owner.state == 'closed':
                lease.close()
            if main_thread:
                signal.signal(signal.SIGTERM,previous_sigterm)
        return success and self.owner.state == "closed"
