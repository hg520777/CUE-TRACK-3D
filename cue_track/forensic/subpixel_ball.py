"""Sub-pixel radial gradient ball center fitting and duplicate-frame detection."""
import cv2 as cv
import numpy as np

_THETA = np.arange(96) * (np.pi / 48.0)
_UNIT_RAYS = np.c_[np.cos(_THETA), np.sin(_THETA)]


def fit_ball_center(frame_bgr, init_xy, radius_px=None, search_spans=(9, 6, 4, 3)):
    """Refine a ball center to sub-pixel accuracy using 96 radial gradient rays.

    Returns ``(center_xy, total_weight)`` where ``center_xy`` is a float ndarray.
    """
    q = np.array(init_xy, dtype=float)
    if radius_px is None:
        radius_px = 13.75 + 0.00785 * (q[1] - 270.0)
    r = float(radius_px)
    r0 = r
    wt = np.zeros(len(_UNIT_RAYS), dtype=float)
    for span in search_spans:
        d = np.arange(-span, span + 0.1, 0.5)
        xy = q + _UNIT_RAYS[:, None, :] * (r + d[None, :, None])
        sampled = cv.remap(frame_bgr, np.float32(xy), None, cv.INTER_LINEAR).astype(float)
        mag = np.linalg.norm(sampled[:, 4:] - sampled[:, :-4], axis=2) * np.exp(
            -0.65 * (d[None, 2:-2] / span) ** 2
        )
        peak_idx = mag.argmax(1)
        wt = np.clip((mag.max(1) - 12.0) / 60.0, 0.0, 1.0) * (1.0 - 0.55 * (_UNIT_RAYS[:, 1] > 0.6))
        if wt.sum() < 12.0:
            break
        A = np.c_[_UNIT_RAYS, np.ones(len(_UNIT_RAYS))] * wt[:, None]
        delta = np.linalg.lstsq(
            np.vstack([A, [0.0, 0.0, 3.0]]),
            np.r_[wt * d[peak_idx + 2], 3.0 * (r0 - r)],
            rcond=None,
        )[0]
        q += delta[:2]
        r += delta[2]
    return q, float(wt.sum())


def fit_upper_arc(frame_bgr, init_xy, radius_px, search_spans=(10, 6, 4)):
    """Fit a ball center using only the upper hemisphere rays.

    Useful when a ball sits tight against the near cushion where the lower rim
    is darkened by shadow or occluded by the rail lip.
    """
    q = np.array(init_xy, dtype=float)
    r = float(radius_px)
    directions = _UNIT_RAYS[_UNIT_RAYS[:, 1] < -0.14]
    for span in search_spans:
        d = np.arange(-span, span + 0.1, 0.5)
        xy = q + directions[:, None, :] * (r + d[None, :, None])
        sampled = cv.remap(frame_bgr, np.float32(xy), None, cv.INTER_LINEAR).astype(float)
        mag = np.linalg.norm(sampled[:, 4:] - sampled[:, :-4], axis=2) * np.exp(
            -0.65 * (d[None, 2:-2] / span) ** 2
        )
        wt = np.clip((mag.max(1) - 15.0) / 80.0, 0.0, 1.0)
        if wt.sum() < 4.0:
            break
        step = np.linalg.lstsq(
            directions * wt[:, None],
            wt * d[mag.argmax(1) + 2],
            rcond=None,
        )[0]
        q += step
    return q


def detect_duplicate_frames(frames_or_diffs, threshold=1.2):
    """Return a boolean mask marking repeated exposures (e.g. 25->30 fps telecine).

    Accepts either a 1D array of inter-frame mean absolute differences (length N-1)
    or a sequence of image frames (length N). In both cases the returned mask has
    length ``len(frames_or_diffs)`` for frames, or ``len(diffs) + 1`` for diffs.
    """
    arr = np.asarray(frames_or_diffs)
    if arr.ndim == 1:
        is_dup = np.zeros(len(arr) + 1, dtype=bool)
        is_dup[1:] = arr < float(threshold)
        return is_dup
    is_dup = np.zeros(len(arr), dtype=bool)
    for i in range(1, len(arr)):
        diff = np.abs(arr[i].astype(np.float32) - arr[i - 1].astype(np.float32)).mean()
        is_dup[i] = diff < float(threshold)
    return is_dup
