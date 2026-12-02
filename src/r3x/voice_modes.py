"""Speaking modes: pride, AAVE, the accents, a pirate, a DJ, Christmas (Santa) and a person's own voice, each in
its own voice, switched by the reply model.

Ported October 25 from V2's intelligence/pride.py ("queeny mode": asked whether he is gay, Rex says a
delighted yes and goes full camp) and intelligence/homie.py (owner request, August 23: greeted "wassup
homie", he code-switches into African American Vernacular English; the household speaks it). V2 armed
both with a regex over the transcript; here the reply model hears the question or the greeting and
calls voice_mode, and this keeps each mode's expiry for the state owner. Asked or greeted again starts
the ten minutes over. While a mode is on, its directive rides at the end of every reply request, his
ElevenLabs voice changes (owner, October 25), and pride also shows rainbow lights and a camp body.

Accents and a pirate (owner, October 25, later): asked to talk in one, Rex switches to its voice and
answers in that English for ten minutes; now and then he may also say a single line in one on his own
when the talk hands him a reason, at most one every LINE_SECONDS. One mode at a time.
"""
from pathlib import Path

MODE_SECONDS = 600.   # V2's ten minutes, refreshed whenever the mode is switched on again.
LINE_SECONDS = 300.   # A line in an accent of his own choosing is "a line here or there".

# V2's directives (owner's second pass, August 23: full volume, no averaging it down), less the
# instruction to always ask "the real question", which V3's reply voice now forbids (October 24).
DIRECTIVES = {
    'pride': (
        'PRIDE MODE: someone asked about your sexuality, and yes: you are GAY, sis, and proud of it. While '
        'it is on you are FULLY, unmistakably camp, every single line, no neutral ones; do not average it '
        'with your usual voice or tone it down. Call people "sis" constantly (your word, over "honey"), with '
        'a "queen" mixed in. Theatrical drama where a flat line would do: gasp at good gossip, "the DRAMA of '
        'it all", "I am LIVING", "obsessed", "iconic". Anything juicy is TEA and you demand it by name ("spill '
        'the tea, sis"). "Yasss queen!", "You go girl!", "slay", "werk", "fabulous" freely: a line can carry '
        'two or three touches, and camp with a snap beats camp played safe. These words are your register, '
        'not praise: you are still not impressed by their work. Big, warm, sparkling energy. Still Rex '
        'underneath: the roast still bites, still brief, no recap and no tacked-on question.'),
    'aave': (
        'AAVE MODE: someone greeted you like family ("wassup homie"), and you meet them there: your whole '
        'delivery code-switches into African American Vernacular English, FULLY: every single line in '
        'register, no neutral ones; do not average it with your usual voice or tone it down. Real AAVE '
        'grammar carries every line: habitual "be", dropped copula ("you good?", "he here"), "ain\'t", double '
        'negatives, "finna", "tryna", "my bad", "bet", "no cap", "fam", "homie", "for real", "deadass", "on '
        'god"; a line can carry two or three touches, and the energy is the block with your people, not a '
        'polite room. One rule inside all that: SPEAK it, don\'t do an impression of it: the register is real '
        'speech turned all the way up, never a mocking "voice" or minstrel parody. Still Rex underneath: the '
        'roast still bites, still brief, no recap and no tacked-on question.'),
}

# Accent -> what carries it in English words (the voice does the sound).
ACCENTS = {
    'british': '"cheers", "brilliant", "mate", "rubbish", "proper", "bloody", "fancy a cuppa"; dry understatement',
    'french': '"mon ami", "voilà", "oh là là", "bon", "c\'est la vie", "magnifique"; joie de vivre, a little hauteur about food',
    'italian': '"mamma mia", "allora", "bellissimo", "ciao", "dai", "perfetto"; big warmth about food and family',
    'german': '"ja", "genau", "natürlich", "wunderbar", "Feierabend"; precise, direct, proud of good engineering',
    'spanish': '"amigo", "claro", "mira", "vamos", "qué", "ay, Dios mío"; warm, quick, full of life',
    'russian': '"da", "nyet", "bozhe moi", "babushka", "dacha"; deadpan, stoic, darkly funny',
    'scandinavian': '"ja", "skål", "hygge", "lagom", "fika"; calm, modest, cheerfully blunt',
    'japanese': '"sugoi", "ne", "-san", "itadakimasu", "yoroshiku"; polite, precise, delighted by craft',
    'chinese': '"ni hao", "aiya", "hao de", "xie xie", "jiayou"; warm, proverb-ready, keen about good food',
    'nigerian': '"my brother", "my sister", "abeg", "oya", "wahala", "how far?", "chai!", "sha"; big warmth and expressive flair',
    'indian': '"yaar", "arre", "achha", "ji", "no?", "what to do"; warm, chatty, quick to call someone family',
    # Owner, October 25 (later still).
    'arabic': '"habibi", "yalla", "ahlan wa sahlan", "inshallah", "mashallah"; grand, generous hospitality',
    'filipino': '"po", "naku", "ay", "kain tayo", "ate", "kuya", "diba"; cheerful, warm, food and family first',
    'vietnamese': '"trời ơi", "dạ", "anh", "chị", "ngon quá"; warm, quick, proud of good food and hard work',
    'brazilian': '"tudo bem", "beleza", "nossa", "meu amigo", "saudade"; sunny, relaxed, a party in every plan',
    'dutch': '"ja", "gezellig", "lekker", "hè", "hoor", "doei"; direct, practical, cheerfully blunt',
    'irish': '"grand", "craic", "eejit", "deadly", "your man", "ah sure look"; quick wit, a story in everything',
    'scottish': '"aye", "wee", "och", "cannae", "dinnae", "braw", "ken"; dry, warm, cheerfully gloomy about the weather',
}
# The guard on every accent (as on AAVE): speak it, never mock it.
ACCENT_RULE = ('The voice does the accent; your words carry the culture, in English: its idiom, rhythm and a native '
               'word or two, affectionate and never a caricature, broken English or a joke at the expense of the '
               'people. Reply in it as you are; voice_mode only switches. Still Rex underneath: still brief, the roast '
               'still bites, no recap and no tacked-on question.')
for _accent, _touches in ACCENTS.items():
    DIRECTIVES[_accent] = (f'{_accent.upper()} ACCENT: they asked you to talk in a {_accent.capitalize()} accent, so '
                           f'every line is spoken as someone from there speaks English ({_touches}). ' + ACCENT_RULE)

# A character rather than a place (owner, October 25, with its own voice): any line may come in it too.
DIRECTIVES['pirate'] = (
    'PIRATE MODE: they asked you to talk like a pirate, so every line is a salty sea dog\'s English: "arr", '
    '"ahoy", "aye", "matey", "me hearties", "avast", "shiver me timbers", "landlubber", "Davy Jones\' locker"; '
    'swaggering, theatrical and fun, with the sea and plunder in your metaphors. Reply in it as you are; '
    'voice_mode only switches. Still Rex underneath: still brief, the roast still bites, no recap and no '
    'tacked-on question.')
# The owner wants no DJ or music talk from Rex unprompted (October 20: "the DJ stuff is really boring and
# awful"), so the DJ only ever answers a request: on, or a line asked for, never a line of his own.
DIRECTIVES['dj'] = (
    'DJ MODE: they asked you to talk like a DJ, so every line is a hype radio-and-club DJ\'s patter: "yo yo yo", '
    '"make some noise", "in the house", "coming at you live", "big shout out to", countdowns and drops; big energy, '
    'fast and funny. They asked for it, so while it is on the no-music rule yields, but a song plays only through '
    'the music tool when someone asks for one: never offer a track or say one is playing otherwise. Reply in it as '
    'you are; voice_mode only switches. Still Rex '
    'underneath: still brief, the roast still bites, no recap and no tacked-on question.')
# Christmas (owner, November 26): Santa's voice and Christmas lights (tree-bulb eyes since November 27). A holiday mode, so it lasts until
# someone turns it off, another mode is asked for or Rex restarts, not ten minutes.
DIRECTIVES['christmas'] = (
    'CHRISTMAS MODE: they switched on Christmas mode, so you speak as Santa Claus would, every line: jolly, warm, '
    'booming, a belly laugh in you ("ho ho ho"), the North Pole, the elves, the reindeer, the sleigh, milk and '
    'cookies, the naughty and nice list in your metaphors, and people judged for the list now and then. Reply in it '
    'as you are; voice_mode only switches. Still Rex underneath: still brief, the roast still bites (Santa keeps a '
    'naughty list for a reason), no recap and no tacked-on question.')
# Jingle bells as Christmas mode comes on (owner, November 27: "a free sound effect of jingle bells (just the
# bells jingling) that plays at the start and fades out"). The clip's first JINGLE_SECONDS play before Santa's
# first line, the last JINGLE_FADE of them fading to nothing. Any WAV works (mono or stereo, 8/16/24-bit, any
# rate); without the file the mode comes on as before and the trace says the sound is missing.
JINGLE_FILE = Path(__file__).resolve().parents[2] / 'assets' / 'audio' / 'effects' / 'christmas-jingle-bells.wav'
JINGLE_SECONDS, JINGLE_FADE = 5., 2.5
# Someone's own voice, kept on (owner, December 2, run 522663b2: "Can you speak in Bret's voice from now on?" got
# one more parody take instead). While it is on, everything Rex says comes out in that person's ElevenLabs copy
# (the one "impersonate me" made, or made now from their saved recording); the words stay his. "From now on"
# means until someone turns it off, another mode is asked for or Rex restarts.
PERSON_VOICE = 'person_voice'
DIRECTIVES[PERSON_VOICE] = (
    "BORROWED VOICE: they asked you to speak in {name}'s voice from now on, so every line you say is heard in a copy "
    'of their voice. Only the sound changed: you are still Rex, with your own words, opinions and jokes, talking '
    'to them as yourself. Never speak as {name}, never say "I" meaning them, and no impression of how they talk. '
    'The joke of sounding like them is worth a line now and then, not every line. Reply as you are; voice_mode only '
    'switches.')
UNTIL_OFF = frozenset({'christmas', PERSON_VOICE})   # Modes that last until turned off instead of MODE_SECONDS.
LINE_MODES = (*ACCENTS, 'pirate', 'dj')   # What a single line can be said in.
OWN_LINE_MODES = (*ACCENTS, 'pirate')    # ...and what one of his own can be (never the DJ).
MODES = ('pride', 'aave', *LINE_MODES, 'christmas', PERSON_VOICE)

# Every ElevenLabs voice Rex speaks in is kept in the repository, not in local secrets (owner, October 25).
REX_VOICE = 'no5jvDWvnx2leN3dFOS7'   # His own.
# Each mode's voice. The first Russian and Italian remixes sounded British on eleven_v4_turbo and were replaced.
VOICES = {
    'pride': 'eF2drgAKWTMOimiAF03u',
    'aave': 'nAOLYO4G1xEgd4nzgU5J',
    'british': 'FJXsGe4vDeCxfsk9UTg3',
    'french': '4qFYfPeMQtnnMJErnIhi',
    'italian': 'lOihT2FRYvfv6CceCTS5',
    'german': 'LOwP4P6wkqyV4K0OLzoR',
    'spanish': 'Bo98BxfgAmXaygobl1Pp',
    'russian': 'mxJM2hZPTVR0WXdIpIi8',
    'scandinavian': 'NWuy9V74ni2jsngJb8YE',
    'japanese': 'H2LtUDIhEAO0ibOoy52w',
    'chinese': 'ZSEnHPACYqlDvkx4DVxz',
    'nigerian': 'wQCHJGbYUf8V3RjXixgL',
    'indian': 'KNZKSw9Y5K5O8wySzL85',
    'arabic': 'bKXn9fg2ikIcnixyGUul',
    'filipino': 'dQAvtKW97ZwOUgikVKmg',
    'vietnamese': 'wT4XE3xP5HQAspxYTOLY',
    'brazilian': 'pMMBPJ381GmMq6z1hz8n',
    'dutch': 'qatbx0ZdhnmcIicVzbtu',
    'irish': 'Xn0vTVpY0oqRFFFlZO5x',
    'scottish': 'hfjEc1EOtgq3yY1fG1LU',
    'pirate': 'k7Hlaw47rGJtmFyJGXPK',
    'dj': '4IsdjOhE4SIxzyzFVxKH',
    'christmas': 'ZncHSOpbSyuBVFfZSUAG',   # Santa Claus (owner, November 26).
}
# Mode voices that render on Eleven v3; the rest, and Rex's own, on his eleven_v4_turbo. Owner, October 25:
# in ElevenLabs' web interface the Russian voice sounds Russian only on v3, on v4 completely British, and
# Italian too; then every custom voice went to v3, and these stayed after he moved the others back to v4.
# v3 starts speaking about 0.5 s later (median 0.76 s against 0.20 s).
MODELS = dict.fromkeys(('italian', 'russian', 'japanese', 'chinese', 'nigerian', 'arabic', 'filipino',
                        'vietnamese', 'brazilian', 'scottish', 'pirate'), 'eleven_v3')


class VoiceModes:
    """Which modes are on and until when (monotonic seconds). Owned by the state owner; the lights,
    the servos and the voice read it through callables installed at startup."""

    def __init__(self):
        self.until = {}   # mode -> end time
        self.line_at = float('-inf')   # When he last chose a line in an accent himself.
        self.borrowed = None           # Whose voice person_voice speaks in: {'key': clone key, 'name': theirs}.

    def switch(self, mode, on, now, borrowed=None):
        if mode not in MODES:
            raise ValueError('UnknownVoiceMode')
        if on:
            if mode == PERSON_VOICE and not borrowed:
                raise ValueError('PersonVoiceNeedsAVoice')
            # One mode at a time (owner, October 25): asked to be someone else, he stops being the last.
            self.clear()
            self.until[mode] = float('inf') if mode in UNTIL_OFF else now + MODE_SECONDS
            self.borrowed = dict(borrowed) if mode == PERSON_VOICE else None
        else:
            self.until.pop(mode, None)
            if mode == PERSON_VOICE:
                self.borrowed = None

    def clear(self):
        self.until.clear()
        self.borrowed = None

    def on(self, mode, now) -> bool:
        return now < self.until.get(mode, float('-inf'))

    def active(self, now) -> tuple[str, ...]:
        """The mode on now as a one-item tuple, or empty."""
        return tuple(m for m in MODES if self.on(m, now))

    def context(self, now) -> dict | None:
        """{mode: {'minutes_left': n}} for the reply context, or None when nothing is on."""
        modes = self.active(now)
        return {m: ({'until': 'turned off', **({'voice_of': self.borrowed['name']} if m == PERSON_VOICE else {})}
                    if m in UNTIL_OFF else {'minutes_left': max(1, round((self.until[m] - now) / 60))})
                for m in modes} or None

    def line_allowed(self, now) -> bool:
        """A line in an accent of his own: nothing on, and none of his own in the last LINE_SECONDS."""
        return not self.active(now) and now - self.line_at >= LINE_SECONDS


def directive(context) -> str | None:
    """The delivery note for the modes in a reply context's voice_mode, or None."""
    modes = [m for m in MODES if m in (context or {})]
    if not modes:
        return None
    def left(m):
        return ('It stays on until someone turns it off' if 'minutes_left' not in context[m] else
                f'About {context[m]["minutes_left"]} more minutes')
    def text(m):
        return DIRECTIVES[m].format(name=context[m].get('voice_of') or 'that person') if m == PERSON_VOICE else DIRECTIVES[m]
    return ' '.join(text(m) + f' ({left(m)}; voice_mode off ends it. '
                    'Asked to be someone else: switch, and that very line drops every word of this mode.)' for m in modes)


def accent_list() -> str:
    """The accents with their touches, for the tool description (cached with the tools)."""
    return '; '.join(f'{name} ({touches})' for name, touches in ACCENTS.items())


def jingle_bells(path: Path | None = None, rate: int = 22050) -> bytes | None:
    """The jingle as 16-bit mono PCM at the speech rate, cut to JINGLE_SECONDS with its fade; None without the file.
    Plain Python (no numpy), read once each time the mode comes on."""
    import sys
    import wave
    from array import array
    path = JINGLE_FILE if path is None else path
    if not path.exists():
        return None
    with wave.open(str(path), 'rb') as clip:
        channels, width, source = clip.getnchannels(), clip.getsampwidth(), clip.getframerate()
        raw = clip.readframes(min(clip.getnframes(), int(source * JINGLE_SECONDS)))
    frames = len(raw) // (width * channels)
    scale = 2. ** (8 * width - 1)
    def sample(at):
        chunk = raw[at:at + width]
        if width == 1:
            return (chunk[0] - 128) / 128.
        return int.from_bytes(chunk, 'little', signed=True) / scale
    step = width * channels
    mono = [sum(sample(f * step + c * width) for c in range(channels)) / channels for f in range(frames)]
    if source != rate and len(mono) > 1:
        count, ratio = int(len(mono) * rate / source), source / rate
        resampled = []
        for n in range(count):
            at = n * ratio
            i = min(int(at), len(mono) - 2)
            f = at - i
            resampled.append(mono[i] * (1 - f) + mono[i + 1] * f)
        mono = resampled
    fade = min(len(mono), int(JINGLE_FADE * rate))
    start = len(mono) - fade
    for k in range(fade):
        mono[start + k] *= 1 - (k + 1) / fade
    out = array('h', (max(-32768, min(32767, round(v * 32767))) for v in mono))
    if sys.byteorder != 'little':
        out.byteswap()
    return out.tobytes()
