"""Reviewed, wordless performances. Only the reply model chooses the intent."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import wave

ASSETS = Path(__file__).resolve().parents[2] / 'assets/audio/laughs'
BASIC = {'chuckles': 'chuckle', 'laughs': 'laugh', 'laughs hard': 'big laugh'}
# Five auditions per row, numbered from 21. A recording can be reassigned by ear.
EXTRA = {
    'amused exhale': 'quiet amused exhale',
    'laughs uncontrollably': 'fit of laughter',
    'laughs playfully': 'playful chuckle',
    'snort laughs': 'snort laugh',
    'laughs fondly': 'fond laugh',
    'laughs knowingly': 'knowing laugh',
    'snickers': 'mischievous snicker',
    'laughs smugly': 'smug laugh',
    'laughs incredulously': 'disbelieving laugh',
    'laughs nervously': 'nervous laugh',
    'laughs sheepishly': 'sheepish laugh',
    'laughs with relief': 'relieved laugh',
}
REVIEWED = {**EXTRA, 'laughs diabolically': 'diabolical laugh'}
LAUGHS = {**BASIC, **REVIEWED}


def read_pcm(path: Path) -> bytes:
    try:
        with wave.open(str(path), 'rb') as clip:
            if clip.getparams()[:3] != (1, 2, 22050) or clip.getnframes() > 22050 * 40:
                return b''
            data = clip.readframes(clip.getnframes())
            return data if len(data) == 2 * clip.getnframes() else b''
    except (OSError, EOFError, wave.Error):
        return b''


class LaughLibrary:
    """Saved local edits take precedence over the shipped selection. Check audio by digest."""
    def __init__(self, folder: Path, assets: Path = ASSETS):
        self.assets = assets
        self.auditions = folder / 'laugh-auditions'
        self.local = folder / 'laugh-library.json'
        self._revision = None
        self._groups: dict[str, dict[str, str]] = {}

    def path(self, number: str) -> Path:
        shipped = self.assets / (number + '.wav')
        return shipped if shipped.is_file() else self.auditions / (number + '.wav')

    def groups(self) -> dict[str, dict[str, str]]:
        source = self.local if self.local.exists() else self.assets / 'choices.json'
        try:
            revision = (source, source.stat().st_mtime_ns)
            if revision != self._revision:
                records = json.loads(source.read_text())
                groups: dict[str, dict[str, str]] = {}
                if not isinstance(records, dict):
                    return {}
                for number, (digest, tag) in records.items():
                    if (len(number) == 2 and number.isdecimal() and tag in LAUGHS
                            and (pcm := read_pcm(self.path(number))) and sha256(pcm).hexdigest() == digest):
                        groups.setdefault(tag, {})[number] = digest
                self._groups, self._revision = groups, revision
            return self._groups
        except (OSError, ValueError, TypeError):
            return {}

    def recording(self, tag: str, number: str) -> bytes:
        digest = self.groups().get(tag, {}).get(number)
        if digest and (pcm := read_pcm(self.path(number))) and sha256(pcm).hexdigest() == digest:
            return pcm
        return b''

    def recordings(self, tag: str) -> dict[str, bytes]:
        return {number: pcm for number in self.groups().get(tag, {}) if (pcm := self.recording(tag, number))}

    def save(self, choices: dict[str, str], heard: dict[str, bytes]) -> None:
        records = {}
        for number, tag in sorted(choices.items()):
            if (len(number) != 2 or not number.isdecimal() or tag not in LAUGHS or not heard.get(number)
                    or heard[number] != read_pcm(self.path(number))):
                raise ValueError('Recordings changed. Reopen the picker to review the current takes.')
            records[number] = [sha256(heard[number]).hexdigest(), tag]
        self.local.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile('w', dir=self.local.parent, delete=False) as out:
            json.dump(records, out, indent=2)
            out.write('\n')
        Path(out.name).replace(self.local)
        self._revision = None
