"""Reusable forensic mathematics for multi-camera billiards reconstruction.

Zero single-match hardcoding. Pair these probes with an AI coding agent or
custom solver script when handling broadcast camera cuts, referee occlusions,
or frame-rate conversion duplicates.
"""
from cue_track.forensic.camera_pnp import (
    BALL_RADIUS_MM,
    BOARD_6PT_MM,
    H_NOSE_M,
    POCKETS_MM,
    TABLE_SIZE_MM,
    calibrate_overhead_pnp,
    calibrate_side_pnp,
    project_points_2d,
)
from cue_track.forensic.subpixel_ball import (
    detect_duplicate_frames,
    fit_ball_center,
    fit_upper_arc,
)
from cue_track.forensic.trajectory_refine import (
    fit_contact_impact,
    fit_rail_impact,
    smooth_trajectory_irls,
)
from cue_track.forensic.qa_gates import (
    check_clear_line,
    check_no_penetration,
    check_shot_closure,
    compute_reprojection_rmse,
)

__all__ = [
    "BALL_RADIUS_MM",
    "BOARD_6PT_MM",
    "H_NOSE_M",
    "POCKETS_MM",
    "TABLE_SIZE_MM",
    "calibrate_overhead_pnp",
    "calibrate_side_pnp",
    "project_points_2d",
    "detect_duplicate_frames",
    "fit_ball_center",
    "fit_upper_arc",
    "fit_contact_impact",
    "fit_rail_impact",
    "smooth_trajectory_irls",
    "check_clear_line",
    "check_no_penetration",
    "check_shot_closure",
    "compute_reprojection_rmse",
]
