"""Sub-frame impact solvers and IRLS acceleration-penalized trajectory smoothing."""
import numpy as np
from scipy.optimize import least_squares

from cue_track.forensic.camera_pnp import BALL_RADIUS_MM, TABLE_SIZE_MM


def fit_rail_impact(
    timestamps,
    positions_mm,
    impact_frame,
    rail_code,
    radius_mm=BALL_RADIUS_MM,
    table_size_mm=TABLE_SIZE_MM,
    window=4,
    time_axis=None,
):
    """Fit a piecewise-linear cushion rebound to recover contact position and sub-frame offset.

    Parameters
    ----------
    rail_code : str
        One of ``'F'`` (x = R), ``'N'`` (x = L - R), ``'L'`` (y = R), ``'R'`` (y = W - R).
    """
    ts = np.asarray(timestamps, dtype=float)
    q = np.asarray(positions_mm, dtype=float)
    size = np.asarray(table_size_mm, dtype=float)
    t_vals = ts if time_axis is None else np.asarray(time_axis, dtype=float)
    ref_mask = ts == impact_frame
    if not np.any(ref_mask):
        raise ValueError(f"impact_frame {impact_frame} not present in timestamps")
    t0 = t_vals[ref_mask][0]

    axis = int(rail_code in ("L", "R"))
    wall = float(radius_mm) if rail_code in ("F", "L") else float(size[axis] - radius_mm)
    u = t_vals - t0
    sel = np.abs(u) <= window
    t = u[sel]
    d = q[sel][:, [axis, 1 - axis]] - np.array([wall, 0.0])

    def residual(x):
        dt = t - x[0]
        return (
            np.c_[
                np.where(dt < 0.0, x[1] * dt, x[2] * dt),
                x[3] + np.where(dt < 0.0, x[4] * dt, x[5] * dt),
            ]
            - d
        ).ravel()

    along_init = float(d[t == 0, 1][0]) if np.any(t == 0) else float(np.median(d[:, 1]))
    init = [0.0, 0.0, 0.0, along_init, 0.0, 0.0]
    sol = least_squares(
        residual,
        init,
        bounds=([-0.75] + [-np.inf] * 5, [0.75] + [np.inf] * 5),
        loss="soft_l1",
        f_scale=4.0,
    )
    xy = np.array([wall, sol.x[3]])[:: 1 if axis == 0 else -1]
    return xy, round(float(sol.x[0]), 5)


def smooth_trajectory_irls(
    raw_xy,
    timestamps,
    cut_frames=(),
    anchor_pins=None,
    skip_frames=(),
    iterations=5,
):
    """Smooth a 2D trajectory using IRLS acceleration penalties.

    Splits the trajectory at ``cut_frames`` so impacts, bounces, and collisions
    keep sharp velocity discontinuities while interior rolling noise is removed.
    """
    raw = np.asarray(raw_xy, dtype=float)
    ts = np.asarray(timestamps)
    anchors = dict(anchor_pins or {})
    skip = set(skip_frames)
    out = raw.copy()
    cuts = sorted({ts[0], ts[-1], *cut_frames})
    for left, right in zip(cuts, cuts[1:]):
        sel = (ts >= left) & (ts <= right)
        x = raw[sel].copy()
        t = ts[sel]
        n = len(t)
        if n < 3:
            continue
        dt = np.maximum(np.diff(t).astype(float), 1.0)
        step = np.linalg.norm(np.diff(x, axis=0), axis=1)
        D = np.diff(np.diff(np.eye(n), axis=0) / dt[:, None], axis=0)
        fixed = np.array([i in anchors for i in t])
        for j in np.where(fixed)[0]:
            x[j] = anchors[t[j]]
        wt = np.array([1e7 if pin else 1e-4 if i in skip else 1.0 for i, pin in zip(t, fixed)])
        w = wt.copy()
        reg = min(1.0 if np.median(step) > 12.0 else 14.0, 0.022 * (n - 2) ** 2)
        for _ in range(iterations):
            A = np.diag(w) + reg * (D.T @ D)
            y = np.linalg.solve(A, w[:, None] * x)
            w = wt * np.minimum(1.0, 4.0 / (np.linalg.norm(x - y, axis=1) + 1e-8))
        out[sel] = y
    for frame_id, pt in anchors.items():
        mask = ts == frame_id
        if np.any(mask):
            out[mask] = pt
    return out


def fit_contact_impact(
    path_xy,
    target_xy,
    normal_prior,
    timestamps,
    hit_frame,
    radius_mm=BALL_RADIUS_MM,
    window=5,
):
    """Estimate sub-frame ball-ball contact center, normal, and frame offset."""
    ts = np.asarray(timestamps, dtype=float)
    q = np.asarray(path_xy, dtype=float)
    target = np.asarray(target_xy, dtype=float)
    prior = np.asarray(normal_prior, dtype=float)
    prior = prior / max(np.linalg.norm(prior), 1e-8)

    u = ts - float(hit_frame)
    keep = (u < 0.0) & (u >= -window)
    if np.count_nonzero(keep) < 2:
        raise ValueError("Need at least 2 pre-impact observations for contact fitting")
    t = u[keep]
    x = q[keep]
    velocity = np.polyfit(t, x, 1)[0]

    def residual(a):
        ang = a[1]
        n = np.array([np.cos(ang), np.sin(ang)])
        return np.r_[
            ((t - a[0])[:, None] * a[2:] + target - 2.0 * radius_mm * n - x).ravel(),
            (prior - n) * 70.0,
        ]

    sol = least_squares(
        residual,
        [-0.35, np.arctan2(prior[1], prior[0]), *velocity],
        bounds=([-1.25, -np.inf, -np.inf, -np.inf], [0.5, np.inf, np.inf, np.inf]),
        loss="soft_l1",
        f_scale=5.0,
    ).x
    normal = np.array([np.cos(sol[1]), np.sin(sol[1])])
    return target - 2.0 * radius_mm * normal, normal, float(sol[0])
