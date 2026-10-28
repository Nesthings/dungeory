from __future__ import annotations

import math

from ._base import BONE, COLS, FPS, PERIOD, RGB, ROWS, STEEL, mix, shade
from ._base import frame as _render_frame

NAME = "THE EXAMINER"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    skull = ((x) / 0.370) ** 2 + ((y + 0.30) / 0.375) ** 2 < 1
    if skull:
        machine = x > 0
        if abs(x) < 0.014:
            return shade(BONE, 0.35)
        if machine and math.sin((y + 1) * 24) > 0.78:
            return STEEL
        if not machine and math.sin(21 * x + 13 * y) > 0.88:
            return shade(BONE, 0.35)
        for side in (-1, 1):
            if ((x - 0.125 * side) / 0.125) ** 2 + ((y + 0.32) / 0.110) ** 2 < 1:
                glowx = 0.035 * math.sin(0.9 * t)
                if math.hypot(x - (0.125 * side + glowx), y + 0.32) < 0.028:
                    return BONE
                return mix((16, 18, 20), (70, 74, 78), 0.45)
        if -0.06 < y < 0.02 and abs(x) < 0.035:
            return shade(BONE, 0.3)
        if 0.02 < y < 0.14 and ((x + 1) * 13 % 1) > 0.34:
            return BONE if x < 0 else STEEL
        if 0.14 < y < 0.20 and abs(x) < 0.22:
            return BONE
        return BONE if not machine else STEEL
    if 0.20 < y < 0.31 and abs(x) < 0.19:
        return shade(BONE, 0.35)
    for side in (-1, 1):
        if abs(y - 0.05) < 0.018 and 0.26 < abs(x) < 0.56:
            return STEEL
        if abs(x - 0.52 * side) < 0.018 and 0.05 < y < 0.40:
            return STEEL
        if math.hypot(x - 0.55 * side, y - 0.42) < 0.028:
            return STEEL
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
