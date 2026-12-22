"""Generate synthetic 4-shot 9-ball showcase data for the built-in 3D interactive demo.

Pure deterministic billiards kinematics (2540 x 1270 mm table, R = 28.575 mm, 30 fps)
with ZERO real broadcast footage or match data. Verifies zero penetration, clean shot
corridors, and exact 0.000 mm inter-shot closure before writing demo_analysis.json.
"""
import json
import math
from pathlib import Path
import numpy as np

from cue_track.forensic.camera_pnp import BALL_RADIUS_MM, TABLE_SIZE_MM, project_points_2d
from cue_track.forensic.qa_gates import check_clear_line, check_no_penetration, check_shot_closure
from cue_track.infer_english import infer as infer_english

L, W = float(TABLE_SIZE_MM[0]), float(TABLE_SIZE_MM[1])
R = float(BALL_RADIUS_MM)
FPS = 30

# Pocket codes matching web/physics3d.js and tests/test_physics.mjs
POCKETS = {
    "TL": np.array([0.0, 0.0]),
    "ML": np.array([W, 0.0]),
    "BL": np.array([L, 0.0]),
    "TR": np.array([0.0, W]),
    "MR": np.array([W, W]),
    "BR": np.array([L, W]),
}

# Synthetic overhead broadcast corners (1920x1080) ordered [FL, FR, NR, NL]
CORNERS_PX = np.array(
    [[410.0, 150.0], [1510.0, 150.0], [1690.0, 930.0], [230.0, 930.0]],
    dtype=float,
)


def _overhead_homography():
    import cv2 as cv

    board = np.float32([[0, 0], [0, W], [L, W], [L, 0]])
    H = cv.getPerspectiveTransform(np.float32(CORNERS_PX), board)
    return H / np.cbrt(np.linalg.det(H))


def _unit(v):
    v = np.asarray(v, dtype=float)
    return v / max(np.linalg.norm(v), 1e-9)


def _ease_out(u):
    u = float(np.clip(u, 0.0, 1.0))
    return 1.0 - (1.0 - u) ** 2


def _polyline_track(waypoints, frame_indices, total_frames):
    """Build a smooth polyline path of length total_frames passing through waypoints."""
    pts = [np.asarray(p, dtype=float) for p in waypoints]
    fs = [int(f) for f in frame_indices]
    out = np.zeros((total_frames, 2), dtype=float)
    out[: fs[0] + 1] = pts[0]
    for (p0, p1), (f0, f1) in zip(zip(pts, pts[1:]), zip(fs, fs[1:])):
        seg_n = max(1, f1 - f0)
        for k in range(seg_n + 1):
            u = k / seg_n
            out[f0 + k] = p0 + u * (p1 - p0)
    out[fs[-1] :] = pts[-1]
    return out


def _decel_track(p0, p1, f0, f1, total_frames):
    out = np.zeros((total_frames, 2), dtype=float)
    p0 = np.asarray(p0, dtype=float)
    p1 = np.asarray(p1, dtype=float)
    out[: f0 + 1] = p0
    seg_n = max(1, f1 - f0)
    for k in range(seg_n + 1):
        out[f0 + k] = p0 + _ease_out(k / seg_n) * (p1 - p0)
    out[f1:] = p1
    return out


def _rail_bounce_xy(start, target_rail_pt, end, f_start, f_rail, f_end, total_frames):
    """Linear segment from start->rail, decelerating segment from rail->end."""
    out = np.zeros((total_frames, 2), dtype=float)
    p0 = np.asarray(start, dtype=float)
    pr = np.asarray(target_rail_pt, dtype=float)
    p1 = np.asarray(end, dtype=float)
    out[: f_start + 1] = p0
    n1 = max(1, f_rail - f_start)
    for k in range(n1 + 1):
        out[f_start + k] = p0 + (k / n1) * (pr - p0)
    n2 = max(1, f_end - f_rail)
    for k in range(n2 + 1):
        out[f_rail + k] = pr + _ease_out(k / n2) * (p1 - pr)
    out[f_end:] = p1
    return out


def _format_tracks(raw_xy, pot_frames, H_inv):
    tracks = {}
    for ball_id, arr in raw_xy.items():
        uv = project_points_2d(arr, H_inv)
        pot_f = pot_frames.get(ball_id)
        rows = []
        for i in range(len(arr)):
            if pot_f is not None and i > pot_f:
                rows.append(None)
            else:
                x, y = float(arr[i, 0]), float(arr[i, 1])
                u, v = float(uv[i, 0]), float(uv[i, 1])
                rows.append([round(x, 2), round(y, 2), round(u, 2), round(v, 2), "T"])
        tracks[str(ball_id)] = rows
    return tracks


def _cue_distance(path_xy):
    return float(np.linalg.norm(np.diff(path_xy, axis=0), axis=1).sum())


def _build_shot(
    shot_id,
    start_frame,
    strike_local,
    rest_local,
    total_frames,
    target_ball,
    raw_xy,
    pot_frames,
    events,
    H_inv,
    is_break=False,
    speed=None,
    cue_type="big",
    label=None,
):
    tracks = _format_tracks(raw_xy, pot_frames, H_inv)
    hit_local = events[0]["frame"] - start_frame
    cue_moves = np.linalg.norm(np.diff(raw_xy[0], axis=0), axis=1)
    if speed is None:
        v_slice = cue_moves[max(0, strike_local):max(strike_local + 1, hit_local)]
        speed = round(float(np.clip(np.mean(v_slice) * 0.03, 0.8, 10.5)), 2)
    shot = {
        "id": shot_id,
        "segment_id": shot_id,
        "cue_type": cue_type,
        "cue_type_hint": {"type": cue_type, "tip_mm_est": 12.2 if cue_type == "big" else 9.8, "confidence": 1.0, "source": "demo"},
        "start": start_frame,
        "end": start_frame + total_frames,
        "frames": total_frames,
        "sourceFrames": list(range(start_frame, start_frame + total_frames)),
        "offset": start_frame,
        "strikeFrame": start_frame + strike_local,
        "restFrame": start_frame + rest_local,
        "side": False,
        "camera": "overhead",
        "isBreak": is_break,
        "tracks": tracks,
        "target": target_ball,
        "events": events,
        "speed": speed,
        "cueDistance": round(_cue_distance(raw_xy[0]), 1),
        "potted": sorted(pot_frames.keys()),
        "cueRails": sum(1 for e in events if e["kind"] == "rail" and e["ball"] == 0),
        "rails": sum(1 for e in events if e["kind"] == "rail"),
        "uncertain": False,
    }
    if label:
        shot["demoLabel"] = label
    shot["english_inference"] = infer_english(shot)
    return shot


def generate_demo_data():
    """Construct the 4-shot synthetic 9-ball showcase dataset and self-verify invariants."""
    H_top = _overhead_homography()
    H_inv = np.linalg.inv(H_top)
    shots = []
    offset = 0

    # --- Shot 1: Break shot (1-ball potted into MR, clean spread of 2, 3, 9) ---
    n1 = 120
    s1_strike, s1_hit, s1_pot1, s1_rest = 18, 28, 72, 108
    # Starting rack positions (well separated after virtual apex placement)
    b1_0 = np.array([1500.0, 635.0])
    cue1_0 = np.array([620.0, 635.0])
    b1_impact = b1_0 - np.array([2.0 * R, 0.0])  # head-on impact
    # 1-ball heads toward MR pocket [1270, 1270]
    p1_hit_to_pot = _polyline_track([b1_0, b1_0, POCKETS["MR"]], [0, s1_hit, s1_pot1], n1)
    # 2, 3, 9 start in a neat separated spread near the foot area, roll gently outward
    b2_0, b2_1 = np.array([1620.0, 440.0]), np.array([1240.0, 320.0])
    b3_0, b3_1 = np.array([1720.0, 740.0]), np.array([2040.0, 940.0])
    b9_0, b9_1 = np.array([1850.0, 560.0]), np.array([2240.0, 300.0])
    cue1_1 = np.array([1050.0, 560.0])
    raw1 = {
        0: _rail_bounce_xy(cue1_0, b1_impact, cue1_1, s1_strike, s1_hit, 86, n1),
        1: p1_hit_to_pot,
        2: _decel_track(b2_0, b2_1, s1_hit + 2, 92, n1),
        3: _decel_track(b3_0, b3_1, s1_hit + 3, 98, n1),
        9: _decel_track(b9_0, b9_1, s1_hit + 4, 102, n1),
    }
    ev1 = [
        {"frame": offset + s1_hit, "kind": "collision", "ball": 0, "other": 1, "xy": ((b1_impact + b1_0) / 2).round(2).tolist()},
        {"frame": offset + s1_pot1, "kind": "pot", "ball": 1, "other": "MR", "xy": POCKETS["MR"].round(2).tolist()},
    ]
    shot1 = _build_shot(
        1, offset, s1_strike, s1_rest, n1, 1, raw1, {1: s1_pot1}, ev1, H_inv,
        is_break=True, speed=7.85, label="开球破阵 · 1 号进中袋",
    )
    shots.append(shot1)
    offset += n1

    # --- Shot 2: Cut 2-ball into ML, 2-rail left-English position onto 3-ball ---
    # Exact continuity from Shot 1 resting state
    cue2_0 = raw1[0][-1].copy()
    b2_start = raw1[2][-1].copy()
    b3_start = raw1[3][-1].copy()
    b9_start = raw1[9][-1].copy()

    n2 = 120
    s2_strike, s2_hit, s2_pot2, s2_r1, s2_r2, s2_rest = 18, 34, 62, 58, 86, 110
    dir_2_to_ml = _unit(POCKETS["ML"] - b2_start)
    cue2_impact = b2_start - 2.0 * R * dir_2_to_ml
    # Leave along the tangent direction (perpendicular to dir_2_to_ml) so ball 0 never penetrates ball 2!
    # At s2_hit, ball 2 starts moving along dir_2_to_ml, so moving ball 0 in a direction >= 90 deg avoids overlap.
    rail2_1 = np.array([1540.0, R])
    rail2_2 = np.array([L - R, 560.0])
    cue2_end = np.array([1480.0, 860.0])
    # Slightly faster 2-ball exit so it separates cleanly from cue ball immediately at s2_hit
    s2_pot2 = 54
    cue2_xy = np.zeros((n2, 2), dtype=float)
    cue2_xy[: s2_strike + 1] = cue2_0
    for k in range(s2_hit - s2_strike + 1):
        cue2_xy[s2_strike + k] = cue2_0 + (k / (s2_hit - s2_strike)) * (cue2_impact - cue2_0)
    for k in range(s2_r1 - s2_hit + 1):
        cue2_xy[s2_hit + k] = cue2_impact + (k / (s2_r1 - s2_hit)) * (rail2_1 - cue2_impact)
    for k in range(s2_r2 - s2_r1 + 1):
        cue2_xy[s2_r1 + k] = rail2_1 + (k / (s2_r2 - s2_r1)) * (rail2_2 - rail2_1)
    for k in range(s2_rest - s2_r2 + 1):
        cue2_xy[s2_r2 + k] = rail2_2 + _ease_out(k / (s2_rest - s2_r2)) * (cue2_end - rail2_2)
    cue2_xy[s2_rest:] = cue2_end

    raw2 = {
        0: cue2_xy,
        2: _polyline_track([b2_start, b2_start, POCKETS["ML"]], [0, s2_hit, s2_pot2], n2),
        3: np.tile(b3_start, (n2, 1)),
        9: np.tile(b9_start, (n2, 1)),
    }
    ev2 = [
        {"frame": offset + s2_hit, "kind": "collision", "ball": 0, "other": 2, "xy": ((cue2_impact + b2_start) / 2).round(2).tolist()},
        {"frame": offset + s2_r1, "kind": "rail", "ball": 0, "other": "L", "xy": rail2_1.round(2).tolist()},
        {"frame": offset + s2_pot2, "kind": "pot", "ball": 2, "other": "ML", "xy": POCKETS["ML"].round(2).tolist()},
        {"frame": offset + s2_r2, "kind": "rail", "ball": 0, "other": "N", "xy": rail2_2.round(2).tolist()},
    ]
    shot2 = _build_shot(
        2, offset, s2_strike, s2_rest, n2, 2, raw2, {2: s2_pot2}, ev2, H_inv,
        speed=3.45, label="薄切左塞 · 两库叫 3 号",
    )
    shots.append(shot2)
    offset += n2

    # --- Shot 3: Cut 3-ball into BR with Right English off R rail (delta > 0, tip_x > 0) ---
    cue3_0 = raw2[0][-1].copy()
    b3_s = raw2[3][-1].copy()
    b9_s = raw2[9][-1].copy()

    n3 = 110
    s3_strike, s3_hit, s3_pot3, s3_r1, s3_rest = 18, 38, 60, 62, 98
    dir_3_to_br = _unit(POCKETS["BR"] - b3_s)
    cue3_impact = b3_s - 2.0 * R * dir_3_to_br
    # Hits R rail (y = W - R) moving toward +x; mirror angle is symmetric across x=rail_x.
    # For R rail (n = [0, -1], t = [1, 0]): positive delta (right English) kicks rebound further toward +x!
    rail3_1 = np.array([2180.0, W - R])
    cue3_end = np.array([2480.0, 910.0])
    cue3_xy = np.zeros((n3, 2), dtype=float)
    cue3_xy[: s3_strike + 1] = cue3_0
    for k in range(s3_hit - s3_strike + 1):
        cue3_xy[s3_strike + k] = cue3_0 + (k / (s3_hit - s3_strike)) * (cue3_impact - cue3_0)
    for k in range(s3_r1 - s3_hit + 1):
        cue3_xy[s3_hit + k] = cue3_impact + (k / (s3_r1 - s3_hit)) * (rail3_1 - cue3_impact)
    for k in range(s3_rest - s3_r1 + 1):
        cue3_xy[s3_r1 + k] = rail3_1 + _ease_out(k / (s3_rest - s3_r1)) * (cue3_end - rail3_1)
    cue3_xy[s3_rest:] = cue3_end

    raw3 = {
        0: cue3_xy,
        3: _polyline_track([b3_s, b3_s, POCKETS["BR"]], [0, s3_hit, s3_pot3], n3),
        9: np.tile(b9_s, (n3, 1)),
    }
    ev3 = [
        {"frame": offset + s3_hit, "kind": "collision", "ball": 0, "other": 3, "xy": ((cue3_impact + b3_s) / 2).round(2).tolist()},
        {"frame": offset + s3_pot3, "kind": "pot", "ball": 3, "other": "BR", "xy": POCKETS["BR"].round(2).tolist()},
        {"frame": offset + s3_r1, "kind": "rail", "ball": 0, "other": "R", "xy": rail3_1.round(2).tolist()},
    ]
    shot3 = _build_shot(
        3, offset, s3_strike, s3_rest, n3, 3, raw3, {3: s3_pot3}, ev3, H_inv,
        speed=2.68, label="薄切右塞 · 吃右库校 9 号",
    )
    shots.append(shot3)
    offset += n3

    # --- Shot 4: Stun-follow finish potting 9-ball into TR ---
    cue4_0 = raw3[0][-1].copy()
    b9_4 = raw3[9][-1].copy()

    n4 = 96
    s4_strike, s4_hit, s4_pot9, s4_rest = 18, 36, 66, 86
    dir_9_to_tl = _unit(POCKETS["TL"] - b9_4)
    cue4_impact = b9_4 - 2.0 * R * dir_9_to_tl
    cue4_end = cue4_impact + 190.0 * _unit(np.array([-0.35, -0.94]))
    cue4_end = np.clip(cue4_end, R + 5.0, np.array([L - R - 5.0, W - R - 5.0]))
    cue4_xy = _rail_bounce_xy(cue4_0, cue4_impact, cue4_end, s4_strike, s4_hit, s4_rest, n4)
    raw4 = {
        0: cue4_xy,
        9: _polyline_track([b9_4, b9_4, POCKETS["TL"]], [0, s4_hit, s4_pot9], n4),
    }
    ev4 = [
        {"frame": offset + s4_hit, "kind": "collision", "ball": 0, "other": 9, "xy": ((cue4_impact + b9_4) / 2).round(2).tolist()},
        {"frame": offset + s4_pot9, "kind": "pot", "ball": 9, "other": "TL", "xy": POCKETS["TL"].round(2).tolist()},
    ]
    shot4 = _build_shot(
        4, offset, s4_strike, s4_rest, n4, 9, raw4, {9: s4_pot9}, ev4, H_inv,
        speed=2.12, label="中高杆定杆 · 9 号清台",
    )
    shots.append(shot4)
    offset += n4

    # Self-verify all physical invariants strictly
    for idx, s in enumerate(shots):
        ok_pen, rep_pen = check_no_penetration(s["tracks"], radius_mm=R, tol_mm=0.1)
        if not ok_pen:
            raise AssertionError(f"Shot {s['id']} penetration detected: {rep_pen}")
        cue_xy = s["tracks"]["0"][0][:2]
        tgt_xy = s["tracks"][str(s["target"])][0][:2]
        others = {k: v[0][:2] for k, v in s["tracks"].items() if k not in ("0", str(s["target"])) and v[0] is not None}
        ok_line, rep_line = check_clear_line(cue_xy, tgt_xy, others, radius_mm=R)
        if not ok_line:
            raise AssertionError(f"Shot {s['id']} blocked corridor: {rep_line}")
        if idx > 0:
            ok_cls, rep_cls = check_shot_closure(shots[idx - 1]["tracks"], s["tracks"], tol_mm=0.01)
            if not ok_cls:
                raise AssertionError(f"Closure jump between shots {idx} and {idx+1}: {rep_cls}")

    return {
        "table": [L, W],
        "radius": R,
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


def main():
    root = Path(__file__).resolve().parents[1]
    out_path = root / "web" / "data" / "demo_analysis.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = generate_demo_data()
    out_path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf8",
    )
    print(f"Wrote {out_path} ({len(data['shots'])} shots, {data['compact']} frames)")
    for s in data["shots"]:
        ai = s["english_inference"]
        print(f"  Shot {s['id']}: target={s['target']} label={ai['stroke_label']} tip=({ai['tip_x']}, {ai['tip_y']}) defl={ai['cushion_deflection_deg']}")


if __name__ == "__main__":
    main()
