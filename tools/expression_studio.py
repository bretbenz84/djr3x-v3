"""Expression Studio, simulation only: what each lasting expression sends to the motors, beside a neutral line.

    .venv/bin/python tools/expression_studio.py

Writes local/studio/index.html. Each expression runs through the production servo owner, talking
motion and idle motion against a simulated board: the gesture, two talking cycles carrying the
feeling, then idle as it holds, fades and ends. The same steps run with no feeling for comparison.
No robot, serial port, model or network. The simulated board reaches each target at once, so the
time axis shows holds and waits; real travel takes longer. Nothing is saved back into the code.
"""
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from r3x.contracts import Cancellation   # noqa: E402
from r3x.drive_space import neck_degrees   # noqa: E402
from r3x.embodiment import FOLLOW_THROUGH, HOLD_SECONDS, MAX_SECONDS, RECOVERY_SECONDS, SIGNATURE_GAP, Feeling   # noqa: E402
from r3x.robot_servos import RobotServos   # noqa: E402
from r3x.servo_poses import HEAD_PAIR, UNPOWERED_REST, head_pose   # noqa: E402
from r3x.servos import ServoRequest, SpeechPosture   # noqa: E402

WHAT = {'skeptical': 'A sideways lean with the chin down and the eye narrowed. Arms rest.',
        'delighted': 'Standing taller with the eye more open; one flick of the hero hand while he talks.',
        'deflated': 'Head, pole and eye lowered. The throttle sinks if raised.',
        'amused': 'Riding a little high, chin up, a slight lean the other way from skeptical. A quick throttle bounce.',
        'proud': 'Tall with the chin up and a measured throttle lift. At full size, one flourish of the hero hand with the gesture.',
        'warm': 'A soft lean toward the person, a little lower. One gentle throttle movement.',
        'offended': 'Chin up and eye narrowed. At full size the head turns aside, then checks back. Arms rest.'}
# What a viewer reads, each on its own small chart (never two scales on one).
READINGS = (('neck', 'Neck, degrees to his left'), ('lift', 'Head height, pole pulse (µs)'),
            ('pitch', 'Chin, up is positive (share of travel)'), ('tilt', 'Side lean (share of travel)'),
            ('visor', 'Eye opening, lower is wider (µs)'), ('elbow', 'Hero elbow (µs)'), ('wrist', 'Hero wrist (µs)'),
            ('shoulder', 'Throttle shoulder, lower is higher (µs)'), ('bend', 'Throttle elbow (µs)'))


class SimulatedBoard:
    """Answers the Maestro's set-target and get-position packets. Reaches every target at once."""
    def __init__(self):
        self.pose, self.channel, self.on_write = dict(UNPOWERED_REST), 0, lambda: None

    def write(self, packet):
        if packet[0] == 0x90:
            self.channel = packet[1]
        elif packet[0] == 0x84:
            self.pose[packet[1]] = packet[2] + 128 * packet[3]
            self.on_write()
        elif packet[0] == 0x9F:
            for i in range(packet[1]):
                self.pose[packet[2] + i] = packet[3 + i*2] + 128 * packet[4 + i*2]
            self.on_write()
        return len(packet)

    def read(self, count):
        return self.pose[self.channel].to_bytes(2, 'little')

    def close(self):
        pass


def reading(pose):
    pitch, tilt = head_pose(pose) if set(HEAD_PAIR) <= pose.keys() else (0., 0.)
    return {'neck': round(neck_degrees(pose[0]), 1), 'lift': pose[1] / 4, 'pitch': round(pitch, 3), 'tilt': round(tilt, 3),
            'visor': pose[3] / 4, 'elbow': pose[4] / 4, 'wrist': pose[5] / 4, 'shoulder': pose[8] / 4, 'bend': pose[9] / 4}


def run(primitive, intensity, expressive, seed=7):
    """One scripted line through the production owners. Returns timeline points and phase marks."""
    now = [1.]
    clock = lambda: now[0]
    def wait(seconds):
        now[0] += seconds
    board = SimulatedBoard()
    robot = RobotServos('simulated', open_port=lambda: board, clock=clock, wait=wait)
    owner = robot.owner
    owner.wait = wait
    owner.rng = robot.idle.rng = random.Random(seed)
    owner.start()
    started = owner.execute(ServoRequest('startup', 0, 'startup', clock() + 120), Cancellation())
    if started.status != 'pulses_reached':
        raise RuntimeError('SimulatedStartupFailed:' + str(started.reason))
    origin = clock()
    points, phases, notes = [{'t': 0., **reading(board.pose)}], [], []
    board.on_write = lambda: points.append({'t': round(clock() - origin, 2), **reading(board.pose)})
    feeling = Feeling.for_gesture(primitive, intensity) if expressive else None
    if feeling and feeling.strength >= 1. and feeling.name in SIGNATURE_GAP:
        feeling = Feeling(feeling.name, feeling.strength, signature=True)
    def phase(name):
        phases.append({'t': round(clock() - origin, 2), 'name': name})
    def check(receipt, what):
        if receipt.status != 'pulses_reached':
            notes.append(f'{what}: {receipt.status} ({receipt.reason})')
    try:
        phase('gesture' if expressive else 'no gesture')
        if expressive:
            check(robot.execute_expression(ServoRequest('g', owner.version, 'gesture', clock() + 30, target='unfocused',
                                                        primitive=primitive, intensity=intensity, follow_through=feeling),
                                           Cancellation()), 'gesture')
        else:
            wait(1.)
        phase('talking')
        for index in range(2):
            speech = SpeechPosture(owner.commanded.get(0), owner.gaze_pitch or 0., False, False,
                                   Feeling(feeling.name, feeling.strength) if feeling else None, arms=not feeling or index == 0)
            check(owner.execute(ServoRequest(f't:talk:{index}', owner.version, 'talking', clock() + 30, speech=speech),
                                Cancellation()), 'talking')
        robot.idle._spoke_at = clock()
        for label, strength in (('holding', 1.), ('fading', .5), ('ended', 0.)):
            phase(label)
            now_feeling = Feeling(feeling.name, feeling.strength * strength) if feeling and strength else None
            robot.idle.feeling = lambda: now_feeling
            robot.idle._due.update(dict.fromkeys(('head', 'visor', 'hero', 'poker', 'throttle'), 0.))
            composed = robot.idle._compose(clock(), False)
            if composed is not None:
                check(owner.execute(ServoRequest('idle:' + label, owner.version, 'idle', clock() + 30, idle=composed),
                                    Cancellation()), 'idle ' + label)
                notes.append(f'idle while {label}: moves ' + ', '.join(part for part, _ in composed.parts))
            wait(HOLD_SECONDS if label == 'holding' else RECOVERY_SECONDS / 2)
        phase('end')
        points.append({'t': round(clock() - origin, 2), **reading(board.pose)})
    finally:
        robot.idle.close()
        owner.close()
    return {'points': points, 'phases': phases, 'notes': notes}


def build():
    cards = []
    for primitive, name in FOLLOW_THROUGH.items():
        for intensity in ('normal', 'subtle'):
            neutral, shown = run(primitive, intensity, False), run(primitive, intensity, True)
            gap = SIGNATURE_GAP.get(name)
            cards.append({
                'id': f'{primitive}-{intensity}', 'gesture': primitive, 'feeling': name, 'intensity': intensity,
                'what': WHAT[name],
                'signature': (f'Signature move at full size, at most once in {gap / 60:g} minutes.'
                              if gap and intensity == 'normal' else
                              'No signature move at the small size.' if gap else 'No signature move.'),
                'timing': f'Holds {HOLD_SECONDS:g} s after the line ends, fades over {RECOVERY_SECONDS:g} s, '
                          f'never longer than {MAX_SECONDS:g} s in all.',
                'neutral': neutral, 'expressive': shown})
    return cards


PAGE = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Rex Expression Studio (simulation)</title>
<style>
:root{--surface:#ffffff;--text:#191919;--muted:#666666;--grid:#e6e6e6;--neutral:#257de0;--expressive:#f47230}
body{font:15px/1.45 -apple-system,system-ui,sans-serif;color:var(--text);background:var(--surface);margin:24px auto;max-width:1080px;padding:0 20px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:17px;margin:20px 0 4px} p{margin:4px 0;max-width:72ch}
.muted{color:var(--muted)} .row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:14px 0}
select,button{font:inherit;padding:5px 10px;border:1px solid #c8c8c8;border-radius:6px;background:#fff;color:var(--text)}
.legend{display:flex;gap:18px;margin:8px 0} .legend span{display:inline-flex;align-items:center;gap:6px}
.key{width:18px;height:0;border-top:2px solid} .key.dash{border-top-style:dashed}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:14px}
figure{margin:0;border:1px solid var(--grid);border-radius:8px;padding:10px 12px}
figcaption{font-size:13px;color:var(--muted);margin-bottom:4px} svg{width:100%;height:160px;display:block}
.tip{position:fixed;pointer-events:none;background:#191919;color:#fff;font-size:12px;padding:6px 8px;border-radius:6px;display:none;white-space:nowrap}
table{border-collapse:collapse;font-size:13px;margin-top:8px} td,th{border-bottom:1px solid var(--grid);padding:3px 10px;text-align:right}
th:first-child,td:first-child{text-align:left} ul{margin:4px 0 0 18px;padding:0}
</style></head><body>
<h1>Rex Expression Studio</h1>
<p class="muted">Simulation only. Each expression is run through Rex's real motion code against a pretend motor board, beside the
same line said with no feeling. The pretend board reaches every position at once, so the time axis shows holds and waits; on the
robot each move also takes travel time. Position values are first guesses, not yet watched on Rex.</p>
<div class="row"><label>Expression <select id="pick"></select></label><button id="toggle">Show as table</button></div>
<h2 id="title"></h2><p id="what"></p><p id="signature"></p><p id="timing" class="muted"></p>
<div class="legend"><span><i class="key" style="border-color:var(--expressive)"></i>With the feeling</span>
<span><i class="key dash" style="border-color:var(--neutral)"></i>Neutral line</span></div>
<div id="charts" class="grid"></div><div id="table" hidden></div>
<h2>What idle did</h2><ul id="notes"></ul>
<div class="tip" id="tip"></div>
<script>
const CARDS = __CARDS__, READINGS = __READINGS__;
const pick = document.getElementById('pick'), tip = document.getElementById('tip');
CARDS.forEach((c, i) => pick.add(new Option(`${c.gesture} → ${c.feeling} (${c.intensity})`, i)));
const valueAt = (points, key, t) => { let v = points[0][key]; for (const p of points) { if (p.t > t) break; v = p[key]; } return v; };
function chart(card, key, label) {
  const W = 330, H = 160, L = 46, R = 8, T = 8, B = 30;
  const all = [...card.neutral.points, ...card.expressive.points];
  const tmax = Math.max(...all.map(p => p.t)) || 1;
  let lo = Math.min(...all.map(p => p[key])), hi = Math.max(...all.map(p => p[key]));
  if (hi - lo < 1e-6) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * .08; lo -= pad; hi += pad;
  const x = t => L + (W - L - R) * t / tmax, y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const path = points => { let d = '', last = null;
    for (const p of points) { d += last === null ? `M${x(p.t)},${y(p[key])}` : `H${x(p.t)}V${y(p[key])}`; last = p; }
    return d + `H${x(tmax)}`; };
  const fmt = v => Math.abs(v) < 5 ? v.toFixed(2) : Math.round(v);
  let lastX = [-99, -99];
  const marks = card.expressive.phases.filter(p => p.name !== 'end').map(p => {
    // Two label rows; a phase too short to label keeps its tick and is named in the table view.
    const px = x(p.t), row = px - lastX[0] >= 48 ? 0 : px - lastX[1] >= 48 ? 1 : -1;
    if (row >= 0) lastX[row] = px;
    return `<line x1="${px}" x2="${px}" y1="${T}" y2="${H - B + (row === 1 ? 14 : 3)}" stroke="var(--grid)"/>` +
      (row < 0 ? '' : `<text x="${px + 3}" y="${H - B + 11 + row * 11}" font-size="10" fill="var(--muted)">${p.name}</text>`); }).join('');
  const fig = document.createElement('figure');
  fig.innerHTML = `<figcaption>${label}</figcaption><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}">
    <text x="${L - 5}" y="${y(hi - pad) + 3}" font-size="10" text-anchor="end" fill="var(--muted)">${fmt(hi - pad)}</text>
    <text x="${L - 5}" y="${y(lo + pad) + 3}" font-size="10" text-anchor="end" fill="var(--muted)">${fmt(lo + pad)}</text>
    <line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" stroke="var(--grid)"/>${marks}
    <path d="${path(card.neutral.points)}" fill="none" stroke="var(--neutral)" stroke-width="2" stroke-dasharray="5 4"/>
    <path d="${path(card.expressive.points)}" fill="none" stroke="var(--expressive)" stroke-width="2"/>
    <line class="cross" y1="${T}" y2="${H - B}" stroke="var(--muted)" visibility="hidden"/>
    <rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent"/></svg>`;
  const svg = fig.querySelector('svg'), cross = fig.querySelector('.cross');
  svg.addEventListener('mousemove', e => {
    const box = svg.getBoundingClientRect(), px = (e.clientX - box.left) * W / box.width;
    const t = Math.max(0, Math.min(tmax, (px - L) / (W - L - R) * tmax));
    cross.setAttribute('x1', x(t)); cross.setAttribute('x2', x(t)); cross.setAttribute('visibility', 'visible');
    tip.style.display = 'block'; tip.style.left = e.clientX + 14 + 'px'; tip.style.top = e.clientY + 14 + 'px';
    tip.textContent = `${t.toFixed(1)} s · with the feeling ${fmt(valueAt(card.expressive.points, key, t))} · neutral ${fmt(valueAt(card.neutral.points, key, t))}`;
  });
  svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); });
  return fig;
}
function show() {
  const card = CARDS[pick.value];
  document.getElementById('title').textContent = `${card.gesture} leaves him ${card.feeling} (${card.intensity} size)`;
  document.getElementById('what').textContent = card.what;
  document.getElementById('signature').textContent = card.signature;
  document.getElementById('timing').textContent = card.timing;
  const charts = document.getElementById('charts'); charts.replaceChildren(...READINGS.map(([key, label]) => chart(card, key, label)));
  const fmt = v => Math.abs(v) < 5 ? v.toFixed(2) : Math.round(v);
  let rows = '<table><tr><th>At the start of</th>' + READINGS.map(([k, l]) => `<th>${l}</th>`).join('') + '</tr>';
  for (const [which, run] of [['with the feeling', card.expressive], ['neutral', card.neutral]])
    for (let i = 0; i + 1 < run.phases.length; i++) { const end = run.phases[i + 1].t - .001;
      rows += `<tr><td>${run.phases[i].name}, at its end (${which})</td>` + READINGS.map(([k]) => `<td>${fmt(valueAt(run.points, k, end))}</td>`).join('') + '</tr>'; }
  document.getElementById('table').innerHTML = rows + '</table>';
  document.getElementById('notes').innerHTML = card.expressive.notes.map(n => `<li>${n}</li>`).join('') || '<li>Nothing to note.</li>';
}
pick.addEventListener('change', show);
document.getElementById('toggle').addEventListener('click', e => {
  const table = document.getElementById('table'), charts = document.getElementById('charts');
  table.hidden = !table.hidden; charts.hidden = !table.hidden; e.target.textContent = table.hidden ? 'Show as table' : 'Show as charts'; });
show();
</script></body></html>
'''


def main():
    cards = build()
    out = ROOT / 'local/studio/index.html'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(PAGE.replace('__CARDS__', json.dumps(cards)).replace('__READINGS__', json.dumps(READINGS)), encoding='utf-8')
    problems = [f"{card['id']}: {note}" for card in cards for note in card['expressive']['notes'] + card['neutral']['notes']
                if not note.startswith('idle while')]
    print(f'{len(cards)} expressions simulated. Open {out}')
    for problem in problems:
        print('  note:', problem)


if __name__ == '__main__':
    main()
