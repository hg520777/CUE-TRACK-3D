"""Shared table geometries, ball ID registries, and media format constants.

Supports three game modes with exact physical dimensions:
- ``9ball``   : Standard 9-foot table (2540 x 1270 mm, R = 28.575 mm)
- ``8ball``   : Chinese 8-ball / American 8-ball (2540 x 1270 mm, R = 28.575 mm)
- ``snooker`` : Full-size 12-foot snooker table (3569 x 1778 mm, R = 26.25 mm)
"""
from __future__ import annotations

import numpy as np

VIDEO_EXTS: frozenset[str] = frozenset(
    {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts", ".flv"}
)
BROWSER_PLAYABLE_EXTS: frozenset[str] = frozenset({".mp4", ".webm", ".m4v"})

CLOTH_COLORS: tuple[str, ...] = ("auto", "green", "blue", "gray")

SNOOKER_RED_CLASS = 100
SNOOKER_RED_IDS: tuple[int, ...] = tuple(range(101, 116))  # 101..115
SNOOKER_COLOR_MAP: dict[int, str] = {
    202: "黄球",
    203: "绿球",
    204: "棕球",
    205: "蓝球",
    206: "粉球",
    207: "黑球",
}

GAME_MODES: dict[str, dict] = {
    "9ball": {
        "id": "9ball",
        "label": "中式九球 / 普尔 9 球",
        "short_label": "9 球",
        "table_mm": (2540.0, 1270.0),
        "radius_mm": 28.575,
        "default_cue": "big",
        "ball_ids": list(range(0, 10)),
    },
    "8ball": {
        "id": "8ball",
        "label": "中式八球 / 美式 8 球",
        "short_label": "中八",
        "table_mm": (2540.0, 1270.0),
        "radius_mm": 28.575,
        "default_cue": "small",
        "ball_ids": list(range(0, 16)),
    },
    "snooker": {
        "id": "snooker",
        "label": "斯诺克 (12 尺台)",
        "short_label": "斯诺克",
        "table_mm": (3569.0, 1778.0),
        "radius_mm": 26.25,
        "default_cue": "small",
        "ball_ids": [0, *SNOOKER_RED_IDS, *sorted(SNOOKER_COLOR_MAP)],
    },
}


def get_mode(name: str | None) -> dict:
    """Return the normalized game-mode configuration dict (defaults to ``9ball``)."""
    key = (name or "9ball").strip().lower()
    if key in ("8", "chinese8", "chinese_8ball", "eight", "8-ball"):
        key = "8ball"
    elif key in ("9", "nine", "9-ball", "pool9"):
        key = "9ball"
    elif key in ("snk", "12ft"):
        key = "snooker"
    return GAME_MODES.get(key, GAME_MODES["9ball"])


def is_snooker_red(ball_id: int | str) -> bool:
    """Return True if ``ball_id`` refers to one of the 15 snooker reds (101..115)."""
    try:
        n = int(ball_id)
    except (TypeError, ValueError):
        return False
    return 101 <= n <= 115


def is_snooker_red_like(ball_id: int | str) -> bool:
    """Return True for either the raw snooker red class (100) or tracked IDs (101..115)."""
    try:
        n = int(ball_id)
    except (TypeError, ValueError):
        return False
    return n == SNOOKER_RED_CLASS or 101 <= n <= 115


def board_corners_mm(mode: str | dict | None = "9ball") -> np.ndarray:
    """Return [FL, FR, NR, NL] board coordinates in mm as float32 (4, 2)."""
    cfg = mode if isinstance(mode, dict) else get_mode(mode)
    w, h = cfg["table_mm"]
    return np.float32([[0.0, 0.0], [0.0, h], [w, h], [w, 0.0]])


def pockets_mm(mode: str | dict | None = "9ball") -> np.ndarray:
    """Return the 6 pocket centers [FL, ML, NL, FR, MR, NR] in mm as float32 (6, 2)."""
    cfg = mode if isinstance(mode, dict) else get_mode(mode)
    w, h = cfg["table_mm"]
    return np.float32(
        [[0.0, 0.0], [w * 0.5, 0.0], [w, 0.0], [0.0, h], [w * 0.5, h], [w, h]]
    )


def ball_label(ball_id: int, mode: str | None = "9ball") -> str:
    """Return a concise human-readable Chinese name for a ball ID."""
    n = int(ball_id)
    if n == 0:
        return "白球"
    if mode == "snooker" or n >= 100:
        if is_snooker_red_like(n):
            return "红球"
        return SNOOKER_COLOR_MAP.get(n, f"{n} 号")
    if mode == "8ball" and n == 8:
        return "黑八"
    return f"{n} 号球"
