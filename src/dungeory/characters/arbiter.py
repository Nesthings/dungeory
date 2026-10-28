from __future__ import annotations

import math

from ._base import BONE, COLS, FPS, PERIOD, RGB, ROWS, STEEL, STONE, mix, ramp, shade
from ._base import frame as _render_frame

NAME = "THE ARBITER"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    if abs(x) > 0.68 and -0.90 < y < 0.86:
        return ramp(STONE, 0.18)
    if -0.95 < y < -0.76 and abs(x) < 0.70:
        return ramp(STONE, 0.22)
    if math.hypot(x, y + 0.30) < 0.25 and y < -0.10:
        if ((x) / 0.21) ** 2 + ((y + 0.42) / 0.25) ** 2 < 1:
            if ((x) / 0.15) ** 2 + ((y + 0.42) / 0.17) ** 2 < 1:
                left_eye = (
                    abs(x + 0.06) < 0.026 and abs(y + 0.36) < 0.022
                )
                right_eye = (
                    abs(x - 0.06) < 0.026 and abs(y + 0.36) < 0.022
                )
                if left_eye or right_eye:
                    return shade(BONE, 0.55 + 0.35 * math.sin(1.4 * t))
                return None
            return ramp(STONE, 0.38)
        return ramp(STONE, 0.28)
    if -0.10 < y < 0.70 and abs(x) < 0.26 + 0.16 * (y + 0.10):
        return ramp(STONE, 0.24)
    if abs(x) < 0.025 and -0.78 < y < 0.82:
        shine = 0.62 + 0.38 * math.sin(8 * y - 2.2 * t)
        return mix((120, 126, 132), (240, 240, 230), shine)
    if abs(y - 0.10) < 0.016 and abs(x) < 0.20:
        return BONE
    if abs(y - 0.10) < 0.012 and 0.20 < abs(x) < 0.36:
        return STEEL
    for side in (-1, 1):
        if abs(x - 0.28 * side) < 0.010 and 0.10 < y < 0.28:
            return STEEL
        if math.hypot(x - 0.28 * side, y - 0.30) < 0.05:
            return STEEL
    for k in range(10):
        px = 0.75 * math.sin(t * 0.18 + k * 1.9)
        py = 0.8 * math.cos(t * 0.14 + k * 2.2)
        if math.hypot(x - px, y - py) < 0.014:
            return STONE[1]
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
