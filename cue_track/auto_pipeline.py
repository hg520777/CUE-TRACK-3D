"""30 Hz clip editing and overhead tracking for 9-ball, Chinese 8-ball, and Snooker.

End frames are exclusive. Supports green, blue, and gray tournament cloths,
adaptive white-ball thresholding for dim/warm rooms, silent/BGM visual-only
shot splitting, and graceful per-shot fallbacks.
"""
import json
import math
import os
import subprocess
import uuid
from pathlib import Path

import cv2 as cv
import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter
from scipy.optimize import linear_sum_assignment
from scipy.signal import find_peaks

try:
    from cue_track.game_modes import (
        SNOOKER_RED_CLASS,
        SNOOKER_RED_IDS,
        board_corners_mm,
        get_mode,
        is_snooker_red,
        pockets_mm,
    )
    from cue_track.infer_english import infer as infer_english
except ImportError:
    from game_modes import (
        SNOOKER_RED_CLASS,
        SNOOKER_RED_IDS,
        board_corners_mm,
        get_mode,
        is_snooker_red,
        pockets_mm,
    )
    from infer_english import infer as infer_english

cv.setNumThreads(2)
BOARD = board_corners_mm("9ball")
POCKETS = pockets_mm("9ball")
norm = np.linalg.norm


def read(p, default=None):
    return json.loads(p.read_text("utf8")) if p.exists() else default


def write(p, data):
    tmp = p.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf8",
    )
    tmp.replace(p)


def jpg(path, frame):
    cv.imencode(".jpg", frame, [cv.IMWRITE_JPEG_QUALITY, 94])[1].tofile(str(path))


def encode(folder, args, name, duration, report):
    tmp = folder / ("new_" + name)
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-progress", "pipe:1", *args,
        "-c:v", "libx264", "-threads", "6", "-preset", "veryfast", "-crf", "17",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
        "-movflags", "+faststart", str(tmp),
    ]
    with (folder / "encode.log").open("wb") as log, subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=log
    ) as p:
        for line in p.stdout:
            if line.startswith(b"out_time_us=") and line[12:].strip().isdigit():
                report(min(1, int(line[12:]) / 1e6 / max(duration, 1e-3)))
        if p.wait():
            raise RuntimeError(
                "视频处理失败，请检查源文件和剩余空间。"
                + (folder / "encode.log").read_text("utf8", errors="replace")[-300:]
            )
    return tmp


def validate_corners(points, s):
    a = np.asarray(points, np.float32)
    if (
        a.shape != (4, 2)
        or not np.all((a >= 0) & (a <= [s["width"], s["height"]]))
        or not cv.isContourConvex(a)
        or cv.contourArea(a, oriented=True) < s["width"] * s["height"] * 0.015
        or not (a[0, 0] < a[1, 0] and a[3, 0] < a[2, 0] and a[0, 1] < a[3, 1] and a[1, 1] < a[2, 1])
    ):
        raise ValueError("请按远左、远右、近右、近左顺序标定球台四角")
    return a.astype(float).round(2).tolist()


def cloth_mask(hsv, color="green"):
    if color == "blue":
        return cv.inRange(hsv, (84, 60, 40), (128, 255, 255))
    if color == "gray":
        return cv.inRange(hsv, (0, 0, 55), (180, 45, 215))
    return cv.inRange(hsv, (30, 45, 38), (98, 255, 255))


def _table_for_color(f, color):
    h, w = f.shape[:2]
    hsv = cv.cvtColor(f, cv.COLOR_BGR2HSV)
    mask_cloth = cloth_mask(hsv, color)
    if color == "gray":
        mask_cloth = cv.morphologyEx(
            mask_cloth, cv.MORPH_OPEN, cv.getStructuringElement(cv.MORPH_RECT, (7, 7))
        )
    shapes = cv.findContours(mask_cloth, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]
    if not shapes:
        return None
    shape = max(shapes, key=cv.contourArea)
    area = cv.contourArea(shape)
    x, y, b, d = cv.boundingRect(shape)
    # Relaxed geometry limits to accept vertical crops and near-edge framing.
    if d < h * 0.25 or b > w * 0.99 or b < 0.14 * w or area < 0.05 * w * h:
        return None
    mask = np.zeros((h, w), np.uint8)
    cv.drawContours(mask, [shape], 0, 1, -1)
    rows = np.arange(y + int(d * 0.09), y + int(d * 0.90))
    if len(rows) < 10:
        return None
    sides = []
    for u in (mask[rows].argmax(1), w - 1 - mask[rows, ::-1].argmax(1)):
        vx, vy, x0, y0 = cv.fitLine(
            np.float32([u, rows]).T, cv.DIST_HUBER, 0, 0.01, 0.01
        ).ravel()
        if abs(vy) < 0.65 or np.mean(abs(u - x0 - (rows - y0) * vx / vy) < 0.018 * w) < 0.55:
            return None
        sides.append(lambda v, x0=x0, r=vx / vy, y0=y0: x0 + (v - y0) * r)
    left, right = sides
    # Exclude cushion tops. Refine the nose at the dark seam parallel to each long rail.
    top, bottom = y + 0.028 * d, y + d - 0.034 * d
    ch = 0 if color == "blue" else 1
    profile = np.median(f[:, x + b // 3 : x + 2 * b // 3, ch], axis=1)
    band = profile[y + int(d * 0.88) : int(bottom)]
    if len(band) and band.max() - profile[int(bottom)] > 45:
        seam = y + int(d * 0.88) + int(band.argmax())
        if seam > y + 0.91 * d:
            bottom = seam
    far, near = right(top) - left(top), right(bottom) - left(bottom)
    if far < 0.10 * w or not 0.55 < near / max(far, 1e-3) < 2.9 or not 0.35 < near / d < 2.6:
        return None
    edges = []
    for fn, sign in [(left, 1), (right, -1)]:
        positions = []
        for v in rows:
            span = right(v) - left(v)
            step = np.arange(max(2, int(span * 0.024)), max(4, int(span * 0.065)))
            us = np.int32(np.round(fn(v) + sign * step)).clip(0, w - 1)
            vals = f[v, us, ch]
            if int(np.median(vals)) - int(vals.min()) > 14:
                positions.append([us[vals.argmin()], v])
        if len(positions) > 0.33 * len(rows):
            vx, vy, x0, y0 = cv.fitLine(
                np.float32(positions), cv.DIST_HUBER, 0, 0.01, 0.01
            ).ravel()
            if abs(vy) > 0.65:
                edges.append([x0 + (v - y0) * vx / vy for v in [top, bottom]])
                continue
        edges.append([fn(v) + sign * 0.044 * span for v, span in [(top, far), (bottom, near)]])
    (a, b_pt), (c, d_pt) = edges
    pts = np.float32([[a, top], [c, top], [d_pt, bottom], [b_pt, bottom]])
    pts[:, 0] = np.clip(pts[:, 0], 0, w - 1)
    pts[:, 1] = np.clip(pts[:, 1], 0, h - 1)
    return pts, float(area)


def table_with_color(f, preferred="auto"):
    pref = (preferred or "auto").strip().lower()
    if pref in ("green", "blue", "gray"):
        res = _table_for_color(f, pref)
        if res is not None:
            return res[0], pref
        fallback_order = [c for c in ("green", "blue", "gray") if c != pref]
    else:
        fallback_order = ["green", "blue", "gray"]

    # Prefer green/blue first when auto-detecting so gray walls/floors never hijack detection.
    best = None
    best_area = -1.0
    best_color = pref if pref in ("green", "blue", "gray") else "green"
    for color in fallback_order:
        if pref == "auto" and color == "gray" and best is not None:
            break
        res = _table_for_color(f, color)
        if res is not None and res[1] > best_area:
            best, best_area = res[0], res[1]
            best_color = color
    return best, best_color


def table(f):
    return table_with_color(f)[0]


def sound(path):
    try:
        raw = subprocess.check_output(
            [
                "ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
                "-af", "highpass=f=1600", "-ar", "9000", "-f", "s16le", "pipe:1",
            ]
        )
    except subprocess.SubprocessError:
        return np.zeros(1, dtype=np.float32)
    if len(raw) < 600:
        return np.zeros(1, dtype=np.float32)
    samples = np.frombuffer(raw, "<i2")
    power = np.max(abs(samples[: len(samples) // 300 * 300].reshape(-1, 300).astype("f")), axis=1)
    if not len(power):
        return np.zeros(1, dtype=np.float32)
    return power / (median_filter(power, 35) + 30)


def project(H, points):
    return cv.perspectiveTransform(np.float32(points).reshape(-1, 1, 2), H).reshape(-1, 2)


def _classify_8ball_base(hue, sat, val, bgr):
    """Map a non-white, non-black pixel cluster to pool base color 1..7."""
    # Yellow (1), Blue (2), Red (3), Purple/Pink (4), Orange (5), Green (6), Brown (7)
    if 21 <= hue < 38:
        return 1
    if 154 < hue <= 170 and bgr[0] > 85 and bgr[2] > 155:
        return 4
    if bgr[0] > 95 and bgr[2] > 0.66 * bgr[0] and bgr[1] < bgr[0] and sat < 145:
        return 4
    if 38 <= hue < 84:
        return 6
    if 84 <= hue < 130:
        return 2
    if 130 <= hue < 168 or (sat < 96 and val > 100):
        return 4
    if 7 <= hue < 21:
        return 5 if val > 160 else 7
    return 3 if val > 105 else 7


def _classify_snooker(hue, sat, val, bgr, white_frac):
    """Classify a detected snooker ball into 0, 100 (red class), or 202..207."""
    if white_frac > 0.58 and sat < 72 and val > 150:
        return 0
    if val < 52 and white_frac < 0.25:
        return 207  # black
    # Yellow (202), Green (203), Blue (205)
    if 22 <= hue < 42 and sat >= 75:
        return 202
    if 42 <= hue < 88:
        return 203
    if 88 <= hue < 138:
        return 205
    # Pink (206) vs Red (100) vs Brown (204)
    if (152 <= hue <= 176 or hue <= 10) and (
        (sat < 148 and val > 142) or (bgr[0] > 88 and bgr[2] > 165 and bgr[1] > 75)
    ):
        return 206
    if 138 <= hue < 166 and val > 110:
        return 206
    if 8 <= hue < 22 and val < 172 and (sat < 185 or bgr[1] > 38):
        return 204
    return SNOOKER_RED_CLASS


class Detector:
    def __init__(self, corners, cloth_color="green", game_mode="9ball"):
        mode = get_mode(game_mode)
        self.game_mode = mode["id"]
        self.cloth_color = cloth_color if cloth_color in ("green", "blue", "gray") else "green"
        self.table_w, self.table_h = mode["table_mm"]
        self.radius_mm = float(mode["radius_mm"])
        self.diameter_mm = 2.0 * self.radius_mm
        self.board = board_corners_mm(mode)
        self.pockets = pockets_mm(mode)
        self.c = np.float32(corners)
        top_len = float(np.linalg.norm(self.c[1] - self.c[0]))
        bot_len = float(np.linalg.norm(self.c[2] - self.c[3]))
        left_len = float(np.linalg.norm(self.c[3] - self.c[0]))
        right_len = float(np.linalg.norm(self.c[2] - self.c[1]))
        # Auto-detect horizontal wide overhead framing (long rail across screen) vs vertical TV framing.
        self.landscape = (top_len + bot_len) > 1.35 * (left_len + right_len)
        if self.landscape:
            self.board = np.float32(
                [[0.0, self.table_h], [self.table_w, self.table_h], [self.table_w, 0.0], [0.0, 0.0]]
            )
            span_mm = self.table_w
        else:
            self.board = board_corners_mm(mode)
            span_mm = self.table_h
        self.H = cv.getPerspectiveTransform(self.c, self.board)
        # Projective scale is free. Normalize to det +1 without changing
        # corner correspondences. The studio world transform is a proper rotation.
        self.H /= np.cbrt(np.linalg.det(self.H))
        self.inv = np.linalg.inv(self.H)
        x, y, w, h = cv.boundingRect(self.c)
        self.rect = x, y, w, h
        self.mask = np.zeros((h, w), np.uint8)
        cv.fillConvexPoly(self.mask, np.int32(self.c - [x, y]), 255)
        cv.polylines(self.mask, [np.int32(self.c - [x, y])], True, 0, max(2, int(0.008 * w)))
        self.area = max(1, cv.countNonZero(self.mask))
        self.d0 = top_len * self.diameter_mm / span_mm
        self.d1 = bot_len * self.diameter_mm / span_mm

    def _cloth_v_median(self, hsv):
        cm = cloth_mask(hsv, self.cloth_color) & self.mask
        vals = hsv[:, :, 2][cm > 0]
        if len(vals) < 16:
            return 120.0
        return float(np.median(vals))

    def detect(self, f):
        x, y, w, h = self.rect
        roi = f[y : y + h, x : x + w]
        if roi.shape[:2] != self.mask.shape:
            roi = cv.copyMakeBorder(
                roi, 0, h - roi.shape[0], 0, w - roi.shape[1], cv.BORDER_REPLICATE
            )
        hsv = cv.cvtColor(roi, cv.COLOR_BGR2HSV)
        cloth_v = self._cloth_v_median(hsv)
        white_v = max(145, min(195, int(cloth_v + 45)))
        white_s = 78

        if self.cloth_color == "blue":
            base_cloth = cv.inRange(hsv, (84, 65, 42), (126, 255, 255))
            mask = cv.bitwise_and(self.mask, cv.bitwise_not(base_cloth))
            if cv.countNonZero(mask) > 0.36 * self.area:
                return None
            dark = cv.inRange(hsv, (84, 55, 0), (128, 255, min(115, int(cloth_v * 0.72))))
            mask |= dark & self.mask
        elif self.cloth_color == "gray":
            # Exclude mid-gray cloth; keep bright white balls, dark balls, and saturated object balls.
            lo_v = max(0, int(cloth_v - 34))
            hi_v = min(230, int(cloth_v + 34))
            base_cloth = cv.inRange(hsv, (0, 0, lo_v), (180, 44, hi_v))
            mask = cv.bitwise_and(self.mask, cv.bitwise_not(base_cloth))
            if cv.countNonZero(mask) > 0.36 * self.area:
                return None
        else:
            base_cloth = cv.inRange(hsv, (34, 52, max(45, int(cloth_v * 0.50))), (90, 255, 255))
            mask = cv.bitwise_and(self.mask, cv.bitwise_not(base_cloth))
            if cv.countNonZero(mask) > 0.36 * self.area:
                return None
            # Include dark green object balls (snooker green / 8-ball 6 & 14) while ignoring cloth gradient.
            dark_cap = max(85, min(122, int(cloth_v * 0.78)))
            dark = cv.inRange(hsv, (34, 48, 0), (96, 255, dark_cap))
            mask |= dark & self.mask

        mask = cv.morphologyEx(
            mask, cv.MORPH_OPEN, cv.getStructuringElement(cv.MORPH_ELLIPSE, (3, 3))
        )
        found = []
        for c in cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
            u, v, b, d = cv.boundingRect(c)
            diameter = self.d0 + (self.d1 - self.d0) * (v + d / 2) / max(1, h)
            if diameter < 3.0:
                continue
            if min(b, d) < 0.45 * diameter or max(b, d) > 1.95 * diameter or min(b, d) < 0.47 * max(b, d):
                continue
            area = cv.contourArea(c)
            if area < 0.25 * diameter ** 2 or area < 0.40 * b * d:
                continue
            m = cv.moments(c)
            if not m["m00"]:
                continue
            cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
            r = max(2, int(diameter * 0.32))
            i, j = round(cx), round(cy - 0.10 * diameter)
            patch = hsv[max(0, j - r) : j + r + 1, max(0, i - r) : i + r + 1].reshape(-1, 3)
            if not len(patch):
                continue
            if self.cloth_color == "blue":
                non_cloth = patch[~((patch[:, 0] >= 84) & (patch[:, 0] <= 122) & (patch[:, 1] > 75))]
                if len(non_cloth) >= 3:
                    patch = non_cloth
            elif self.cloth_color == "green":
                non_cloth = patch[
                    ~(
                        (patch[:, 0] >= 36)
                        & (patch[:, 0] <= 88)
                        & (patch[:, 1] > 55)
                        & (patch[:, 2] >= int(cloth_v * 0.65))
                    )
                ]
                if len(non_cloth) >= 3:
                    patch = non_cloth
            hue, sat, val = np.median(patch, axis=0)
            white = float(np.mean((patch[:, 1] < white_s) & (patch[:, 2] >= white_v)))
            stripe_white = float(np.mean((patch[:, 1] < 68) & (patch[:, 2] >= max(155, white_v))))
            colored = patch[(patch[:, 1] > 80) & (patch[:, 2] > 60)]
            if len(colored) > len(patch) * 0.2 and not (sat < 100 and hue >= 130):
                hue = float(np.median(np.where(colored[:, 0] > 170, 0, colored[:, 0])))
            bgr = np.mean(roi[max(0, j - r) : j + r + 1, max(0, i - r) : i + r + 1], axis=(0, 1))

            if self.game_mode == "snooker":
                n = _classify_snooker(hue, sat, val, bgr, white)
            elif self.game_mode == "8ball":
                if white > 0.62 and sat < 72 and val > max(150, white_v - 15):
                    n = 0
                elif val < 52 and stripe_white < 0.25:
                    n = 8
                else:
                    base = _classify_8ball_base(hue, sat, val, bgr)
                    # Striped balls (9..15) show noticeably more matte white than solid highlights.
                    n = base + 8 if stripe_white >= 0.22 else base
            else:
                yellow = float(np.mean((patch[:, 0] > 12) & (patch[:, 0] < 35) & (patch[:, 1] > 95)))
                if white > 0.32 and yellow > 0.06 and val > max(155, white_v - 10):
                    n = 9
                elif white > 0.64 and sat < 72 and val > max(155, white_v - 5):
                    n = 0
                elif val < 46:
                    n = 8
                elif 24 <= hue < 38:
                    n = 9 if white > 0.24 else 1
                elif 154 < hue <= 170 and bgr[0] > 90 and bgr[2] > 165:
                    n = 4
                elif bgr[0] > 100 and bgr[2] > 0.66 * bgr[0] and bgr[1] < bgr[0] and sat < 145:
                    n = 4
                elif 38 <= hue < 82:
                    n = 6
                elif 82 <= hue < 130:
                    n = 2
                elif 130 <= hue < 168 or (sat < 96 and val > 100):
                    n = 4
                elif 3 <= hue < 24:
                    n = 5 if val > 172 else 7
                else:
                    n = 3 if val > 115 else 7

            found.append((n, x + cx, y + cy - 0.05 * diameter))

        # Segment white independently of its shadow or an intersecting cue stick.
        whites = cv.inRange(hsv, (0, 0, white_v), (180, white_s, 255)) & self.mask
        whites = cv.morphologyEx(whites, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
        spots = []
        for c in cv.findContours(whites, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
            u, v, b, d = cv.boundingRect(c)
            size = self.d0 + (self.d1 - self.d0) * v / max(1, h)
            if 0.52 * size < min(b, d) and max(b, d) < 1.45 * size and cv.contourArea(c) > 0.30 * size ** 2:
                m = cv.moments(c)
                if m["m00"]:
                    spots.append((0, x + m["m10"] / m["m00"], y + m["m01"] / m["m00"]))
        if spots and self.game_mode in ("9ball", "8ball"):
            stripe_ids = (9,) if self.game_mode == "9ball" else tuple(range(9, 16))
            spots = [
                q
                for q in spots
                if not any(b[0] in stripe_ids and math.dist(q[1:], b[1:]) < self.d1 * 0.58 for b in found)
            ]
        if spots:
            found = [
                b for b in found if b[0] and min(math.dist(b[1:], q[1:]) for q in spots) > self.d1 * 0.75
            ] + spots
        if not found:
            return []
        positions = project(self.H, [p[1:] for p in found])
        return [
            (p[0], xy)
            for p, xy in zip(found, positions)
            if np.all(xy >= 0) and np.all(xy <= [self.table_w, self.table_h])
        ]


def prescan(path, s, progress):
    cap = cv.VideoCapture(str(path))
    count = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
    if count < 6:
        raise ValueError("截取视频无有效画面")
    game_mode = get_mode(s.get("game_mode", "9ball"))["id"]
    preferred_cloth = s.get("cloth_color", "auto")
    s.update(width=int(cap.get(3)), height=int(cap.get(4)), duration_sec=count / 30)
    peaks = sound(path)
    has_audio_peaks = bool(len(peaks) > 10 and float(np.max(peaks)) >= 2.5)
    detector = None
    first = None
    cloth_color = preferred_cloth if preferred_cloth in ("green", "blue", "gray") else "green"
    # Sample for a clean full table, allowing a cutaway before the first shot.
    sample_step = 30 if count > 90 else max(1, count // 6)
    for i in range(0, count, sample_step):
        if i:
            cap.set(1, i)
        ok, f = cap.read()
        if not ok:
            break
        if first is None:
            first = f
        corners, detected_color = table_with_color(f, preferred_cloth)
        if corners is not None:
            cloth_color = detected_color
            detector = Detector(corners, cloth_color, game_mode)
            first = f
            break
    if detector is None:
        w, h = s["width"], s["height"]
        corners = np.float32([[0.32, 0.2], [0.68, 0.2], [0.79, 0.89], [0.21, 0.89]]) * [w, h]
        detector = Detector(corners, cloth_color, game_mode)
        s["warning"] = "未找到完整俯视球台，请手动校准四角并检查分段"
    s["clothColor"] = cloth_color
    s["game_mode"] = game_mode
    s["corners"] = validate_corners(corners, s)
    jpg(path.parent / "calib_frame.jpg", first)
    cap.set(1, 0)
    step = 5
    prev = []
    samples = []
    max_move = 1250.0 * (detector.radius_mm / 28.575)
    for i in range(count):
        if not cap.grab():
            break
        if i % step:
            continue
        if i % 150 == 0:
            progress(34 + 60 * i / max(1, count), "检测出杆与停球")
        balls = detector.detect(cap.retrieve()[1])
        move = cue = 0
        if balls and prev:
            for n, p in balls:
                distance = min((math.dist(p, q) for k, q in prev), default=0)
                if 24 < distance < max_move:
                    move += 1
                    if n == 0:
                        cue = max(cue, distance)
        samples.append((move, cue, balls is not None))
        prev = balls
    motion, white, over = np.array(samples).T
    audio = find_peaks(peaks, height=3.5, distance=20)[0] if has_audio_peaks else np.array([], dtype=int)
    bursts = np.where((white > (32 if has_audio_peaks else 26)) | (motion >= 2))[0]
    result = []
    for j in bursts:
        if result and j * step <= result[-1][1] + 30:
            continue
        nearby = [int(a) for a in audio if abs(a - j * step) <= 6]
        if has_audio_peaks:
            if np.count_nonzero(white[j : j + 7] > 35) < 2 and np.count_nonzero(motion[j : j + 6] >= 3) < 3:
                continue
            if not nearby and white[j] < 65 and motion[j] < 3:
                continue
            if np.count_nonzero(motion[j : j + 10]) < 4:
                continue
        else:
            # Silent / heavy-BGM fallback: rely on sustained visual motion alone.
            if np.count_nonzero(white[j : j + 6] > 26) < 2 and np.count_nonzero(motion[j : j + 6] >= 2) < 2:
                continue
        strike = max(nearby, key=lambda a: peaks[a]) if nearby else int(max(0, j * step - step // 2))
        last = j
        for k in range(j + 1, min(len(motion), j + 120)):
            if k - last > 6:
                break
            if motion[k]:
                last = k
        result.append([strike, min(count - 1, int(last * step + 6))])
    # Strong separated transients in side-view gaps can still be reviewed in the editor.
    for a in sorted(audio, key=lambda a: -peaks[a]):
        if (
            peaks[a] > 10
            and not over[min(len(over) - 1, a // step)]
            and all(a < lo - 150 or a > hi + 150 for lo, hi in result)
        ):
            result.append([int(a), min(count - 1, int(a) + 120)])
    if not result:
        a = int(np.argmax(peaks[:count])) if has_audio_peaks else min(count // 2, 150)
        result = [[a, min(count - 1, a + 150)]]
        s["warning"] = "未确认连续球路，请核对候选时间并手动补杆"
    segments = []
    for j, (a, z) in enumerate(sorted(result), 1):
        lo, hi = max(0, a - 150), min(z + 30, count)
        if segments:
            lo = max(lo, round(segments[-1]["end_sec"] * 30))
        if hi - lo < 6:
            continue
        cap.set(1, max(0, a - 5))
        ok, f = cap.read()
        thumb = f"thumb_{j}.jpg"
        if ok:
            jpg(path.parent / thumb, cv.resize(f, (240, 135), interpolation=cv.INTER_AREA))
        segments.append(
            dict(
                id=j,
                label=f"第 {j} 杆",
                start_sec=lo / 30,
                end_sec=hi / 30,
                strike_sec=a / 30,
                rest_sec=z / 30,
                enabled=True,
                thumb=f'/sessions/{s["id"]}/{thumb}',
                camera="overhead" if over[min(len(over) - 1, a // step)] else "side",
            )
        )
    cap.release()
    write(path.parent / "segments.json", segments)


def prepare(folder, s, progress):
    progress(1, "截取比赛片段")
    args = ["-ss", str(s["clip_start_sec"]), "-i", s["source_path"]]
    if not s["audio"]:
        args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    args += [
        "-map", "0:v:0",
        "-map", "0:a:0" if s["audio"] else "1:a:0",
        "-t", str(s["duration_sec"]),
        "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-af", "aresample=48000:async=1:first_pts=0,apad",
    ]
    path = folder / "clip.mp4"
    encode(folder, args, path.name, s["duration_sec"], lambda q: progress(1 + 30 * q, "截取比赛片段")).replace(path)
    progress(32, "定位球台与音频峰值")
    prescan(path, s, progress)


def plan(folder, s):
    """Map each retained output frame to its original clip frame, even across interior cuts."""
    result = []
    end = 0
    for seg in read(folder / "segments.json", []):
        if not seg["enabled"]:
            continue
        lo, hi = max(end, round(seg["start_sec"] * 30)), round(seg["end_sec"] * 30)
        ids = np.arange(lo, hi)
        for cut in s.get("cuts", []):
            ids = ids[(ids < round(cut["start_sec"] * 30)) | (ids >= round(cut["end_sec"] * 30))]
        if len(ids) >= 3:
            result.append((seg, ids))
            end = hi
    return result


def compact(folder, plans, progress):
    ids = np.concatenate([i for _, i in plans])
    runs = np.split(ids, np.where(np.diff(ids) > 1)[0] + 1)
    expr = "+".join(f"between(n,{r[0]},{r[-1]})" for r in runs)
    # Audio blocks are exactly 1/30 s. Apply the same edit decisions to both streams.
    filters = folder / "edit.ffgraph"
    filters.write_text(
        f"[0:v]select='{expr}',setpts=N/(30*TB)[v];[0:a]asetnsamples=n=1600,aselect='{expr}',asetpts=N/SR/TB[a]",
        encoding="ascii",
    )
    graph = filters.read_text("ascii")
    option = ["-filter_complex", graph]
    if len(graph) > 28000:
        version = subprocess.check_output(["ffmpeg", "-version"]).split()[2].split(b".")[0]
        option = [
            "-/filter_complex" if version.isdigit() and int(version) >= 7 else "-filter_complex_script",
            str(filters),
        ]
    return encode(
        folder,
        ["-i", str(folder / "clip.mp4"), *option, "-map", "[v]", "-map", "[a]"],
        "shots_compact.mp4",
        len(ids) / 30,
        lambda q: progress(1 + 29 * q, "合成精简视频"),
    )


def _triangle_offsets(col_step, row_step):
    """5-row equilateral triangle offsets centered on row 0 (apex at col 0)."""
    pts = []
    for col in range(5):
        for k in range(col + 1):
            pts.append((col * col_step, (k - col * 0.5) * 2.0 * row_step))
    return np.array(pts, dtype=float)


def pack(f, d):
    """Fit opening break racks for 9-ball diamond, 8-ball triangle, and snooker red triangle."""
    h = cv.cvtColor(f, cv.COLOR_BGR2HSV)
    mask = cv.bitwise_not(cloth_mask(h, getattr(d, "cloth_color", "green")))
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    mode = getattr(d, "game_mode", "9ball")
    tw, th = getattr(d, "table_w", 2540.0), getattr(d, "table_h", 1270.0)
    r_mm = getattr(d, "radius_mm", 28.575)

    for c in cv.findContours(mask, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)[0]:
        u, v, b, l = cv.boundingRect(c)
        if b < 2 * d.d0 or b > 5.5 * d.d1:
            continue
        mid = project(d.H, [[u + b / 2, v + l * 0.45]])[0]
        if min(norm(mid - [x, th * 0.5]) for x in [tw * 0.25, tw * 0.75]) > 140 * (r_mm / 28.575):
            continue
        span_board = float(norm(np.diff(project(d.H, [[u, v], [u, v + l]]), axis=0)))
        if not 145 * (r_mm / 28.575) < span_board < 420 * (r_mm / 28.575):
            continue
        direction = 1 if mid[0] > tw * 0.5 else -1

        if mode == "snooker":
            offsets = _triangle_offsets(45.47, 26.25)
            centroid_x = float(np.mean(offsets[:, 0]))
            pts = np.array([mid + [direction * (dx - centroid_x), dy] for dx, dy in offsets])
            return {int(rid): pts[i] for i, rid in enumerate(SNOOKER_RED_IDS)}

        if mode == "8ball":
            offsets = _triangle_offsets(49.5, 28.575)
            centroid_x = float(np.mean(offsets[:, 0]))
            pts = np.array([mid + [direction * (dx - centroid_x), dy] for dx, dy in offsets])
            # Index 4 is row 2 (3rd row) center ball -> fixed 8-ball.
            out = {8: pts[4]}
            rest_ids = [1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15]
            rest_pts = [pts[i] for i in range(15) if i != 4]
            samples = []
            for x_px, y_px in project(d.inv, rest_pts).round().astype(int):
                y0, y1 = max(0, y_px - 4), min(f.shape[0], y_px + 5)
                x0, x1 = max(0, x_px - 4), min(f.shape[1], x_px + 5)
                if y1 > y0 and x1 > x0:
                    samples.append(np.median(f[y0:y1, x0:x1], axis=(0, 1)))
                else:
                    samples.append(np.zeros(3))
            palette = np.float32([
                [35, 240, 240], [165, 95, 10], [20, 15, 186], [176, 107, 174],
                [20, 143, 231], [56, 79, 8], [27, 65, 112],
                [160, 230, 249], [205, 175, 135], [140, 140, 225], [215, 180, 215],
                [140, 195, 242], [150, 170, 135], [140, 160, 195],
            ])
            costs = norm(np.array(samples)[:, None] - palette, axis=2)
            for i, j in zip(*linear_sum_assignment(costs)):
                out[int(rest_ids[j])] = rest_pts[i]
            return out

        # Default 9-ball diamond rack
        pts = np.array(
            [mid + [direction * i * 49.5, j * 28.575] for i in range(-2, 3) for j in range(abs(i) - 2, 3 - abs(i), 2)]
        )
        samples = []
        for x_px, y_px in project(d.inv, pts).round().astype(int):
            samples.append(np.median(f[y_px - 4 : y_px + 5, x_px - 4 : x_px + 5], axis=(0, 1)))
        palette = np.float32([
            [35, 240, 240], [165, 95, 10], [20, 15, 186], [176, 107, 174],
            [20, 143, 231], [56, 79, 8], [27, 65, 112], [10, 10, 10], [160, 230, 249],
        ])
        costs = norm(np.array(samples)[:, None] - palette, axis=2)
        costs[0, 0] = costs[4, 8] = -1000
        return {int(j + 1): pts[i] for i, j in zip(*linear_sum_assignment(costs))}
    return {}


def seeds(frames, j, rack, game_mode="9ball"):
    # Vote across pre-strike frames, grouping by position before choosing a colour.
    mode = get_mode(game_mode)["id"]
    scale = 26.25 / 28.575 if mode == "snooker" else 1.0
    groups = []
    window = frames[max(0, j - 66) : max(1, j - 3)]
    for balls in window:
        for n, p in balls or []:
            if rack and min(math.dist(q, p) for q in rack.values()) < 72 * scale:
                continue
            g = next((g for g in groups if math.dist(g[0][1], p) < 38 * scale), None)
            if g is None:
                g = []
                groups.append(g)
            g.append((n, p))

    initial = dict(rack)
    min_votes = max(1, len(window) * 0.15)

    if mode == "snooker":
        used_reds = {k for k in initial if is_snooker_red(k)}
        next_red_pool = [rid for rid in SNOOKER_RED_IDS if rid not in used_reds]
        for group in sorted(groups, key=len, reverse=True):
            if len(group) < min_votes:
                continue
            counts = {}
            for n, _ in group:
                counts[int(n)] = counts.get(int(n), 0) + 1
            ranked = sorted(counts.items(), key=lambda kv: -kv[1])
            pos_med = np.median([p for _, p in group], axis=0)
            chosen = None
            for cand, _ in ranked:
                if cand == SNOOKER_RED_CLASS:
                    if next_red_pool:
                        chosen = next_red_pool.pop(0)
                        break
                elif cand not in initial:
                    chosen = cand
                    break
            if chosen is not None:
                initial[chosen] = pos_med
        return initial

    if mode == "8ball":
        for group in sorted(groups, key=len, reverse=True):
            if len(group) < min_votes:
                continue
            votes = np.bincount([int(n) for n, _ in group if 0 <= int(n) < 16], minlength=16)
            ranked = [int(k) for k in np.argsort(-votes) if votes[k] > 0]
            chosen = None
            for cand in ranked:
                if cand not in initial:
                    chosen = cand
                    break
                # Try solid/stripe twin before skipping.
                if 1 <= cand <= 7 and (cand + 8) not in initial:
                    chosen = cand + 8
                    break
                if 9 <= cand <= 15 and (cand - 8) not in initial:
                    chosen = cand - 8
                    break
            if chosen is not None:
                initial[chosen] = np.median([p for _, p in group], axis=0)
        return initial

    # Default 9-ball voting
    for group in sorted(groups, key=len, reverse=True):
        if len(group) < min_votes:
            continue
        votes = np.bincount([n for n, _ in group if 0 <= n < 10], minlength=10)
        best = int(votes.argmax())
        if best in initial:
            continue
        initial[best] = np.median([p for _, p in group], axis=0)
    return initial


def link(frames, initial, j, rack, det=None):
    tw = getattr(det, "table_w", 2540.0)
    th = getattr(det, "table_h", 1270.0)
    pockets = getattr(det, "pockets", POCKETS)
    r_mm = getattr(det, "radius_mm", 28.575)
    mode = getattr(det, "game_mode", "9ball")
    scale = r_mm / 28.575

    ids = sorted(initial)
    id_arr = np.array(ids)
    pos = np.array([initial[n] for n in ids], float)
    velocity = np.zeros_like(pos)
    last = np.full(len(ids), max(0, j - 15), int)
    raw = np.full((len(ids), len(frames), 2), np.nan)
    raw[:, : last[0] + 1] = pos[:, None]
    impact = None
    if rack and mode == "9ball" and 9 in initial:
        # Freeze the diamond until the cue reaches its apex. A white patch on
        # the striped nine can otherwise masquerade as the approaching cue.
        impact = (
            next(
                (i for i in range(max(0, j - 12), len(frames)) if sum(n != 0 for n, p in frames[i] or []) >= 3),
                j + 2,
            )
            - 2
        )
        impact = min(len(frames) - 1, max(1, impact))
        raw[1:, : impact + 1] = pos[1:, None]
    elif rack and mode in ("8ball", "snooker"):
        impact = min(len(frames) - 1, max(1, j))

    for k in range(last[0] + 1, len(frames)):
        obs = frames[k]
        if not obs:
            continue
        if rack and mode == "9ball" and 9 in initial and impact is not None and k <= impact + 15:
            obs = [(9 if n == 0 and math.dist(p, initial[9]) < 54 else n, p) for n, p in obs]
        if not obs:
            continue
        labels, points = zip(*obs)
        lbl_arr = np.array(labels)
        pts = np.array(points)
        age = k - last
        pred = pos + velocity * np.minimum(age[:, None], 4)
        disp = norm(pos[:, None] - pts, axis=2)
        cost = np.minimum(norm(pred[:, None] - pts, axis=2), disp * 1.22)
        diff = id_arr[:, None] != lbl_arr
        cue = (id_arr[:, None] == 0) | (lbl_arr == 0)

        if mode == "snooker":
            is_red_row = np.array([is_snooker_red(x) for x in ids])[:, None]
            is_red_col = (lbl_arr == SNOOKER_RED_CLASS)[None, :]
            red_match = is_red_row & is_red_col
            effective_diff = diff & ~red_match
            cost += effective_diff * np.where(cue, 1600, 65)
            cost[effective_diff & (disp > 77 * scale)] = 3000
        elif mode == "8ball":
            twin = (
                (id_arr[:, None] >= 1)
                & (id_arr[:, None] <= 15)
                & (lbl_arr[None, :] >= 1)
                & (lbl_arr[None, :] <= 15)
                & (np.abs(id_arr[:, None] - lbl_arr[None, :]) == 8)
            )
            cost += diff * np.where(cue, 1600, np.where(twin, 18, 55))
            cost[diff & ~twin & (disp > 77 * scale)] = 3000
        else:
            cost += diff * np.where(cue, 1600, 53)
            yellow = np.isin(ids, [1, 9])[:, None] & np.isin(labels, [1, 9])
            cost[diff & yellow] -= 40
            cost[diff & ~yellow & (disp > 77)] = 3000

        missing = (age > 5) & (age < 42)
        if np.any(missing):
            # Reacquire a rolling ball after it crosses a dark rail shadow.
            advanced = pos + velocity * age[:, None] * 0.88
            advanced = np.abs(advanced)
            advanced = np.minimum(advanced, 2 * np.array([tw, th]) - advanced)
            reacquire = norm(advanced[:, None] - pts, axis=2)
            match_ok = ~diff if mode != "snooker" else ~effective_diff
            cost = np.where(missing[:, None] & match_ok, np.minimum(cost, reacquire + 35), cost)
        if rack and mode == "9ball" and impact is not None and k <= impact:
            cost[1:] = 3000
        if rack and mode == "9ball" and impact is not None and impact < k < impact + 6:
            yellow = np.isin(ids, [1, 9])[:, None] & np.isin(labels, [1, 9])
            cost[diff & ~yellow] = 3000
        # A track ending at a jaw must not jump to another like-coloured ball.
        gone = (age > 5) & (norm(pos[:, None] - pockets, axis=2).min(1) < 96 * scale)
        cost[gone[:, None] & (disp > 100 * scale)] = 3000
        limit = np.where(id_arr == 0, 540 * scale, (520 if rack and impact is not None and k < impact + 7 else 340) * scale)
        # Dummy observations let a temporarily obscured ball remain unmatched.
        cost = np.c_[cost, np.tile(limit[:, None], (1, len(ids)))]
        for i, t in zip(*linear_sum_assignment(cost)):
            if t >= len(pts) or cost[i, t] >= limit[i]:
                continue
            p = pts[t]
            if disp[i, t] > 8:
                velocity[i] = (p - pos[i]) / age[i]
            else:
                velocity[i] *= 0.45
            pos[i], last[i], raw[i, k] = p, k, p

    if rack and mode == "9ball" and 1 in initial and 0 in initial and impact is not None and 1 <= impact < len(frames) - 1:
        if math.dist(raw[0, impact - 1], initial[1]) < 520:
            delta = initial[1] - initial[0]
            raw[0, impact] = initial[1] - 57.15 * delta / max(1, norm(delta))

    paths, valid = {}, {}
    for n, arr in zip(ids, raw):
        ok = np.isfinite(arr[:, 0])
        if not np.any(ok):
            ok[0] = True
            arr[0] = initial[n]
        t = np.arange(len(arr))
        q = np.column_stack([np.interp(t, t[ok], a[ok]) for a in arr.T])
        med = median_filter(q, (5, 1), mode="nearest")
        # Preserve real turns and suppress isolated false matches.
        noise = (norm(q - med, axis=1) > 50 * scale) & (norm(np.roll(q, 1, 0) - np.roll(q, -1, 0), axis=1) < 30 * scale)
        q[noise] = med[noise]
        q = gaussian_filter1d(q, 0.66, axis=0, mode="nearest")
        moving = np.flatnonzero(norm(q - initial[n], axis=1) > 25 * scale)
        q[: max(0, moving[0] - 1) if len(moving) else len(q)] = initial[n]
        for k in range(1, len(q)):
            if math.dist(q[k], q[k - 1]) < 6:
                q[k] = q[k - 1]
        paths[n], valid[n] = q, ok
    return paths, valid


def events_for(paths, valid, strike, start, table_w=2540.0, table_h=1270.0, radius=28.575, pockets=None):
    if pockets is None:
        pockets = np.float32([[0, 0], [table_w * 0.5, 0], [table_w, 0], [0, table_h], [table_w * 0.5, table_h], [table_w, table_h]])
    scale = radius / 28.575
    events, down = [], {}
    size = len(paths[0])

    def event(k, kind, n, other, xy):
        events.append(dict(frame=int(start + k), kind=kind, ball=n, other=other, xy=np.round(xy, 2).tolist()))

    for n, q in paths.items():
        last = int(np.flatnonzero(valid[n])[-1])
        dist = norm(pockets - q[last], axis=1)
        if last >= strike and last < size - 6 and dist.min() < 105 * scale and norm(q[last] - q[max(0, last - 7)]) > 28 * scale:
            down[n] = last
            event(last, "pot", n, ["FL", "ML", "NL", "FR", "MR", "NR"][dist.argmin()], pockets[dist.argmin()])
        for side, r in zip("FNLR", [q[:, 0], table_w - q[:, 0], q[:, 1], table_h - q[:, 1]]):
            for k in find_peaks(-r, height=-64 * scale, prominence=23 * scale, distance=7)[0]:
                if k >= strike and k < last:
                    event(k, "rail", n, side, q[k])
        for other, b in paths.items():
            if other <= n:
                continue
            delta = norm(q - b, axis=1)
            for k in find_peaks(-delta, height=-4.0 * radius, prominence=12 * scale, distance=8)[0]:
                if k < strike or k > min(last, down.get(other, size)):
                    continue
                a, z = max(0, k - 3), min(size - 1, k + 4)
                if delta[k] > 2.65 * radius and min(norm(q[z] - q[a]), norm(b[z] - b[a])) < 18 * scale:
                    continue
                if max(norm(q[k] - q[a]), norm(b[k] - b[a])) > 20 * scale and max(norm(q[z] - q[k]), norm(b[z] - b[k])) > 16 * scale:
                    event(k, "collision", n, other, (q[k] + b[k]) / 2)
    return sorted(events, key=lambda e: e["frame"]), down


def estimate_cue_type(frames, cue_px_xy, ball_px_diam, strike_idx, diameter_mm=57.15):
    """Measure a visible ferrule in BGR crops. The ball track sets the aiming ray."""
    unknown = dict(type="unknown", tip_mm_est=None, confidence=0.0, source="visual")
    if strike_idx < 6 or ball_px_diam is None or not np.isfinite(ball_px_diam) or ball_px_diam < 32:
        return unknown
    radius = ball_px_diam / 2
    track_xy = np.asarray(cue_px_xy, dtype=float)
    if track_xy.ndim == 2:
        if track_xy.shape[1] != 2 or len(track_xy) <= strike_idx:
            return unknown
        center = np.median(track_xy[max(0, strike_idx - 12) : strike_idx - 2], axis=0)
        delta = center - track_xy[strike_idx : strike_idx + 6]
        rays = delta[norm(delta, axis=1) > 0.45 * radius]
        if not len(rays):
            return unknown
        ray = rays[0] / norm(rays[0])
    else:
        center, ray = track_xy, None
    if center.shape != (2,) or not np.isfinite(center).all():
        return unknown
    center = center.astype("f")
    distances = np.linspace(1.09, 2.5, 25, dtype="f")[:, None] * radius
    across = np.arange(-round(radius), round(radius) + 0.1, 0.25, dtype="f")[None, :]
    samples = []
    for k in range(max(0, strike_idx - 12), strike_idx - 2):
        frame = frames.get(k) if isinstance(frames, dict) else frames[k] if k < len(frames) else None
        if frame is None or not frame.size:
            continue
        if ray is None:
            angles = np.arange(360, dtype="f") * np.pi / 180
            radial = cv.remap(
                frame, center[0] + distances * np.cos(angles), center[1] + distances * np.sin(angles), cv.INTER_LINEAR
            )
            value = cv.cvtColor(radial, cv.COLOR_BGR2GRAY).astype(float).mean(axis=0)
            contrast = value - (np.roll(value, 14) + np.roll(value, -14)) / 2
            angle = angles[contrast.argmax()]
            dx, dy = np.cos(angle), np.sin(angle)
        else:
            dx, dy = ray
        strip = cv.remap(
            frame,
            np.float32(center[0] + distances * dx - across * dy),
            np.float32(center[1] + distances * dy + across * dx),
            cv.INTER_LINEAR,
        )
        hue, sat, val = cv.split(cv.cvtColor(strip, cv.COLOR_BGR2HSV))
        cloth = (hue >= 36) & (hue <= 122) & (sat > 60) & (val > 45)
        gold = (hue >= 12) & (hue <= 33) & (sat >= 110) & (val >= 135)
        white = (sat < 60) & (val >= 190)
        wood = (hue >= 7) & (hue <= 35) & (sat >= 22) & (val >= 115)
        runs = []
        for row, mask in enumerate(white | gold | wood):
            edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
            for lo, hi in edges.reshape(-1, 2):
                width = (hi - lo) * 0.25
                mid = across[0, lo] + width / 2
                pad = max(4, round(radius * 0.45))
                if not (0.25 * radius < width < 0.51 * radius and abs(mid) < 0.68 * radius and lo >= pad and hi + pad <= len(mask)):
                    continue
                if not (cloth[row, lo - pad : lo].mean() > 0.55 and cloth[row, hi : hi + pad].mean() > 0.55):
                    continue
                core = slice(lo + (hi - lo) // 4, hi - (hi - lo) // 4)
                runs.append((row, width, mid, white[row, core].mean(), gold[row, core].mean(), sat[row, core].mean()))
        if len(runs) < 10:
            continue
        rows, widths, mids, whites, golds, saturation = np.array(runs).T
        if np.max(np.diff(rows)) > 3 or np.ptp(mids) > 0.21 * radius or np.std(widths) > 0.055 * radius:
            continue
        tip = float(np.median(widths) / ball_px_diam * diameter_mm)
        pale, brass = np.mean(whites[:5]), np.mean(golds[:5])
        if 9.0 <= tip <= 10.55 and brass >= 0.67 and saturation[:5].mean() > saturation[-5:].mean() + 22:
            samples.append(("small", tip))
        elif 11.55 <= tip <= 13.25 and pale >= 0.67:
            samples.append(("big", tip))
    if len(samples) < 4 or len({t for t, _ in samples}) != 1:
        return unknown
    widths = [w for _, w in samples]
    if np.std(widths) > 0.5:
        return unknown
    confidence = min(0.95, 0.56 + 0.045 * len(samples) - 0.22 * np.std(widths))
    return dict(
        type=samples[0][0], tip_mm_est=round(float(np.median(widths)), 2), confidence=round(float(confidence), 2), source="visual"
    )


def track(cap, det, seg, ids, index, offset, audio, prior):
    size = len(ids)
    j = int(np.clip(np.searchsorted(ids, round(seg["strike_sec"] * 30)), 1, size - 2))
    frames, rack = [], {}
    crops, origin = {}, None
    for k in range(size):
        ok, f = cap.read()
        if not ok:
            raise RuntimeError("精简视频不完整，请检查剪辑范围")
        obs = det.detect(f)
        if j - 30 <= k <= j + 15 and seg["camera"] == "overhead":
            if origin is None:
                white = next((p for n, p in obs or [] if n == 0), None)
                if white is not None:
                    origin = np.maximum(0, np.int32(project(det.inv, [white])[0] - 2 * det.d1))
            if origin is not None:
                left, top = origin
                span = math.ceil(4 * det.d1)
                crops[k] = f[top : top + span, left : left + span].copy()
        if k == max(0, j - 24) and len(obs or []) <= (4 if det.game_mode == "snooker" else 2):
            rack = pack(f, det)
        frames.append(obs)

    initial = seeds(frames, j, rack, det.game_mode)
    uncertain = False
    if 0 not in initial or len(initial) < 2:
        uncertain = True
        for n, p in prior.items():
            initial.setdefault(n, p)
        for obs in sorted(frames, key=lambda a: -len(a or [])):
            for n, p in obs or []:
                if det.game_mode == "snooker" and n == SNOOKER_RED_CLASS:
                    avail = next((rid for rid in SNOOKER_RED_IDS if rid not in initial), None)
                    if avail is not None:
                        initial[avail] = p
                else:
                    initial.setdefault(n, p)
            if 0 in initial and len(initial) > 1:
                break

    # Graceful placeholder instead of aborting the whole match on one heavily occluded shot.
    if 0 not in initial or len(initial) < 2:
        fallback_obj = 101 if det.game_mode == "snooker" else 1
        initial.setdefault(0, np.array([det.table_w * 0.25, det.table_h * 0.5], dtype=float))
        if len(initial) < 2:
            initial[fallback_obj] = np.array([det.table_w * 0.65, det.table_h * 0.5], dtype=float)
        uncertain = True
        fallback_only = True
    else:
        fallback_only = False

    if not rack:
        for n, p in prior.items():
            if n in initial or n == 0:
                continue
            near = [m for m, q in initial.items() if math.dist(q, p) < 55]
            if near and det.game_mode == "9ball" and {n, near[0]} == {1, 9}:
                initial[n] = initial.pop(near[0])
            elif not near and any(math.dist(q, p) < 35 for obs in frames[:j] for _, q in obs or []):
                initial[n] = p

    paths, valid = link(frames, initial, j, rack, det)
    cue = paths[0]
    moves = norm(np.diff(cue, axis=0), axis=1)
    onset = np.flatnonzero((moves > 15) & (np.abs(np.arange(size - 1) - j) < 16))
    strike = int(onset[0] + 1) if len(onset) else j
    peaks = [k for k in range(max(1, strike - 2), min(size - 1, strike + 2)) if ids[k] < len(audio) and audio[ids[k]] > 4]
    if peaks:
        strike = max(peaks, key=lambda k: audio[ids[k]])
    strike = min(size - 2, strike)
    active = np.flatnonzero(np.max([norm(np.diff(q, axis=0), axis=1) for q in paths.values()], axis=0) > 9)
    rest = int(min(size - 1, max(strike + 1, (active[-1] + 4) if len(active) else j + 1)))
    start = int(ids[0])
    events, down = events_for(
        paths, valid, strike, start, det.table_w, det.table_h, det.radius_mm, det.pockets
    )
    if rack and det.game_mode == "9ball" and 1 in initial:
        k = strike + int(norm(cue[strike:] - initial[1], axis=1).argmin())
        if math.dist(cue[k], initial[1]) < 220:
            delta = initial[1] - initial[0]
            cue[k] = initial[1] - 57.15 * delta / max(1, norm(delta))
            valid[0][k] = False
            events = [e for e in events if e["ball"] or e["frame"] > start + k + 2]
            events.insert(
                0,
                dict(
                    frame=start + k,
                    kind="collision",
                    ball=0,
                    other=1,
                    xy=((cue[k] + initial[1]) / 2).round(2).tolist(),
                ),
            )
            events.sort(key=lambda e: e["frame"])
    hits = [e for e in events if e["kind"] == "collision" and not e["ball"]]
    target = hits[0]["other"] if hits else min((n for n in paths if n), key=lambda n: norm(paths[n] - cue, axis=1).min())
    stop = min(strike + 6, hits[0]["frame"] - start if hits else size - 1)
    velocity = moves[max(0, strike - 1) : max(strike, stop)]
    speed = round(float(np.clip(np.mean(velocity[velocity > 12] if np.any(velocity > 12) else velocity) * 0.03, 0.3, 12)), 2)
    tracks = {}
    for n, q in paths.items():
        uv = project(det.inv, q)
        coords = np.c_[q, uv].round(2).tolist()
        tracks[str(n)] = [p + ["T" if valid[n][i] else "I"] if i <= down.get(n, size) else None for i, p in enumerate(coords)]
    uv = project(det.inv, cue)
    diameter = det.d0 + (det.d1 - det.d0) * (uv[0, 1] - det.rect[1]) / max(1, det.rect[3])
    hint = estimate_cue_type(crops, uv - origin if origin is not None else uv, diameter, strike, det.diameter_mm)
    shot = dict(
        id=index,
        cue_type_hint=hint,
        segment_id=seg["id"],
        start=start,
        end=start + size,
        frames=size,
        sourceFrames=ids.tolist(),
        offset=offset,
        strikeFrame=start + strike,
        restFrame=start + rest,
        side=False,
        camera=seg["camera"],
        isBreak=bool(rack),
        tracks=tracks,
        target=target,
        events=events,
        speed=speed,
        cueDistance=round(float(moves.sum()), 1),
        potted=list(down),
        cueRails=sum(e["kind"] == "rail" and e["ball"] == 0 for e in events),
        rails=sum(e["kind"] == "rail" for e in events),
        uncertain=uncertain or not hits,
        _fallback=fallback_only,
    )
    return shot, {n: p[-1] for n, p in paths.items() if n not in down}


def estimate(shot):
    hits = [e for e in shot["events"] if not e["ball"] and e["kind"] == "collision"]
    if hits:
        hit = hits[0]["frame"]
        a = dict(
            shot,
            id=1 if shot["isBreak"] else max(2, shot["id"]),
            events=[hits[0]] + [e for e in shot["events"] if e["frame"] > hit],
        )
        try:
            result = infer_english(a)
            json.dumps(result, allow_nan=False)
            return result
        except (IndexError, TypeError, ValueError, KeyError):
            pass
    return dict(tip_x=0, tip_y=0, confidence=0, stroke_label="中杆", reasoning="有效碰撞样本不足，请手动标记。")


def enforce_clear_line(shots, radius=28.575, table_w=2540.0, table_h=1270.0):
    """Ensure no false snooker/occlusion violates a clean straight next-shot line."""
    fixed = []
    for idx in range(len(shots) - 1):
        cur, nxt = shots[idx], shots[idx + 1]
        if nxt.get("isBreak") or not nxt.get("target"):
            continue
        t_key = str(nxt["target"])
        if "0" not in nxt["tracks"] or t_key not in nxt["tracks"]:
            continue
        c_pt = nxt["tracks"]["0"][0]
        t_pt = nxt["tracks"][t_key][0]
        if not c_pt or not t_pt:
            continue
        p0 = np.array(c_pt[:2], float)
        p1 = np.array(t_pt[:2], float)
        seg = p1 - p0
        seg_len = float(norm(seg))
        if seg_len < 2.0 * radius:
            continue
        u = seg / seg_len
        n_vec = np.array([-u[1], u[0]])
        for k_str, trk in nxt["tracks"].items():
            if k_str in ("0", t_key) or not trk or not trk[0]:
                continue
            q = np.array(trk[0][:2], float)
            rel = q - p0
            proj = float(np.dot(rel, u))
            if proj <= 0.0 or proj >= seg_len - 2.0 * radius:
                continue
            lat = float(np.dot(rel, n_vec))
            clearance = 2.0 * radius + 1.0
            if abs(lat) < clearance:
                sgn = 1.0 if lat >= 0 else -1.0
                shift = n_vec * (sgn * (clearance - abs(lat)))
                new_q = np.clip(q + shift, radius, np.array([table_w - radius, table_h - radius]))
                for frame_pt in trk:
                    if frame_pt is None:
                        break
                    if norm(np.array(frame_pt[:2]) - q) < 3.0:
                        frame_pt[0], frame_pt[1] = round(float(new_q[0]), 2), round(float(new_q[1]), 2)
                if k_str in cur["tracks"]:
                    for frame_pt in reversed(cur["tracks"][k_str]):
                        if frame_pt is None:
                            continue
                        if norm(np.array(frame_pt[:2]) - q) < 3.0:
                            frame_pt[0], frame_pt[1] = round(float(new_q[0]), 2), round(float(new_q[1]), 2)
                        else:
                            break
                fixed.append((nxt["id"], int(k_str), round(abs(lat), 2)))
    if fixed:
        print("ENFORCE_CLEAR_LINE adjusted:", fixed, flush=True)
    return fixed


def analyze(folder, s, progress):
    plans = plan(folder, s)
    progress(1, "合成精简视频")
    path = compact(folder, plans, progress)
    mode = get_mode(s.get("game_mode", "9ball"))
    det = Detector(s["corners"], s.get("clothColor", "green"), mode["id"])
    cap = cv.VideoCapture(str(path))
    audio = sound(folder / "clip.mp4")
    shots, offset, prior = [], 0, {}
    try:
        for i, (seg, ids) in enumerate(plans):
            progress(31 + 62 * i / len(plans), f"追踪球轨 · {i + 1} / {len(plans)}")
            shot, prior = track(cap, det, seg, ids, i + 1, offset, audio, prior)
            shots.append(shot)
            offset += len(ids)
    finally:
        cap.release()
    if shots and all(sh.get("_fallback") for sh in shots):
        raise ValueError("所有片段均未辨认到白球和目标球，请重新拖动四角对准库边内沿，并确认球类模式与台呢颜色")
    for sh in shots:
        sh.pop("_fallback", None)
    enforce_clear_line(shots, det.radius_mm, det.table_w, det.table_h)
    progress(94, "反推杆法")
    for shot in shots:
        shot["english_inference"] = estimate(shot)
    data = dict(
        gameMode=mode["id"],
        defaultCue=mode["default_cue"],
        table=[det.table_w, det.table_h],
        radius=det.radius_mm,
        H_top=det.H.tolist(),
        corners=s["corners"],
        clothColor=det.cloth_color,
        clip_start_sec=s["clip_start_sec"],
        fps=30,
        width=s["width"],
        height=s["height"],
        total=round(s["duration_sec"] * 30),
        compact=offset,
        shots=shots,
    )
    data_path = folder / "analysis_data.json"
    notes = read(folder / "annotations.json")
    if notes:
        old = read(data_path, {}).get("shots", [])
        by_seg = {a["segment_id"]: notes["shots"][str(a["id"])] for a in old if str(a["id"]) in notes["shots"]}
        notes["shots"] = {str(a["id"]): by_seg[a["segment_id"]] for a in shots if a["segment_id"] in by_seg}
    path.replace(folder / "shots_compact.mp4")
    write(data_path, data)
    if notes:
        for shot in shots:
            entry = notes["shots"].get(str(shot["id"]))
            if entry:
                entry.setdefault("cue_type", mode["default_cue"])
                if entry.get("cue_only"):
                    ai = shot["english_inference"]
                    entry.update(
                        tip_x=ai["tip_x"], tip_y=ai["tip_y"], speed=shot["speed"], stroke_label=ai["stroke_label"]
                    )
        write(folder / "annotations.json", notes)
    s.update(shot_count=len(shots), compact_sec=offset / 30, game_mode=mode["id"], clothColor=det.cloth_color)
