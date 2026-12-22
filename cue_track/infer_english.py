"""Estimate cue tip offsets from observed ball trajectories.

Deterministic geometric estimator based on separation angle, normal travel,
and first-cushion rebound deflection. No learned model or spin ground truth.
"""
from pathlib import Path
import json
import math
import sys
import numpy as np


def unit(v):
    return v / max(np.linalg.norm(v), 1e-8)


def angle(a, b):
    return math.degrees(math.acos(np.clip(unit(a) @ unit(b), -1, 1)))


def fit(path, a, b):
    # Direction of the least-squares velocity, ignoring absent post-pot frames.
    pts = np.array([p[:2] for p in path[max(0, a):b + 1] if p])
    t = np.arange(len(pts))
    return unit((t - t.mean()) @ pts)


def infer(s):
    events = [e for e in s['events'] if e['ball'] == 0]
    a, b = s['tracks']['0'], s['tracks'][str(s['target'])]
    j = events[0]['frame'] - s['start']
    stop = events[1]['frame'] - s['start'] if len(events) > 1 else s['restFrame'] - s['start']
    inc = fit(a, s['strikeFrame'] - s['start'] - 1, j - 1)
    normal = fit(b, j - 1, j + 5)
    tangent = inc - normal * (normal @ inc)
    early = fit(a, j, min(j + 5, stop))
    sep = angle(early, normal)
    run = np.subtract(a[stop][:2], a[j][:2])
    advance = float(run @ normal) / 1000
    # Signed departure from the tangent, with little weight for near-stop noise.
    drift = unit(run) @ normal
    power = min(1, np.linalg.norm(run) / 320)
    y = (.19 * (early @ normal) + .30 * drift + .14 * math.tanh(advance)) * power
    conf = .73 if not s.get('side') else .51
    why = f'分离 {sep:.1f}°，偏离定杆切线 {abs(90 - sep):.1f}°。'
    if s['id'] == 1 or s.get('isBreak'):
        # The first ball rebounds from the pack. Its departure cannot stand in for a single impact normal.
        y = 0
        conf = .15
        why += '开球群碰，1 号球出射受二次碰撞影响，保留中杆基准。'
    else:
        why += f'至下一事件沿法线{"前移" if advance >= 0 else "回拉"} {abs(advance):.2f} m。'
        if power < .2:
            conf = .37
    x = 0
    delta = None
    rails = [e for e in events if e['kind'] == 'rail']
    if rails:
        e = rails[0]
        k = e['frame'] - s['start']
        n = np.array(dict(N=(-1, 0), F=(1, 0), L=(0, 1), R=(0, -1))[e['other']])
        t = np.array([-n[1], n[0]])
        u = fit(a, max(j, k - 7), k)
        v = fit(a, k, k + 7)
        delta = math.degrees(math.atan2(v @ t, v @ n) - math.atan2(u @ t, -u @ n))
        # Right-handed table (+x near, +y right, +z up): local tangent t = up x n points to
        # the shooter's right at normal incidence, so positive deflection delta > 0 means right spin.
        x = np.clip(delta / 52, -.55, .55)
        why += f'首库相对镜面反射偏 {delta:+.1f}°，含库性影响。'
        conf -= .07
    else:
        why += '未吃库，侧塞未知。'
    if s.get('side'):
        why += '侧视复原。'
    x, y = round(float(x), 2), round(float(np.clip(y, -.6, .6)), 2)
    x = math.copysign(min(abs(x), math.floor(100 * math.sqrt(.65 ** 2 - y * y)) / 100), x)
    label = ('强力' if abs(y) >= .45 else '') + ('低杆' if y < -.06 else '高杆' if y > .06 else '中杆')
    if abs(x) >= .02:
        label += ' · ' + ('微' if abs(x) < .18 else '') + ('右塞' if x > 0 else '左塞')
    return dict(
        tip_x=x,
        tip_y=y,
        stroke_label=label,
        separation_angle_deg=round(sep, 2),
        cushion_deflection_deg=None if delta is None else round(delta, 2),
        confidence=round(conf, 2),
        reasoning=why,
        cut_angle_deg=round(angle(inc, normal), 2),
        normal_travel_m=round(advance, 3),
        tangent_xy=unit(tangent).round(5).tolist(),
    )


def main(argv=None):
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print('Usage: python -m cue_track.infer_english <analysis_data.json>', file=sys.stderr)
        return 2
    source = Path(args[0]).expanduser().resolve()
    data = json.loads(source.read_text('utf8'))
    for shot in data['shots']:
        result = shot['english_inference'] = infer(shot)
        print(shot['id'], result)
    source.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')),
        encoding='utf8',
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
