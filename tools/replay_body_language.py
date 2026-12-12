"""Replay saved session logs through today's gaze, glance and posture rules. No robot, no network.

    .venv/bin/python tools/replay_body_language.py                # every saved session
    .venv/bin/python tools/replay_body_language.py --last 20      # the newest twenty
    .venv/bin/python tools/replay_body_language.py local/sessions/<id>.jsonl

Writes the full figures to local/validation/body-replay/report.json and prints a summary.
Open loop: decisions are re-made from what the camera and microphones logged; the head is
not re-simulated (see r3x.body_replay).
"""
import argparse
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from r3x.body_replay import Replay, load, merge, plain   # noqa: E402


def share(part, whole):
    return f'{part} of {whole}' + (f' ({100 * part / whole:.0f}%)' if whole else '')


def summary(total, sessions):
    lines = [f'{sessions} sessions, {total["seconds"] / 3600:.1f} hours, {total["human_turns"]} things heard, '
             f'{total["replies_played"]} replies played. Neck angle logged in {total["neck_known"]} sessions.']
    gaze = total['reply_gaze']
    replies = sum(gaze.values())
    lines.append('\nWHERE HE LOOKS AS A REPLY STARTS')
    names = {'speaker_face': "the speaker's recognized face", 'only_face': 'the only face in view',
             'speaker_track': "the speaker's face, name carried through a recognition flicker",
             'largest_face': 'the nearest of several faces (no voice direction)',
             'voice_picked_face': 'the face nearest the voice direction',
             'held_ambiguous_voice': 'stays put: voice from two directions',
             'held_unclear_voice': 'stays put: voice not clearly at any face',
             'voice_bearing': 'nobody in view: toward the voice', 'nothing': 'nobody in view, no direction: stays put',
             'waiting_for_view': 'stays put: camera not settled'}
    for key, count in sorted(gaze.items(), key=lambda item: -item[1]):
        lines.append(f'  {names.get(key, key)}: {share(count, replies)}')
    for key, count in sorted(total['reply_gaze_notes'].items(), key=lambda item: -item[1]):
        lines.append(f'  note, {key.replace("_", " ")}: {count}')
    group = total['group']
    minutes = group['seconds'] / 60
    lines.append('\nSEVERAL PEOPLE IN VIEW (idle gaze)')
    lines.append(f'  {minutes:.1f} minutes with two or more recognized people; {group["switches"]} changes of person'
                 + (f' ({group["switches"] / minutes:.1f} a minute)' if minutes else '')
                 + f'; left someone who had just spoken: {group["left_recent_speaker"]}'
                 + f'; times the second face dropped out for a moment: {group["second_face_flickers"]}')
    focus, waits = total['reply_focus'], total['reply_focus_seconds']
    lines.append('\nBACK TO THE LISTENER AFTER A LINE')
    lines.append(f'  listener found in view: {share(focus["found"], focus["found"] + focus["never_found"])}'
                 + (f'; median {statistics.median(waits):.1f} s, slowest {max(waits):.1f} s after the line ended' if waits else ''))
    glances = total['glances']
    hours = total['quiet_seconds'] / 3600
    lines.append('\nGLANCES AT THINGS IN THE CORNER OF HIS EYE')
    lines.append(f'  {sum(glances.values())} glances in {hours:.1f} quiet hours'
                 + (f' ({sum(glances.values()) / hours:.1f} an hour)' if hours else ''))
    for (label, reason), count in sorted(glances.items(), key=lambda item: -item[1])[:8]:
        lines.append(f'  {label} ({reason}): {count}')
    lines.append(f'  second look: {dict(total["glance_rechecks"])}')
    lines.append('\nLASTING POSTURES')
    speaking = total['speaking_seconds']
    for name, count in sorted(total['postures'].items(), key=lambda item: -item[1]):
        lines.append(f'  {name}: {count} times, {total["posture_seconds"][name] / 60:.1f} minutes in all')
    lines.append(f'  first playback to delivery, including pauses: {speaking / 60:.1f} minutes; endings: {dict(total["posture_endings"])}')
    done = sum(count for (_, status), count in total['gestures'].items() if status in ('pulses_reached', 'simulated'))
    lines.append(f'  gestures that reached the motors: {share(done, sum(total["gestures"].values()))}')
    lines.append('\nVOICE TAGS THAT CUE MOVEMENT')
    lines.append(f'  {dict(total["voice_tags"])} in {total["phrases"]} spoken phrases')
    lines.append('\nTURNING THE BODY TOWARD THE CONVERSATION')
    if total['neck_known']:
        lines.append(f'  would have turned: {dict(total["social_turns"])}')
    else:
        lines.append('  not measurable: no replayed session logged the neck angle (logged from December 12).')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('paths', nargs='*', type=Path)
    parser.add_argument('--last', type=int, default=0)
    parser.add_argument('--out', type=Path, default=ROOT / 'local/validation/body-replay/report.json')
    args = parser.parse_args()
    paths = args.paths or sorted((ROOT / 'local/sessions').glob('*.jsonl'), key=lambda path: path.stat().st_mtime)
    if args.last:
        paths = paths[-args.last:]
    reports = {}
    for path in paths:
        rows = load(path)
        if rows:
            reports[path.stem] = Replay(rows).run()
    total = merge(reports.values())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({'evidence': 'saved session logs replayed open loop; no robot, model or network',
                                    'total': plain(total), 'sessions': plain(reports)}, indent=1))
    print(summary(total, len(reports)))
    print(f'\nFull figures: {args.out}')


if __name__ == '__main__':
    main()
