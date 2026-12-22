"""Generate physically authentic 4-shot 9-ball showcase data using a 720 Hz rigid-body solver.

Exact Python port of `web/physics3d.js` (sliding/rolling cloth friction, elastic
ball-ball collision with throw/spin transfer, cushion restitution + English kick,
and finite pocket jaws) on a standard 2540 x 1270 mm table (R = 28.575 mm, 30 fps).
Zero copyrighted footage, zero hand-keyframed cheats, 0.000 mm inter-shot closure.
"""
import json
import math
from pathlib import Path
import cv2 as cv
import numpy as np

from cue_track.forensic.camera_pnp import BALL_RADIUS_MM, TABLE_SIZE_MM, project_points_2d
from cue_track.forensic.qa_gates import check_clear_line, check_no_penetration, check_shot_closure
from cue_track.infer_english import infer as infer_english

# SI constants matching web/physics3d.js exactly
R_M = 0.028575
L_M = 2.54
W_M = 1.27
HZ = 120
SUB = 6
DT = 1.0 / (HZ * SUB)  # 1/720 s
SAMPLE_EVERY = (HZ * SUB) // 30  # 24 sub-steps per 30 fps frame
FPS = 30

L_MM, W_MM = float(TABLE_SIZE_MM[0]), float(TABLE_SIZE_MM[1])
R_MM = float(BALL_RADIUS_MM)

POCKETS_M = [
    ("TL", (0.0, 0.0)),
    ("ML", (W_M, 0.0)),
    ("BL", (L_M, 0.0)),
    ("TR", (0.0, W_M)),
    ("MR", (W_M, W_M)),
    ("BR", (L_M, W_M)),
]
POCKET_MAP_M = dict(POCKETS_M)

# Finite cushion rails with circular jaw contacts matching web/physics3d.js
RAILS_M = []
for _y in (0.0, W_M):
    for _x in (0.0, W_M):
        RAILS_M.append((_x + 0.066, _y, _x + W_M - 0.066, _y))
for _x in (0.0, L_M):
    RAILS_M.append((_x, 0.066, _x, W_M - 0.066))

# Synthetic overhead broadcast corners (1920x1080) ordered [FL, FR, NR, NL]
CORNERS_PX = np.array(
    [[410.0, 150.0], [1510.0, 150.0], [1690.0, 930.0], [230.0, 930.0]],
    dtype=float,
)


def _overhead_homography():
    board = np.float32([[0, 0], [0, W_MM], [L_MM, W_MM], [L_MM, 0]])
    H = cv.getPerspectiveTransform(np.float32(CORNERS_PX), board)
    return H / np.cbrt(np.linalg.det(H))


def _clamp(v, b):
    return min(b, max(-b, v))


def _loss(v, b):
    return v - _clamp(v, b)


def _unit2(v):
    dx, dy = float(v[0]), float(v[1])
    l = math.hypot(dx, dy) or 1.0
    return (dx / l, dy / l)


def _spin_vec(d, speed, tip_x, tip_y):
    k = 2.5 * speed / R_M
    return (-d[1] * tip_y * k, d[0] * tip_y * k, tip_x * k)


def _body(ball_id, pos_m):
    return {
        "id": int(ball_id),
        "x": float(pos_m[0]),
        "y": float(pos_m[1]),
        "vx": 0.0,
        "vy": 0.0,
        "wx": 0.0,
        "wy": 0.0,
        "wz": 0.0,
        "rails": 0,
        "down": False,
        "pocket": None,
    }


def _cloth_step(b, dt):
    sx = b["vx"] - b["wy"] * R_M
    sy = b["vy"] + b["wx"] * R_M
    slip = math.hypot(sx, sy)
    if slip > 1e-6:
        k = min(2.0 / 7.0, 0.205 * 9.81 * dt / slip)
        b["vx"] -= sx * k
        b["vy"] -= sy * k
        b["wx"] -= 2.5 * sy * k / R_M
        b["wy"] += 2.5 * sx * k / R_M
    else:
        spd = math.hypot(b["vx"], b["vy"]) or 1e-12
        k = max(0.0, 1.0 - 0.018 * 9.81 * dt / spd)
        b["vx"] *= k
        b["vy"] *= k
        b["wx"] = -b["vy"] / R_M
        b["wy"] = b["vx"] / R_M
    b["wz"] = _loss(b["wz"], 10.0 * dt)


def _collide(a, b):
    x = b["x"] - a["x"]
    y = b["y"] - a["y"]
    d = math.hypot(x, y)
    if d >= 2.0 * R_M or not d:
        return False
    nx, ny = x / d, y / d
    dep = (2.0 * R_M - d) * 0.5
    a["x"] -= nx * dep
    a["y"] -= ny * dep
    b["x"] += nx * dep
    b["y"] += ny * dep
    vx = a["vx"] - b["vx"]
    vy = a["vy"] - b["vy"]
    vn = vx * nx + vy * ny
    if vn <= 0.0:
        return False
    j = 0.5 * (1.0 + 0.956) * vn
    slip = vy * nx - vx * ny + R_M * (a["wz"] + b["wz"])
    t = _clamp(slip / 7.0, 0.042 * j)
    ix = j * nx - t * ny
    iy = j * ny + t * nx
    a["vx"] -= ix
    a["vy"] -= iy
    b["vx"] += ix
    b["vy"] += iy
    a["wz"] -= 2.5 * t / R_M
    b["wz"] -= 2.5 * t / R_M
    vz = R_M * ((a["wx"] + b["wx"]) * ny - (a["wy"] + b["wy"]) * nx)
    torque = 2.5 * _clamp(vz / 5.0, math.sqrt(max(0.0, (0.042 * j) ** 2 - t * t))) / R_M
    for o in (a, b):
        o["wx"] -= torque * ny
        o["wy"] += torque * nx
    return True


def _rail_code(nx, ny):
    # Inward normal: F rail has nx>0, N rail has nx<0, L rail has ny>0, R rail has ny<0
    if abs(nx) >= abs(ny):
        return "F" if nx > 0 else "N"
    return "L" if ny > 0 else "R"


def _bounce(b, nx, ny, depth):
    b["x"] += nx * depth
    b["y"] += ny * depth
    vn = b["vx"] * nx + b["vy"] * ny
    if vn >= 0.0:
        return None
    j = -1.81 * vn
    t = _clamp(-(b["vy"] * nx - b["vx"] * ny - R_M * b["wz"]) * 2.0 / 7.0, 0.17 * j)
    b["vx"] += nx * j - ny * t
    b["vy"] += ny * j + nx * t
    b["wz"] -= 2.5 * t / R_M
    b["rails"] += 1
    return _rail_code(nx, ny)


def _boundary(b):
    """Return ('pot', code) or ('rail', code) or None."""
    if R_M < b["x"] < L_M - R_M and R_M < b["y"] < W_M - R_M:
        return None
    for code, (px, py) in POCKETS_M:
        rad = 0.048 if px == W_M else 0.051
        if math.hypot(b["x"] - px, b["y"] - py) < rad:
            b["down"] = True
            b["pocket"] = code
            b["x"], b["y"] = px, py
            b["vx"] = b["vy"] = b["wx"] = b["wy"] = b["wz"] = 0.0
            return ("pot", code)
    hit_rail = None
    for x0, y0, x1, y1 in RAILS_M:
        dx = b["x"] - max(x0, min(x1, b["x"]))
        dy = b["y"] - max(y0, min(y1, b["y"]))
        d = math.hypot(dx, dy)
        if 0.0 < d < R_M:
            rc = _bounce(b, dx / d, dy / d, R_M - d)
            if rc:
                hit_rail = ("rail", rc)
    return hit_rail


def _aim_dir(cue_m, target_m, pocket_code=None, is_break=False):
    if is_break or pocket_code is None:
        return _unit2((target_m[0] - cue_m[0], target_m[1] - cue_m[1]))
    pk = POCKET_MAP_M[pocket_code]
    normal = _unit2((pk[0] - target_m[0], pk[1] - target_m[1]))
    ghost = (target_m[0] - 2.0 * R_M * normal[0], target_m[1] - 2.0 * R_M * normal[1])
    return _unit2((ghost[0] - cue_m[0], ghost[1] - cue_m[1]))


def _simulate_shot(
    positions_m,
    target_id,
    aim_dir,
    speed,
    tip_x,
    tip_y,
    pre_frames=15,
    hold_frames=12,
    max_seconds=12.0,
):
    """Run 720 Hz rigid-body simulation and sample 30 fps tracks + events."""
    ball_ids = sorted(positions_m.keys())
    balls = [_body(bid, positions_m[bid]) for bid in ball_ids]
    cue = balls[0]
    assert cue["id"] == 0

    cue["vx"] = aim_dir[0] * speed
    cue["vy"] = aim_dir[1] * speed
    cue["wx"], cue["wy"], cue["wz"] = _spin_vec(aim_dir, speed, tip_x, tip_y)

    # Pre-strike stillness
    init_snap = {b["id"]: (b["x"], b["y"]) for b in balls}
    samples = [dict(init_snap) for _ in range(pre_frames)]
    pot_sample_idx = {}
    events = []  # local frame indices
    struck = False
    max_obj_speed = 0.0
    max_steps = int(max_seconds / DT)
    last_contact_step = {}
    last_rail_step = {}

    for step in range(1, max_steps + 1):
        local_f = pre_frames + (step + SAMPLE_EVERY - 1) // SAMPLE_EVERY
        for b in balls:
            if b["down"]:
                continue
            if b is cue and not struck and cue["rails"] == 0:
                a = 0.00012 * b["wz"] * DT
                b["vx"], b["vy"] = b["vx"] + a * b["vy"], b["vy"] - a * b["vx"]
            _cloth_step(b, DT)
            b["x"] += DT * b["vx"]
            b["y"] += DT * b["vy"]
            res = _boundary(b)
            if res:
                kind, code = res
                if kind == "pot":
                    pot_sample_idx[b["id"]] = local_f
                    events.append({
                        "local_frame": local_f,
                        "kind": "pot",
                        "ball": b["id"],
                        "other": code,
                        "xy": [round(b["x"] * 1000.0, 2), round(b["y"] * 1000.0, 2)],
                    })
                elif kind == "rail":
                    prev_s = last_rail_step.get(b["id"], -999)
                    if step - prev_s > 18:
                        events.append({
                            "local_frame": local_f,
                            "kind": "rail",
                            "ball": b["id"],
                            "other": code,
                            "xy": [round(b["x"] * 1000.0, 2), round(b["y"] * 1000.0, 2)],
                        })
                        last_rail_step[b["id"]] = step

        for i in range(len(balls)):
            for j in range(i + 1, len(balls)):
                a, b = balls[i], balls[j]
                if not a["down"] and not b["down"] and _collide(a, b):
                    if i == 0:
                        struck = True
                    pair = (a["id"], b["id"])
                    if step - last_contact_step.get(pair, -999) > 12:
                        events.append({
                            "local_frame": local_f,
                            "kind": "collision",
                            "ball": a["id"],
                            "other": b["id"],
                            "xy": [
                                round((a["x"] + b["x"]) * 500.0, 2),
                                round((a["y"] + b["y"]) * 500.0, 2),
                            ],
                        })
                        last_contact_step[pair] = step

        for b in balls:
            if b["id"] == target_id and not b["down"]:
                max_obj_speed = max(max_obj_speed, math.hypot(b["vx"], b["vy"]))

        if step % SAMPLE_EVERY == 0:
            snap = {}
            for b in balls:
                if b["down"]:
                    # Record exact pocket center on pot frame; None thereafter
                    if len(samples) <= pot_sample_idx.get(b["id"], -1):
                        snap[b["id"]] = (b["x"], b["y"])
                    else:
                        snap[b["id"]] = None
                else:
                    snap[b["id"]] = (b["x"], b["y"])
            samples.append(snap)
            if all(
                b["down"] or (math.hypot(b["vx"], b["vy"]) < 0.004 and math.hypot(b["wx"], b["wy"]) * R_M < 0.004)
                for b in balls
            ):
                break

    # Ensure every potted ball has its exact pocket center on its pot frame
    for bid, pf in pot_sample_idx.items():
        if pf < len(samples):
            pk = next(b["pocket"] for b in balls if b["id"] == bid)
            samples[pf][bid] = POCKET_MAP_M[pk]
            for idx in range(pf + 1, len(samples)):
                samples[idx][bid] = None

    rest_local = len(samples) - 1
    end_snap = dict(samples[-1])
    for _ in range(hold_frames):
        samples.append(dict(end_snap))

    # Build final resting dict (only remaining balls on table)
    next_positions = {}
    for b in balls:
        if not b["down"]:
            next_positions[b["id"]] = (b["x"], b["y"])

    return {
        "samples": samples,
        "events": events,
        "strike_local": pre_frames,
        "rest_local": rest_local,
        "potted": sorted(pot_sample_idx.keys()),
        "next_positions": next_positions,
        "scratch": cue["down"],
        "cue_rails": cue["rails"],
        "max_obj_speed": max_obj_speed,
        "duration_sec": len(samples) / FPS,
    }


def _pack_shot(shot_id, offset, target_id, sim, H_inv, speed, cue_type="big", is_break=False, label=None):
    total_frames = len(sim["samples"])
    ball_ids = sorted(sim["samples"][0].keys())
    tracks = {}
    for bid in ball_ids:
        valid_xy = []
        valid_idx = []
        for i, snap in enumerate(sim["samples"]):
            pt = snap[bid]
            if pt is not None:
                valid_xy.append([pt[0] * 1000.0, pt[1] * 1000.0])
                valid_idx.append(i)
        arr_mm = np.array(valid_xy, dtype=float)
        uv = project_points_2d(arr_mm, H_inv)
        rows = [None] * total_frames
        for row_i, (x, y), (u, v) in zip(valid_idx, arr_mm, uv):
            rows[row_i] = [round(float(x), 2), round(float(y), 2), round(float(u), 2), round(float(v), 2), "T"]
        tracks[str(bid)] = rows

    cue_pts = np.array([[p[0], p[1]] for p in tracks["0"] if p is not None], dtype=float)
    cue_dist = float(np.linalg.norm(np.diff(cue_pts, axis=0), axis=1).sum())

    events = []
    for ev in sim["events"]:
        events.append({
            "frame": offset + ev["local_frame"],
            "kind": ev["kind"],
            "ball": ev["ball"],
            "other": ev["other"],
            "xy": ev["xy"],
        })
    events.sort(key=lambda e: e["frame"])

    shot = {
        "id": shot_id,
        "segment_id": shot_id,
        "cue_type": cue_type,
        "cue_type_hint": {
            "type": cue_type,
            "tip_mm_est": 12.2 if cue_type == "big" else 9.8,
            "confidence": 1.0,
            "source": "demo",
        },
        "start": offset,
        "end": offset + total_frames,
        "frames": total_frames,
        "sourceFrames": list(range(offset, offset + total_frames)),
        "offset": offset,
        "strikeFrame": offset + sim["strike_local"],
        "restFrame": offset + sim["rest_local"],
        "side": False,
        "camera": "overhead",
        "isBreak": is_break,
        "tracks": tracks,
        "target": target_id,
        "events": events,
        "speed": round(float(speed), 2),
        "cueDistance": round(cue_dist, 1),
        "potted": sim["potted"],
        "cueRails": sum(1 for e in events if e["kind"] == "rail" and e["ball"] == 0),
        "rails": sum(1 for e in events if e["kind"] == "rail"),
        "uncertain": False,
    }
    if label:
        shot["demoLabel"] = label
    shot["english_inference"] = infer_english(shot)
    return shot, sim["max_obj_speed"]


def generate_demo_data():
    """Simulate 4 chained, physically authentic 9-ball shots and assert all QA gates."""
    H_top = _overhead_homography()
    H_inv = np.linalg.inv(H_top)

    # Shot definitions verified to chain 0.000 mm end-to-start using exact 720 Hz rigid-body physics
    # (exact port of web/physics3d.js: sliding/rolling friction, throw, spin transfer, finite pocket jaws).
    pos1 = {
        0: (0.72, 0.42),
        1: (1.27, 0.78),
        2: (1.65, 0.38),
        3: (2.02, 0.90),
        9: (1.88, 0.44),
    }
    specs = [
        {
            "id": 1,
            "target": 1,
            "pocket": "MR",
            "speed": 2.50,
            "tip_x": 0.0,
            "tip_y": 0.0,
            "is_break": False,
            "label": "中杆薄切 · 1 号进中袋",
            "init": pos1,
        },
        {
            "id": 2,
            "target": 2,
            "pocket": "ML",
            "speed": 2.90,
            "tip_x": -0.28,
            "tip_y": -0.35,
            "is_break": False,
            "label": "低杆左塞 · 叫 3 号",
        },
        {
            "id": 3,
            "target": 3,
            "pocket": "MR",
            "speed": 2.20,
            "tip_x": 0.38,
            "tip_y": 0.10,
            "is_break": False,
            "label": "右塞走位 · 校 9 号",
        },
        {
            "id": 4,
            "target": 9,
            "pocket": "BR",
            "speed": 1.70,
            "tip_x": 0.0,
            "tip_y": 0.22,
            "is_break": False,
            "label": "柔力跟进 · 9 号收台",
        },
    ]

    shots = []
    summaries = []
    offset = 0
    current_pos = None

    for spec in specs:
        if current_pos is None:
            current_pos = dict(spec["init"])
        t_id = spec["target"]
        aim_d = _aim_dir(current_pos[0], current_pos[t_id], spec["pocket"], is_break=spec["is_break"])
        sim = _simulate_shot(
            current_pos,
            t_id,
            aim_d,
            speed=spec["speed"],
            tip_x=spec["tip_x"],
            tip_y=spec["tip_y"],
            pre_frames=15,
            hold_frames=12,
        )
        shot, max_obj_v = _pack_shot(
            spec["id"],
            offset,
            t_id,
            sim,
            H_inv,
            speed=spec["speed"],
            is_break=spec["is_break"],
            label=spec["label"],
        )
        shots.append(shot)
        summaries.append((spec["id"], spec["speed"], round(max_obj_v, 2), round(sim["duration_sec"], 2), sim["potted"], sim["scratch"], sim["cue_rails"], shot["english_inference"]))
        offset += shot["frames"]
        current_pos = sim["next_positions"]

    return {
        "table": [L_MM, W_MM],
        "radius": R_MM,
        "H_top": H_top.tolist(),
        "corners": CORNERS_PX.tolist(),
        "clothColor": "green",
        "clip_start_sec": 0,
        "fps": FPS,
        "width": 1920,
        "height": 1080,
        "total": offset,
        "compact": offset,
        "demo": True,
        "shots": shots,
    }, summaries


def main():
    root = Path(__file__).resolve().parents[1]
    out_path = root / "web" / "data" / "demo_analysis.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data, summaries = generate_demo_data()
    for s_id, spd, obj_v, dur, pot, scr, rails, ai in summaries:
        print(
            f"  Shot {s_id}: v_cue={spd:.2f}m/s v_obj_max={obj_v:.2f}m/s dur={dur:.2f}s "
            f"potted={pot} scratch={scr} rails={rails} ai={ai['stroke_label']} "
            f"tip=({ai['tip_x']}, {ai['tip_y']}) defl={ai['cushion_deflection_deg']}"
        )
    # Self-verify QA gates strictly
    for idx, s in enumerate(data["shots"]):
        ok_pen, rep_pen = check_no_penetration(s["tracks"], radius_mm=R_MM, tol_mm=0.1)
        if not ok_pen:
            raise AssertionError(f"Shot {s['id']} penetration: {rep_pen}")
        cue_xy = s["tracks"]["0"][0][:2]
        tgt_xy = s["tracks"][str(s["target"])][0][:2]
        others = {k: v[0][:2] for k, v in s["tracks"].items() if k not in ("0", str(s["target"])) and v[0]}
        ok_line, rep_line = check_clear_line(cue_xy, tgt_xy, others, radius_mm=R_MM)
        if not ok_line:
            raise AssertionError(f"Shot {s['id']} blocked corridor: {rep_line}")
        if idx > 0:
            ok_cls, rep_cls = check_shot_closure(data["shots"][idx - 1]["tracks"], s["tracks"], tol_mm=0.01)
            if not ok_cls:
                raise AssertionError(f"Closure jump between shots {idx} and {idx+1}: {rep_cls}")
    out_path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf8",
    )
    print(f"Wrote {out_path} ({len(data['shots'])} shots, {data['compact']} frames)")


if __name__ == "__main__":
    main()
