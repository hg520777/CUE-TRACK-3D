"""Unit tests for reusable forensic 3D PnP, smoothing, and QA gate modules."""
import unittest
import cv2 as cv
import numpy as np

from cue_track.forensic import (
    BALL_RADIUS_MM,
    BOARD_6PT_MM,
    H_NOSE_M,
    TABLE_SIZE_MM,
    calibrate_overhead_pnp,
    calibrate_side_pnp,
    check_clear_line,
    check_no_penetration,
    check_shot_closure,
    compute_reprojection_rmse,
    detect_duplicate_frames,
    fit_rail_impact,
    project_points_2d,
    smooth_trajectory_irls,
)


def _synth_overhead():
    K = np.array([[2200.0, 0.0, 960.0], [0.0, 2200.0, 540.0], [0.0, 0.0, 1.0]])
    rvec = np.array([[0.32], [0.02], [-0.01]])
    tvec = np.array([[0.0], [0.05], [4.2]])
    nose_xyz = np.c_[(BOARD_6PT_MM - TABLE_SIZE_MM / 2.0) / 1000.0, np.full(6, H_NOSE_M)]
    nose_px = cv.projectPoints(nose_xyz, rvec, tvec, K, None)[0].reshape(-1, 2)
    return K, rvec, tvec, nose_px


class TestForensicMath(unittest.TestCase):
    def test_overhead_pnp_recovers_ball_plane_submillimetre(self):
        K, rvec, tvec, nose_px = _synth_overhead()
        H_ball, calib = calibrate_overhead_pnp(nose_px, f_init=2100.0, cx_init=960.0, cy_init=540.0)
        self.assertLess(calib["maxPx"], 0.05)
        # Test arbitrary ball centers on z = BALL_RADIUS_MM
        world_pts = np.array([[400.0, 300.0], [1270.0, 635.0], [2100.0, 980.0]])
        xyz = np.c_[(world_pts - TABLE_SIZE_MM / 2.0) / 1000.0, np.full(3, BALL_RADIUS_MM / 1000.0)]
        img_px = cv.projectPoints(xyz, rvec, tvec, K, None)[0].reshape(-1, 2)
        recovered = project_points_2d(img_px, H_ball)
        err = np.linalg.norm(recovered - world_pts, axis=1)
        self.assertLess(err.max(), 0.5)
        rmse = compute_reprojection_rmse(world_pts, img_px, np.linalg.inv(H_ball))
        self.assertLess(rmse["maxPx"], 0.5)

    def test_side_pnp_calibration(self):
        K = np.array([[1800.0, 0.0, 960.0], [0.0, 1800.0, 540.0], [0.0, 0.0, 1.0]])
        rvec = np.array([[1.05], [0.05], [0.0]])
        tvec = np.array([[0.1], [0.2], [3.1]])
        world_xy = np.vstack([BOARD_6PT_MM[:4], [[900.0, 400.0], [1500.0, 800.0], [1800.0, 500.0]]])
        heights = np.array([H_NOSE_M] * 4 + [BALL_RADIUS_MM / 1000.0] * 3)
        xyz = np.c_[(world_xy - TABLE_SIZE_MM / 2.0) / 1000.0, heights]
        px = cv.projectPoints(xyz, rvec, tvec, K, None)[0].reshape(-1, 2)
        H_side, calib = calibrate_side_pnp(world_xy, heights, px, f_init=1900.0)
        self.assertEqual(H_side.shape, (3, 3))
        self.assertLess(calib["rmsPx"], 0.5)

    def test_fit_rail_impact_subframe(self):
        ts = np.arange(0, 9)
        # Rebound at exact t = 4.25 on L rail (y = R)
        wall = BALL_RADIUS_MM
        pos = []
        for t in ts:
            dt = t - 4.25
            y = wall + (-30.0 * dt if dt < 0 else 28.0 * dt)
            x = 900.0 + 18.0 * dt
            pos.append([x, y])
        xy, dt = fit_rail_impact(ts, pos, 4, "L")
        self.assertAlmostEqual(xy[1], wall, places=2)
        self.assertAlmostEqual(xy[0], 900.0, delta=2.0)
        self.assertAlmostEqual(dt, 0.25, delta=0.05)

    def test_smooth_trajectory_irls_preserves_pins_and_breaks(self):
        ts = np.arange(20)
        rng = np.random.default_rng(7)
        true_xy = np.c_[100.0 + 10.0 * ts, 500.0 + 2.0 * ts]
        noisy = true_xy + rng.normal(0, 3.0, size=true_xy.shape)
        pins = {0: true_xy[0], 19: true_xy[19]}
        smoothed = smooth_trajectory_irls(noisy, ts, cut_frames=[10], anchor_pins=pins)
        np.testing.assert_allclose(smoothed[0], true_xy[0], atol=1e-6)
        np.testing.assert_allclose(smoothed[19], true_xy[19], atol=1e-6)
        self.assertLess(np.linalg.norm(smoothed - true_xy), np.linalg.norm(noisy - true_xy))

    def test_duplicate_detection(self):
        diffs = np.array([5.2, 0.3, 4.8, 0.1, 6.0])
        mask = detect_duplicate_frames(diffs, threshold=1.0)
        # diffs[i] is the change between frame i and frame i+1, so diffs[1]=0.3 flags frame 2 and diffs[3]=0.1 flags frame 4
        self.assertEqual(mask.tolist(), [False, False, True, False, True, False])

    def test_qa_gates(self):
        clean = {
            "0": [[100.0, 500.0], [200.0, 500.0]],
            "1": [[500.0, 500.0], [500.0, 500.0]],
        }
        self.assertTrue(check_no_penetration(clean)[0])
        crossing = {
            "0": [[100.0, 500.0], [900.0, 500.0]],
            "1": [[500.0, 500.0], [500.0, 500.0]],
        }
        ok, rep = check_no_penetration(crossing)
        self.assertFalse(ok)
        self.assertLess(rep["minSweptMM"], 1.0)

        self.assertFalse(check_clear_line([100, 500], [900, 500], {"3": [500, 510]})[0])
        self.assertTrue(check_clear_line([100, 500], [900, 500], {"3": [500, 700]})[0])

        next_exact = {"0": [[200.0, 500.0]], "1": [[500.0, 500.0]]}
        next_shifted = {"0": [[202.0, 500.0]], "1": [[500.0, 500.0]]}
        self.assertTrue(check_shot_closure(clean, next_exact)[0])
        self.assertFalse(check_shot_closure(clean, next_shifted, tol_mm=0.5)[0])


if __name__ == "__main__":
    unittest.main()
