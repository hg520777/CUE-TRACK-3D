"""End-to-end tests for 8-ball, Snooker 12-ft tracking, health check, and streaming upload."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

import cv2 as cv
import numpy as np

from cue_track import auto_pipeline as pipeline
from cue_track import serve
from cue_track.game_modes import is_snooker_red

QA_ROOT = Path(r"D:\AG\cache\cue_track_v2_qa")


def _make_synth_video(out_path: Path, mode: str, n_frames: int = 120):
    """Render a crisp 1280x720 synthetic overhead billiards video with moving balls."""
    w, h = 1280, 720
    # Table rectangle inside frame
    tx0, ty0, tx1, ty1 = (160, 140, 1120, 620)
    if mode == "snooker":
        tw_mm, th_mm, r_mm = 3569.0, 1778.0, 26.25
        # Keep 2:1 aspect inside frame
        tx0, ty0, tx1, ty1 = (140, 130, 1140, 630)
    else:
        tw_mm, th_mm, r_mm = 2540.0, 1270.0, 28.575

    sx = (tx1 - tx0) / tw_mm
    sy = (ty1 - ty0) / th_mm
    r_px = max(6, int(round(r_mm * (sx + sy) * 0.5)))

    def mm_to_px(x_mm, y_mm):
        return int(round(tx0 + x_mm * sx)), int(round(ty1 - y_mm * sy))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_mp4 = out_path.with_suffix(".raw.mp4")
    fourcc = cv.VideoWriter_fourcc(*"mp4v")
    vw = cv.VideoWriter(str(raw_mp4), fourcc, 30.0, (w, h))

    # Build base frame with dark rails + green cloth
    base = np.full((h, w, 3), (24, 24, 26), dtype=np.uint8)
    cv.rectangle(base, (tx0 - 26, ty0 - 26), (tx1 + 26, ty1 + 26), (48, 88, 56), -1)
    cv.rectangle(base, (tx0, ty0), (tx1, ty1), (52, 138, 62), -1)
    # Subtle dark seam line along inner cushion edge
    cv.rectangle(base, (tx0, ty0), (tx1, ty1), (20, 60, 26), 2)

    for k in range(n_frames):
        fr = base.copy()
        t = max(0.0, (k - 25) / 50.0)
        t = min(1.0, t)
        if mode == "8ball":
            # Cue ball moves toward stripe 11; solid 3 & black 8 sit on table
            cue_x = 550.0 + 480.0 * t
            cue_y = 635.0
            balls = [
                (0, cue_x, cue_y, (245, 245, 245), False),
                (11, 1180.0 + (260.0 * max(0.0, t - 0.55)), 635.0, (40, 40, 220), True),
                (3, 1580.0, 920.0, (35, 35, 210), False),
                (8, 1980.0, 410.0, (18, 18, 22), False),
                (2, 820.0, 320.0, (200, 90, 25), False),
            ]
            for bid, x_mm, y_mm, bgr, is_stripe in balls:
                px, py = mm_to_px(x_mm, y_mm)
                if is_stripe:
                    cv.circle(fr, (px, py), r_px, (242, 242, 242), -1)
                    cv.rectangle(fr, (px - r_px, py - max(2, r_px // 3)), (px + r_px, py + max(2, r_px // 3)), bgr, -1)
                    # Re-clip circle edge cleanly
                    mask = np.zeros((r_px * 2 + 4, r_px * 2 + 4), np.uint8)
                    cv.circle(mask, (r_px + 2, r_px + 2), r_px, 255, -1)
                    sub = fr[py - r_px - 2 : py + r_px + 2, px - r_px - 2 : px + r_px + 2]
                    orig = base[py - r_px - 2 : py + r_px + 2, px - r_px - 2 : px + r_px + 2]
                    sub[mask == 0] = orig[mask == 0]
                else:
                    cv.circle(fr, (px, py), r_px, bgr, -1)
        else:
            # Snooker: cue ball + 6 distinct reds + yellow/green/blue/pink/black
            cue_x = 920.0 + 520.0 * t
            balls = [
                (0, cue_x, 889.0, (245, 245, 245)),
                (101, 1680.0 + (220.0 * max(0.0, t - 0.5)), 889.0, (28, 28, 210)),
                (102, 2320.0, 600.0, (28, 28, 210)),
                (103, 2480.0, 889.0, (28, 28, 210)),
                (104, 2480.0, 1180.0, (28, 28, 210)),
                (105, 2720.0, 740.0, (28, 28, 210)),
                (106, 2720.0, 1040.0, (28, 28, 210)),
                (202, 737.0, 1180.0, (20, 215, 245)),
                (205, 1784.0, 500.0, (210, 100, 20)),
                (207, 3245.0, 889.0, (18, 18, 22)),
            ]
            for bid, x_mm, y_mm, bgr in balls:
                px, py = mm_to_px(x_mm, y_mm)
                cv.circle(fr, (px, py), r_px, bgr, -1)
        vw.write(fr)
    vw.release()
    # Transcode with ffmpeg into standard H.264 container requested by out_path
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(raw_mp4), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_path)],
        check=True,
    )
    raw_mp4.unlink(missing_ok=True)
    return [[tx0, ty0], [tx1, ty0], [tx1, ty1], [tx0, ty1]]


class TestMultiModeAndUpload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QA_ROOT.mkdir(parents=True, exist_ok=True)

    def test_8ball_end_to_end_pipeline(self):
        with tempfile.TemporaryDirectory(dir=str(QA_ROOT)) as td:
            folder = Path(td)
            src = folder / "synth_8ball.mp4"
            corners = _make_synth_video(src, "8ball", n_frames=120)
            s = {
                "id": "t8",
                "game_mode": "8ball",
                "cloth_color": "green",
                "source_path": str(src),
                "audio": False,
                "clip_start_sec": 0.0,
                "clip_end_sec": 4.0,
                "duration_sec": 4.0,
                "width": 1280,
                "height": 720,
            }
            pipeline.prepare(folder, s, lambda p, st: None)
            # Lock exact synthetic corners for deterministic ID assertions
            s["corners"] = corners
            s["clothColor"] = "green"
            segs = [{"id": 1, "start_sec": 0.0, "end_sec": 4.0, "strike_sec": 0.85, "rest_sec": 3.5, "enabled": True, "label": "第 1 杆", "camera": "overhead", "thumb": ""}]
            pipeline.write(folder / "segments.json", segs)
            pipeline.analyze(folder, s, lambda p, st: None)
            data = json.loads((folder / "analysis_data.json").read_text("utf8"))
            self.assertEqual(data["gameMode"], "8ball")
            self.assertEqual(data["table"], [2540.0, 1270.0])
            self.assertEqual(data["defaultCue"], "small")
            tids = {int(k) for k in data["shots"][0]["tracks"]}
            self.assertIn(0, tids)
            self.assertIn(8, tids)
            self.assertTrue(any(n >= 9 for n in tids), f"Expected stripe ball ID >= 9, got {tids}")

    def test_snooker_end_to_end_pipeline(self):
        with tempfile.TemporaryDirectory(dir=str(QA_ROOT)) as td:
            folder = Path(td)
            src = folder / "synth_snooker.mp4"
            corners = _make_synth_video(src, "snooker", n_frames=120)
            s = {
                "id": "tsnk",
                "game_mode": "snooker",
                "cloth_color": "green",
                "source_path": str(src),
                "audio": False,
                "clip_start_sec": 0.0,
                "clip_end_sec": 4.0,
                "duration_sec": 4.0,
                "width": 1280,
                "height": 720,
            }
            pipeline.prepare(folder, s, lambda p, st: None)
            s["corners"] = corners
            s["clothColor"] = "green"
            segs = [{"id": 1, "start_sec": 0.0, "end_sec": 4.0, "strike_sec": 0.85, "rest_sec": 3.5, "enabled": True, "label": "第 1 杆", "camera": "overhead", "thumb": ""}]
            pipeline.write(folder / "segments.json", segs)
            pipeline.analyze(folder, s, lambda p, st: None)
            data = json.loads((folder / "analysis_data.json").read_text("utf8"))
            self.assertEqual(data["gameMode"], "snooker")
            self.assertEqual(data["table"], [3569.0, 1778.0])
            self.assertEqual(data["radius"], 26.25)
            self.assertEqual(data["defaultCue"], "small")
            tids = {int(k) for k in data["shots"][0]["tracks"]}
            reds = [n for n in tids if is_snooker_red(n)]
            self.assertIn(0, tids)
            self.assertGreaterEqual(len(reds), 4, f"Expected multiple snooker reds tracked simultaneously, got {tids}")

    def test_health_and_mov_upload(self):
        os.environ["CUE_TRACK_QUIET"] = "1"
        server = serve.create_server("127.0.0.1", 0)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        uploaded_path = None
        try:
            with urlopen(base + "/api/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read())
                self.assertTrue(health["ffmpeg"])
                self.assertIn(".mov", health["video_exts"])
                self.assertEqual(len(health["modes"]), 3)

            with urlopen(base + "/api/sessions", timeout=5) as resp:
                sessions = json.loads(resp.read())
                ids = [x["id"] for x in sessions]
                self.assertEqual(ids[0], "demo")
                self.assertIn("demo_8ball", ids)
                self.assertIn("demo_snooker", ids)

            # Create tiny .mov and upload it via streaming POST
            with tempfile.TemporaryDirectory(dir=str(QA_ROOT)) as td:
                mov = Path(td) / "upload_test.mov"
                _make_synth_video(mov, "8ball", n_frames=30)
                raw = mov.read_bytes()
                req = Request(
                    base + "/api/sources/upload?filename=qa_upload_test.mov",
                    data=raw,
                    headers={"Content-Type": "application/octet-stream", "Origin": base},
                    method="POST",
                )
                with urlopen(req, timeout=15) as resp:
                    self.assertEqual(resp.status, 200)
                    info = json.loads(resp.read())
                    uploaded_path = Path(info["path"])
                    self.assertTrue(uploaded_path.is_file())
                    self.assertEqual(info["ext"], ".mov")
                    self.assertFalse(info["browser_playable"])
        finally:
            server.shutdown()
            server.server_close()
            if uploaded_path and uploaded_path.exists():
                uploaded_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
