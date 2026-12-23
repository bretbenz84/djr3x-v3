"""Strict, consumed core settings; credentials live separately in ignored storage."""
from dataclasses import dataclass, fields, field
from pathlib import Path
import math
import os
import tomllib


OPENAI_MODELS = frozenset({'gpt-6.2-sol', 'gpt-6.3-astra', 'gpt-6-luna', 'gpt-5.6-terra', 'gpt-6-terra', 'gpt-6-sol', 'gpt-6-astra'})


@dataclass(frozen=True)
class Settings:
    profile: str = "dev-mac"
    input_device_name: str = ""
    input_device_index: int | None = None
    output_device_name: str = ""
    microphone_mode: str = "standard"
    input_gain: float = 1.0
    direction_enabled: bool = False
    servo_port: str = ""  # Empty disables physical servos; explicit device path opts in.
    led_port: str = ""  # ESP32 LED board (firmware/djr3x_leds); empty disables the lights.
    drive_port: str = ""  # V2 ESP32 drive base; empty disables wheels.
    radar_port: str = ""  # V2 ESP32-S3 radar ring; requires drive_port.
    echo_isolated: bool = False
    vad_threshold: float = 0.5
    end_silence_seconds: float = 0.5   # Owner, October 17 (0.35 split three-person talk); 1.0 with Smart Turn.
    # Smart Turn v3.2 (local, models/smart-turn): at 0.2 s of silence it judges from the audio whether the
    # speaker finished; finished-sounding speech ends there, the rest waits end_silence_seconds. Off by
    # default (it needs the downloaded model); the owner turned it on October 26 with a 1.0 s longest wait.
    # docs/TURN_DETECTION.md.
    smart_turn_enabled: bool = False
    # CED-Tiny voice check (local, models/ced-tiny): a brief sound it does not hear as a human voice is kept
    # but never answered. Off by default (it needs the downloaded model); the owner turned it on October 26.
    # docs/VOICE_CHECK.md.
    voice_check_enabled: bool = False
    # Room sounds (local, the same CED-Tiny model): Rex listens all the time and logs doorbells, knocks, dogs
    # and alarms with a short clip each, and does nothing else with them. Off by default; the owner turned it
    # on October 26 to count false alarms. docs/ROOM_SOUNDS.md.
    room_sounds_enabled: bool = False
    spontaneous_laughter_enabled: bool = False
    asr_trust_logprob: float = -0.35
    camera_enabled: bool = False
    camera_device_name: str = ""
    camera_width: int = 1280
    camera_height: int = 720
    camera_framerate: float = 30.0
    record_evaluation: bool = False
    # OpenAI models (owner, December 23: a larger monthly budget and newer models). The reply model answers people;
    # the planner's writes his ideas for a visit, his own lines, asked roasts and the daily reflection.
    openai_reply_model: str = "gpt-6.2-sol"
    agency_planner_model: str = "gpt-6.2-sol"
    # OpenAI service tier for the reply model (owner, October 22): "fast" (Fast mode, formerly priority
    # processing) at twice the Standard token price, or "default" (Standard). An asked roast, which the reply
    # waits for, and requested jokes always use Fast; the planner stays Standard. December 23: with a shorter prompt Sol
    # on Standard started its replies as soon as Luna on Fast had (median .95 s against 1.11 s), so Standard is the default.
    reply_service_tier: str = "default"
    # Whose hosted models Rex uses (owner, November 10): "openai" or "claude", for replies, the goal planner,
    # the picture locator and the news search alike. docs/CLAUDE_REPLIES.md.
    llm_provider: str = "openai"
    # Replies with llm_provider "claude": "claude-sonnet-5-5" (the owner's blind pick) or the cheaper "claude-haiku-5-5".
    claude_reply_model: str = "claude-sonnet-5-5"
    # OpenAI only. Enables a single Sol Fast joke on request and the existing requested roast tool.
    joke_writer_enabled: bool = True
    # Rex's own tastes and his rapport with people (December 12; docs/REX_PREFERENCES_PLAN.md): the views he
    # holds on a few everyday subjects reach his replies when those subjects come up. No model call, no cost.
    rex_opinions_enabled: bool = True
    # The daily reflection (same plan, stage 4): once a day at most, at live shutdown, the planner's model
    # reviews saved conversation and proposes changes to his tastes and rapport. Paid, so off until the owner
    # turns it on; reflection_monthly_usd is the most it may spend in a calendar month.
    reflection_enabled: bool = False
    reflection_monthly_usd: float = 2.5
    proactive_lull_seconds: float = 5.0
    scene_observations_enabled: bool = True
    object_memory_enabled: bool = False
    place_recognition_enabled: bool = False  # Camera room recognition (local MobileCLIP-S2); needs the camera and model.
    face_expressions_enabled: bool = False  # What faces show (local MediaPipe); needs the camera and model.
    social_turn_enabled: bool = False       # He may turn his body, on his own, to face people he is talking with; needs camera, head and wheels.
    impersonation_enabled: bool = True  # Impressions: famous and known voices on local Breeze, "impersonate me" as an ElevenLabs clone.
    news_feed_urls: tuple[str, ...] = ("https://feeds.bbci.co.uk/news/rss.xml",)
    news_search_enabled: bool = True  # Daily web-searched stories and interest news (paid OpenAI searches).
    web_search_enabled: bool = True  # Search the web when someone asks (search_web; paid, a cent or two a search).
    weather_enabled: bool = True
    weather_location: str = "Sacramento, CA"
    weather_latitude: float = 38.5816
    weather_longitude: float = -121.4944
    # The base's climate sensor sits inside Rex beside warm electronics. October 21: the house read
    # 72 F while it reported 87 F. Added to its temperature before he reports the room.
    room_temperature_offset_f: float = -15.0
    # Owner, October 26: whole words the recognizer misspells, replaced in every transcript ("Exodia" = "Exudica").
    transcript_corrections: dict = field(default_factory=dict)
    # Telepresence (owner, November 16; docs/TELEPRESENCE_PLAN.md): the one address `python -m r3x telepresence`
    # listens on, "IP:port" or "[IPv6]:port" (never every interface), and the networks a client may connect
    # from (the home WireGuard subnet, and the house's own for calls from home). Empty turns the mode off.
    telepresence_listen: str = ""
    telepresence_allowed_networks: tuple[str, ...] = ()
    # House devices (owner, November 17; docs/HOUSE_DEVICES.md): the Homebridge UI server on the home network,
    # "http://192.168.1.211:8581". Empty turns house control off. Rex's own non-admin account is in secrets.
    homebridge_url: str = ""
    # Homebridge device names Rex neither sees nor touches (a sensor that reads wrong, a room left alone).
    homebridge_hidden_devices: tuple[str, ...] = ()
    # Apple Music (owner, November 18; docs/MUSIC.md): songs from the owner's library, announced and played by
    # the Music app on request. Off by default: it needs the Music app signed in on this Mac.
    apple_music_enabled: bool = False
    # The Music app's own volume (0-100) when Rex first plays something; asking him louder or quieter changes
    # it after that. Calibration: "Hey Rex" has to be heard over the music from his own speaker.
    music_volume: int = 50

    def __post_init__(self) -> None:
        if self.agency_planner_model not in OPENAI_MODELS:
            raise ValueError("UnsupportedAgencyPlannerModel")
        if self.openai_reply_model not in OPENAI_MODELS:
            raise ValueError("UnsupportedReplyModel")
        if self.reply_service_tier not in {"default", "fast"}:
            raise ValueError("UnsupportedReplyServiceTier")
        if self.llm_provider not in {"openai", "claude"}:
            raise ValueError("UnsupportedModelProvider")
        if self.claude_reply_model not in {"claude-sonnet-5-5", "claude-haiku-5-5"}:
            raise ValueError("UnsupportedClaudeReplyModel")
        if self.profile != "dev-mac":
            raise ValueError("Only the dev-mac boot profile is implemented")
        if self.microphone_mode not in ("standard", "respeaker-flex"):
            raise ValueError("Unknown microphone_mode")
        if self.direction_enabled and self.microphone_mode != "respeaker-flex":
            raise ValueError("Direction requires the ReSpeaker Flex microphone")
        for name in ("input_device_name", "output_device_name", "camera_device_name", "servo_port", "led_port", "drive_port", "radar_port"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"{name} must be text")
        ports = [self.servo_port,self.led_port,self.drive_port,self.radar_port]
        if self.radar_port and not self.drive_port:
            raise ValueError('Radar requires the drive base')
        if len([p for p in ports if p]) != len({p for p in ports if p}):
            raise ValueError('Hardware ports must be distinct')
        for port in ports:
            if port and (not port.startswith('/dev/cu.') or any(c.isspace() for c in port)
                         or '..' in port or '/' in port[5:]):
                raise ValueError('Hardware port must be an explicit macOS /dev/cu. device')
        if self.input_device_index is not None and (type(self.input_device_index) is not int or self.input_device_index < 0):
            raise ValueError("input_device_index must be a nonnegative integer")
        value = self.reflection_monthly_usd
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= 20:
            raise ValueError("Invalid reflection_monthly_usd")   # More than $20 a month is a mistake, not a setting.
        for name in ("rex_opinions_enabled","reflection_enabled","echo_isolated","smart_turn_enabled","voice_check_enabled","room_sounds_enabled","spontaneous_laughter_enabled","camera_enabled","record_evaluation","scene_observations_enabled","weather_enabled","news_search_enabled","web_search_enabled","direction_enabled","object_memory_enabled","place_recognition_enabled","face_expressions_enabled","social_turn_enabled","impersonation_enabled","joke_writer_enabled"):
            if type(getattr(self,name)) is not bool:
                raise ValueError(f"{name} must be boolean")
        from .observations import https_url
        if not isinstance(self.news_feed_urls,(list,tuple)) or len(self.news_feed_urls)>4:
            raise ValueError('AtMostFourNewsFeeds')
        for url in self.news_feed_urls:
            if not isinstance(url,str):raise ValueError('InvalidNewsFeed')
            https_url(url)
        object.__setattr__(self,'news_feed_urls',tuple(self.news_feed_urls))
        if not isinstance(self.weather_location,str) or not 0<len(self.weather_location)<=120:raise ValueError('WeatherLocationRequired')
        for name,limit in (('weather_latitude',90),('weather_longitude',180)):
            value=getattr(self,name)
            if type(value) not in (int,float) or not math.isfinite(value) or not -limit<=value<=limit:raise ValueError('InvalidWeatherCoordinates')
        from .spelling import compile_table
        compile_table(self.transcript_corrections)   # Raises on an invalid or duplicate entry.
        value=self.room_temperature_offset_f
        if type(value) not in (int,float) or not math.isfinite(value) or not -40<=value<=40:raise ValueError('InvalidRoomTemperatureOffset')
        from .telepresence.protocol import parse_listen, parse_networks
        if not isinstance(self.telepresence_listen, str):
            raise ValueError('telepresence_listen must be text')
        parse_networks(self.telepresence_allowed_networks)
        object.__setattr__(self, 'telepresence_allowed_networks', tuple(self.telepresence_allowed_networks))
        if self.telepresence_listen:
            parse_listen(self.telepresence_listen)
            if not self.telepresence_allowed_networks:
                raise ValueError('TelepresenceNeedsAllowedNetworks')
        if not isinstance(self.homebridge_url, str):
            raise ValueError('homebridge_url must be text')
        if self.homebridge_url:
            from urllib.parse import urlsplit
            try:
                parts = urlsplit(self.homebridge_url)
                port = parts.port
            except ValueError:
                raise ValueError('InvalidHomebridgeUrl') from None
            if (parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username or parts.password
                    or parts.path not in {'', '/'} or parts.query or parts.fragment or port == 0
                    or any(c.isspace() for c in self.homebridge_url)):
                raise ValueError('InvalidHomebridgeUrl')   # Scheme, host and port only: http://192.168.1.211:8581
        hidden = self.homebridge_hidden_devices
        if (not isinstance(hidden, (list, tuple)) or len(hidden) > 64
                or not all(isinstance(n, str) and 0 < len(n.strip()) <= 120 for n in hidden)):
            raise ValueError('InvalidHomebridgeHiddenDevices')
        object.__setattr__(self, 'homebridge_hidden_devices', tuple(hidden))
        if type(self.apple_music_enabled) is not bool:
            raise ValueError('apple_music_enabled must be true or false')
        if type(self.music_volume) is not int or not 0 < self.music_volume <= 100:
            raise ValueError('InvalidMusicVolume')   # 1-100, the Music app's own scale.
        if self.camera_enabled and not self.camera_device_name.strip():
            raise ValueError("Enabled camera requires a device name")
        for name, lower, upper in (("camera_width", 320, 1920), ("camera_height", 240, 1080)):
            value = getattr(self, name)
            if type(value) is not int or not lower <= value <= upper or value % 2:
                raise ValueError(f"Invalid {name}")
        for name, lower, upper in (("vad_threshold", .01, .99), ("end_silence_seconds", .2, 2),
                                   ("asr_trust_logprob", -5, 0), ("proactive_lull_seconds", 3, 120),
                                   ("camera_framerate", 1, 120.2), ("input_gain", .1, 4)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not lower <= value <= upper:
                raise ValueError(f"Invalid {name}")

    @classmethod
    def load(cls, path: Path) -> "Settings":
        with path.open("rb") as handle:
            values = tomllib.load(handle)
        if values.keys() & {"head_led_port", "chest_led_port"}:
            raise ValueError("head_led_port and chest_led_port were replaced by led_port (one LED board)")
        unknown = values.keys() - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
        return cls(**values)


@dataclass(frozen=True)
class Secrets:
    openai_api_key: str = field(default="", repr=False)
    elevenlabs_api_key: str = field(default="", repr=False)
    # Sentry mode's phone alerts (owner, October 22): the private ntfy topic name. Optional.
    ntfy_topic: str = field(default="", repr=False)
    # One of the two model keys is needed: the one settings.llm_provider names (the app's readiness check).
    anthropic_api_key: str = field(default="", repr=False)
    # Telepresence (owner, November 16): the token a client proves it holds. Made by `python -m r3x
    # telepresence-setup`; the client's Mac keeps the same line. Needed only by the telepresence program.
    telepresence_token: str = field(default="", repr=False)
    # House devices through Homebridge (owner, November 17): Rex's own non-admin Homebridge UI account.
    # Needed only when settings.homebridge_url is set.
    homebridge_username: str = field(default="", repr=False)
    homebridge_password: str = field(default="", repr=False)

    OPTIONAL = frozenset({"ntfy_topic", "anthropic_api_key", "telepresence_token",
                          "homebridge_username", "homebridge_password"})   # openai_api_key: app readiness decides.

    @classmethod
    def load(cls, root: Path) -> "Secrets":
        path = root / "secrets.toml"
        if path.resolve() != path:
            raise ValueError("Secrets must be an independent local file")
        values = tomllib.loads(path.read_text()) if path.exists() else {}
        if values.keys() - {f.name for f in fields(cls)}:
            raise ValueError("Unknown secret setting")
        for f in fields(cls):
            values[f.name] = os.environ.get(f.name.upper(), values.get(f.name, ""))
            if not isinstance(values[f.name], str):
                raise ValueError("Credentials must be strings")
        return cls(**values)

    def readiness(self) -> dict[str, bool]:
        return {f.name: bool(getattr(self, f.name).strip()) for f in fields(self) if f.name not in self.OPTIONAL}


@dataclass(frozen=True)
class ScratchPaths:
    """All mutable runtime artifacts stay under this checkout's local directory."""
    root: Path

    @classmethod
    def for_project(cls, project: Path) -> "ScratchPaths":
        project = project.resolve(strict=True)
        root = project / "local"
        if root.resolve() != root:
            raise ValueError("Scratch root must not be a symlink")
        return cls(root)

    def prepare(self) -> None:
        # Recheck at the write boundary, including pre-existing child links.
        paths = [self.root, *(self.root / name for name in ("sessions", "recordings", "cache", "validation"))]
        for path in paths:
            if path.resolve() != path:
                raise ValueError("Scratch paths must not contain symlinks")
        for path in paths:
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
