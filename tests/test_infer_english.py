"""Unit tests for geometric English/spin inference."""
import math
import unittest
import numpy as np

from cue_track.infer_english import infer


def _make_shot(shot_id, cue_pts, obj_pts, events, strike=0, rest=None, is_break=False):
    n = len(cue_pts)
    if rest is None:
        rest = n - 1
    tracks = {
        "0": [[float(p[0]), float(p[1]), 0.0, 0.0, "T"] for p in cue_pts],
        "2": [[float(p[0]), float(p[1]), 0.0, 0.0, "T"] for p in obj_pts],
    }
    return {
        "id": shot_id,
        "start": 0,
        "strikeFrame": strike,
        "restFrame": rest,
        "target": 2,
        "isBreak": is_break,
        "side": False,
        "events": events,
        "tracks": tracks,
    }


class TestInferEnglish(unittest.TestCase):
    def test_follow_shot_positive_tip_y(self):
        # Cue travels along +x, hits 2-ball head-on at frame 10, follows forward +x
        cue = [[500 + 20 * i, 600] for i in range(10)] + [[700 + 14 * (i - 10), 600] for i in range(10, 35)]
        obj = [[757.15, 600]] * 10 + [[757.15 + 25 * (i - 10), 600] for i in range(10, 35)]
        ev = [{"frame": 10, "kind": "collision", "ball": 0, "other": 2, "xy": [728.5, 600]}]
        res = infer(_make_shot(2, cue, obj, ev))
        self.assertGreater(res["tip_y"], 0.1)
        self.assertEqual(res["tip_x"], 0.0)
        self.assertIsNone(res["cushion_deflection_deg"])
        self.assertLessEqual(math.hypot(res["tip_x"], res["tip_y"]), 0.65)

    def test_draw_shot_negative_tip_y(self):
        # Cue travels along +x, hits 2-ball head-on at frame 10, draws straight back along -x
        cue = [[500 + 20 * i, 600] for i in range(10)] + [[700 - 16 * (i - 10), 600] for i in range(10, 35)]
        obj = [[757.15, 600]] * 10 + [[757.15 + 25 * (i - 10), 600] for i in range(10, 35)]
        ev = [{"frame": 10, "kind": "collision", "ball": 0, "other": 2, "xy": [728.5, 600]}]
        res = infer(_make_shot(2, cue, obj, ev))
        self.assertLess(res["tip_y"], -0.1)
        self.assertIn("低杆", res["stroke_label"])

    def test_break_shot_stays_center_baseline(self):
        cue = [[500 + 20 * i, 600] for i in range(10)] + [[700 - 10 * (i - 10), 600] for i in range(10, 25)]
        obj = [[757.15, 600]] * 10 + [[757.15 + 25 * (i - 10), 600] for i in range(10, 25)]
        ev = [{"frame": 10, "kind": "collision", "ball": 0, "other": 2, "xy": [728.5, 600]}]
        res = infer(_make_shot(1, cue, obj, ev, is_break=True))
        self.assertEqual(res["tip_y"], 0.0)
        self.assertEqual(res["confidence"], 0.15)

    def test_right_english_sign_on_r_rail(self):
        # Approach R rail (y = W - R) moving toward +x; rebound strongly further toward +x => positive delta & tip_x
        cue = []
        for i in range(10):
            cue.append([500 + 20 * i, 900])
        # After contact at frame 10, cue heads toward R rail at frame 20 (x=1000, y=1241)
        for i in range(10, 21):
            u = (i - 10) / 10
            cue.append([700 + 300 * u, 900 + 341 * u])
        # Rebound with right English kicks sharper along +x (x=1000 -> 1650 over 10 frames)
        for i in range(21, 31):
            u = (i - 20) / 10
            cue.append([1000 + 650 * u, 1241 - 241 * u])
        obj = [[757.15, 900]] * 10 + [[757.15 + 30 * (i - 10), 900] for i in range(10, 31)]
        ev = [
            {"frame": 10, "kind": "collision", "ball": 0, "other": 2, "xy": [728.5, 900]},
            {"frame": 20, "kind": "rail", "ball": 0, "other": "R", "xy": [1000, 1241]},
        ]
        res = infer(_make_shot(3, cue, obj, ev))
        self.assertGreater(res["cushion_deflection_deg"], 0)
        self.assertGreater(res["tip_x"], 0)
        self.assertLessEqual(math.hypot(res["tip_x"], res["tip_y"]), 0.65)


if __name__ == "__main__":
    unittest.main()
