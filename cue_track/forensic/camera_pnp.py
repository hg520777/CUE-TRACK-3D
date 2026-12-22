"""3D cushion-nose PnP calibration for overhead and side-angle billiards cameras.

Standard 2D corner homography introduces parallax error because the visible
cushion nose sits at height H_NOSE_M (36.5 mm) while ball centers lie at height
BALL_RADIUS_MM (28.575 mm). Solving 3D camera pose against the 6 pocket noses
and reprojecting back onto z = BALL_RADIUS_MM removes that vertical offset.
"""
import cv2 as cv
import numpy as np
from scipy.optimize import least_squares

BALL_RADIUS_MM = 28.575
H_NOSE_M = 0.0365
TABLE_SIZE_MM = np.array([2540.0, 1270.0], dtype=float)

# Table coordinates: x from far rail (F=0) to near rail (N=2540);
# y from left rail (L=0) to right rail (R=1270).
POCKETS_MM = {
    a + b: np.array([x, y], dtype=float)
    for a, x in zip("FMN", [0.0, 1270.0, 2540.0])
    for b, y in zip("LR", [0.0, 1270.0])
}
BOARD_6PT_MM = np.array([POCKETS_MM[n] for n in ("FL", "FR", "NR", "NL", "ML", "MR")], dtype=float)


def project_points_2d(pts, H):
    """Apply a 3x3 homography H to 2D point(s) shaped (2,) or (N, 2)."""
    a = np.asarray(pts, dtype=float)
    t = np.c_[a.reshape(-1, 2), np.ones(a.size // 2)] @ np.asarray(H, dtype=float).T
    return (t[:, :2] / t[:, 2:]).reshape(a.shape)


def calibrate_overhead_pnp(
    nose_pts_px,
    h_nose=H_NOSE_M,
    ball_radius_mm=BALL_RADIUS_MM,
    f_init=4300.0,
    cx_init=960.0,
    cy_init=540.0,
    bounds=([750.0, 0.0, 0.0], [12000.0, 4096.0, 4096.0]),
):
    """Calibrate an overhead camera from 6 pocket cushion-nose pixels.

    Order of ``nose_pts_px`` must match ``BOARD_6PT_MM``:
    ``[FL, FR, NR, NL, ML, MR]``.

    Returns ``(H_ball_plane, calib_dict)`` where ``H_ball_plane`` maps image
    pixels ``(u, v)`` to ball-center table coordinates ``(x_mm, y_mm)``.
    """
    pts = np.asarray(nose_pts_px, dtype=float)
    if pts.shape != (6, 2):
        raise ValueError("nose_pts_px must have shape (6, 2) ordered [FL, FR, NR, NL, ML, MR]")

    xyz = np.c_[(BOARD_6PT_MM - TABLE_SIZE_MM / 2.0) / 1000.0, np.full(6, float(h_nose))]

    def pose(x):
        f, cx, cy = x
        K = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]])
        _, rvec, tvec = cv.solvePnP(xyz, pts, K, None, flags=cv.SOLVEPNP_ITERATIVE)
        return K, rvec, tvec

    def project_plane(x, z_m):
        K, rvec, tvec = pose(x)
        plane_xyz = np.c_[xyz[:, :2], np.full(6, z_m)]
        return cv.projectPoints(plane_xyz, rvec, tvec, K, None)[0].reshape(-1, 2)

    sol = least_squares(
        lambda x: (project_plane(x, h_nose) - pts).ravel(),
        [float(f_init), float(cx_init), float(cy_init)],
        x_scale="jac",
        diff_step=1e-5,
        bounds=bounds,
    ).x
    K, rvec, tvec = pose(sol)
    ball_plane_px = project_plane(sol, ball_radius_mm / 1000.0)
    H_ball, _ = cv.findHomography(ball_plane_px, BOARD_6PT_MM)
    err = np.linalg.norm(project_plane(sol, h_nose) - pts, axis=1)
    calib = {
        "K": K.tolist(),
        "rvec": rvec.tolist(),
        "tvec": tvec.tolist(),
        "nosePointsPx": pts.tolist(),
        "heightM": float(h_nose),
        "ballPlaneM": float(ball_radius_mm / 1000.0),
        "errorsPx": err.tolist(),
        "maxPx": float(err.max()),
        "rmsPx": float(np.sqrt(np.mean(err ** 2))),
        "centerPlanePx": ball_plane_px.tolist(),
    }
    return H_ball, calib


def calibrate_side_pnp(
    world_xy_mm,
    heights_m,
    image_px,
    sigmas_px=None,
    f_init=3000.0,
    cx=960.0,
    cy=540.0,
    focal_prior_weight=1900.0,
    focal_bounds=(800.0, 14000.0),
    ball_radius_mm=BALL_RADIUS_MM,
):
    """Calibrate a side-angle camera using mixed pocket noses and ball centers.

    Parameters
    ----------
    world_xy_mm : array-like of shape (N, 2)
        Table-plane coordinates in millimetres.
    heights_m : array-like of shape (N,)
        Vertical heights in metres (e.g. ``H_NOSE_M`` for pocket noses,
        ``BALL_RADIUS_MM / 1000`` for resting ball centers).
    image_px : array-like of shape (N, 2)
        Observed image pixels corresponding to each 3D anchor.
    sigmas_px : array-like of shape (N,), optional
        Per-anchor pixel standard deviation for weighted nonlinear least squares.
    """
    world_xy = np.asarray(world_xy_mm, dtype=float)
    z_m = np.asarray(heights_m, dtype=float)
    px = np.asarray(image_px, dtype=float)
    n = len(world_xy)
    if n < 4 or world_xy.shape != (n, 2) or px.shape != (n, 2) or z_m.shape != (n,):
        raise ValueError("Expected at least 4 matching (world_xy_mm, heights_m, image_px) anchors")
    sigma = np.ones(n, dtype=float) if sigmas_px is None else np.asarray(sigmas_px, dtype=float)
    xyz = np.c_[(world_xy - TABLE_SIZE_MM / 2.0) / 1000.0, z_m]

    def build_K(f):
        return np.array([[f, 0.0, float(cx)], [0.0, f, float(cy)], [0.0, 0.0, 1.0]])

    ok, rvec0, tvec0 = cv.solvePnP(xyz, px, build_K(f_init), None, flags=cv.SOLVEPNP_SQPNP)
    if not ok:
        raise RuntimeError("SOLVEPNP_SQPNP failed to find an initial side-camera pose")

    def project(x, pts_xyz):
        return cv.projectPoints(pts_xyz, x[:3], x[3:6], build_K(x[6]), None)[0].reshape(-1, 2)

    def residual(x):
        reproj = ((project(x, xyz) - px) / sigma[:, None]).ravel()
        prior = (x[6] - f_init) / max(float(focal_prior_weight), 1e-6)
        return np.r_[reproj, prior]

    x0 = np.r_[rvec0.ravel(), tvec0.ravel(), float(f_init)]
    sol = least_squares(
        residual,
        x0,
        x_scale="jac",
        bounds=([-np.inf] * 6 + [float(focal_bounds[0])], [np.inf] * 6 + [float(focal_bounds[1])]),
    ).x
    board_xyz = np.c_[(BOARD_6PT_MM - TABLE_SIZE_MM / 2.0) / 1000.0, np.full(6, ball_radius_mm / 1000.0)]
    center_plane_px = project(sol, board_xyz)
    H_side, _ = cv.findHomography(center_plane_px, BOARD_6PT_MM)
    errs = project(sol, xyz) - px
    err_norm = np.linalg.norm(errs, axis=1)
    calib = {
        "K": build_K(sol[6]).tolist(),
        "rvec": sol[:3].tolist(),
        "tvec": sol[3:6].tolist(),
        "errorsPx": errs.tolist(),
        "maxPx": float(err_norm.max()),
        "rmsPx": float(np.sqrt(np.mean(err_norm ** 2))),
        "centerPlanePx": center_plane_px.tolist(),
    }
    return H_side, calib
