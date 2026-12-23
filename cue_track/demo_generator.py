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


def _make_table_geom(l_m, w_m, r_m):
    pockets = [
        ("TL", (0.0, 0.0)),
        ("ML", (l_m * 0.5, 0.0)),
        ("BL", (l_m, 0.0)),
        ("TR", (0.0, w_m)),
        ("MR", (l_m * 0.5, w_m)),
        ("BR", (l_m, w_m)),
    ]
    jaw = 0.066 * (r_m / R_M)
    rails = []
    for y in (0.0, w_m):
        rails.append((jaw, y, l_m * 0.5 - jaw, y))
        rails.append((l_m * 0.5 + jaw, y, l_m - jaw, y))
    for x in (0.0, l_m):
        rails.append((x, jaw, x, w_m - jaw))
    return pockets, dict(pockets), rails


def _sim_mode_shot(init_pos_m, target_id, aim_dir, speed, tip_x, tip_y, l_m, w_m, r_m, pre_frames=12, hold_frames=10):
    pockets, pocket_map, rails = _make_table_geom(l_m, w_m, r_m)
    jaw_mid = 0.048 * (r_m / R_M)
    jaw_corner = 0.052 * (r_m / R_M)

    def _cloth(b, dt):
        sx = b["vx"] - b["wy"] * r_m
        sy = b["vy"] + b["wx"] * r_m
        slip = math.hypot(sx, sy)
        if slip > 1e-6:
            k = min(2.0 / 7.0, 0.205 * 9.81 * dt / slip)
            b["vx"] -= sx * k
            b["vy"] -= sy * k
            b["wx"] -= 2.5 * sy * k / r_m
            b["wy"] += 2.5 * sx * k / r_m
        else:
            spd = math.hypot(b["vx"], b["vy"]) or 1e-12
            k = max(0.0, 1.0 - 0.018 * 9.81 * dt / spd)
            b["vx"] *= k
            b["vy"] *= k
            b["wx"] = -b["vy"] / r_m
            b["wy"] = b["vx"] / r_m
        b["wz"] = _loss(b["wz"], 10.0 * dt)

    def _col(a, b):
        x, y = b["x"] - a["x"], b["y"] - a["y"]
        d = math.hypot(x, y)
        if d >= 2.0 * r_m or not d:
            return False
        nx, ny = x / d, y / d
        dep = (2.0 * r_m - d) * 0.5
        a["x"] -= nx * dep
        a["y"] -= ny * dep
        b["x"] += nx * dep
        b["y"] += ny * dep
        vx, vy = a["vx"] - b["vx"], a["vy"] - b["vy"]
        vn = vx * nx + vy * ny
        if vn <= 0.0:
            return False
        j = 0.5 * (1.0 + 0.956) * vn
        slip = vy * nx - vx * ny + r_m * (a["wz"] + b["wz"])
        t = _clamp(slip / 7.0, 0.042 * j)
        ix, iy = j * nx - t * ny, j * ny + t * nx
        a["vx"] -= ix
        a["vy"] -= iy
        b["vx"] += ix
        b["vy"] += iy
        a["wz"] -= 2.5 * t / r_m
        b["wz"] -= 2.5 * t / r_m
        vz = r_m * ((a["wx"] + b["wx"]) * ny - (a["wy"] + b["wy"]) * nx)
        tq = 2.5 * _clamp(vz / 5.0, math.sqrt(max(0.0, (0.042 * j) ** 2 - t * t))) / r_m
        for o in (a, b):
            o["wx"] -= tq * ny
            o["wy"] += tq * nx
        return True

    def _bnd(b, f_idx, evs):
        if r_m < b["x"] < l_m - r_m and r_m < b["y"] < w_m - r_m:
            return
        for code, (px, py) in pockets:
            lim = jaw_mid if abs(px - l_m * 0.5) < 1e-6 else jaw_corner
            if math.hypot(b["x"] - px, b["y"] - py) < lim:
                b["down"] = True
                b["pocket"] = code
                b["x"], b["y"] = px, py
                evs.append({"rel_frame": f_idx, "kind": "pot", "ball": b["id"], "other": code, "xy": [round(px * 1000, 2), round(py * 1000, 2)]})
                return
        for rx0, ry0, rx1, ry1 in rails:
            cx = max(rx0, min(rx1, b["x"]))
            cy = max(ry0, min(ry1, b["y"]))
            dx, dy = b["x"] - cx, b["y"] - cy
            d = math.hypot(dx, dy)
            if 0.0 < d < r_m:
                nx, ny = dx / d, dy / d
                b["x"] += nx * (r_m - d)
                b["y"] += ny * (r_m - d)
                vn = b["vx"] * nx + b["vy"] * ny
                if vn < 0.0:
                    j = -1.81 * vn
                    t = _clamp(-(b["vy"] * nx - b["vx"] * ny - r_m * b["wz"]) * 2.0 / 7.0, 0.17 * j)
                    b["vx"] += nx * j - ny * t
                    b["vy"] += ny * j + nx * t
                    b["wz"] -= 2.5 * t / r_m
                    b["rails"] += 1
                    evs.append({"rel_frame": f_idx, "kind": "rail", "ball": b["id"], "other": _rail_code(nx, ny), "xy": [round(b["x"] * 1000, 2), round(b["y"] * 1000, 2)]})

    ids = sorted(init_pos_m)
    balls = [_body(bid, init_pos_m[bid]) for bid in ids]
    cue = balls[0]
    cue["vx"] = aim_dir[0] * speed
    cue["vy"] = aim_dir[1] * speed
    k_spin = 2.5 * speed / r_m
    cue["wx"], cue["wy"], cue["wz"] = (-aim_dir[1] * tip_y * k_spin, aim_dir[0] * tip_y * k_spin, tip_x * k_spin)

    samples = {bid: [] for bid in ids}
    raw_events = []
    # Pre-strike hold
    for _ in range(pre_frames):
        for b in balls:
            samples[b["id"]].append((b["x"], b["y"], False))

    struck = False
    max_obj_v = 0.0
    for step in range(1, HZ * SUB * 12 + 1):
        f_idx = pre_frames + step // SAMPLE_EVERY
        for b in balls:
            if b["down"]:
                continue
            if b is cue and not struck and not cue["rails"]:
                a = 0.00012 * b["wz"] * DT
                b["vx"], b["vy"] = b["vx"] + a * b["vy"], b["vy"] - a * b["vx"]
            _cloth(b, DT)
            b["x"] += DT * b["vx"]
            b["y"] += DT * b["vy"]
            _bnd(b, f_idx, raw_events)
        for i in range(len(balls)):
            for j in range(i + 1, len(balls)):
                a, b = balls[i], balls[j]
                if not a["down"] and not b["down"] and _col(a, b):
                    if i == 0:
                        struck = True
                    mx, my = (a["x"] + b["x"]) * 500.0, (a["y"] + b["y"]) * 500.0
                    raw_events.append({"rel_frame": f_idx, "kind": "collision", "ball": a["id"], "other": b["id"], "xy": [round(mx, 2), round(my, 2)]})
                    if b["id"] == target_id:
                        max_obj_v = max(max_obj_v, math.hypot(b["vx"], b["vy"]))
        if step % SAMPLE_EVERY == 0:
            for b in balls:
                samples[b["id"]].append((b["x"], b["y"], b["down"]))
            if all(b["down"] or (math.hypot(b["vx"], b["vy"]) < 0.004 and math.hypot(b["wx"], b["wy"]) * r_m < 0.004) for b in balls):
                break

    rest_rel = len(samples[0]) - 1
    for _ in range(hold_frames):
        for b in balls:
            samples[b["id"]].append((b["x"], b["y"], b["down"]))

    next_pos = {b["id"]: (b["x"], b["y"]) for b in balls if not b["down"]}
    potted = [b["id"] for b in balls if b["down"]]
    return {
        "samples": samples,
        "events": raw_events,
        "pre_frames": pre_frames,
        "rest_rel": rest_rel,
        "frames": len(samples[0]),
        "next_positions": next_pos,
        "potted": potted,
        "cue_rails": cue["rails"],
        "max_obj_v": max_obj_v,
    }


def _pack_mode_shot(shot_id, offset, target_id, sim, H_inv, speed, label):
    tracks = {}
    cue_dist = 0.0
    for bid, seq in sim["samples"].items():
        pts_mm = np.array([[x * 1000.0, y * 1000.0] for x, y, _ in seq], dtype=float)
        uv = project_points_2d(pts_mm, H_inv)
        trk = []
        for idx, ((x, y, down), (u, v)) in enumerate(zip(seq, uv)):
            if down:
                trk.append(None)
            else:
                trk.append([round(x * 1000.0, 2), round(y * 1000.0, 2), round(float(u), 2), round(float(v), 2), "T"])
                if bid == 0 and idx > 0 and not seq[idx - 1][2]:
                    cue_dist += math.hypot(x - seq[idx - 1][0], y - seq[idx - 1][1]) * 1000.0
        tracks[str(bid)] = trk

    events = []
    seen = set()
    for e in sim["events"]:
        key = (e["kind"], e["ball"], e["other"], e["rel_frame"] // 2)
        if key in seen:
            continue
        seen.add(key)
        events.append({"frame": offset + e["rel_frame"], "kind": e["kind"], "ball": e["ball"], "other": e["other"], "xy": e["xy"]})
    events.sort(key=lambda e: e["frame"])
    shot = {
        "id": shot_id,
        "segment_id": shot_id,
        "start": offset,
        "end": offset + sim["frames"],
        "frames": sim["frames"],
        "sourceFrames": list(range(offset, offset + sim["frames"])),
        "offset": offset,
        "strikeFrame": offset + sim["pre_frames"],
        "restFrame": offset + sim["rest_rel"],
        "side": False,
        "camera": "overhead",
        "isBreak": False,
        "demoLabel": label,
        "tracks": tracks,
        "target": target_id,
        "events": events,
        "speed": round(speed, 2),
        "cueDistance": round(cue_dist, 1),
        "potted": sim["potted"],
        "cueRails": sim["cue_rails"],
        "rails": sum(1 for e in events if e["kind"] == "rail"),
        "uncertain": False,
    }
    try:
        shot["english_inference"] = infer_english(shot)
    except Exception:
        shot["english_inference"] = dict(tip_x=0.0, tip_y=0.0, confidence=0.0, stroke_label="中杆", reasoning="演示样本")
    return shot


def _build_mode_demo(mode_id, l_mm, w_mm, r_mm, default_cue, init_pos_m, shot_specs):
    l_m, w_m, r_m = l_mm / 1000.0, w_mm / 1000.0, r_mm / 1000.0
    _, pocket_map, _ = _make_table_geom(l_m, w_m, r_m)
    board = np.float32([[0, 0], [0, w_mm], [l_mm, w_mm], [l_mm, 0]])
    H_top = cv.getPerspectiveTransform(np.float32(CORNERS_PX), board)
    H_top = H_top / np.cbrt(np.linalg.det(H_top))
    H_inv = np.linalg.inv(H_top)

    def _aim(c_xy, t_xy, p_code):
        px, py = pocket_map[p_code]
        dx, dy = px - t_xy[0], py - t_xy[1]
        dn = math.hypot(dx, dy) or 1.0
        gx, gy = t_xy[0] - 2.0 * r_m * dx / dn, t_xy[1] - 2.0 * r_m * dy / dn
        return _unit2((gx - c_xy[0], gy - c_xy[1]))

    shots = []
    offset = 0
    cur = dict(init_pos_m)
    for sid, target_id, p_code, speed, tx, ty, label in shot_specs:
        d_vec = _aim(cur[0], cur[target_id], p_code)
        sim = _sim_mode_shot(cur, target_id, d_vec, speed, tx, ty, l_m, w_m, r_m)
        sh = _pack_mode_shot(sid, offset, target_id, sim, H_inv, speed, label)
        shots.append(sh)
        offset += sh["frames"]
        cur = sim["next_positions"]

    # Strict QA checks
    for i, s in enumerate(shots):
        ok_p, rep_p = check_no_penetration(s["tracks"], radius_mm=r_mm, tol_mm=0.15)
        if not ok_p:
            raise AssertionError(f"{mode_id} shot {s['id']} penetration: {rep_p}")
        if i > 0:
            ok_c, rep_c = check_shot_closure(shots[i - 1]["tracks"], s["tracks"], tol_mm=0.05)
            if not ok_c:
                raise AssertionError(f"{mode_id} closure {i}->{i+1}: {rep_c}")

    return {
        "gameMode": mode_id,
        "defaultCue": default_cue,
        "table": [l_mm, w_mm],
        "radius": r_mm,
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
    }


def generate_8ball_demo(out_path):
    init_pos = {
        0: (0.90, 0.62),
        1: (0.50, 1.02),
        3: (0.55, 0.25),
        6: (2.22, 0.28),
        8: (2.15, 0.96),
        10: (1.27, 0.96),
        11: (1.76, 0.96),
        13: (1.92, 0.22),
    }
    specs = [
        (1, 10, "MR", 1.90, 0.0, -0.18, "花色 10 号 · 进中袋"),
        (2, 11, "BR", 2.00, -0.15, 0.12, "花色 11 号 · 两库走黑八"),
        (3, 8, "BR", 1.80, 0.0, 0.10, "黑八决胜 · 稳进底袋"),
    ]
    data = _build_mode_demo("8ball", 2540.0, 1270.0, 28.575, "small", init_pos, specs)
    out_path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf8")
    return data


def generate_snooker_demo(out_path):
    # Full 12-foot snooker table (3569 x 1778 mm, R = 26.25 mm)
    init_pos = {
        0: (1.30, 0.95),
        101: (1.7845, 1.38),
        102: (3.06, 1.25),
        103: (3.12, 0.55),
        104: (2.52, 0.42),
        202: (0.737, 1.18),   # yellow
        203: (0.737, 0.598),  # green
        204: (0.737, 0.889),  # brown
        205: (2.05, 0.62),    # blue
        206: (2.677, 0.889),  # pink
        207: (3.245, 0.889),  # black
    }
    specs = [
        (1, 101, "MR", 2.10, 0.0, -0.12, "红球中袋 · 控球叫蓝"),
        (2, 205, "ML", 1.60, 0.0, 0.20, "蓝球过渡 · 衔接长台"),
        (3, 103, "BL", 2.20, 0.0, 0.05, "长台红球 · 贴进底袋"),
    ]
    data = _build_mode_demo("snooker", 3569.0, 1778.0, 26.25, "small", init_pos, specs)
    out_path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf8")
    return data


def main():
    root = Path(__file__).resolve().parents[1]
    out_dir = root / "web" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "demo_analysis.json"
    data, summaries = generate_demo_data()
    for s_id, spd, obj_v, dur, pot, scr, rails, ai in summaries:
        print(
            f"  [9ball] Shot {s_id}: v_cue={spd:.2f}m/s v_obj_max={obj_v:.2f}m/s dur={dur:.2f}s "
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

    out_8 = out_dir / "demo_8ball_analysis.json"
    d8 = generate_8ball_demo(out_8)
    print(f"Wrote {out_8} ({len(d8['shots'])} shots, {d8['compact']} frames, potted={[s['potted'] for s in d8['shots']]})")

    out_snk = out_dir / "demo_snooker_analysis.json"
    ds = generate_snooker_demo(out_snk)
    print(f"Wrote {out_snk} ({len(ds['shots'])} shots, {ds['compact']} frames, potted={[s['potted'] for s in ds['shots']]})")


if __name__ == "__main__":
    main()
