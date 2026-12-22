"""Physical and geometric QA gates for billiards tracking output."""
import itertools
import numpy as np

from cue_track.forensic.camera_pnp import BALL_RADIUS_MM, project_points_2d


def check_no_penetration(tracks_by_ball, radius_mm=BALL_RADIUS_MM, tol_mm=0.05):
    """Verify static and swept inter-frame distances between all active balls.

    Returns ``(passed, report_dict)``.
    """
    ball_ids = sorted(tracks_by_ball.keys())
    lengths = {len(tracks_by_ball[b]) for b in ball_ids}
    if len(lengths) != 1:
        raise ValueError("All ball tracks must share the same frame count")
    n_frames = lengths.pop() if lengths else 0
    min_static = float("inf")
    min_swept = float("inf")
    violations = []
    threshold = 2.0 * float(radius_mm) - float(tol_mm)

    for i in range(n_frames):
        pos = {}
        for b in ball_ids:
            row = tracks_by_ball[b][i]
            if row is not None:
                pos[b] = np.asarray(row[:2], dtype=float)
        for u, v in itertools.combinations(sorted(pos), 2):
            r = pos[u] - pos[v]
            dist = float(np.linalg.norm(r))
            if dist < min_static:
                min_static = dist
            swept = dist
            if i > 0 and tracks_by_ball[u][i - 1] is not None and tracks_by_ball[v][i - 1] is not None:
                prev = np.asarray(tracks_by_ball[u][i - 1][:2], dtype=float) - np.asarray(
                    tracks_by_ball[v][i - 1][:2], dtype=float
                )
                delta = r - prev
                denom = float(delta @ delta)
                if denom > 1e-10:
                    s = float(np.clip(-(prev @ delta) / denom, 0.0, 1.0))
                    swept = float(np.linalg.norm(prev + s * delta))
            if swept < min_swept:
                min_swept = swept
            if dist < threshold or swept < threshold:
                violations.append(
                    {"frame": i, "balls": [u, v], "staticMM": round(dist, 4), "sweptMM": round(swept, 4)}
                )

    passed = not violations
    return passed, {
        "passed": passed,
        "minStaticMM": None if not np.isfinite(min_static) else round(min_static, 4),
        "minSweptMM": None if not np.isfinite(min_swept) else round(min_swept, 4),
        "thresholdMM": round(threshold, 4),
        "violations": violations,
    }


def check_clear_line(cue_xy, target_xy, other_balls_xy, radius_mm=BALL_RADIUS_MM, tol_mm=0.05):
    """Verify no blocking ball lies inside the swept shot corridor from cue to target."""
    p0 = np.asarray(cue_xy, dtype=float)
    p1 = np.asarray(target_xy, dtype=float)
    seg = p1 - p0
    seg_sq = float(seg @ seg)
    if seg_sq < 1e-8:
        return True, {"passed": True, "minClearanceMM": None, "blockers": []}
    min_dist = float("inf")
    blockers = []
    threshold = 2.0 * float(radius_mm) - float(tol_mm)
    for key, pt in other_balls_xy.items():
        q = np.asarray(pt, dtype=float)
        t = float(np.clip(((q - p0) @ seg) / seg_sq, 0.0, 1.0))
        d = float(np.linalg.norm(q - (p0 + t * seg)))
        if d < min_dist:
            min_dist = d
        if d < threshold:
            blockers.append({"ball": key, "distanceMM": round(d, 4), "t": round(t, 4)})
    passed = not blockers
    return passed, {
        "passed": passed,
        "minClearanceMM": None if not np.isfinite(min_dist) else round(min_dist, 4),
        "blockers": blockers,
    }


def check_shot_closure(prev_tracks, next_tracks, tol_mm=0.5):
    """Measure the maximum inter-shot rest-to-start discontinuity across shared balls."""
    shared = []
    max_jump = 0.0
    worst = None
    for ball, next_path in next_tracks.items():
        if ball not in prev_tracks:
            continue
        prev_pt = prev_tracks[ball][-1]
        next_pt = next_path[0]
        if prev_pt is None or next_pt is None:
            continue
        jump = float(np.linalg.norm(np.asarray(next_pt[:2], dtype=float) - np.asarray(prev_pt[:2], dtype=float)))
        shared.append((ball, jump))
        if jump > max_jump:
            max_jump = jump
            worst = ball
    passed = max_jump <= float(tol_mm)
    return passed, {
        "passed": passed,
        "maxJumpMM": round(max_jump, 5),
        "worstBall": worst,
        "checkedCount": len(shared),
    }


def compute_reprojection_rmse(world_xy, observed_px, H_world_to_px):
    """Compute pixel reprojection RMSE and max error between world mm and image px."""
    proj = project_points_2d(world_xy, H_world_to_px)
    errs = np.linalg.norm(proj - np.asarray(observed_px, dtype=float), axis=1)
    return {
        "rmsPx": float(np.sqrt(np.mean(errs ** 2))),
        "maxPx": float(errs.max()),
        "count": int(len(errs)),
    }
